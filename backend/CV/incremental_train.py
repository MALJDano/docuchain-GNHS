#!/usr/bin/env python3
"""
Incremental Training with Champion/Challenger Gating
======================================================
A model that genuinely improves every time it is trained - on synthetic
crops, real crops, or both - rather than merely changing.

WHY THIS EXISTS

`finetune_trocr.py` trains one model, once, from the pretrained checkpoint.
Run it twice and you get two unrelated models; the second knows nothing of
the first. Worse, every fine-tuned checkpoint this project has produced
measured WORSE than the pretrained baseline:

    180 held-out synthetic crops        char acc    exact
    microsoft/trocr-base-handwritten      88.0%     47.2%
    best fine-tuned variant               42.1%      2.8%

Simply chaining runs (`--base-model ./previous`) would have compounded that
damage round after round, with nothing to notice it was happening.

So "learns every time" needs three things, not one:

  1. CHAINING - each round starts from the current best checkpoint, so
     learning carries forward instead of restarting.

  2. ACCUMULATION - each round trains on the union of every registered
     data source, not just the newest batch. Neural networks overwrite:
     train only on new data and the model forgets the old. Replaying
     everything is what makes the knowledge additive.

  3. A GATE - after training, candidate and champion are both scored on a
     holdout that neither has trained on. The candidate is promoted only
     if it is actually better. Without this, "learns every time" is just
     "changes every time", which is precisely how this project ended up
     shipping worse models while the loss curve looked healthy.

The gate is the part that makes the claim true. A rejected round is not a
failure of the system - it is the system doing its job, and it leaves the
best known model in place.

USAGE

    # register data sources (repeatable; synthetic and real both welcome)
    python incremental_train.py add ./synthetic_mixed
    python incremental_train.py add ./more_real_crops

    # run a training round: trains, evaluates, promotes or rejects
    python incremental_train.py train --epochs 4

    # what has happened so far, and which model is in use
    python incremental_train.py status

    # path to the current best model, for scripts
    python incremental_train.py champion

The holdout defaults to ./dataset (the hand-labelled real crops) and is
never trained on, even if registered. That is deliberate: the only number
worth gating on is performance on real documents the model has not seen.
"""

import argparse
import csv
import gc
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

CV_DIR = os.path.dirname(os.path.abspath(__file__))
if CV_DIR not in sys.path:
    sys.path.insert(0, CV_DIR)

STORE_DIR = "model_store"
REGISTRY = "registry.json"
BASELINE_MODEL = "microsoft/trocr-base-handwritten"


def _is_offline(offline_flag: bool = False) -> bool:
    return (
        offline_flag
        or os.getenv("HF_HUB_OFFLINE") == "1"
        or os.getenv("TRANSFORMERS_OFFLINE") == "1"
    )


def _load_trocr(model_name: str, offline: bool = False):
    """Load TrOCR processor and model, honoring HF_HUB_OFFLINE / local cache."""
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel

    local_only = _is_offline(offline)
    try:
        processor = TrOCRProcessor.from_pretrained(model_name, local_files_only=local_only)
        model = VisionEncoderDecoderModel.from_pretrained(model_name, local_files_only=local_only)
    except Exception:
        if local_only:
            raise
        processor = TrOCRProcessor.from_pretrained(model_name, local_files_only=True)
        model = VisionEncoderDecoderModel.from_pretrained(model_name, local_files_only=True)
    return processor, model


def _free_cuda_memory():
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


class _CachedDataset:
    """Caches deterministic dataset items after epoch 1 to avoid repeating CPU preprocessing."""

    def __init__(self, base_ds):
        self.base_ds = base_ds
        self._cache = {}

    def __len__(self):
        return len(self.base_ds)

    def __getitem__(self, idx):
        if idx not in self._cache:
            self._cache[idx] = self.base_ds[idx]
        return self._cache[idx]


