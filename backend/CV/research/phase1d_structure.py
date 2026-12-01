"""
Phase 1D - structural references for historical Form 137 layouts (LOCAL ONLY).

Authorized local pixel processing of backend/CV/Images/sf10 (see
docs/FORM137_DATASET_ASSESSMENT.md section 1). No text is read: no OCR of any
field. Everything this script writes goes to research_runs/phase1d/
(git-ignored). Images that leave this script for viewing are STRUCTURE ONLY:
masks of morphologically long ruling lines, never photo pixels.

    python -m research.phase1d_structure survey
"""

import argparse
import collections
import datetime as _dt
import json
import sys
from pathlib import Path

import cv2
import numpy as np

CV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CV_DIR))
INV = CV_DIR / "research_runs" / "dataset_inventory"
OUT = CV_DIR / "research_runs" / "phase1d"
WORK_EDGE = 1600


def load_inventory():
    inv = {r["anon_id"]: r for r in json.loads((INV / "inventory_private.json").read_text())
           if r.get("group") == "sf10" or "sf10" in str(r.get("subdir", ""))}
    metrics = {}
    for line in (INV / "metrics.jsonl").read_text().splitlines():
        m = json.loads(line)
        if m.get("anon_id") in inv and m.get("layout_desc"):
            metrics[m["anon_id"]] = m
    return inv, metrics


def layout_clusters(metrics, t=3.0):
    from scipy.cluster.hierarchy import fcluster, linkage
    keys = list(metrics)
    X = np.array([metrics[k]["layout_desc"] for k in keys], float)
    lab = fcluster(linkage(X, "average", metric="euclidean"), t, "distance")
    # relabel by size: A = largest
    order = [c for c, _ in collections.Counter(lab).most_common()]
    names = {c: (chr(ord("A") + i) if i < 3 else f"X{i}") for i, c in enumerate(order)}
    return {k: names[c] for k, c in zip(keys, lab)}


def capture_sessions(inv, keys, gap_s=45):
    def ts(k):
        d = inv[k].get("dt")
        try:
            return _dt.datetime.strptime(d, "%Y:%m:%d %H:%M:%S") if d else None
        except ValueError:
            return None
    timed = sorted((ts(k), k) for k in keys if ts(k))
    sess, cur, last = {}, 0, None
    for t, k in timed:
        if last is not None and (t - last).total_seconds() > gap_s:
            cur += 1
        sess[k], last = cur, t
    for k in keys:
        if k not in sess:
            cur += 1
            sess[k] = cur
    return sess


def load_bgr(path, edge=WORK_EDGE):
    path = Path(path)
    if not path.is_absolute():
        path = CV_DIR.parent / path
    from PIL import Image, ImageOps
    import pillow_heif
    pillow_heif.register_heif_opener()
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    s = edge / max(im.size)
    if s < 1:
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def line_mask(bgr, min_frac=0.06, thicken=1):
    """
    Structure-only mask: horizontal and vertical runs at least min_frac of the
    image width/height (table_extract.detect_lines morphology). Short strokes
    - handwriting, printed text - do not survive the opening.
    """
    from table_extract import _binary, detect_lines
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    h, v = detect_lines(_binary(gray), min_ratio=min_frac)
    m = cv2.bitwise_or(h, v)
    if thicken > 1:
        m = cv2.dilate(m, np.ones((thicken, thicken), np.uint8))
    return m


