#!/usr/bin/env python3
"""
TrOCR Fine-Tuning Script
===========================
Fine-tunes microsoft/trocr-base-handwritten on your own labeled Form 137
crops (from label_tool.py + hand-filled labels.csv), so the model adapts
to your actual students' handwriting instead of relying on the generic
pretrained model.

WHY THIS EXISTS:
The baseline TrOCR model (tested via hwr_trocr.py / hwr_accuracy.py) is
trained on general handwriting datasets, not Filipino students' handwriting
on this specific form. Fine-tuning on even 50-150 labeled examples can
meaningfully improve accuracy toward your 80% target.

Usage:
    python finetune_trocr.py ./dataset -o ./finetuned_model --epochs 10

Requirements:
    pip install torch transformers datasets accelerate

This needs a reasonable amount of compute - a GPU is strongly recommended.
On CPU-only, this WILL run but could take hours even for a small dataset.
If you don't have a GPU available, Google Colab's free tier (with a GPU
runtime) is a practical option - upload dataset/ there and run this script.
"""

import argparse
import csv
import math
import os
import random

from PIL import Image, ImageEnhance, ImageFilter


def load_dataset_from_csv(dataset_dir: str, val_split: float = 0.15,
                           group_col: str = "source_image", seed: int = 42):
    """
    Load labeled crops from dataset/labels.csv (produced by label_tool.py),
    skipping any row where the label is empty (not yet labeled, or
    intentionally left blank because the crop was unusable).

    Splits into train/validation sets. With small datasets, val_split may
    need to be adjusted (or set to 0) if you don't have enough examples
    per field to spare any for validation - the script will warn you.

    GROUPED SPLITTING (group_col):
    A plain random row-level split puts crops from the SAME document on
    both sides of the train/validation line. Those crops share the same
    handwriting, the same paper, the same lighting and the same scan
    artifacts, so the model can score well on validation by having
    memorized that document rather than by having learned to read. The
    reported validation loss then looks better than the model's real
    accuracy on a document it has never seen - which is the only number
    that matters here, since every new record photographed in future IS
    an unseen document.

    Passing group_col (default "source_image", the column label_tool.py
    already writes) splits at the GROUP level instead: every crop from one
    source document lands entirely in train or entirely in validation,
    never split across both. Validation loss then measures what we
    actually care about. Pass group_col=None for the old row-level random
    split.

    Borrowed from the HW-Recog project's --group_col, which solves the
    same problem for per-writer splits.
    """
    labels_path = os.path.join(dataset_dir, "labels.csv")
    images_dir = os.path.join(dataset_dir, "images")

    if not os.path.isfile(labels_path):
        raise FileNotFoundError(f"{labels_path} not found. Run label_tool.py first.")

    examples = []
    csv_columns = []
    with open(labels_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        csv_columns = list(reader.fieldnames or [])
        for row in reader:
            label = row["label"].strip()
            if not label:
                continue
            img_path = os.path.join(images_dir, row["crop_filename"])
            if not os.path.isfile(img_path):
                print(f"  WARNING: {img_path} referenced in labels.csv but missing on disk, skipping.")
                continue
            example = {"image_path": img_path, "text": label, "field": row["field_name"]}
            # Keep the grouping value on the example so the split can use it.
            if group_col and group_col in row:
                example["group"] = (row[group_col] or "").strip() or "__ungrouped__"
            examples.append(example)

    if len(examples) == 0:
        raise ValueError(
            "No labeled examples found (labels.csv 'label' column is empty). "
            "Fill in some labels before fine-tuning."
        )

    print(f"Loaded {len(examples)} labeled example(s).")
    if len(examples) < 30:
        print(f"  WARNING: {len(examples)} examples is quite small for fine-tuning. "
              f"Results may be unstable. Consider labeling more before trusting this run.")

    if len(examples) < 10:
        print("  Dataset too small for a validation split - training on all examples, "
              "no held-out accuracy check during training.")
        print(f"  Train: {len(examples)}  |  Validation: 0")
        return examples, []

    # Decide whether a grouped split is possible, and say plainly when it
    # isn't - a silent fallback to row-level splitting would quietly
    # reintroduce the inflated validation score this option exists to stop.
    if group_col and group_col not in csv_columns:
        print(f"  WARNING: --group-col '{group_col}' is not a column in labels.csv "
              f"(columns: {', '.join(csv_columns)}). Falling back to a row-level "
              f"random split; validation loss may be optimistic.")
        group_col = None

    if group_col:
        groups = {}
        for ex in examples:
            groups.setdefault(ex["group"], []).append(ex)
        print(f"  Grouping by '{group_col}': {len(groups)} distinct group(s).")

        if len(groups) < 2:
            only = next(iter(groups))
            print(f"  WARNING: every labeled row has the same '{group_col}' value "
                  f"('{only}'), so there is nothing to hold out at the group level.")
            print(f"  Falling back to a row-level random split. Treat the resulting "
                  f"validation loss as a training-fit number, NOT as evidence the "
                  f"model generalizes to an unseen document.")
            print(f"  (Synthetic data generated by generate_synthetic.py has one "
                  f"source value by construction. To get a meaningful grouped split, "
                  f"label crops from several real documents, or make "
                  f"generate_synthetic.py write a distinct source per synthetic page.)")
            group_col = None

    if group_col:
        return _split_by_group(groups, val_split, seed)
    return _split_by_row(examples, val_split, seed)


def _split_by_row(examples, val_split, seed):
    """Original behavior: shuffle rows and take the first val_split fraction."""
    import random
    rng = random.Random(seed)
    shuffled = list(examples)
    rng.shuffle(shuffled)

    n_val = max(1, int(len(shuffled) * val_split))
    val_examples = shuffled[:n_val]
    train_examples = shuffled[n_val:]

    print(f"  Train: {len(train_examples)}  |  Validation: {len(val_examples)}  "
          f"(row-level split)")
    return train_examples, val_examples


def _split_by_group(groups, val_split, seed):
    """
    Assign whole groups to validation until the target row count is reached.

    Groups are shuffled (seeded, so the split is reproducible across runs)
    and then consumed one at a time. Because groups differ in size, the
    realized validation fraction rarely lands exactly on val_split - that
    is the intended trade: an honest split of uneven groups beats an exact
    fraction that leaks documents across the line. At least one group is
    always held out, and at least one is always kept for training.
    """
    import random
    rng = random.Random(seed)

    group_names = sorted(groups)          # sort first so dict order can't
    rng.shuffle(group_names)              # make the shuffle machine-dependent

    total_rows = sum(len(groups[g]) for g in group_names)
    target_val_rows = max(1, int(total_rows * val_split))

    val_groups, val_rows = [], 0
    for name in group_names:
        # Stop before consuming the last group - training needs data too.
        if len(val_groups) == len(group_names) - 1:
            break
        if val_rows >= target_val_rows:
            break
        val_groups.append(name)
        val_rows += len(groups[name])

    train_groups = [g for g in group_names if g not in set(val_groups)]

    val_examples = [ex for g in val_groups for ex in groups[g]]
    train_examples = [ex for g in train_groups for ex in groups[g]]

    print(f"  Train: {len(train_examples)} rows from {len(train_groups)} group(s)  |  "
          f"Validation: {len(val_examples)} rows from {len(val_groups)} group(s)  "
          f"(grouped split)")
    print(f"  Held out for validation: {', '.join(val_groups)}")
    realized = len(val_examples) / total_rows if total_rows else 0
    print(f"  Realized validation fraction: {realized:.0%} (requested {val_split:.0%}; "
          f"whole groups rarely divide evenly)")

    # Same handwriting appearing on both sides is exactly what this split
    # prevents, so verify it rather than assuming the logic above held.
    overlap = set(val_groups) & set(train_groups)
    if overlap:
        raise AssertionError(f"grouped split leaked groups across sides: {overlap}")

    return train_examples, val_examples


# ---------------------------------------------------------------------------
# Train-time augmentation
# ---------------------------------------------------------------------------
#
# MEASURED RESULT: this HURT, and is therefore OFF by default (--augment to
# re-enable). On the 14 real labeled crops, identical runs differing only in
# this setting scored 48.7% character accuracy without augmentation and 41.3%
# with; general_average, the priority field, fell 73.3% -> 50.0%. Pushed to 6
# epochs it collapsed to -13.2% (CER above 100%).
#
# The likely reason is double degradation. generate_synthetic.py ALREADY bakes
# ruling lines, paper texture, blur, noise and JPEG artifacts into each PNG at
# generation time. Augmenting again on top compounds it past the point where
# there is signal left to learn. The CVVModel2 notebook this stack was adapted
# from applies augmentation to CLEAN scans, where it makes sense.
#
# Kept rather than deleted because it is a genuine negative result, and because
# it becomes the right approach if generate_synthetic.py's baked-in degradation
# is ever removed in favour of doing it all here - which is the arrangement the
# notebook actually uses, and worth testing.
#
# The original rationale, still valid in principle: a 3-epoch run otherwise
# shows the model the SAME 600 images three times, so augmenting per epoch
# multiplies the effective variety of a small dataset at no storage cost.
#
# Written with PIL rather than torchvision on purpose: torchvision pins
# specific torch versions, and installing it can silently replace a working
# CUDA build of torch with a CPU one. PIL is already a dependency.
#
# Ranges follow the CVVModel2 notebook's torchvision pipeline
# (RandomAffine(2, translate=(0.01,0.03), scale=(0.9,1.05), shear=(-5,5)),
# ColorJitter(0.4,0.4,0.3), GaussianBlur(5, (0.1,1.5))), with the same
# per-transform probabilities.


def _random_affine(img, degrees=2.0, translate=(0.01, 0.03),
                    scale=(0.9, 1.05), shear=5.0, fill=None):
    """
    Small random rotation / translation / scale / shear, filling exposed
    edges with white so the crop still looks like ink on paper rather than
    ink on a black border.

    PIL's AFFINE maps OUTPUT coordinates back to input, so the matrix here
    is the inverse of the transform being applied, taken about the image
    centre. With angle=shear=0, scale=1 and no translation it reduces to
    the identity - which is asserted in the self-test at the bottom of
    this file, because an inverse-affine sign error is easy to make and
    produces subtly shifted crops rather than an obvious crash.
    """
    # A bare 255 fills only the FIRST channel of an RGB image, giving a red
    # border rather than a white one - and since scale can drop below 1.0,
    # most augmented crops expose that border. Match the fill to the mode.
    if fill is None:
        fill = 255 if img.mode in ("L", "1") else (255,) * len(img.getbands())

    w, h = img.size
    angle = math.radians(random.uniform(-degrees, degrees))
    shear_x = math.radians(random.uniform(-shear, shear))
    s = random.uniform(*scale)
    tx = random.uniform(-translate[0], translate[0]) * w
    ty = random.uniform(-translate[1], translate[1]) * h
    cx, cy = w / 2.0, h / 2.0

    cos_a, sin_a, tan_s = math.cos(angle), math.sin(angle), math.tan(shear_x)
    a = (cos_a + sin_a * tan_s) / s
    b = (sin_a - cos_a * tan_s) / s
    d = -sin_a / s
    e = cos_a / s
    c = cx - a * (cx + tx) - b * (cy + ty)
    f = cy - d * (cx + tx) - e * (cy + ty)

    return img.transform((w, h), Image.AFFINE, (a, b, c, d, e, f),
                          resample=Image.BILINEAR, fillcolor=fill)


def _random_photometric(img, brightness=0.4, contrast=0.4, saturation=0.3):
    """Brightness / contrast / saturation jitter - stands in for the varying
    lighting and exposure of handheld photos."""
    for enhancer, amount in ((ImageEnhance.Brightness, brightness),
                              (ImageEnhance.Contrast, contrast),
                              (ImageEnhance.Color, saturation)):
        if amount > 0:
            img = enhancer(img).enhance(random.uniform(1 - amount, 1 + amount))
    return img


def augment(img):
    """
    Apply the augmentation stack with per-transform probabilities. Returns a
    new image; the original is untouched.
    """
    if random.random() < 0.7:
        img = _random_affine(img)
    if random.random() < 0.7:
        img = _random_photometric(img)
    if random.random() < 0.3:
        img = img.filter(ImageFilter.GaussianBlur(random.uniform(0.1, 1.5)))
    return img


def apply_inference_preprocessing(pil_image):
    """
    Run a training image through hwr_trocr.preprocess_handwritten, the exact
    transform run_hwr() applies at inference.

    WHY THIS EXISTS - the single most damaging bug found in this project:

    Training fed raw crops straight to the processor. Inference fed crops
    that had first been upscaled, colour-denoised, CLAHE-enhanced and
    aspect-padded. The model therefore learned one pixel distribution and
    was tested on another, and the mismatch got worse the longer it trained,
    because more epochs meant more specialization to crops it would never
    see again.

    Measured on 180 held-out synthetic crops:
        baseline (never fine-tuned)   88.0% char accuracy, 47.2% exact
        eos_only (3 epochs)           56.5%                  5.0%
        unified_model (4 epochs)      24.2%                  0.0%

    A model getting worse at reading the very data it trained on is not a
    data problem. It was this. Experiment 3's conclusion that synthetic
    rendering does not transfer, and Experiment 4's per-field routing table,
    were both measured on models damaged this way.

    Augmentation is applied BEFORE this, deliberately: augmentation
    simulates variation in how a page was captured, preprocessing is what
    the pipeline then does to whatever it captured. That is the order
    inference sees.
    """
    import cv2
    import numpy as np
    from hwr_trocr import preprocess_handwritten

    bgr = cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGB2BGR)
    processed = preprocess_handwritten(bgr)
    return Image.fromarray(cv2.cvtColor(processed, cv2.COLOR_BGR2RGB))