def _collate_trocr_batch(features, pad_token_id: int, decoder_start_token_id: int):
    """Stack pixel_values/labels and build decoder_input_ids so label smoothing works with VisionEncoderDecoderModel."""
    import torch

    pixel_values = torch.stack([f["pixel_values"] for f in features])
    labels = torch.stack([f["labels"] for f in features])
    decoder_input_ids = labels.new_zeros(labels.shape)
    decoder_input_ids[:, 1:] = labels[:, :-1].clone()
    decoder_input_ids[:, 0] = decoder_start_token_id
    decoder_input_ids.masked_fill_(decoder_input_ids == -100, pad_token_id)
    return {
        "pixel_values": pixel_values,
        "labels": labels,
        "decoder_input_ids": decoder_input_ids,
    }


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

def registry_path(store):
    return os.path.join(store, REGISTRY)


def load_registry(store):
    path = registry_path(store)
    if not os.path.isfile(path):
        return {
            "champion": None,          # None means the pretrained baseline
            "champion_score": None,
            "sources": [],
            "holdout": None,
            "rounds": [],
        }
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_registry(store, reg):
    os.makedirs(store, exist_ok=True)
    with open(registry_path(store), "w", encoding="utf-8") as f:
        json.dump(reg, f, indent=2)


def champion_model(reg):
    """The checkpoint currently in use. None means the pretrained baseline."""
    return reg["champion"] or BASELINE_MODEL


# ---------------------------------------------------------------------------
# Data accumulation
# ---------------------------------------------------------------------------

