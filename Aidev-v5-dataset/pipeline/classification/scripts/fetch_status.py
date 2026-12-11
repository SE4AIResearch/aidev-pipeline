"""Re-check the CURRENT merge status of every v3 PR directly on GitHub (GraphQL), then join it to v3_classified.csv.
Tokens come from ~/.gh_tokens (one per line) and are never printed.
  worker : python3 fetch_status.py --input prs.csv.gz --out status_out --token-index K --shard K --of N
  check  : python3 fetch_status.py --input prs.csv.gz --out status_out --check
  join   : python3 fetch_status.py --input prs.csv.gz --out status_out --join v3_classified.csv --result v3_classified_merge.csv
"""
import argparse, collections, csv, glob, gzip, json, os, sys, time, urllib.request, urllib.error

csv.field_size_limit(10**9)
FIELDS = "state merged mergedAt closedAt"
NOW = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def log(*a): print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


def run(token, query, tries=8):
    body = json.dumps({"query": query}).encode()
    for t in range(tries):
        req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
            "Authorization": "bearer " + token, "Content-Type": "application/json", "User-Agent": "aidev-v3-status"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r: d = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 401: log("token rejected (401): stopping this worker"); sys.exit(2)
            wait = int(e.headers.get("Retry-After") or 0) or min(30 * (t + 1), 300)
            if e.code in (403, 429, 502, 503, 504): log("http", e.code, "- waiting", wait, "s"); time.sleep(wait); continue
            raise
        except Exception as e:
            log("net error", type(e).__name__); time.sleep(10 * (t + 1)); continue
        rl = (d.get("data") or {}).get("rateLimit") or {}
        if rl and rl.get("remaining", 9999) < 100:
            wait = max(5, int(time.mktime(time.strptime(rl["resetAt"], "%Y-%m-%dT%H:%M:%SZ")) - time.mktime(time.gmtime())) + 5)
            log("rate limit low, sleeping", wait, "s"); time.sleep(wait)
        if d.get("data") is None: log("empty data:", str(d.get("errors"))[:200]); time.sleep(20); continue
        d["_rl"] = rl
        return d
    return None


def build(batch):
    q = ["query{rateLimit{cost remaining resetAt}"]
    for i, r in enumerate(batch):
        q.append(f'p{i}:repository(owner:{json.dumps(r["owner"])},name:{json.dumps(r["repo"])}){{pullRequest(number:{int(r["number"])}){{{FIELDS}}}}}')
    q.append("}")
    return "".join(q)


def rows_of(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f): yield r