def build_torch_dataset(examples, processor, max_target_length=32,
                         augment_images: bool = False):
    """
    Wraps our example list in a torch Dataset that TrOCR's Trainer can
    consume: loads the image, runs it through the processor (resize/
    normalize to what the model expects), and tokenizes the label text.

    augment_images must be True ONLY for the training set. Augmenting the
    validation set would make the held-out score move for reasons unrelated
    to the model, so validation always sees the unmodified crop.
    """
    import torch
    from torch.utils.data import Dataset

    class HandwritingDataset(Dataset):
        def __len__(self):
            return len(examples)

        def __getitem__(self, idx):
            example = examples[idx]
            image = Image.open(example["image_path"]).convert("RGB")
            if augment_images:
                image = augment(image)
            # Apply the SAME preprocessing inference uses. Without this the
            # model trains on raw crops and is then asked to read denoised,
            # CLAHE-enhanced, aspect-padded ones - a train/inference skew
            # that silently wrecked every fine-tune this project produced.
            image = apply_inference_preprocessing(image)
            pixel_values = processor(images=image, return_tensors="pt").pixel_values.squeeze()

            labels = processor.tokenizer(
                example["text"],
                padding="max_length",
                max_length=max_target_length,
                truncation=True,
            ).input_ids
            # Replace pad token id with -100 so it's ignored in the loss
            labels = [
                label if label != processor.tokenizer.pad_token_id else -100
                for label in labels
            ]
            return {"pixel_values": pixel_values, "labels": torch.tensor(labels)}

    return HandwritingDataset()


