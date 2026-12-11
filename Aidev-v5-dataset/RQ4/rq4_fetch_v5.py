#!/usr/bin/env python3
"""v5 version of rq4_fetch.py (same GitHub GraphQL query and fields) for the v5 RQ4 PRs: Agent PRs, analysed, n_ref > 0, merge_status = merged.
Run from the Aidev-v5-dataset folder. Sharded, one token per shard, resumable."""
"""RQ4 data fetch: review-effort fields for the merged Agent/Human PRs, via GitHub GraphQL.
Tokens: ~/.gh_tokens (one per line, never printed). Sharded (one token per shard), resumable.
  python3 rq4_fetch.py --db refminer_v3.db --out rq4_fetch --token-index K --shard K --of N
Per PR it stores: createdAt, mergedAt, author, mergedBy (login, type), body length, additions, deletions, changedFiles, commits.totalCount,
issue-comment count + first 50 comment (time, author), reviews (first 100: state, time, author),
inline review-thread comment counts (first 100 threads)."""
import argparse, json, os, sqlite3, sys, time, urllib.request, urllib.error

def log(*a): print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)

FIELDS = ("number createdAt mergedAt state author{login} mergedBy{login __typename} body additions deletions changedFiles commits{totalCount} "
          "comments(first:50){totalCount nodes{createdAt author{login}}} "
          "reviews(first:100){totalCount nodes{state submittedAt author{login}}} "
          "reviewThreads(first:100){totalCount nodes{comments{totalCount}}}")

class Gh:
    def __init__(self, tok): self.tok = tok; self.left = None
    def run(self, q, tries=8):
        body = json.dumps({"query": q}).encode()
        for t in range(tries):
            req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
                "Authorization": "bearer " + self.tok, "Content-Type": "application/json", "User-Agent": "aidev-rq4-v5"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r: d = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 401: log("token rejected (401): stopping"); sys.exit(2)
                w = int(e.headers.get("Retry-After") or 0) or min(30 * (t + 1), 300)
                if e.code in (403, 429, 502, 503, 504): log("http", e.code, "wait", w); time.sleep(w); continue
                raise
            except Exception as e:
                log("net error", type(e).__name__); time.sleep(10 * (t + 1)); continue
            rl = (d.get("data") or {}).get("rateLimit") or {}
            self.left = rl.get("remaining")
            if rl and rl.get("remaining", 9999) < 100:
                w = max(5, int(time.mktime(time.strptime(rl["resetAt"], "%Y-%m-%dT%H:%M:%SZ")) - time.mktime(time.gmtime())) + 5)
                log("rate limit low, sleeping", w); time.sleep(w)
            if d.get("data") is None: log("empty data", str(d.get("errors"))[:200]); time.sleep(20); continue
            return d
        return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/refminer_v5.db")
    ap.add_argument("--out", default="RQ4/rq4_fetch"); ap.add_argument("--tokens", default=os.path.expanduser("~/.gh_tokens"))
    ap.add_argument("--token-index", type=int, default=0); ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1); ap.add_argument("--batch", type=int, default=20); ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    toks = [t.strip() for t in open(a.tokens) if t.strip()]
    gh = Gh(toks[a.token_index % len(toks)])
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"rq4_{a.shard}of{a.of}.jsonl")
    done = set()
    if os.path.exists(path):
        for l in open(path):
            try:
                j = json.loads(l)
                if j.get("status") in ("ok", "not_found"): done.add(str(j["pr_id"]))
            except Exception: pass
        if os.path.getsize(path) and open(path, "rb").read()[-1:] != b"\n": open(path, "a").write("\n")
    import glob as _g
    for _f in _g.glob(os.path.join(a.out, '*.jsonl')):   # PRs fetched by any earlier part are done too
        if os.path.abspath(_f) == os.path.abspath(path): continue
        for l in open(_f):
            try: j = json.loads(l)
            except Exception: continue
            if j.get('status') in ("ok", "not_found"): done.add(str(j['pr_id']))
    con = sqlite3.connect(a.db)
    rows = con.execute("""select pr_id,repo,pr_number from pull_requests where selected=1 and analysed=1
      and status in('ok','partial') and label='pure_agent' and n_ref>0 and merge_status='merged'
      order by pr_id""").fetchall()
    rows = [r for i, r in enumerate(rows) if i % a.of == a.shard and str(r[0]) not in done]
    if a.limit: rows = rows[:a.limit]
    log(f"shard {a.shard}/{a.of}: {len(rows)} PRs to fetch ({len(done)} done)")
    t0 = time.time(); n = 0
    with open(path, "a") as out:
        for s in range(0, len(rows), a.batch):
            b = rows[s:s + a.batch]; q = ["query{rateLimit{cost remaining resetAt}"]
            for i, (pid, repo, num) in enumerate(b):
                o, nm = repo.split("/", 1)
                q.append(f'p{i}:repository(owner:{json.dumps(o)},name:{json.dumps(nm)}){{pullRequest(number:{int(num)}){{{FIELDS}}}}}')
            q.append("}")
            d = gh.run("".join(q))
            for i, (pid, repo, num) in enumerate(b):
                if d is None: out.write(json.dumps({"pr_id": pid, "status": "error"}) + "\n"); continue
                pr = (d["data"].get(f"p{i}") or {}).get("pullRequest")
                if pr is None:
                    nf = any(e.get("type") == "NOT_FOUND" and e.get("path", [None])[0] == f"p{i}" for e in (d.get("errors") or []))
                    out.write(json.dumps({"pr_id": pid, "status": "not_found" if nf else "error"}) + "\n"); continue
                rv = pr["reviews"]; th = pr["reviewThreads"]; cm = pr["comments"]
                rec = {"pr_id": pid, "status": "ok", "created_at": pr["createdAt"], "merged_at": pr["mergedAt"], "author": (pr["author"] or {}).get("login"), "body_len": len(pr["body"] or ""),
                       "merged_by": [(pr["mergedBy"] or {}).get("login"), (pr["mergedBy"] or {}).get("__typename")], "additions": pr["additions"], "deletions": pr["deletions"], "changed_files": pr["changedFiles"],
                       "commits": pr["commits"]["totalCount"], "issue_comments": cm["totalCount"],
                       "issue_comment_events": [[x["createdAt"], (x["author"] or {}).get("login")] for x in cm["nodes"]],
                       "reviews_total": rv["totalCount"],
                       "reviews": [[x["state"], x["submittedAt"], (x["author"] or {}).get("login")] for x in rv["nodes"]],
                       "threads_total": th["totalCount"], "thread_comments": sum(x["comments"]["totalCount"] for x in th["nodes"]),
                       "truncated": rv["totalCount"] > 100 or th["totalCount"] > 100 or cm["totalCount"] > 50}
                out.write(json.dumps(rec) + "\n")
            out.flush(); n += len(b)
            if (s // a.batch) % 20 == 0:
                log(f"{n}/{len(rows)} ~{int(n / max(time.time() - t0, 1) * 3600)} PRs/h, limit left {gh.left}")
    log("shard finished")
main()