def read_source(source_dir, labels_file="labels.csv"):
    """
    Read one registered data source into example dicts.

    Rows with an empty label are skipped - they are unlabelled, not blank
    ground truth. Image paths are resolved to absolute so sources can live
    anywhere and the union still works.
    """
    labels_path = os.path.join(source_dir, labels_file)
    images_dir = os.path.join(source_dir, "images")
    if not os.path.isfile(labels_path):
        raise FileNotFoundError(f"{labels_path} not found")

    examples, skipped = [], 0
    with open(labels_path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            label = (row.get("label") or "").strip()
            if not label:
                skipped += 1
                continue
            img = os.path.abspath(os.path.join(images_dir, row["crop_filename"]))
            if not os.path.isfile(img):
                skipped += 1
                continue
            examples.append({
                "image_path": img,
                "text": label,
                "field": row.get("field_name", ""),
                # Group by source document/style so the train/val split
                # inside a round never puts one document on both sides.
                "group": (row.get("source_image") or source_dir).strip(),
                "origin": source_dir,
            })
    return examples, skipped


def _content_id(path):
    """
    Hash of the image bytes, used to recognise the same crop wherever it
    sits on disk.

    Matching on path alone is not enough. Copying a holdout crop into a
    training folder - an entirely ordinary thing to do while organising
    data - would slip past a path check and quietly poison the gate: the
    candidate would be scored on an image it had trained on, and would
    look better than it is. That failure is invisible in the output, which
    is exactly the kind of bug this project has been bitten by twice.
    """
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def accumulate(sources, holdout_dir):
    """
    Union of every registered source, minus any crop that also appears in
    the holdout - matched by image CONTENT, not filename or path.

    Also de-duplicates across sources, so registering the same data twice
    does not double its weight in training.
    """
    holdout_ids = set()
    if holdout_dir and os.path.isdir(holdout_dir):
        try:
            held, _ = read_source(holdout_dir)
            holdout_ids = {_content_id(e["image_path"]) for e in held}
        except FileNotFoundError:
            pass

    examples, per_source, leaked = [], {}, 0
    seen = set()
    for src in sources:
        got, _ = read_source(src)
        kept = 0
        for e in got:
            cid = _content_id(e["image_path"])
            if cid in holdout_ids:
                leaked += 1
                continue
            if cid in seen:
                continue          # the same crop, registered twice
            seen.add(cid)
            examples.append(e)
            kept += 1
        per_source[src] = kept
    return examples, per_source, leaked


# ---------------------------------------------------------------------------
# Evaluation (the gate)
# ---------------------------------------------------------------------------

def evaluate(
    model_name,
    holdout_dir,
    batch_size: int = 16,
    offline: bool = False,
    num_beams: int = 4,
    no_repeat_ngram_size: int = 3,
):
    """
    Score a model on the holdout, reusing hwr_accuracy's CER/WER so gate
    numbers are directly comparable to everything else reported.

    Runs batched GPU inference on CUDA when available (clearing VRAM afterwards)
    so 160+ holdout crops evaluate quickly on an 8 GB RTX 3070 without OOM.
    Returns {"char_acc", "exact_match", "n"} as percentages, or None when
    the holdout has no usable rows.
    """
    import cv2
    import torch
    from PIL import Image
    from hwr_accuracy import normalize, compute_cer
    from hwr_trocr import preprocess_handwritten, clean_output, FIELD_CLEANUP_TYPES

    rows, _ = read_source(holdout_dir)
    if not rows:
        return None

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    processor, model = _load_trocr(model_name, offline=offline)
    model = model.to(device)
    model.eval()

    cers, exact = [], 0
    batch_rows, batch_pils = [], []

    def _flush():
        nonlocal exact
        if not batch_rows:
            return
        pixel_values = processor(images=batch_pils, return_tensors="pt").pixel_values.to(device)
        with torch.no_grad():
            generated_ids = model.generate(
                pixel_values,
                max_new_tokens=32,
                num_beams=num_beams,
                no_repeat_ngram_size=no_repeat_ngram_size,
            )
        raw_preds = processor.batch_decode(generated_ids, skip_special_tokens=True)
        for row, raw in zip(batch_rows, raw_preds):
            pred = clean_output(raw.strip(), field_type=FIELD_CLEANUP_TYPES.get(row["field"]))
            ref, hyp = normalize(row["text"]), normalize(pred)
            cers.append(compute_cer(ref, hyp))
            exact += (ref == hyp)
        batch_rows.clear()
        batch_pils.clear()

    try:
        for row in rows:
            img = cv2.imread(row["image_path"])
            if img is None:
                continue
            processed = preprocess_handwritten(img)
            rgb = cv2.cvtColor(processed, cv2.COLOR_BGR2RGB)
            batch_rows.append(row)
            batch_pils.append(Image.fromarray(rgb))
            if len(batch_rows) >= batch_size:
                _flush()
        _flush()
    finally:
        del model, processor
        _free_cuda_memory()

    if not cers:
        return None
    return {
        "char_acc": round((1 - sum(cers) / len(cers)) * 100, 2),
        "exact_match": round(exact / len(cers) * 100, 2),
        "n": len(cers),
    }


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_add(args):
    reg = load_registry(args.store)
    src = os.path.normpath(args.source)

    if not os.path.isdir(src):
        print(f"Error: {src} is not a directory.")
        return 1
    try:
        examples, skipped = read_source(src)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        print("A data source needs images/ and labels.csv, as produced by "
              "label_tool.py or generate_synthetic.py.")
        return 1

    if src in reg["sources"]:
        print(f"{src} is already registered ({len(examples)} labelled rows).")
        return 0

    reg["sources"].append(src)
    save_registry(args.store, reg)
    print(f"Registered {src}: {len(examples)} labelled rows"
          + (f" ({skipped} skipped - unlabelled or missing)" if skipped else ""))
    print(f"Sources now registered: {len(reg['sources'])}")
    print("\nEvery round trains on the union of all of them, so earlier data "
          "keeps being learned instead of being forgotten.")
    return 0


def cmd_status(args):
    reg = load_registry(args.store)
    champ = champion_model(reg)

    print(f"Champion : {champ}"
          + ("   (pretrained baseline - nothing has beaten it yet)"
             if not reg["champion"] else ""))
    if reg["champion_score"]:
        s = reg["champion_score"]
        print(f"           {s['char_acc']}% char accuracy, "
              f"{s['exact_match']}% exact match on {s['n']} holdout crops")
    print(f"Holdout  : {reg['holdout'] or '(not set - defaults to ./dataset)'}")
    print(f"Sources  : {len(reg['sources'])}")
    for s in reg["sources"]:
        try:
            ex, _ = read_source(s)
            print(f"            {s}  ({len(ex)} rows)")
        except FileNotFoundError:
            print(f"            {s}  (UNREADABLE)")

    if not reg["rounds"]:
        print("\nNo training rounds yet. Run: python incremental_train.py train")
        return 0

    print(f"\nRounds ({len(reg['rounds'])}):")
    print(f"  {'#':<3} {'when':<17} {'from':<22} {'char acc':>9} {'exact':>7}  verdict")
    print("  " + "-" * 78)
    for r in reg["rounds"]:
        cand = r.get("candidate_score") or {}
        verdict = "PROMOTED" if r["promoted"] else "rejected"
        print(f"  {r['round']:<3} {r['when'][:16]:<17} "
              f"{os.path.basename(r['started_from'])[:21]:<22} "
              f"{cand.get('char_acc', '—'):>9} {cand.get('exact_match', '—'):>7}  "
              f"{verdict}")
        if not r["promoted"] and r.get("reason"):
            print(f"      {r['reason']}")
    return 0


def _evaluate_isolated(
    model_name,
    holdout_dir,
    batch_size: int = 8,
    offline: bool = False,
    num_beams: int = 4,
    no_repeat_ngram_size: int = 3,
):
    """
    Run `evaluate()` in a fresh Python subprocess so Windows WDDM CUDA context
    state from training or a prior model never triggers `CUDA error: unknown error`.
    """
    cmd = [
        sys.executable,
        os.path.abspath(__file__),
        "eval",
        model_name,
        holdout_dir,
        "--batch-size",
        str(batch_size),
        "--num-beams",
        str(num_beams),
        "--no-repeat-ngram-size",
        str(no_repeat_ngram_size),
        "--json",
    ]
    if offline:
        cmd.append("--offline")
    env = os.environ.copy()
    if offline:
        env["HF_HUB_OFFLINE"] = "1"
        env["TRANSFORMERS_OFFLINE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        raise RuntimeError(
            f"Isolated eval failed for {model_name}:\n{proc.stderr or proc.stdout}"
        )
    last_line = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()][-1]
    return json.loads(last_line)