def main():
    parser = argparse.ArgumentParser(
        description="Fine-tune TrOCR on your labeled Form 137 handwriting dataset."
    )
    parser.add_argument("dataset_dir", help="Directory containing images/ and labels.csv "
                                             "(output of label_tool.py)")
    parser.add_argument("-o", "--output-dir", required=True,
                         help="Where to save the fine-tuned model checkpoint")
    parser.add_argument("--base-model", default="microsoft/trocr-base-handwritten",
                         help="Starting model to fine-tune from (default: %(default)s)")
    parser.add_argument("--epochs", type=int, default=10,
                         help="Training epochs (default: %(default)s). Small datasets "
                              "may need more epochs; watch for overfitting (val loss "
                              "going up while train loss keeps dropping).")
    parser.add_argument("--batch-size", type=int, default=4,
                         help="Lower this if you get out-of-memory errors (default: %(default)s)")
    parser.add_argument("--learning-rate", type=float, default=5e-5)
    parser.add_argument("--val-split", type=float, default=0.15)
    parser.add_argument("--group-col", default="source_image",
                         help="labels.csv column used to keep related crops on the "
                              "same side of the train/validation split (default: "
                              "%(default)s). Crops from one document share handwriting, "
                              "paper and lighting, so splitting them across train and "
                              "validation inflates the validation score. Pass "
                              "--group-col none for the old row-level random split.")
    parser.add_argument("--augment", action="store_true",
                         help="Enable train-time image augmentation (small random "
                              "affine / brightness / contrast / blur, applied fresh "
                              "each epoch). OFF by default: measured HARMFUL on this "
                              "dataset - 48.7%% char accuracy without it vs 41.3%% "
                              "with, on the 14 real crops. See the note above augment() "
                              "for why. Kept available for re-testing if "
                              "generate_synthetic.py's baked-in degradation is ever "
                              "removed. Validation crops are never augmented.")
    args = parser.parse_args()

    group_col = None if args.group_col.lower() in ("none", "") else args.group_col
    augment_images = args.augment

    print("Loading dataset...")
    train_examples, val_examples = load_dataset_from_csv(
        args.dataset_dir, args.val_split, group_col=group_col)

    print(f"\nLoading base model ({args.base_model})...")
    print("(First run downloads ~1.3GB from Hugging Face - needs internet access)")
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel, Seq2SeqTrainer, Seq2SeqTrainingArguments
    import torch

    processor = TrOCRProcessor.from_pretrained(args.base_model)
    model = VisionEncoderDecoderModel.from_pretrained(args.base_model)

    # Required config for TrOCR fine-tuning - without these the model
    # doesn't know how to start/pad/end generated sequences correctly.
    #
    # eos_token_id and the generation settings are set on BOTH model.config
    # and model.generation_config, and on purpose. generation_config is what
    # .generate() actually reads; setting only model.config leaves generation
    # falling back to defaults. The earlier run showed exactly what that
    # looks like - the model knew the right digits but not when to stop:
    #     2015-2016 -> 2015201620162016
    #     2010-2011 -> 19912010201020102011
    # Both are saved with save_pretrained, so inference through hwr_trocr.py
    # picks these up automatically without needing its own copy.
    for cfg in (model.config, model.generation_config):
        cfg.decoder_start_token_id = processor.tokenizer.cls_token_id
        cfg.pad_token_id = processor.tokenizer.pad_token_id
        cfg.eos_token_id = processor.tokenizer.sep_token_id
    model.config.vocab_size = model.config.decoder.vocab_size

    # Form 137 fields are short - the longest real label is a full name at
    # roughly 25 characters. Capping generation near the label budget stops
    # a non-terminating decode from running on for dozens of tokens.
    model.generation_config.max_length = 32
    model.generation_config.num_beams = 1

    train_dataset = build_torch_dataset(train_examples, processor,
                                         augment_images=augment_images)
    val_dataset = build_torch_dataset(val_examples, processor) if val_examples else None

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"\nTraining device: {device}")
    print(f"Train-time augmentation: {'ON' if augment_images else 'OFF'}"
          f"{'' if augment_images else ' (--no-augment)'}")
    if device == "cpu":
        print("  WARNING: no GPU detected. Fine-tuning on CPU will be SLOW - "
              "could take hours even for a small dataset. Consider Google Colab "
              "with a free GPU runtime if this is impractical.")

    training_args = Seq2SeqTrainingArguments(
        output_dir=args.output_dir,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        num_train_epochs=args.epochs,
        learning_rate=args.learning_rate,
        eval_strategy="epoch" if val_dataset else "no",
        save_strategy="epoch",
        save_total_limit=2,
        logging_steps=5,
        predict_with_generate=True,
        load_best_model_at_end=bool(val_dataset),
        metric_for_best_model="eval_loss" if val_dataset else None,
        fp16=(device == "cuda"),
        report_to=[],  # disable wandb/etc auto-logging
    )

    trainer = Seq2SeqTrainer(
        model=model,
        args=training_args,
        train_dataset=train_dataset,
        eval_dataset=val_dataset,
    )

    print("\nStarting training...\n")
    trainer.train()

    print(f"\nSaving fine-tuned model to {args.output_dir}...")
    model.save_pretrained(args.output_dir)
    processor.save_pretrained(args.output_dir)

    print(f"\nDone. To use this model, point hwr_trocr.py / hwr_accuracy.py at it:")
    print(f"  run_hwr(image, model_name='{args.output_dir}')")
    print(f"Or edit hwr_trocr.py's default model_name to '{args.output_dir}'.")
    print(f"\nRe-run hwr_accuracy.py against this fine-tuned model to see if it")
    print(f"actually improved over the baseline - don't assume it did without checking.")


