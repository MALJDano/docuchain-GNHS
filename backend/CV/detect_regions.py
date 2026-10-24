#!/usr/bin/env python3
"""
Learned Region Detector for the Form 137 2015 Template
========================================================
Learns where each field sits on a page, instead of being told by a
hand-calibrated regions_*.json. Accumulates every dataset it is given,
retrains from scratch each round, and only replaces the champion if the
new model is measurably better on a held-out background.

WHY NOT AN OBJECT DETECTOR
Faster R-CNN and YOLO solve a harder problem than this one: unknown
numbers of objects, at unknown scales, of unknown classes. Here the
template is fixed, there are exactly seven fields, and exactly one of
each appears per page. That is box REGRESSION - a page in, 28 numbers
out - and it trains in minutes on a few hundred images with no anchors,
no NMS, and no torchvision dependency (which on this machine would risk
replacing a working CUDA build of torch).

WHAT "LEARNS EVERY TIME IT IS TRAINED" MEANS HERE
Each `add` registers a dataset and its content hashes. Each `train`
rebuilds from EVERY registered dataset, so earlier data is never
forgotten - the failure mode where a model retrained on only the newest
batch quietly loses what it knew. The new model is then scored against
the current champion on a holdout, and promoted only if it wins by at
least --min-gain. A round that makes things worse leaves the champion
in place and says so.

THE HOLDOUT IS A WHOLE SOURCE PHOTOGRAPH, NOT A RANDOM SPLIT
Composited pages are variations on a handful of real photographs. A
random split puts near-identical pages on both sides and reports a score
that means nothing - the model can memorise the background and still
look perfect. Holding out every page from one source background instead
asks the question that matters: does this work on a photo it has never
seen? Expect that number to be much lower, and trust it more.

Usage:
    python detect_regions.py add ./real_pages
    python detect_regions.py train --epochs 60
    python detect_regions.py status
    python detect_regions.py predict page.HEIC -o regions_predicted.json
"""

import argparse
import hashlib
import json
import os
import random
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

STORE = "detector_store"
REGISTRY = os.path.join(STORE, "registry.json")
CHAMPION = os.path.join(STORE, "champion.pt")
CHALLENGER = os.path.join(STORE, "challenger.pt")

# Network input size. Small fields are the constraint: a tight lrn box is
# ~0.065 x 0.015 of the page, which at 448x336 is 29 x 5 pixels - being
# two pixels off vertically takes its IoU to zero, and it measured 0.000
# while every other field reached 0.2-0.6. Raising this costs memory and
# time and is the first thing to try when one small field will not learn.
IN_W, IN_H = 448, 336


# --------------------------------------------------------------------------
# registry
# --------------------------------------------------------------------------
def _load_registry():
    if os.path.isfile(REGISTRY):
        with open(REGISTRY, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"datasets": [], "fields": [], "rounds": [], "champion": None}


def _save_registry(reg):
    os.makedirs(STORE, exist_ok=True)
    with open(REGISTRY, "w", encoding="utf-8") as f:
        json.dump(reg, f, indent=2)


