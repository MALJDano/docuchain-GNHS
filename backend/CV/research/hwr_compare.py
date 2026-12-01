"""Phase 0 vs Phase 1C HWR breakdown. Prints counts only (synthetic values never printed)."""
import json, sys, statistics as st
PRINTED = {"school"}
REJECT = {"invalid", "suspicious", "corrected"}
def load(p):
    return [r for r in (json.loads(l) for l in open(p, encoding="utf-8") if l.strip())
            if r.get("kind") == "document" and "error" not in r]
def cat(doc, f):
    if not doc["alignment"]["ok"]: return "registration_failure"
    if f.get("validation_status") in REJECT and not f.get("value"): return "validation_rejection"
    if not f.get("value"): return "missing_extraction"
    return "correct" if f.get("exact_match") else "incorrect_recognition"
def report(name, docs, pages=None):
    if pages is not None: docs = [d for d in docs if d["page_id"] in pages]
    print(f"\n== {name}: pages {len(docs)}, registered {sum(d['alignment']['ok'] for d in docs)}")
    print(f"   time s {min(d['process_s'] for d in docs)}-{max(d['process_s'] for d in docs)} mean {round(st.mean(d['process_s'] for d in docs),1)};"
          f" peak RSS MB {min(d['peak_rss_mb'] for d in docs)}-{max(d['peak_rss_mb'] for d in docs)}")
    for grp, sel in (("handwritten", lambda k: k not in PRINTED), ("printed", lambda k: k in PRINTED)):
        cats, n, hasval, raw_ok, review, pub, pub_ok, cer = {}, 0, 0, 0, 0, 0, 0, []
        for d in docs:
            for k, f in d["fields"].items():
                if not sel(k): continue
                n += 1; c = cat(d, f); cats[c] = cats.get(c, 0) + 1
                if f.get("value"): hasval += 1; raw_ok += bool(f.get("exact_match"))
                if f.get("cer_evidence") is not None: cer.append(f["cer_evidence"])
                if f.get("needs_review"): review += 1
                elif f.get("value"): pub += 1; pub_ok += bool(f.get("exact_match"))
        print(f"   [{grp}] fields {n}; outcomes {cats}")
        print(f"     coverage (value produced) {hasval}/{n}; raw exact {raw_ok}/{n} (of produced {raw_ok}/{hasval});"
              f" mean CER {round(st.mean(cer),3) if cer else None} over {len(cer)}")
        print(f"     manual review {review}/{n}; accepted (published) {pub}, correct {pub_ok}")
a, b = load(sys.argv[1]), load(sys.argv[2])
report("Phase 0", a); report("Phase 1C", b)
common = {d["page_id"] for d in a if d["alignment"]["ok"]} & {d["page_id"] for d in b if d["alignment"]["ok"]}
print(f"\n-- paired, pages registered in both ({len(common)}): {sorted(common)}")
report("Phase 0 paired", a, common); report("Phase 1C paired", b, common)
bm = {d["page_id"]: d for d in b}
print("\n-- per-field raw exact / mean CER on paired pages, and general_average crop h x w")
for k in a[0]["fields"]:
    def s(docs):
        fs = [d["fields"][k] for d in docs if d["page_id"] in common]
        c = [f["cer_evidence"] for f in fs if f.get("cer_evidence") is not None]
        return f"{sum(bool(f.get('exact_match')) for f in fs)}/{len(fs)} CER {round(st.mean(c),3) if c else None}"
    print(f"   {k:16s} P0 {s(a):22s} P1C {s(b)}")
for pid in sorted(common):
    print("  ", pid, "legacy", a[[d['page_id'] for d in a].index(pid)]["crops"].get("general_average", {}).get("legacy_hw"),
          "dual", bm[pid]["crops"].get("general_average", {}).get("dual_hw"))
