"""
Aggregate the dataset assessment (LOCAL ONLY). Prints counts only; never paths,
names or field values. Writes a PROVISIONAL partition proposal keyed by
anonymous id to research_runs/dataset_inventory/partition_proposal.json
(git-ignored).

    python -m research.dataset_summary
"""

import collections
import json
import random
from datetime import datetime
from pathlib import Path

import numpy as np

CV_DIR = Path(__file__).resolve().parents[1]
OUT = CV_DIR / "research_runs" / "dataset_inventory"

# Indicative, UNCALIBRATED flag thresholds [E] — reported with the distributions.
FLAGS = {
    "blur (laplacian_var < 150)": lambda m: m.get("laplacian_var", 1e9) < 150,
    "uneven illumination / shadow (bg p5/p95 < 0.60)": lambda m: m.get("illum_p5_over_p95", 1) < 0.60,
    "red ink present (red_ink_frac > 0.001)": lambda m: m.get("red_ink_frac", 0) > 0.001,
    "faded/low-contrast ink (ink_contrast < 45)": lambda m: m.get("ink_contrast", 999) < 45,
    "page fills/cut by frame (>=2 sides touching)": lambda m: m.get("page_sides_touching_frame", 0) >= 2,
    "much background visible (page_area_frac < 0.55)": lambda m: m.get("page_area_frac", 1) < 0.55,
    "strong perspective (quad corner dev > 8 deg)": lambda m: m.get("quad_max_corner_angle_dev_deg", 0) > 8,
    "no clean 4-corner boundary found": lambda m: not m.get("page_quad_found", False),
    "OSD says rotate 90/270": lambda m: m.get("osd_rotate_deg") in (90, 270),
    "OSD says rotate 180": lambda m: m.get("osd_rotate_deg") == 180,
    "page judged blank by assess_page_content": lambda m: m.get("page_content", {}).get("blank", False),
}


def ham(a, b):
    return bin(a ^ b).count("1")


class DSU:
    def __init__(self, items):
        self.p = {i: i for i in items}

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)

    def groups(self):
        g = collections.defaultdict(list)
        for i in self.p:
            g[self.find(i)].append(i)
        return list(g.values())


def q(vals):
    v = np.array([x for x in vals if x is not None], float)
    return {k: round(float(np.percentile(v, p)), 3) for k, p in (("p5", 5), ("p25", 25), ("median", 50), ("p75", 75), ("p95", 95))} if len(v) else None