def _content_id(path):
    """
    Identify a page by its CONTENT, not its path.

    Datasets get copied, renamed and regenerated. Keying on the path lets
    the same image sit in both the training set and the holdout under two
    names, which reports a score the model has not earned.
    """
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------
def _read_dataset(root):
    """Read one composite_pages/generate_pages output directory."""
    boxes_path = os.path.join(root, "boxes.json")
    if not os.path.isfile(boxes_path):
        raise SystemExit(f"{boxes_path} not found - is that a composite "
                         f"output directory?")
    with open(boxes_path, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    images_dir = os.path.join(root, "images")
    default_source = "synthetic:" + os.path.basename(root.rstrip("/\\"))
    out, dup_fields = [], {}
    for page in manifest:
        p = os.path.join(images_dir, page["image"])
        if not os.path.isfile(p):
            continue
        # Keep the FIRST box for each field, not the last.
        #
        # generate_pages.py puts extra instances of school, school_year
        # and general_average further down the page under other labels,
        # which is realistic but breaks the one-instance-per-field
        # assumption this model is built on. Dict-building silently kept
        # the LAST one, so the detector would have been taught to find
        # the header field on composited pages and a footer field on
        # synthetic ones - two different targets under one name, with
        # nothing in the output to say so. The header block comes first,
        # and the header is what the pipeline crops.
        boxes = {}
        for b in page["boxes"]:
            f = b["field"]
            if f in boxes:
                dup_fields[f] = dup_fields.get(f, 0) + 1
                continue
            boxes[f] = (b["x1"], b["y1"], b["x2"], b["y2"])
        out.append({
            "path": p,
            "source": page.get("source") or default_source,
            "w": page["width"], "h": page["height"],
            "boxes": boxes,
        })
    if dup_fields:
        print(f"  NOTE: {root} has more than one box for "
              f"{', '.join(f'{k} (x{v})' for k, v in sorted(dup_fields.items()))}. "
              f"Keeping the first of each - this model predicts exactly one "
              f"box per field, and the first is the header instance the "
              f"pipeline crops.")
    return out


def _load_all(reg):
    items = []
    for d in reg["datasets"]:
        if not os.path.isdir(d["path"]):
            print(f"  WARNING: registered dataset missing: {d['path']}")
            continue
        items.extend(_read_dataset(d["path"]))
    return items


def _encode(item, fields):
    """Page -> (image tensor-ready array, target 4F, mask F)."""
    img = cv2.imread(item["path"], cv2.IMREAD_GRAYSCALE)
    if img is None:
        return None
    x = cv2.resize(img, (IN_W, IN_H), interpolation=cv2.INTER_AREA)
    x = x.astype(np.float32) / 255.0
    t = np.zeros(len(fields) * 4, np.float32)
    m = np.zeros(len(fields), np.float32)
    W, H = item["w"], item["h"]
    for i, f in enumerate(fields):
        b = item["boxes"].get(f)
        if b is None:
            continue           # field absent on this page - see composite_pages
        t[4*i:4*i+4] = [b[0]/W, b[1]/H, b[2]/W, b[3]/H]
        m[i] = 1.0
    return x, t, m


# --------------------------------------------------------------------------
# model
# --------------------------------------------------------------------------
def _augment_geom(x, t, m, rng, max_deg=7.0, scale=(0.80, 1.20), shift=0.08):
    """
    Randomly rotate/scale/shift the page AND its boxes together.

    This is the difference between a detector that works and one that
    memorises. Composited pages vary their field VALUES but not their
    geometry: every page built from one source photograph has its boxes
    at exactly the same coordinates, so 200 composites from 4 photos
    contain only 4 distinct layouts. A model can fit those 4 perfectly
    and score 0.03 mIoU on a 5th - which is exactly what happened.

    Moving the page under the boxes manufactures a new layout every time
    a sample is drawn, so the only way to reduce the loss is to actually
    locate the fields in the image.
    """
    h, w = x.shape
    ang = rng.uniform(-max_deg, max_deg)
    sc = rng.uniform(*scale)
    M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), ang, sc)
    M[0, 2] += rng.uniform(-shift, shift) * w
    M[1, 2] += rng.uniform(-shift, shift) * h

    xa = cv2.warpAffine(x, M, (w, h), flags=cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_REPLICATE)
    ta, ma = t.copy(), m.copy()
    for i in range(len(m)):
        if m[i] < 0.5:
            continue
        x1, y1, x2, y2 = t[4*i:4*i+4]
        pts = np.float32([[[x1*w, y1*h]], [[x2*w, y1*h]],
                          [[x2*w, y2*h]], [[x1*w, y2*h]]])
        mv = cv2.transform(pts, M).reshape(-1, 2)
        nx1, ny1 = mv[:, 0].min(), mv[:, 1].min()
        nx2, ny2 = mv[:, 0].max(), mv[:, 1].max()
        before = max(1e-6, (x2-x1)*w * (y2-y1)*h)
        cx1, cy1 = max(0.0, nx1), max(0.0, ny1)
        cx2, cy2 = min(float(w), nx2), min(float(h), ny2)
        after = max(0.0, cx2-cx1) * max(0.0, cy2-cy1)
        # A field pushed (mostly) out of frame is absent for this sample,
        # not a box squashed against the edge.
        if after < 0.6 * before:
            ma[i] = 0.0
            continue
        ta[4*i:4*i+4] = [cx1/w, cy1/h, cx2/w, cy2/h]
    return xa, ta, ma