def _selftest():
    """
    Check the augmentation in isolation, without torch or a dataset:
        python finetune_trocr.py --selftest

    Exists because an inverse-affine sign error does not crash - it shifts
    every training crop slightly, which would look like a model problem.
    """
    import numpy as np

    def ink_contrast(im):
        """
        How far the darkest ink sits below the paper level, in grey levels.

        Deliberately RELATIVE rather than an absolute "darker than 128"
        count: brightness and contrast jitter legitimately lift ink from
        near-black to mid-grey, which an absolute threshold reads as the
        text having vanished when it is still perfectly legible. What has
        to hold is that ink stays separable from paper, not that it stays
        black - the processor normalizes the crop afterwards anyway.
        """
        a = np.asarray(im.convert("L"), dtype=float)
        return float(np.median(a) - np.percentile(a, 2))

    # Strokes 3px wide, closer to real pen/pencil than a 1px hairline.
    img = Image.new("RGB", (120, 40), "white")
    for x in range(20, 100, 8):
        for dx in range(3):
            for y in range(12, 28):
                img.putpixel((min(x + dx, 119), y), (0, 0, 0))

    # 1. Identity: no rotation, no shear, unit scale, no translation must
    #    return the image unchanged.
    ident = _random_affine(img, degrees=0, translate=(0, 0), scale=(1.0, 1.0), shear=0)
    diff = np.abs(np.asarray(img, dtype=int) - np.asarray(ident, dtype=int)).max()
    assert diff == 0, f"identity affine altered the image (max diff {diff})"
    print("identity affine        OK (unchanged)")

    # 2. Shape preserved and text still separable from paper across many
    #    draws, including the unluckiest combination of all three stages.
    random.seed(0)
    worst = 1e9
    for i in range(300):
        out = augment(img)
        assert out.size == img.size, f"augment changed size: {out.size}"
        worst = min(worst, ink_contrast(out))
    assert worst > 20, f"augmentation left ink only {worst:.1f} levels below paper"
    print(f"300x augment           OK (size preserved, "
          f"worst ink/paper contrast {worst:.0f} levels)")

    # 3. Edge fill must be white, not black - a black border would teach the
    #    model that crops have dark edges, which real crops do not.
    shifted = _random_affine(img, degrees=0, translate=(0, 0),
                              scale=(0.8, 0.8), shear=0)
    corners = [shifted.getpixel(p) for p in
               ((0, 0), (119, 0), (0, 39), (119, 39))]
    assert all(c == (255, 255, 255) for c in corners), \
        f"exposed edges not filled white: {corners}"
    print("edge fill              OK (white)")

    # 4. Augmentation must actually vary between calls, otherwise it is
    #    doing nothing and the per-epoch variety claim is false.
    random.seed(1)
    a = np.asarray(augment(img), dtype=int)
    b = np.asarray(augment(img), dtype=int)
    assert np.abs(a - b).max() > 0, "two augment calls produced identical output"
    print("variation between runs OK")

    print("\nAll augmentation self-tests passed.")


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        _selftest()
    else:
        main()