def load_status(folder):
    st = {}
    for f in sorted(glob.glob(folder.rstrip("/") + "/status_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            try: j = json.loads(line)
            except Exception: continue
            k = str(j["pr_id"])
            if k not in st or j.get("status") in ("ok", "not_found"): st[k] = j
    return st


def aidev_label(r):
    return "merged" if str(r.get("merged_at") or "").startswith("20") else "unmerged"


def worker(a):
    toks = [t.strip() for t in open(os.path.expanduser(a.tokens)) if t.strip()]
    token = toks[a.token_index % len(toks)]
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"status_{a.shard}of{a.of}.jsonl")
    done = set()
    if os.path.exists(path):
        for l in open(path):
            try:
                j = json.loads(l)
                if j.get("status") in ("ok", "not_found") and not a.refresh: done.add(str(j["pr_id"]))
            except Exception: pass
        with open(path, "rb") as fb:
            fb.seek(0, 2)
            if fb.tell():
                fb.seek(-1, 2)
                if fb.read(1) != b"\n":
                    with open(path, "a") as fa: fa.write("\n")
    rows = [r for i, r in enumerate(rows_of(a.input)) if i % a.of == a.shard and str(r["pr_id"]) not in done]
    if a.limit: rows = rows[:a.limit]
    log(f"shard {a.shard}/{a.of}: {len(rows)} PRs to check ({len(done)} done)")
    t0, n = time.time(), 0
    with open(path, "a", encoding="utf-8") as out:
        for s in range(0, len(rows), a.batch):
            batch = rows[s:s + a.batch]
            d = run(token, build(batch))
            if d is None:
                for r in batch: out.write(json.dumps({"pr_id": r["pr_id"], "status": "error"}) + "\n")
                continue
            errs = {}
            for e in d.get("errors") or []: errs.setdefault((e.get("path") or [None])[0], set()).add(e.get("type") or "OTHER")
            for i, r in enumerate(batch):
                pr = ((d["data"].get(f"p{i}")) or {}).get("pullRequest")
                e_ = errs.get(f"p{i}", set())
                if pr: rec = {"pr_id": r["pr_id"], "status": "ok", "state": pr["state"], "merged": pr["merged"], "mergedAt": pr["mergedAt"], "closedAt": pr["closedAt"], "checked_at": NOW()}
                elif "NOT_FOUND" in e_: rec = {"pr_id": r["pr_id"], "status": "not_found", "checked_at": NOW()}          # only an explicit NOT_FOUND counts as not found
                else: rec = {"pr_id": r["pr_id"], "status": "error", "note": ",".join(sorted(e_)) or "null result without any error", "checked_at": NOW()}   # retried on the next run
                out.write(json.dumps(rec) + "\n")
            out.flush(); n += len(batch)
            if (s // a.batch) % 20 == 0:
                rate = n / max(time.time() - t0, 1) * 3600
                log(f"{n}/{len(rows)} done, ~{int(rate)} PRs/hour, ETA {(len(rows)-n)/max(rate,1):.1f} h | rate-limit left {d['_rl'].get('remaining')}, cost {d['_rl'].get('cost')}")
    log("shard finished")


def check(a):
    st = load_status(a.out); total = missing = 0
    for r in rows_of(a.input):
        total += 1
        if st.get(str(r["pr_id"]), {}).get("status") not in ("ok", "not_found"): missing += 1
    print(f"{total - missing}/{total} PRs checked, {missing} missing")
    sys.exit(0 if missing == 0 else 1)


def join(a):
    st = load_status(a.out)
    ad = {str(r["pr_id"]): aidev_label(r) for r in rows_of(a.input)}
    cnt = collections.Counter(); chg = collections.Counter()
    with open(a.join, encoding="utf-8", newline="") as f, open(a.result, "w", encoding="utf-8", newline="") as o:
        rd = csv.DictReader(f); w = csv.writer(o)
        w.writerow(rd.fieldnames + ["merge_status", "merge_source", "github_state", "aidev_merge_status", "status_changed", "status_checked_at"])
        for r in rd:
            k = str(r["pr_id"]); s = st.get(k, {}); old = ad.get(k, "unmerged")
            if s.get("status") == "ok":
                new = "merged" if s["merged"] else "unmerged"; src = "github"; gs = s["state"]; ch = int(new != old)
            else:
                new = old; src = "aidev (not re-checked on GitHub)"; gs = ""; ch = ""
            cnt[(src.split(" ")[0], new)] += 1
            if ch != "": chg[(old, new)] += 1
            w.writerow([r[c] for c in rd.fieldnames] + [new, src, gs, old, ch, s.get("checked_at", "") if s.get("status") == "ok" else ""])
    print("merge status (current):")
    for (src, new), n in sorted(cnt.items()): print(f"  {src:8s} {new:9s} {n:8d}")
    print("AIDev -> GitHub (re-checked PRs only):")
    for (old, new), n in sorted(chg.items()): print(f"  {old:9s} -> {new:9s} {n:8d}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True); ap.add_argument("--out", default="status_out")
    ap.add_argument("--token-index", type=int, default=0); ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=50); ap.add_argument("--tokens", default="~/.gh_tokens")
    ap.add_argument("--refresh", action="store_true", help="re-read every PR even if a cached status exists (otherwise cached ok/not_found rows are reused)")
    ap.add_argument("--check", action="store_true"); ap.add_argument("--join"); ap.add_argument("--result", default="v3_classified_merge.csv")
    a = ap.parse_args()
    check(a) if a.check else join(a) if a.join else worker(a)


if __name__ == "__main__":
    main()