def cmd_eval(args):
    res = evaluate(
        args.model,
        args.holdout,
        batch_size=args.batch_size,
        offline=_is_offline(getattr(args, "offline", False)),
        num_beams=getattr(args, "num_beams", 4),
        no_repeat_ngram_size=getattr(args, "no_repeat_ngram_size", 3),
    )
    if args.json:
        print(json.dumps(res))
    else:
        print(res)
    return 0


def cmd_champion(args):
    print(champion_model(load_registry(args.store)))
    return 0


def cmd_train(args):
    reg = load_registry(args.store)
    holdout = args.holdout or reg["holdout"] or "dataset"
    reg["holdout"] = holdout

    if not reg["sources"]:
        print("No data sources registered. Add one first:")
        print("  python incremental_train.py add ./synthetic_mixed")
        return 1
    if not os.path.isdir(holdout):
        print(f"Holdout directory '{holdout}' not found. The gate needs a "
              f"labelled set the model has never trained on - pass --holdout.")
        return 1

    round_no = len(reg["rounds"]) + 1
    current_champion = champion_model(reg)
    started_from = BASELINE_MODEL if getattr(args, "from_baseline", False) else current_champion
    num_beams = max(1, getattr(args, "num_beams", 4))
    no_repeat_ngram_size = max(0, getattr(args, "no_repeat_ngram_size", 3))

    print(f"=== Round {round_no} ===")
    print(f"Starting from : {started_from}" + (" (--from-baseline)" if getattr(args, "from_baseline", False) else ""))
    print(f"Champion      : {current_champion}")
    print(f"Holdout       : {holdout}  (never trained on)")

    examples, per_source, leaked = accumulate(reg["sources"], holdout)
    print(f"\nTraining data (union of {len(reg['sources'])} source(s)):")
    for src, n in per_source.items():
        print(f"  {src:<40} {n:>6} rows")
    print(f"  {'TOTAL':<40} {len(examples):>6} rows")
    if leaked:
        print(f"  ({leaked} row(s) excluded - they are in the holdout)")
    if not examples:
        print("\nNothing to train on after holdout exclusion.")
        return 1

    # --- split, train -----------------------------------------------------
    from finetune_trocr import _split_by_group, _split_by_row, build_torch_dataset

    groups = {}
    for e in examples:
        groups.setdefault(e["group"], []).append(e)
    if len(groups) >= 2:
        train_examples, val_examples = _split_by_group(groups, args.val_split, 42)
    else:
        print("  (only one group - falling back to a row-level split; "
              "validation loss will be optimistic)")
        train_examples, val_examples = _split_by_row(examples, args.val_split, 42)

    from transformers import Seq2SeqTrainer, Seq2SeqTrainingArguments
    import torch

    offline = _is_offline(getattr(args, "offline", False))
    if offline:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"

    print(f"\nLoading {started_from}...")
    processor, model = _load_trocr(started_from, offline=offline)

    for cfg in (model.config, model.generation_config):
        cfg.decoder_start_token_id = processor.tokenizer.cls_token_id
        cfg.pad_token_id = processor.tokenizer.pad_token_id
        cfg.eos_token_id = processor.tokenizer.sep_token_id
    model.config.vocab_size = model.config.decoder.vocab_size
    model.generation_config.max_length = 32
    model.generation_config.num_beams = num_beams
    model.generation_config.no_repeat_ngram_size = no_repeat_ngram_size
    model.generation_config.repetition_penalty = 1.35

    if getattr(args, "freeze_encoder", False):
        for param in model.encoder.parameters():
            param.requires_grad = False
        trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
        total = sum(p.numel() for p in model.parameters())
        print(f"Encoder frozen ({trainable:,} / {total:,} parameters trainable)")

    device = ("cuda" if torch.cuda.is_available()
              else "mps" if torch.backends.mps.is_available()
              else "cpu")
    use_bf16 = device == "cuda" and torch.cuda.is_bf16_supported()
    use_fp16 = device == "cuda" and not use_bf16
    grad_accum = max(1, getattr(args, "grad_accum", 2))
    candidate_dir = os.path.join(args.store, f"round_{round_no:03d}")
    precision = "bf16" if use_bf16 else ("fp16" if use_fp16 else "fp32")
    print(f"Training on {device} ({precision}), {args.epochs} epoch(s), batch={args.batch_size}x{grad_accum} -> {candidate_dir}")

    raw_train_ds = build_torch_dataset(train_examples, processor, augment_images=args.augment)
    train_ds = raw_train_ds if args.augment else _CachedDataset(raw_train_ds)
    eval_ds = _CachedDataset(build_torch_dataset(val_examples, processor)) if val_examples else None
    pad_id = processor.tokenizer.pad_token_id
    start_id = processor.tokenizer.cls_token_id

    trainer = Seq2SeqTrainer(
        model=model,
        args=Seq2SeqTrainingArguments(
            output_dir=os.path.join(candidate_dir, "_checkpoints"),
            per_device_train_batch_size=args.batch_size,
            per_device_eval_batch_size=min(args.batch_size, 2),
            gradient_accumulation_steps=grad_accum,
            eval_accumulation_steps=1,
            num_train_epochs=args.epochs,
            learning_rate=args.learning_rate,
            label_smoothing_factor=getattr(args, "label_smoothing", 0.1),
            weight_decay=getattr(args, "weight_decay", 0.05),
            warmup_ratio=getattr(args, "warmup_ratio", 0.1),
            max_grad_norm=1.0,
            eval_strategy="epoch" if val_examples else "no",
            save_strategy="epoch" if val_examples else "no",
            save_total_limit=1,
            logging_steps=25,
            predict_with_generate=False,
            load_best_model_at_end=bool(val_examples),
            metric_for_best_model="eval_loss" if val_examples else None,
            bf16=use_bf16,
            fp16=use_fp16,
            dataloader_num_workers=0,
            dataloader_pin_memory=(device == "cuda"),
            report_to=[],
        ),
        train_dataset=train_ds,
        eval_dataset=eval_ds,
        data_collator=lambda features: _collate_trocr_batch(
            features,
            pad_token_id=pad_id,
            decoder_start_token_id=start_id,
        ),
    )
    trainer.train()

    os.makedirs(candidate_dir, exist_ok=True)
    trainer.model.config.use_cache = True
    trainer.model.generation_config.use_cache = True
    trainer.model.generation_config.num_beams = num_beams
    trainer.model.generation_config.no_repeat_ngram_size = no_repeat_ngram_size
    trainer.save_model(candidate_dir)
    processor.save_pretrained(candidate_dir)
    shutil.rmtree(os.path.join(candidate_dir, "_checkpoints"), ignore_errors=True)

    del trainer, model, processor, train_ds, eval_ds, raw_train_ds
    _free_cuda_memory()

    # --- the gate ---------------------------------------------------------
    print(f"\n=== Gate: scoring on {holdout} ===")
    print("Both models are scored on crops neither has trained on. Training "
          "loss is not evidence - this is.\n")

    eval_batch_size = getattr(args, "eval_batch_size", 8)
    champion_score = reg["champion_score"]
    if champion_score is None:
        print(f"  scoring champion ({current_champion}) ...")
        champion_score = _evaluate_isolated(
            current_champion,
            holdout,
            batch_size=eval_batch_size,
            offline=offline,
            num_beams=num_beams,
            no_repeat_ngram_size=no_repeat_ngram_size,
        )
    else:
        print(f"  champion score on record: {champion_score['char_acc']}%")

    print(f"  scoring candidate (round {round_no}) ...")
    candidate_score = _evaluate_isolated(
        candidate_dir,
        holdout,
        batch_size=eval_batch_size,
        offline=offline,
        num_beams=num_beams,
        no_repeat_ngram_size=no_repeat_ngram_size,
    )

    if candidate_score is None or champion_score is None:
        print("  Could not score - holdout has no usable labelled rows.")
        return 1

    print(f"\n  {'':<12} {'char acc':>9} {'exact':>8}")
    print(f"  {'champion':<12} {champion_score['char_acc']:>8}% "
          f"{champion_score['exact_match']:>7}%")
    print(f"  {'candidate':<12} {candidate_score['char_acc']:>8}% "
          f"{candidate_score['exact_match']:>7}%")

    delta = candidate_score["char_acc"] - champion_score["char_acc"]
    promoted = delta > args.min_gain
    reason = None

    if promoted:
        reg["champion"] = candidate_dir
        reg["champion_score"] = candidate_score
        print(f"\n  PROMOTED (+{delta:.2f} points). The pipeline will now use "
              f"{candidate_dir}.")
    else:
        reason = (f"candidate scored {delta:+.2f} points vs champion "
                  f"(needs more than +{args.min_gain}); champion kept")
        print(f"\n  REJECTED: {reason}")
        print(f"  {current_champion} remains the champion. The candidate is kept "
              f"at {candidate_dir} for inspection; delete it if you don't "
              f"need it (~1.3GB).")
        print("\n  A rejected round is the gate working. It means this data "
              "did not improve the model, and the best known model is still "
              "in place.")

    reg["rounds"].append({
        "round": round_no,
        "when": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "started_from": started_from,
        "candidate": candidate_dir,
        "sources": list(reg["sources"]),
        "train_rows": len(train_examples),
        "val_rows": len(val_examples),
        "epochs": args.epochs,
        "champion_score": champion_score,
        "candidate_score": candidate_score,
        "promoted": promoted,
        "reason": reason,
    })
    save_registry(args.store, reg)

    print(f"\nUse the champion with:")
    print(f"  python export_form137.py <images> -r <regions> -o out "
          f"--unified-model {champion_model(reg)}")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Incremental training that only keeps models which "
                    "measurably improve.")
    parser.add_argument("--store", default=STORE_DIR,
                         help="Where models and the registry live (default: %(default)s)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Register a data source (images/ + labels.csv)")
    p_add.add_argument("source")
    p_add.set_defaults(func=cmd_add)

    p_tr = sub.add_parser("train", help="Run a training round, then gate it")
    p_tr.add_argument("--epochs", type=int, default=4)
    p_tr.add_argument("--batch-size", type=int, default=2)
    p_tr.add_argument("--grad-accum", type=int, default=4,
                       help="Gradient accumulation steps (default: %(default)s)")
    p_tr.add_argument("--eval-batch-size", type=int, default=8,
                       help="Batch size for holdout gate evaluation (default: %(default)s)")
    p_tr.add_argument("--learning-rate", type=float, default=5e-5)
    p_tr.add_argument("--label-smoothing", type=float, default=0.1,
                       help="Label smoothing factor for Seq2SeqTrainingArguments (default: %(default)s)")
    p_tr.add_argument("--weight-decay", type=float, default=0.05,
                       help="Weight decay for Seq2SeqTrainingArguments (default: %(default)s)")
    p_tr.add_argument("--warmup-ratio", type=float, default=0.1,
                       help="Linear warmup ratio for Seq2SeqTrainingArguments (default: %(default)s)")
    p_tr.add_argument("--freeze-encoder", action="store_true",
                       help="Freeze model.encoder parameters (requires_grad=False) before training")
    p_tr.add_argument("--from-baseline", action="store_true",
                       help="Initialize weights from BASELINE_MODEL instead of current champion while gating against champion_score")
    p_tr.add_argument("--num-beams", type=int, default=4,
                       help="Beam width for gate evaluation and saved generation_config (default: %(default)s)")
    p_tr.add_argument("--no-repeat-ngram-size", type=int, default=3,
                       help="No-repeat n-gram size for gate evaluation and saved generation_config (default: %(default)s)")
    p_tr.add_argument("--val-split", type=float, default=0.15)
    p_tr.add_argument("--holdout", default=None,
                       help="Labelled set used to gate, never trained on "
                            "(default: ./dataset)")
    p_tr.add_argument("--min-gain", type=float, default=0.0,
                       help="Character-accuracy points the candidate must beat "
                            "the champion by to be promoted (default: %(default)s). "
                            "Raise it on a small holdout, where a point or two "
                            "is noise.")
    p_tr.add_argument("--augment", action="store_true",
                       help="Train-time augmentation. Measured harmful on this "
                            "project's data; off by default.")
    p_tr.add_argument("--offline", action="store_true",
                       help="Force HuggingFace local-cache offline mode (HF_HUB_OFFLINE=1)")
    p_tr.set_defaults(func=cmd_train)

    p_ev = sub.add_parser("eval", help="Evaluate a model on a holdout directory")
    p_ev.add_argument("model")
    p_ev.add_argument("holdout")
    p_ev.add_argument("--batch-size", type=int, default=8)
    p_ev.add_argument("--num-beams", type=int, default=4)
    p_ev.add_argument("--no-repeat-ngram-size", type=int, default=3)
    p_ev.add_argument("--offline", action="store_true")
    p_ev.add_argument("--json", action="store_true")
    p_ev.set_defaults(func=cmd_eval)

    p_st = sub.add_parser("status", help="Show champion, sources and round history")
    p_st.set_defaults(func=cmd_status)

    p_ch = sub.add_parser("champion", help="Print the current best model path")
    p_ch.set_defaults(func=cmd_champion)

    args = parser.parse_args()
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main()