def match(target, reference, max_dim=1000, n_features=3000, ratio=0.75, ransac=5.0, seed=42):
    """
    Same ORB + ratio test + RANSAC as align_to_reference.compute_alignment,
    returning the evidence the acceptance study needs:
    (H target->reference, n_good_matches, n_inliers, inlier_target_pts, inlier_ref_pts).
    """
    from align_to_reference import _prep_gray
    cv2.setRNGSeed(seed)
    g_t, s_t = _prep_gray(target, max_dim)
    g_r, s_r = _prep_gray(reference, max_dim)
    orb = cv2.ORB_create(nfeatures=n_features)
    kp_t, d_t = orb.detectAndCompute(g_t, None)
    kp_r, d_r = orb.detectAndCompute(g_r, None)
    if d_t is None or d_r is None or len(kp_t) < 10 or len(kp_r) < 10:
        return None, 0, 0, None, None
    knn = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(d_t, d_r, k=2)
    good = [p[0] for p in knn if len(p) == 2 and p[0].distance < ratio * p[1].distance]
    if len(good) < 12:
        return None, len(good), 0, None, None
    src = np.float32([kp_t[m.queryIdx].pt for m in good]) / s_t
    dst = np.float32([kp_r[m.trainIdx].pt for m in good]) / s_r
    H, mask = cv2.findHomography(src.reshape(-1, 1, 2), dst.reshape(-1, 1, 2), cv2.RANSAC, ransac)
    if H is None:
        return None, len(good), 0, None, None
    inl = mask.ravel().astype(bool)
    return H, len(good), int(inl.sum()), src[inl], dst[inl]


def best_turn(target, reference, **kw):
    """Best sane match over the four quarter turns of the target: (k, H, good, inliers, pts_t, pts_r)."""
    from align_to_reference import homography_sanity
    best = (0, None, 0, 0, None, None)
    for k in range(4):
        cand = target if k == 0 else np.ascontiguousarray(np.rot90(target, k))
        H, good, inl, pt, pr = match(cand, reference, **kw)
        if H is not None and homography_sanity(H, cand.shape)[0] and inl > best[3]:
            best = (k, H, good, inl, pt, pr)
    return best


def sample_per_cluster(cl, sess, n, seed, clusters=("A", "B", "C"), exclude=()):
    rng = np.random.RandomState(seed)
    out = {}
    for c in clusters:
        ks = sorted(k for k in cl if cl[k] == c and k not in exclude)
        rng.shuffle(ks)
        seen, pick = set(), []
        for k in ks:
            if sess[k] not in seen:
                seen.add(sess[k])
                pick.append(k)
            if len(pick) == n:
                break
        out[c] = pick
    return out