def main():
    inv = json.loads((OUT / "inventory_private.json").read_text())
    by_sha = collections.defaultdict(list)
    for r in inv:
        by_sha[r["sha256"]].append(r)
    uid_of_sha = {sha: min(r["anon_id"] for r in rs) for sha, rs in by_sha.items()}
    # metrics may be keyed by any anon_id of an image (e.g. a --group run): re-key to the canonical one
    sha_of_anon = {r["anon_id"]: r["sha256"] for r in inv}
    M = {uid_of_sha[sha_of_anon[m["anon_id"]]]: m
         for m in (json.loads(l) for l in open(OUT / "metrics.jsonl", encoding="utf-8"))}
    ok = {k: m for k, m in M.items() if "error" not in m}
    meta = {}
    for sha, rs in by_sha.items():
        r0 = rs[0]
        meta[uid_of_sha[sha]] = {"groups": sorted({r["group"] for r in rs}), "dt": r0.get("dt"),
                                 "stem": [Path(r["path"]).stem for r in rs]}
    S = {"unique_images": len(by_sha), "files": len(inv), "measured": len(ok),
         "errors": collections.Counter(m["error"] for m in M.values() if "error" in m)}
    S["unique_by_location"] = dict(collections.Counter(tuple(v["groups"]) and "+".join(v["groups"]) for v in meta.values()))

    # quality distributions and flags (sf10 unique images)
    sf = {k: m for k, m in ok.items() if "sf10" in meta[k]["groups"]}
    S["sf10_unique_measured"] = len(sf)
    S["quality_distributions"] = {f: q([m.get(f) for m in sf.values()]) for f in (
        "laplacian_var", "illum_p5_over_p95", "ink_contrast", "red_ink_frac", "page_area_frac",
        "quad_max_corner_angle_dev_deg", "n_long_hlines", "n_long_vlines", "seconds")}
    S["quality_flags_sf10"] = {name: sum(1 for m in sf.values() if fn(m)) for name, fn in FLAGS.items()}
    S["pixel_orientation_sf10"] = dict(collections.Counter(m["pixel_orientation"] for m in sf.values()))
    S["osd_sf10"] = dict(collections.Counter(str(m.get("osd_rotate_deg", "error:" + m.get("osd_error", "?"))) for m in sf.values()))
    S["classifier_sf10"] = dict(collections.Counter(f'{m["classifier"]["status"]}:{m["classifier"]["template"]}' for m in sf.values()))
    S["classifier_max_inliers_sf10"] = q([max(m["classifier"]["evidence"].values() or [0]) for m in sf.values()])

    # reference images used by current templates (must stay out of test)
    ref_stems = {"IMG_0958", "IMG_0961", "IMG_0965", "IMG_0971", "IMG_0981", "IMG_0957"}
    gt = json.loads((CV_DIR / "ground_truth.json").read_text(encoding="utf-8"))
    gt_stems = {Path(k).stem for k in gt}
    ref_ids = {k for k, v in meta.items() if ref_stems & set(v["stem"])}
    gt_ids = {k for k, v in meta.items() if gt_stems & set(v["stem"])}
    S["template_reference_images_found"] = len(ref_ids)
    S["template_reference_self_classification"] = dict(collections.Counter(
        f'{ok[k]["classifier"]["status"]}' for k in ref_ids if k in ok))
    S["ground_truth_entries"] = len(gt)
    S["ground_truth_images_found"] = len(gt_ids)

    # near duplicates (dHash, incl. 180-degree)
    ids = sorted(ok)
    pairs = collections.Counter()
    dsu = DSU(ids)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            d = min(ham(ok[a]["dhash"], ok[b]["dhash"]), ham(ok[a]["dhash"], ok[b]["dhash_r180"]))
            for t in (4, 8, 12):
                if d <= t:
                    pairs[t] += 1
            if d <= 8:
                dsu.union(a, b)
    S["near_duplicate_pairs_by_hamming"] = {f"<= {t}": pairs[t] for t in (4, 8, 12)}
    nd_groups = [g for g in dsu.groups() if len(g) > 1]
    S["near_duplicate_groups_h8"] = {"groups": len(nd_groups), "images_in_groups": sum(map(len, nd_groups)),
                                     "sizes": dict(collections.Counter(map(len, nd_groups)))}

    # capture sequence (EXIF DateTime) - bursts suggest retakes / consecutive pages of one record
    times = sorted((datetime.strptime(meta[k]["dt"], "%Y:%m:%d %H:%M:%S"), k) for k in sf if meta[k]["dt"])
    gaps = [(b[0] - a[0]).total_seconds() for a, b in zip(times, times[1:])]
    S["capture_gap_seconds_sf10"] = q(gaps)
    for thr in (10, 20, 45):
        d2 = DSU([k for _, k in times])
        for (ta, a), (tb, b) in zip(times, times[1:]):
            if (tb - ta).total_seconds() <= thr:
                d2.union(a, b)
        sizes = collections.Counter(len(g) for g in d2.groups())
        S[f"capture_bursts_gap_le_{thr}s"] = {"groups": sum(sizes.values()), "sizes": dict(sorted(sizes.items()))}

    # layout clustering on table-line descriptor
    from scipy.cluster.hierarchy import fcluster, linkage
    X = np.array([ok[k]["layout_desc"] for k in sf], float)
    keys = list(sf)
    Z = linkage(X, "average", metric="euclidean")
    lay = {}
    for t in (2.0, 3.0, 4.0):
        lab = fcluster(Z, t, "distance")
        sizes = sorted(collections.Counter(lab).values(), reverse=True)
        lay[f"t={t}"] = {"clusters": len(sizes), "sizes_top10": sizes[:10], "singletons": sum(1 for s in sizes if s == 1)}
    S["layout_clusters_sf10"] = lay
    lab = fcluster(Z, 3.0, "distance")
    cl = dict(zip(keys, lab))
    S["layout_cluster_vs_orientation_t3"] = {str(c): dict(collections.Counter(sf[k]["pixel_orientation"] for k in keys if cl[k] == c))
                                             for c, _ in collections.Counter(lab).most_common(6)}

    # PROVISIONAL partition: group = near-dup group U capture burst (<=20 s); refs + GT -> train/dev
    d3 = DSU(keys)
    for g in nd_groups:
        g = [x for x in g if x in cl]
        for x in g[1:]:
            d3.union(g[0], x)
    for (ta, a), (tb, b) in zip(times, times[1:]):
        if (tb - ta).total_seconds() <= 20:
            d3.union(a, b)
    groups = d3.groups()
    rng = random.Random(1960)
    rng.shuffle(groups)
    groups.sort(key=lambda g: -len(g))
    n = len(keys)
    target = {"train_dev": 0.70 * n, "validation": 0.15 * n, "test": 0.15 * n}
    part, filled = {}, collections.Counter()
    for g in groups:
        if any(x in ref_ids or x in gt_ids for x in g):
            dest = "train_dev"
        else:
            dest = max(target, key=lambda p: (target[p] - filled[p]) / target[p])
        for x in g:
            part[x] = dest
        filled[dest] += len(g)
    S["provisional_partition"] = {"grouping": "near-dup (dHash<=8) U capture burst (<=20 s)",
                                  "groups": len(groups), "images": dict(filled),
                                  "groups_per_partition": dict(collections.Counter(part[g[0]] for g in groups)),
                                  "largest_group": max(map(len, groups))}
    (OUT / "partition_proposal.json").write_text(json.dumps({"status": "PROVISIONAL - not final", "partition": part}, indent=1))
    (OUT / "summary.json").write_text(json.dumps(S, indent=1, default=str))
    print(json.dumps(S, indent=1, default=str))


if __name__ == "__main__":
    main()