def _build(n_fields):
    import torch.nn as nn

    def block(i, o):
        return nn.Sequential(
            nn.Conv2d(i, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU(True),
            nn.Conv2d(o, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU(True),
            nn.MaxPool2d(2))

    return nn.Sequential(
        block(1, 16), block(16, 32), block(32, 64), block(64, 96),
        block(96, 128),
        nn.AdaptiveAvgPool2d((3, 4)), nn.Flatten(),
        nn.Linear(128 * 12, 256), nn.ReLU(True), nn.Dropout(0.1),
        nn.Linear(256, n_fields * 4), nn.Sigmoid())   # coords are in [0,1]


def _iou(a, b):
    # Order the corners before measuring.
    #
    # The output layer is a plain Sigmoid with nothing forcing x1 < x2 or
    # y1 < y2, so a predicted box can come out inverted - and an inverted
    # box scored exactly 0.000, every page, forever. lrn is the shortest
    # field on the form (0.015 of the page height), so its top and bottom
    # edges flip on the smallest error; it read 0.000 at 448x336 AND at
    # 768x576 while every other field learned, which is not what a
    # resolution limit looks like. predict() has always sorted the
    # corners before writing them out; the scorer did not, so the number
    # and the saved regions disagreed.
    ax1, ax2 = sorted((a[0], a[2]))
    ay1, ay2 = sorted((a[1], a[3]))
    bx1, bx2 = sorted((b[0], b[2]))
    by1, by2 = sorted((b[1], b[3]))
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2-ix1), max(0.0, iy2-iy1)
    inter = iw * ih
    ua = max(0.0, ax2-ax1)*max(0.0, ay2-ay1) + max(0.0, bx2-bx1)*max(0.0, by2-by1) - inter
    return inter / ua if ua > 0 else 0.0


def _expand_eval(enc, reps, seed=1234):
    """
    Make the holdout contain more than one layout.

    Composited pages from a single photograph all share one homography,
    so their boxes are IDENTICAL on every page - measured: the standard
    deviation of every target box across 53 holdout pages was 0.0000.
    "mIoU over 53 pages" was therefore one measurement repeated 53 times,
    and a model emitting a fixed layout scored whatever that one guess
    happened to overlap. It is why the holdout score swung between 0.03
    and 0.45 from epoch to epoch: nothing was being averaged.

    Applying the same geometric jitter used in training, with a fixed
    seed so the set is identical between runs, gives the holdout many
    layouts and asks the question that matters - can the model find the
    fields when the page is somewhere it has not seen?
    """
    if reps <= 1:
        return enc
    rng = random.Random(seed)
    out = []
    for x, t, m in enc:
        out.append((x, t, m))                      # the original framing
        for _ in range(reps - 1):
            out.append(_augment_geom(x, t, m, rng))
    return out


def _evaluate(model, data, fields, device, report_inverted=False):
    import torch
    model.eval()
    per_field = {f: [] for f in fields}
    inverted = {f: 0 for f in fields}
    with torch.no_grad():
        for i in range(0, len(data), 16):
            chunk = data[i:i+16]
            X = torch.from_numpy(np.stack([c[0] for c in chunk])).unsqueeze(1).to(device)
            P = model(X).cpu().numpy()
            for (x, t, m), p in zip(chunk, P):
                for k, f in enumerate(fields):
                    if m[k] < 0.5:
                        continue
                    q = p[4*k:4*k+4]
                    if q[2] < q[0] or q[3] < q[1]:
                        inverted[f] += 1
                    per_field[f].append(_iou(q, t[4*k:4*k+4]))
    summary = {f: (float(np.mean(v)) if v else None) for f, v in per_field.items()}
    present = [v for v in summary.values() if v is not None]
    if report_inverted:
        bad = {f: c for f, c in inverted.items() if c}
        if bad:
            print("  corners predicted in the wrong order (now sorted "
                  "before scoring): "
                  + ", ".join(f"{f} x{c}" for f, c in sorted(bad.items())))
    return (float(np.mean(present)) if present else 0.0), summary


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def cmd_add(args):
    reg = _load_registry()
    root = os.path.abspath(args.dataset)
    items = _read_dataset(root)
    if not items:
        raise SystemExit("no usable pages in that directory")

    fields = sorted({f for it in items for f in it["boxes"]})
    if reg["fields"] and set(fields) - set(reg["fields"]):
        new = sorted(set(fields) - set(reg["fields"]))
        print(f"  NOTE: this dataset adds field(s) {new} that earlier ones "
              f"did not have. The model's output layer changes shape, so the "
              f"champion cannot be compared against it directly and the next "
              f"train starts a fresh lineage.")
    merged = sorted(set(reg["fields"]) | set(fields))

    ids = [_content_id(it["path"]) for it in items]
    sources = sorted({it["source"] for it in items})
    for d in reg["datasets"]:
        if d["path"] == root:
            print(f"  (replacing earlier registration of this path)")
            reg["datasets"].remove(d)
            break
    reg["datasets"].append({
        "path": root, "pages": len(items), "sources": sources,
        "content_ids": ids, "added": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    reg["fields"] = merged
    _save_registry(reg)

    total = sum(d["pages"] for d in reg["datasets"])
    print(f"Registered {len(items)} page(s) from {root}")
    print(f"  source photographs: {', '.join(sources)}")
    print(f"  fields: {', '.join(fields)}")
    print(f"\n{len(reg['datasets'])} dataset(s) registered, {total} page(s) total.")
    print("Run:  python detect_regions.py train")


def cmd_train(args):
    import torch
    import torch.nn as nn

    global IN_W, IN_H
    IN_W, IN_H = args.input_width, args.input_height

    reg = _load_registry()
    if not reg["datasets"]:
        raise SystemExit("Nothing registered. Run 'add' first.")
    if args.reset:
        for f_ in (CHAMPION, CHALLENGER):
            if os.path.isfile(f_):
                os.remove(f_)
        reg["champion"], reg["rounds"] = None, []
        reg.pop("holdout_source", None)
        print("Reset: champion, challenger and round history discarded.\n")
    fields = reg["fields"]
    items = _load_all(reg)
    if not items:
        raise SystemExit("No readable pages in the registered datasets.")

    # --- holdout: one whole source photograph ---------------------------
    sources = sorted({it["source"] for it in items})
    # Prefer a holdout source that carries every field. Holding out a
    # photograph that is missing some leaves those fields unscored - the
    # first run held out IMG_0960, which has no lrn or student_name, so
    # five of seven fields carried the whole number.
    full = [s_ for s_ in sources
            if {f for it in items if it["source"] == s_ for f in it["boxes"]}
            >= set(fields)]
    if len(sources) >= 2:
        # The holdout source is fixed for the LINEAGE, not chosen fresh
        # each round. Changing it invalidates every champion/challenger
        # comparison: a champion scored on a background it trained on
        # beats a challenger scored on one it has never seen, and the
        # better model gets rejected. (Observed: champion 0.038 on its
        # own holdout "beat" a challenger at 0.338 on its own.)
        hold_src = (args.holdout_source or reg.get("holdout_source")
                    or (full[-1] if full else sources[-1]))
        if reg.get("holdout_source") and hold_src != reg["holdout_source"]:
            print(f"  NOTE: holdout changed from {reg['holdout_source']} to "
                  f"{hold_src}. Scores before and after this point are not "
                  f"comparable, so the lineage restarts.")
            reg["champion"] = None
            for f_ in (CHAMPION, CHALLENGER):
                if os.path.isfile(f_):
                    os.remove(f_)
        reg["holdout_source"] = hold_src
        train_items = [i for i in items if i["source"] != hold_src]
        val_items = [i for i in items if i["source"] == hold_src]
        how = f"all pages from {hold_src} (a background the model never sees)"
        missing = set(fields) - {f for it in val_items for f in it["boxes"]}
        if missing:
            how += (f"\n         WARNING: this source has no "
                    f"{', '.join(sorted(missing))} - those fields cannot be "
                    f"scored at all. Pick another with --holdout-source.")
    else:
        rng = random.Random(42)
        shuffled = items[:]; rng.shuffle(shuffled)
        cut = max(1, int(0.2 * len(shuffled)))
        val_items, train_items = shuffled[:cut], shuffled[cut:]
        how = (f"a random 20% - ONLY ONE source photograph is registered, so "
               f"this score is optimistic: train and holdout share a "
               f"background and the model can score well by memorising it")
    if not train_items or not val_items:
        raise SystemExit("Holdout left one side empty; register more data.")

    print(f"Pages: {len(items)} total, {len(train_items)} train, "
          f"{len(val_items)} holdout")
    print(f"Holdout: {how}\n")

    enc_tr = [e for e in (_encode(i, fields) for i in train_items) if e]
    enc_va = [e for e in (_encode(i, fields) for i in val_items) if e]

    spread = float(np.mean([np.std(np.stack([e[1] for e in enc_va]), axis=0).mean()]))
    if spread < 1e-4 and args.eval_reps <= 1:
        print(f"  WARNING: every holdout page has its boxes in the SAME "
              f"place (target spread {spread:.5f}). The score below is one "
              f"measurement repeated {len(enc_va)} times, not an average "
              f"over {len(enc_va)} cases. Use --eval-reps to jitter the "
              f"holdout into many layouts.")
    enc_va = _expand_eval(enc_va, args.eval_reps)
    if args.eval_reps > 1:
        print(f"  Holdout expanded to {len(enc_va)} layouts "
              f"({args.eval_reps} per page, fixed seed)")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")
    torch.manual_seed(args.seed)
    model = _build(len(fields)).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=args.epochs)
    lossf = nn.SmoothL1Loss(reduction="none")

    n = len(enc_tr)
    rng = random.Random(args.seed)

    best_iou, best_state = -1.0, None
    for ep in range(1, args.epochs + 1):
        model.train()
        perm = torch.randperm(n).tolist()
        tot = 0.0
        for i in range(0, n, args.batch):
            idx = perm[i:i+args.batch]
            batch = [enc_tr[j] for j in idx]
            if args.no_geom:
                xs = [b[0] for b in batch]; ts = [b[1] for b in batch]
                ms = [b[2] for b in batch]
            else:
                aug = [_augment_geom(b[0], b[1], b[2], rng) for b in batch]
                xs = [a[0] for a in aug]; ts = [a[1] for a in aug]
                ms = [a[2] for a in aug]
            xb = torch.from_numpy(np.stack(xs)).unsqueeze(1).to(device)
            tb = torch.from_numpy(np.stack(ts)).to(device)
            mb = torch.from_numpy(np.stack(ms)).to(device)
            # Brightness/contrast jitter only. The backgrounds are real
            # photographs that already carry real blur, shadow and noise;
            # piling synthetic degradation on top is the mistake that made
            # train-time augmentation harmful for the recogniser.
            if args.augment:
                xb = torch.clamp(xb * (0.9 + 0.2*torch.rand(len(idx),1,1,1,device=device))
                                 + (torch.rand(len(idx),1,1,1,device=device)-0.5)*0.08, 0, 1)
            pred = model(xb)
            # Mask out fields absent from a page so their zeros are not
            # treated as a box at the origin.
            w = mb.repeat_interleave(4, dim=1)
            resid = lossf(pred, tb)

            if args.loss_power > 0:
                # Scale each residual by the size of the box it belongs
                # to, so being 0.01 out on a field 0.018 of the page tall
                # costs more than being 0.01 out on one 0.05 tall.
                #
                # Measured cause: every field was localised to roughly
                # the same ABSOLUTE error (0.005-0.018 of page height),
                # and the predicted boxes were the right size to within
                # 0.003. IoU then scored district (0.0254 tall, offset
                # 0.24 of its height) at 0.698 and lrn (0.0186 tall,
                # offset 0.97 of its height) at 0.047. Raw Smooth L1
                # gives the model no reason to be more precise on a thin
                # field; the metric demands that it is.
                # Partial correction, and renormalised.
                #
                # Dividing fully by box size (power 1.0) fixed the thin
                # fields exactly as intended - lrn 0.047 -> 0.364,
                # general_average 0.207 -> 0.383 - and destroyed the tall
                # ones: district 0.698 -> 0.086, division 0.582 -> 0.035.
                # It also multiplied the loss by ~50x, since the sizes it
                # divides by are ~0.02, which is a 50x effective learning
                # rate. Two changes at once, and the collapsing holdout
                # trace looked more like an unstable optimiser than a
                # considered trade-off. So: raise the scale to a power
                # (0 = raw, 1 = full) and divide by its own mean, which
                # leaves the loss magnitude - and the learning rate -
                # where they were.
                bw = (tb[:, 2::4] - tb[:, 0::4]).abs().clamp(min=0.01)
                bh = (tb[:, 3::4] - tb[:, 1::4]).abs().clamp(min=0.01)
                scale = torch.ones_like(resid)
                scale[:, 0::4] = bw.pow(-args.loss_power)
                scale[:, 2::4] = bw.pow(-args.loss_power)
                scale[:, 1::4] = bh.pow(-args.loss_power)
                scale[:, 3::4] = bh.pow(-args.loss_power)
                scale = scale / scale.mean().clamp(min=1e-6)
                resid = resid * scale
            loss = (resid * w).sum() / w.sum().clamp(min=1)
            opt.zero_grad(); loss.backward(); opt.step()
            tot += float(loss.detach()) * len(idx)
        sched.step()
        if ep % max(1, args.epochs // 10) == 0 or ep == args.epochs:
            iou, _ = _evaluate(model, enc_va, fields, device)
            print(f"  epoch {ep:3d}/{args.epochs}  loss {tot/n:.5f}  "
                  f"holdout mIoU {iou:.3f}")
            if iou > best_iou:
                best_iou = iou
                best_state = {k: v.detach().cpu().clone()
                              for k, v in model.state_dict().items()}

    model.load_state_dict(best_state)
    chal_iou, chal_fields = _evaluate(model, enc_va, fields, device,
                                       report_inverted=True)
    os.makedirs(STORE, exist_ok=True)
    torch.save({"state": model.state_dict(), "fields": fields,
                "in_w": IN_W, "in_h": IN_H}, CHALLENGER)

    print(f"\nChallenger holdout mIoU: {chal_iou:.3f}")
    for f in fields:
        v = chal_fields.get(f)
        print(f"    {f:18} {'-' if v is None else f'{v:.3f}'}")

    # --- gate ------------------------------------------------------------
    champ_iou = None
    if os.path.isfile(CHAMPION):
        ck = torch.load(CHAMPION, map_location=device, weights_only=False)
        ck_hold = ck.get("holdout_source")
        cur_hold = hold_src if len(sources) >= 2 else "random"
        if ck["fields"] != fields:
            print("Champion was trained on a different field set - starting "
                  "a fresh lineage.")
        elif (ck.get("in_w"), ck.get("in_h")) != (IN_W, IN_H):
            print(f"Champion was trained at "
                  f"{ck.get('in_w')}x{ck.get('in_h')}, this run at "
                  f"{IN_W}x{IN_H}. IoU is not comparable across input sizes "
                  f"- promoting on the challenger's own merit.")
        elif ck_hold is not None and ck_hold != cur_hold:
            print(f"Champion was validated against {ck_hold}, this run "
                  f"against {cur_hold}. Scoring it here would score it on a "
                  f"background it trained on, so the two are not comparable "
                  f"- promoting on the challenger's own merit.")
        elif True:
            cm = _build(len(fields)).to(device)
            cm.load_state_dict(ck["state"])
            champ_iou, _ = _evaluate(cm, enc_va, fields, device)
            print(f"Champion holdout mIoU:   {champ_iou:.3f}")

    promoted = champ_iou is None or chal_iou >= champ_iou + args.min_gain
    if promoted:
        torch.save({"state": model.state_dict(), "fields": fields,
                    "in_w": IN_W, "in_h": IN_H,
                    "holdout_source": (hold_src if len(sources) >= 2
                                        else "random")}, CHAMPION)
        print(f"\nPROMOTED. champion.pt updated.")
    else:
        print(f"\nREJECTED. The challenger did not beat the champion by "
              f"{args.min_gain:.3f} mIoU, so champion.pt is unchanged. "
              f"The challenger is kept at {CHALLENGER} if you want to look "
              f"at it.")

    reg["rounds"].append({
        "when": time.strftime("%Y-%m-%d %H:%M:%S"),
        "pages": len(items), "train": len(train_items), "holdout": len(val_items),
        "holdout_source": (hold_src if len(sources) >= 2 else "random 20%"),
        "challenger_miou": round(chal_iou, 4),
        "champion_miou": (round(champ_iou, 4) if champ_iou is not None else None),
        "promoted": bool(promoted),
        "per_field": {k: (round(v, 4) if v is not None else None)
                      for k, v in chal_fields.items()},
    })
    if promoted:
        reg["champion"] = reg["rounds"][-1]
    _save_registry(reg)

    if len(sources) < 2:
        print("\nNOTE: every page came from one source photograph, so this "
              "score says the model fits that background - not that it "
              "generalises. Register composites built from other photos "
              "before believing it.")


def cmd_diagnose(args):
    """Print what the champion actually predicts, per field, on the holdout."""
    import torch
    if not os.path.isfile(CHAMPION):
        raise SystemExit("No champion yet. Run 'train' first.")
    reg = _load_registry()
    items = _load_all(reg)
    fields = reg["fields"]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    ck = torch.load(CHAMPION, map_location=device, weights_only=False)

    global IN_W, IN_H
    IN_W, IN_H = ck.get("in_w", IN_W), ck.get("in_h", IN_H)
    hold = ck.get("holdout_source") or reg.get("holdout_source")
    val = [i for i in items if i["source"] == hold] or items
    print(f"Champion trained at {IN_W}x{IN_H}, holdout {hold}, "
          f"{len(val)} page(s)\n")

    model = _build(len(fields)).to(device)
    model.load_state_dict(ck["state"]); model.eval()
    enc = [e for e in (_encode(i, fields) for i in val) if e]

    import numpy as _np
    P, T, M = [], [], []
    with torch.no_grad():
        for i in range(0, len(enc), 16):
            c = enc[i:i+16]
            X = torch.from_numpy(_np.stack([e[0] for e in c])).unsqueeze(1).to(device)
            P.append(model(X).cpu().numpy())
            T.append(_np.stack([e[1] for e in c]))
            M.append(_np.stack([e[2] for e in c]))
    P, T, M = _np.concatenate(P), _np.concatenate(T), _np.concatenate(M)

    print(f"{'field':16} {'n':>3} {'target box (x1,y1,x2,y2)':>30} "
          f"{'predicted (mean)':>30} {'w err':>7} {'h err':>7} {'IoU':>6} "
          f"{'pred sd':>8} {'true sd':>8}")
    for k, f in enumerate(fields):
        sel = M[:, k] > 0.5
        if not sel.any():
            print(f"{f:16} {'-':>3}   absent from the holdout"); continue
        t = T[sel, 4*k:4*k+4]; p = P[sel, 4*k:4*k+4]
        tm, pm = t.mean(0), p.mean(0)
        tw, th = (tm[2]-tm[0]), (tm[3]-tm[1])
        pw, ph = (pm[2]-pm[0]), (pm[3]-pm[1])
        ious = [_iou(pi, ti) for pi, ti in zip(p, t)]
        # How much the prediction MOVES from page to page, against how
        # much the truth moves. A model that reads the image tracks the
        # target; one that has memorised an average layout emits almost
        # the same box every time, and pred sd collapses toward zero
        # while true sd does not.
        print(f"{f:16} {sel.sum():3d} "
              f"{tm[0]:7.4f},{tm[1]:.4f},{tm[2]:.4f},{tm[3]:.4f} "
              f"{pm[0]:9.4f},{pm[1]:.4f},{pm[2]:.4f},{pm[3]:.4f} "
              f"{pw-tw:+7.4f} {ph-th:+7.4f} {_np.mean(ious):6.3f} "
              f"{p.std(0).mean():8.4f} {t.std(0).mean():8.4f}")
    print("\n  w err / h err are predicted size minus true size. A box that "
          "is the right size but in the wrong place is a different problem "
          "from one that is the wrong size.")
    print("  pred sd / true sd are how much each box MOVES across the "
          "holdout pages. If pred sd is far below true sd, the model is "
          "emitting roughly the same layout for every page rather than "
          "reading the image - and the IoU is measuring how well one fixed "
          "guess happens to fit, not detection.")


def cmd_status(args):
    reg = _load_registry()
    if not reg["datasets"]:
        print("Nothing registered yet."); return
    print("DATASETS")
    for d in reg["datasets"]:
        print(f"  {d['path']}")
        print(f"      {d['pages']} pages, sources: {', '.join(d['sources'])}, "
              f"added {d['added']}")
    print(f"\nFIELDS: {', '.join(reg['fields'])}")
    print(f"\nROUNDS ({len(reg['rounds'])})")
    for i, r in enumerate(reg["rounds"], 1):
        c = "-" if r["champion_miou"] is None else f"{r['champion_miou']:.3f}"
        print(f"  {i:2d}. {r['when']}  pages={r['pages']:<5} "
              f"challenger={r['challenger_miou']:.3f} champion={c} "
              f"{'PROMOTED' if r['promoted'] else 'rejected'}")
    if reg.get("champion"):
        print(f"\nCURRENT CHAMPION  mIoU {reg['champion']['challenger_miou']:.3f} "
              f"(holdout: {reg['champion']['holdout_source']})")
        for k, v in reg["champion"]["per_field"].items():
            print(f"    {k:18} {'-' if v is None else f'{v:.3f}'}")


def cmd_predict(args):
    import torch
    if not os.path.isfile(CHAMPION):
        raise SystemExit("No champion yet. Run 'train' first.")
    from form137_ocr import load_image_as_cv2, orient_image

    device = "cuda" if torch.cuda.is_available() else "cpu"
    ck = torch.load(CHAMPION, map_location=device, weights_only=False)
    fields = ck["fields"]
    model = _build(len(fields)).to(device)
    model.load_state_dict(ck["state"]); model.eval()

    img = orient_image(load_image_as_cv2(args.image))
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    x = cv2.resize(g, (IN_W, IN_H), interpolation=cv2.INTER_AREA).astype(np.float32)/255.0
    with torch.no_grad():
        p = model(torch.from_numpy(x)[None, None].to(device)).cpu().numpy()[0]

    out = {"_reference_image": os.path.basename(args.image),
           "_note": "predicted by detect_regions.py - verify with roi_preview.py"}
    for i, f in enumerate(fields):
        x1, y1, x2, y2 = [float(v) for v in p[4*i:4*i+4]]
        out[f] = {"coordinates": [round(min(x1, x2), 4), round(min(y1, y2), 4),
                                  round(max(x1, x2), 4), round(max(y1, y2), 4)],
                  "unit": "fraction", "type": "handwritten"}
    dest = args.out or "regions_predicted.json"
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"Wrote {dest}")
    for f in fields:
        c = out[f]["coordinates"]
        print(f"  {f:18} x={c[0]:.4f}..{c[2]:.4f}  y={c[1]:.4f}..{c[3]:.4f}")
    print(f"\nLOOK at it before using it:\n"
          f"    python roi_preview.py {args.image} -r {dest}")

    if args.preview:
        H, W = img.shape[:2]
        vis = img.copy()
        for f in fields:
            c = out[f]["coordinates"]
            cv2.rectangle(vis, (int(c[0]*W), int(c[1]*H)),
                          (int(c[2]*W), int(c[3]*H)), (0, 0, 255), 3)
            cv2.putText(vis, f, (int(c[0]*W), max(18, int(c[1]*H)-8)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
        cv2.imwrite(args.preview, vis)
        print(f"Preview: {args.preview}")


def main():
    # Line-buffer stdout so progress appears as it happens even when the
    # output is piped to a file or a log. Python block-buffers a
    # redirected stream, which makes a running job look like a hung one.
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        pass

    p = argparse.ArgumentParser(
        description="Learned field-region detector for the Form 137 2015 template.")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="Register a composite_pages output directory")
    a.add_argument("dataset")
    a.set_defaults(func=cmd_add)

    t = sub.add_parser("train", help="Retrain on everything registered and gate on a holdout")
    t.add_argument("--epochs", type=int, default=60)
    t.add_argument("--batch", type=int, default=16)
    t.add_argument("--lr", type=float, default=2e-3)
    t.add_argument("--seed", type=int, default=42)
    t.add_argument("--min-gain", type=float, default=0.005,
                   help="mIoU the challenger must beat the champion by to be "
                        "promoted (default: %(default)s). Small random "
                        "improvements are not improvements.")
    t.add_argument("--holdout-source", default=None,
                   help="Which source photograph to hold out (default: the "
                        "last alphabetically)")
    t.add_argument("--augment", action="store_true",
                   help="Brightness/contrast jitter during training")
    t.add_argument("--eval-reps", type=int, default=8,
                   help="Geometric variations of each holdout page to score "
                        "against (default: %(default)s). Composites from one "
                        "photograph all share one layout, so without this "
                        "the holdout is a single case and its mIoU is noise.")
    t.add_argument("--loss-power", type=float, default=0.5,
                   help="How much to weight a field by how thin it is: 0 is "
                        "plain Smooth L1 on coordinates, 1.0 divides each "
                        "residual by its box size. Measured on this data: "
                        "0 gives tall fields 0.5-0.7 IoU and lrn 0.047; 1.0 "
                        "gives lrn 0.364 and tall fields 0.04-0.09. Default "
                        "%(default)s splits the difference. The scale is "
                        "renormalised to mean 1 so changing it does not "
                        "change the effective learning rate.")
    t.add_argument("--input-width", type=int, default=IN_W,
                   help="Network input width (default: %(default)s). Raise "
                        "this when a small field such as lrn will not learn "
                        "- see the note by IN_W in this file.")
    t.add_argument("--input-height", type=int, default=IN_H,
                   help="Network input height (default: %(default)s)")
    t.add_argument("--reset", action="store_true",
                   help="Discard the current champion and round history "
                        "before training. Use after a change that makes old "
                        "scores meaningless - a different holdout, or a fix "
                        "to how the data is built.")
    t.add_argument("--no-geom", action="store_true",
                   help="Disable random rotate/scale/shift of the page and "
                        "its boxes. Only for diagnosing: without it the "
                        "model sees one fixed layout per source photograph "
                        "and memorises positions instead of finding fields "
                        "(measured: 0.82 mIoU on a seen background, 0.03 on "
                        "an unseen one).")
    t.set_defaults(func=cmd_train)

    s = sub.add_parser("status", help="Show registry and champion")
    s.set_defaults(func=cmd_status)

    g = sub.add_parser("diagnose",
                       help="Print predicted vs true boxes per field on the holdout")
    g.set_defaults(func=cmd_diagnose)

    q = sub.add_parser("predict", help="Predict regions for one page")
    q.add_argument("image")
    q.add_argument("-o", "--out", default=None)
    q.add_argument("--preview", default=None, help="Also save a boxed image here")
    q.set_defaults(func=cmd_predict)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
