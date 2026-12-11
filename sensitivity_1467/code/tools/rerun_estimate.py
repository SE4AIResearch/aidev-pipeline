"""Read-only: summarises RefactoringMiner run records (shard_*.jsonl) to estimate the cost of re-running partial / timeout / skipped PRs.
  python3 rerun_estimate.py <folder with shard_*.jsonl>"""
import glob, json, re, statistics as st, sys
last = {}
for f in sorted(glob.glob(sys.argv[1] + "/shard_*.jsonl")):
    for l in open(f):
        try: r = json.loads(l)
        except Exception: continue
        last[r["pr_id"]] = r
def q(v, p): v = sorted(v); return v[min(len(v) - 1, int(p * len(v)))] if v else 0
by = {}
for r in last.values(): by.setdefault(r["status"], []).append(r)
print("statuses:", {k: len(v) for k, v in sorted(by.items())})
ok = by.get("ok", [])
cs = [r["seconds"] / r["n_expected"] for r in ok if r.get("n_expected")]
print(f"ok PRs: {len(ok)} | sec/commit mean {st.mean(cs):.1f} median {st.median(cs):.1f} p90 {q(cs,.9):.1f} p99 {q(cs,.99):.1f} | sec/PR mean {st.mean(r['seconds'] for r in ok):.0f} p99 {q([r['seconds'] for r in ok],.99):.0f} max {max(r['seconds'] for r in ok):.0f}")
for s in ("partial", "timeout", "skipped", "error"):
    v = by.get(s, [])
    if not v: continue
    n = [r.get("n_expected", 0) for r in v]
    print(f"\n{s}: {len(v)} PRs | commits total {sum(n)} | per PR median {st.median(n):.0f} p90 {q(n,.9)} max {max(n)}")
    if s in ("partial", "timeout"):
        done = fail = 0
        for r in v:
            m = re.search(r"(\d+)/(\d+) commits", r.get("message", ""))
            if m: done += int(m.group(1)); fail += int(m.group(2)) - int(m.group(1))
        print(f"  commits already analysed {done} | commits still missing {fail}")
    if s == "partial":
        why = {}
        for r in v:
            for w in re.findall(r"\(([^)]{0,40})", r.get("message", "")): why[w[:25]] = why.get(w[:25], 0) + 1
        print("  failure reasons (top):", sorted(why.items(), key=lambda x: -x[1])[:6])
    if s == "timeout": print("  seconds spent before stop: median", st.median(r["seconds"] for r in v))