def cmd_affinity(args):
    inv, metrics = load_inventory()
    cl = layout_clusters(metrics)
    sess = capture_sessions(inv, list(metrics))
    picks = sample_per_cluster(cl, sess, args.n, args.seed)
    keys = [k for c in ("A", "B", "C") for k in picks[c]]
    imgs = {k: load_bgr(inv[k]["path"], edge=2000) for k in keys}
    M = {}
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            k, H, good, inl, _, _ = best_turn(imgs[a], imgs[b])
            M[f"{a}|{b}"] = {"inliers": inl, "good": good, "turns": k}
    (OUT / "affinity_private.json").write_text(json.dumps({"picks": picks, "pairs": M}, indent=1))
    def stats(ca, cb):
        v = [M[f"{a}|{b}"]["inliers"] if f"{a}|{b}" in M else M[f"{b}|{a}"]["inliers"]
             for a in picks[ca] for b in picks[cb] if a != b]
        v = sorted(v)
        return {"pairs": len(v), "min": v[0], "median": v[len(v) // 2], "max": v[-1],
                ">=150": sum(x >= 150 for x in v)} if v else {}
    for ca, cb in (("A", "A"), ("B", "B"), ("C", "C"), ("A", "B"), ("A", "C"), ("B", "C")):
        print(ca, cb, stats(ca, cb))
    turns = collections.Counter(v["turns"] for v in M.values() if v["inliers"] >= 150)
    print("quarter turns among matching pairs:", dict(turns))
    # registration-graph components (union of pairs above a threshold)
    for thr in (60, 100, 150):
        parent = {k: k for k in keys}
        def f(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for pair, v in M.items():
            if v["inliers"] >= thr:
                a, b = pair.split("|")
                parent[f(a)] = f(b)
        comps = collections.defaultdict(list)
        for k in keys:
            comps[f(k)].append(k)
        desc = sorted((collections.Counter(cl[k] for k in g) for g in comps.values()),
                      key=lambda c: -sum(c.values()))
        print(f"components at >={thr}:", [dict(c) for c in desc if sum(c.values()) > 1],
              "singletons", sum(1 for c in desc if sum(c.values()) == 1))
    deg = {k: sorted((v["inliers"] for p, v in M.items() if k in p.split("|")), reverse=True) for k in keys}
    print("per-image best partner inliers:", sorted((d[0] if d else 0) for d in deg.values()))


def split_sessions(sess, test_frac=0.4, seed=2026):
    """Whole capture sessions go to dev or test; a session never spans both."""
    ids = sorted(set(sess.values()))
    rng = np.random.RandomState(seed)
    rng.shuffle(ids)
    n_test = int(round(len(ids) * test_frac))
    test = set(ids[:n_test])
    return {k: ("test" if s in test else "dev") for k, s in sess.items()}


def _flatten(gray, k=51):
    """Divide out the paper background so paper is ~255 and ink keeps its relative darkness."""
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    return cv2.divide(gray, np.maximum(bg, 1), scale=255)


def _ink(gray):
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY_INV, 31, 15)


# --- Privacy guards (Phase 1D remediation) -----------------------------------
#
# The ink-consensus reconstruction below was shown to retain handwriting-like
# residue in fillable cells (report section 5). Its outputs are quarantined and
# must never be read again; the method itself only runs with an approved
# privacy configuration that excludes fillable areas BY CONSTRUCTION. Raising
# the consensus threshold is NOT accepted as a mitigation.

QUARANTINE_DIR = OUT / "quarantine"
CLEAN_REFERENCE_KINDS = ("authentic_blank_form", "manual_structural_specification")
PRIVACY_CONFIG_REQUIRED = ("approved", "approved_by_role", "approval_date", "method",
                           "fillable_mask", "acknowledges_threshold_is_not_a_safeguard")


class PrivacyGuardError(SystemExit):
    pass


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _quarantined_hashes():
    p = QUARANTINE_DIR / "sha256.txt"
    if not p.exists():
        return set()
    return {line.split()[0] for line in p.read_text().splitlines() if line.strip()}


def guarded_read_reference(path):
    """
    Read a reference image only if it is NOT quarantined (by location or by
    content hash, so a renamed copy is also refused) and carries a provenance
    sidecar declaring a clean source with no student pixels.
    """
    path = Path(path).resolve()
    if QUARANTINE_DIR.resolve() in path.parents:
        raise PrivacyGuardError(f"refused: {path.name} is in the quarantine folder")
    if not path.exists():
        raise PrivacyGuardError(f"reference not found: {path.name}")
    if _sha256(path) in _quarantined_hashes():
        raise PrivacyGuardError(f"refused: {path.name} matches a quarantined artifact")
    side = path.with_name(path.stem + "_provenance.json")
    prov = json.loads(side.read_text()) if side.exists() else {}
    if prov.get("kind") not in CLEAN_REFERENCE_KINDS or prov.get("contains_student_pixels") is not False:
        raise PrivacyGuardError(
            f"refused: {path.name} has no clean provenance sidecar ({side.name} must declare kind in "
            f"{CLEAN_REFERENCE_KINDS} and contains_student_pixels=false)")
    return cv2.imread(str(path), 0), prov


def check_privacy_config(path):
    """The consensus method runs only with an approved, fillable-area-excluding configuration."""
    if not path:
        raise PrivacyGuardError(
            "refused: the ink-consensus reconstruction is disabled. It retained student handwriting "
            "(docs/PHASE_1D_STRUCTURAL_REFERENCE_REPORT.md section 5). Provide --privacy-config with an "
            "approved configuration whose fillable_mask excludes every fillable area by construction.")
    cfg = json.loads(Path(path).read_text())
    missing = [k for k in PRIVACY_CONFIG_REQUIRED if not cfg.get(k)]
    if missing or cfg.get("approved") is not True:
        raise PrivacyGuardError(f"refused: privacy config incomplete or not approved (missing {missing})")
    if cfg.get("method") != "consensus_with_fillable_exclusion":
        raise PrivacyGuardError("refused: method must be 'consensus_with_fillable_exclusion'")
    mask = Path(cfg["fillable_mask"])
    if not mask.exists():
        raise PrivacyGuardError("refused: fillable_mask file not found")
    return cfg


def cmd_reconstruct(args):
    """
    DISABLED unless --privacy-config is approved (see check_privacy_config).

    Build a structural reference for one page type from DEV sessions only.
    The seed is a dev image; members are dev images that register to it.
    Every pixel inside the approved fillable mask is forced to paper white
    before anything is written, and the output goes to pending_review/ - it is
    not a usable reference until a second person verifies it and adds a
    provenance sidecar.
    """
    cfg = check_privacy_config(args.privacy_config)
    inv, metrics = load_inventory()
    cl = layout_clusters(metrics)
    sess = capture_sessions(inv, list(metrics))
    part = split_sessions(sess)
    dev = [k for k in metrics if part[k] == "dev"]
    seed_key = args.seed_key
    if seed_key not in dev:
        raise SystemExit(f"seed {seed_key} is not in a dev session")
    seed = load_bgr(inv[seed_key]["path"], edge=2000)
    # orient the seed so the frame is portrait-or-as-captured; members turn to it
    if args.seed_turns:
        seed = np.ascontiguousarray(np.rot90(seed, args.seed_turns))
    seed_sess = sess[seed_key]
    cands = []
    for k in dev:
        if k == seed_key or sess[k] == seed_sess:
            continue
        img = load_bgr(inv[k]["path"], edge=2000)
        t, H, good, inl, _, _ = best_turn(img, seed)
        if inl >= args.min_inliers:
            cands.append((inl, k, t))
    cands.sort(reverse=True)
    # one member per session (records in one session may be the same student's)
    members, used = [], {seed_sess}
    for inl, k, t in cands:
        if sess[k] not in used:
            used.add(sess[k])
            members.append((k, t, inl))
        if len(members) == args.max_members:
            break
    print(f"dev images registering to seed (>= {args.min_inliers}): {len(cands)}; "
          f"members from distinct sessions: {len(members)}")
    if len(members) < args.min_members:
        raise SystemExit(f"BLOCKER: only {len(members)} members (< {args.min_members}); "
                         "a reliable consensus cannot be formed")
    h, w = seed.shape[:2]
    acc = np.zeros((h, w), np.float32)
    cov = np.zeros((h, w), np.float32)
    seed_gray = cv2.cvtColor(seed, cv2.COLOR_BGR2GRAY)
    acc += (_ink(seed_gray) > 0)
    cov += 1
    flats = [_flatten(seed_gray)]
    valids = [np.ones((h, w), bool)]
    used_members = []
    for k, t, _ in members:
        img = np.ascontiguousarray(np.rot90(load_bgr(inv[k]["path"], edge=2000), t))
        H, good, inl, _, _ = match(img, seed, max_dim=1600, n_features=8000)
        if H is None:
            continue
        g = cv2.warpPerspective(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), H, (w, h),
                                flags=cv2.INTER_LINEAR, borderValue=0)
        valid = cv2.warpPerspective(np.ones(img.shape[:2], np.uint8), H, (w, h),
                                    flags=cv2.INTER_NEAREST, borderValue=0)
        ink = cv2.dilate((_ink(g) > 0).astype(np.uint8), np.ones((3, 3), np.uint8))
        acc += (ink > 0) & (valid > 0)
        cov += valid
        flats.append(_flatten(g))
        valids.append(valid > 0)
        used_members.append({"anon_id": k, "turns": t, "inliers_1600": inl, "good": good})
    n = len(used_members) + 1
    frac = np.where(cov >= max(3, 0.7 * n), acc / np.maximum(cov, 1), 0)
    keep = (frac >= args.support).astype(np.uint8)
    # drop tiny isolated specks
    num, lab, stats, _ = cv2.connectedComponentsWithStats(keep, 8)
    small = np.isin(lab, [i for i in range(1, num) if stats[i, cv2.CC_STAT_AREA] < args.min_area])
    keep[small] = 0
    # Render: consensus pixels take the per-pixel MEDIAN grey of the aligned,
    # illumination-flattened members (natural stroke appearance for ORB);
    # every other pixel is paper white. Nothing outside the consensus survives.
    stack = np.stack(flats).astype(np.float32)
    stack[~np.stack(valids)] = np.nan
    med = np.nanmedian(stack, axis=0)
    med = np.nan_to_num(med, nan=255.0)
    # Fillable-area exclusion BY CONSTRUCTION (approved mask, 255 = fillable).
    fill = cv2.imread(str(cfg["fillable_mask"]), 0)
    if fill is None or fill.shape != (h, w):
        raise PrivacyGuardError(f"refused: fillable_mask must be a {w}x{h} image in the seed frame")
    keep[fill > 0] = 0
    ref = np.where(keep > 0, med, 255).clip(0, 255).astype(np.uint8)
    name = args.name
    pending = OUT / "pending_review"
    pending.mkdir(exist_ok=True)
    cv2.imwrite(str(pending / f"ref_{name}.png"), ref)
    meta = {"name": name, "seed": seed_key, "seed_turns": args.seed_turns, "members": used_members,
            "n_images": n, "support": args.support, "frame_size": [w, h],
            "ink_fraction": round(float(keep.mean()), 4),
            "sessions_used": len({sess[m["anon_id"]] for m in used_members} | {seed_sess}),
            "split_seed": 2026, "partition": "dev",
            "privacy_config": {k: cfg[k] for k in ("approved_by_role", "approval_date", "method")},
            "status": "pending second-person verification; no provenance sidecar until verified"}
    (pending / f"ref_{name}_meta.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps({k: v for k, v in meta.items() if k != "members"}))


def anchors_from_lines(mask, min_frac=0.06):
    """Grid intersections: centroids of where long horizontal and vertical runs cross."""
    from table_extract import detect_lines
    h, v = detect_lines(mask, min_ratio=min_frac)
    x = cv2.bitwise_and(cv2.dilate(h, np.ones((3, 3), np.uint8)), cv2.dilate(v, np.ones((3, 3), np.uint8)))
    n, _, _, cent = cv2.connectedComponentsWithStats(x, 8)
    return cent[1:].astype(np.float32)


def structure_metrics(ref_gray, ref_lines, ref_anchors, target_bgr, H):
    """Line agreement and anchor alignment of a target warped into the reference frame."""
    hh, ww = ref_gray.shape[:2]
    warped = cv2.warpPerspective(target_bgr, H, (ww, hh), flags=cv2.INTER_LINEAR,
                                 borderValue=(255, 255, 255))
    valid = cv2.warpPerspective(np.full(target_bgr.shape[:2], 255, np.uint8), H, (ww, hh),
                                flags=cv2.INTER_NEAREST, borderValue=0) > 0
    tl = line_mask(warped)
    tl[~valid] = 0
    d_t = cv2.distanceTransform((tl == 0).astype(np.uint8), cv2.DIST_L2, 3)
    d_r = cv2.distanceTransform((ref_lines == 0).astype(np.uint8), cv2.DIST_L2, 3)
    rl = (ref_lines > 0) & valid
    recall = float((d_t[rl] <= 4).mean()) if rl.any() else 0.0
    tp = tl > 0
    precision = float((d_r[tp] <= 4).mean()) if tp.any() else 0.0
    ta = anchors_from_lines(tl)
    in_frame = [a for a in ref_anchors if valid[int(a[1]), int(a[0])]]
    if len(ta) and in_frame:
        from scipy.spatial import cKDTree
        dist, _ = cKDTree(ta).query(np.array(in_frame), k=1)
        anc = {"anchors": len(in_frame), "median_px": round(float(np.median(dist)), 2),
               "within_5px": round(float((dist <= 5).mean()), 3)}
    else:
        anc = {"anchors": len(in_frame), "median_px": None, "within_5px": 0.0}
    return {"line_recall": round(recall, 3), "line_precision": round(precision, 3),
            "valid_frac": round(float(valid.mean()), 3), "anchors": anc}, tl


def _coverage(pts, shape, grid=4):
    if pts is None or not len(pts):
        return 0.0, 0.0
    h, w = shape[:2]
    cells = {(min(grid - 1, int(x / w * grid)), min(grid - 1, int(y / h * grid))) for x, y in pts}
    hull = cv2.convexHull(pts.astype(np.float32))
    return len(cells) / grid ** 2, float(cv2.contourArea(hull)) / (w * h)


def evaluate_one(img, ref_bgr, ref_gray, ref_lines, ref_anchors, others):
    from align_to_reference import homography_sanity, MIN_INLIERS
    from template_selection import MIN_CLASSIFY_INLIERS, AMBIGUITY_RATIO
    k, H, good, inl, pt, pr = best_turn(img, ref_bgr)               # classifier settings
    ev = {"classify_inliers": inl, "classify_turns": k,
          "classify_pass": inl >= MIN_CLASSIFY_INLIERS}
    other = {name: best_turn(img, o)[3] for name, o in others.items()}
    ev["existing_templates_best"] = max(other.values()) if other else 0
    ev["ambiguous"] = bool(inl and ev["existing_templates_best"] >= AMBIGUITY_RATIO * inl)
    tgt = np.ascontiguousarray(np.rot90(img, k)) if k else img
    H2, good2, inl2, pt2, pr2 = match(tgt, ref_bgr, max_dim=1600, n_features=8000)  # registration
    ok = H2 is not None and homography_sanity(H2, tgt.shape)[0]
    ev.update({"reg_good": good2, "reg_inliers": inl2,
               "reg_inlier_ratio": round(inl2 / good2, 3) if good2 else 0.0,
               "reg_sane": bool(ok), "reg_pass": bool(ok and inl2 >= MIN_INLIERS)})
    tl = None
    if ok:
        proj = cv2.perspectiveTransform(pt2.reshape(-1, 1, 2), H2).reshape(-1, 2)
        err = np.hypot(*(proj - pr2).T)
        cov_cells, cov_hull = _coverage(pr2, ref_gray.shape)
        sm, tl = structure_metrics(ref_gray, ref_lines, ref_anchors, tgt, H2)
        ev.update({"reproj_median_px": round(float(np.median(err)), 2),
                   "reproj_p90_px": round(float(np.percentile(err, 90)), 2),
                   "coverage_cells": round(cov_cells, 3), "coverage_hull": round(cov_hull, 3), **sm})
    return ev, tl


def _overlay(ref_lines, tl, path):
    """Structure-only overlay: reference lines green, target lines magenta, agreement white."""
    o = np.zeros(ref_lines.shape + (3,), np.uint8)
    o[ref_lines > 0] = (0, 200, 0)
    if tl is not None:
        o[(tl > 0) & (ref_lines == 0)] = (200, 0, 200)
        o[(tl > 0) & (ref_lines > 0)] = (255, 255, 255)
    s = 900 / max(o.shape[:2])
    cv2.imwrite(str(path), cv2.resize(o, None, fx=s, fy=s, interpolation=cv2.INTER_AREA))


def load_reference(name, turns=0, path=None):
    """Clean references only - see guarded_read_reference."""
    g, _ = guarded_read_reference(path or (OUT / f"ref_{name}.png"))
    if turns:
        g = np.ascontiguousarray(np.rot90(g, turns))
    return g


def cmd_evaluate(args):
    """Evaluate a reference on TEST sessions only, plus rejection controls."""
    import glob
    from template_selection import TEMPLATE_REGISTRY, _load_reference, _resize_long_edge
    inv, metrics = load_inventory()
    sess = capture_sessions(inv, list(metrics))
    part = split_sessions(sess)
    ref_gray = load_reference(args.name, args.ref_turns, path=args.reference)
    ref_bgr = cv2.cvtColor(ref_gray, cv2.COLOR_GRAY2BGR)
    ref_lines = line_mask(ref_bgr)
    ref_anchors = anchors_from_lines(ref_lines)
    others = {t: _load_reference(t) for t in TEMPLATE_REGISTRY}
    others = {t: o for t, o in others.items() if o is not None}
    print(f"reference {ref_gray.shape[::-1]}, anchors {len(ref_anchors)}, existing refs {list(others)}")
    odir = OUT / f"overlays_{args.name}"
    odir.mkdir(exist_ok=True)
    results = {}
    test = sorted(k for k in metrics if part[k] == "test")
    if args.limit:
        test = test[:args.limit]
    for i, k in enumerate(test):
        img = load_bgr(inv[k]["path"], edge=2000)
        ev, tl = evaluate_one(img, ref_bgr, ref_gray, ref_lines, ref_anchors, others)
        ev["session"] = sess[k]
        results[k] = ev
        if i < args.overlays:
            _overlay(ref_lines, tl, odir / f"{k}.png")
    controls = {}
    for t, o in others.items():
        controls[f"existing_ref_{t}"] = best_turn(_resize_long_edge(o), ref_bgr)[3]
    syn = sorted(glob.glob(str(CV_DIR / "research_runs" / "datasets" / "synthetic_v1" / "pages" / "*.jpg")))
    for pth in syn[:4]:
        controls[f"synthetic_{Path(pth).stem}"] = best_turn(_resize_long_edge(cv2.imread(pth)), ref_bgr)[3]
    controls["blank_page"] = best_turn(np.full((2000, 1500, 3), 235, np.uint8), ref_bgr)[3]
    out = {"name": args.name, "ref_turns": args.ref_turns, "n_test": len(results),
           "results": results, "controls_classify_inliers": controls}
    (OUT / f"eval_{args.name}.json").write_text(json.dumps(out, indent=1))
    print("controls (classify inliers; must be < 150):", controls)


def lines_only_image(bgr_or_gray, thick=3):
    """Black long ruling lines on white - no text, no handwriting by construction."""
    bgr = bgr_or_gray if bgr_or_gray.ndim == 3 else cv2.cvtColor(bgr_or_gray, cv2.COLOR_GRAY2BGR)
    m = line_mask(bgr, thicken=thick)
    return cv2.cvtColor(np.where(m > 0, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def cmd_structmatch(args):
    """
    Privacy-safe variant: the reference is ONLY the long ruling lines of the
    consensus (line_mask of ref_<name>_binary.png); each test photo is reduced
    to its own long-line image and matched structure-to-structure with the
    same ORB / sanity / thresholds. Metrics as in `evaluate`.
    """
    inv, metrics = load_inventory()
    sess = capture_sessions(inv, list(metrics))
    part = split_sessions(sess)
    binref = load_reference(args.name, args.ref_turns, path=args.reference)
    ref_bgr = lines_only_image(binref)
    ref_gray = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2GRAY)
    ref_lines = line_mask(ref_bgr)
    ref_anchors = anchors_from_lines(ref_lines)
    results = {}
    test = sorted(k for k in metrics if part[k] == "test")[:args.limit or None]
    for k in test:
        photo = load_bgr(inv[k]["path"], edge=2000)
        img = lines_only_image(photo)
        ev, _ = evaluate_one(img, ref_bgr, ref_gray, ref_lines, ref_anchors, {})
        results[k] = ev
    ctrl = {}
    for pth in sorted((CV_DIR / "research_runs" / "datasets" / "synthetic_v1" / "pages").glob("*.jpg"))[:4]:
        ctrl[pth.stem] = best_turn(lines_only_image(cv2.imread(str(pth))), ref_bgr)[3]
    out = {"name": args.name, "variant": "lines_only", "results": results, "controls_classify_inliers": ctrl}
    (OUT / f"eval_{args.name}_linesonly.json").write_text(json.dumps(out, indent=1))
    print("controls:", ctrl)


def cmd_survey(args):
    inv, metrics = load_inventory()
    cl = layout_clusters(metrics)
    sess = capture_sessions(inv, list(metrics))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "clusters_private.json").write_text(json.dumps(
        {k: {"cluster": cl[k], "session": sess[k], "orientation": metrics[k]["pixel_orientation"]}
         for k in metrics}, indent=1))
    sizes = collections.Counter(cl.values())
    print("cluster sizes:", dict(sizes.most_common()))
    for c in ("A", "B", "C"):
        ks = [k for k in metrics if cl[k] == c]
        print(c, "orientation", dict(collections.Counter(metrics[k]["pixel_orientation"] for k in ks)),
              "sessions", len({sess[k] for k in ks}),
              "quad_found", sum(1 for k in ks if metrics[k].get("page_quad_found")),
              "hlines med", int(np.median([metrics[k].get("n_long_hlines", 0) for k in ks])),
              "vlines med", int(np.median([metrics[k].get("n_long_vlines", 0) for k in ks])))
    # montage of structure-only masks, n per cluster from distinct sessions
    rng = np.random.RandomState(args.seed)
    tiles = []
    for c in ("A", "B", "C"):
        ks = [k for k in metrics if cl[k] == c]
        rng.shuffle(ks)
        seen, pick = set(), []
        for k in ks:
            if sess[k] not in seen:
                seen.add(sess[k])
                pick.append(k)
            if len(pick) == args.n:
                break
        row = []
        for k in pick:
            m = line_mask(load_bgr(inv[k]["path"]))
            s = 360 / max(m.shape)
            m = cv2.resize(m, (round(m.shape[1] * s), round(m.shape[0] * s)), interpolation=cv2.INTER_AREA)
            tile = np.full((370, 370), 40, np.uint8)
            tile[5:5 + m.shape[0], 5:5 + m.shape[1]] = m
            cv2.putText(tile, f"{c} {k}", (8, 365), cv2.FONT_HERSHEY_SIMPLEX, 0.45, 160, 1)
            row.append(tile)
        tiles.append(np.hstack(row))
    cv2.imwrite(str(OUT / "survey_linemasks.png"), np.vstack(tiles))
    print("wrote", OUT / "survey_linemasks.png")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("survey")
    s.add_argument("--n", type=int, default=5)
    s.add_argument("--seed", type=int, default=7)
    a = sub.add_parser("affinity")
    a.add_argument("--n", type=int, default=6)
    a.add_argument("--seed", type=int, default=11)
    r = sub.add_parser("reconstruct")
    r.add_argument("--name", required=True)
    r.add_argument("--seed-key", required=True)
    r.add_argument("--seed-turns", type=int, default=0)
    r.add_argument("--min-inliers", type=int, default=150)
    r.add_argument("--max-members", type=int, default=14)
    r.add_argument("--min-members", type=int, default=6)
    r.add_argument("--support", type=float, default=0.7)
    r.add_argument("--min-area", type=int, default=12)
    r.add_argument("--privacy-config", default=None,
                   help="approved JSON (see check_privacy_config); without it the command refuses")
    e = sub.add_parser("evaluate")
    e.add_argument("--name", required=True)
    e.add_argument("--ref-turns", type=int, default=0)
    e.add_argument("--limit", type=int, default=0)
    e.add_argument("--overlays", type=int, default=8)
    e.add_argument("--reference", default=None, help="clean reference image with a provenance sidecar")
    m = sub.add_parser("structmatch")
    m.add_argument("--name", required=True)
    m.add_argument("--ref-turns", type=int, default=0)
    m.add_argument("--limit", type=int, default=0)
    m.add_argument("--reference", default=None, help="clean reference image with a provenance sidecar")
    args = ap.parse_args()
    {"survey": cmd_survey, "affinity": cmd_affinity, "reconstruct": cmd_reconstruct,
     "evaluate": cmd_evaluate, "structmatch": cmd_structmatch}[args.cmd](args)


if __name__ == "__main__":
    main()
