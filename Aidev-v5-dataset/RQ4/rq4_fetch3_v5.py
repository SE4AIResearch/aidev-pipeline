#!/usr/bin/env python3
"""v5 version of rq4_fetch3.py (same GitHub GraphQL query and fields) for the v5 RQ4 PRs: Agent PRs, analysed, n_ref > 0, merge_status = merged.
Run from the Aidev-v5-dataset folder. Sharded, one token per shard, resumable."""
"""RQ4 pass 3: author of every issue comment, every inline review comment and every review, for the PRs fetched by rq4_fetch.py.
Tokens: ~/.gh_tokens (one per line, never printed). Sharded (one token per shard), resumable.
  python3 rq4_fetch3.py --out rq4_fetch3 --fetched rq4_fetch --token-index K --shard K --of N
Per PR it stores: the login and account type (User / Bot / Organization / Mannequin) of the author of all issue comments (all pages),
of all inline review comments (all threads, all pages) and of the first 100 reviews."""
import argparse, glob, json, os, sqlite3, sys, time, urllib.request, urllib.error

def log(*a): print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)

AU = "author{login __typename}"
PG = "pageInfo{hasNextPage endCursor}"
FIELDS = (f"comments(first:100){{totalCount {PG} nodes{{{AU}}}}} "
          f"reviews(first:100){{totalCount nodes{{{AU}}}}} "
          f"reviewThreads(first:100){{totalCount {PG} nodes{{id comments(first:100){{totalCount {PG} nodes{{{AU}}}}}}}}}")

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

def who(n): return [(n.get("author") or {}).get("login"), (n.get("author") or {}).get("__typename")]

def more_pr(gh, repo, num, field, cursor, inner):
    o, nm = repo.split("/", 1)
    q = (f'query{{repository(owner:{json.dumps(o)},name:{json.dumps(nm)}){{pullRequest(number:{int(num)}){{'
         f'{field}(first:100,after:{json.dumps(cursor)}){{{PG} nodes{{{inner}}}}}}}}}}}')
    d = gh.run(q)
    if d is None: return None
    return d["data"]["repository"]["pullRequest"][field]

def more_thread(gh, tid, cursor):
    q = (f'query{{node(id:{json.dumps(tid)}){{... on PullRequestReviewThread{{comments(first:100,after:{json.dumps(cursor)}){{{PG} nodes{{{AU}}}}}}}}}}}')
    d = gh.run(q)
    if d is None: return None
    return d["data"]["node"]["comments"]

def build(gh, repo, num, pr):
    ok = True
    cm = pr["comments"]; issue = [who(n) for n in cm["nodes"]]
    page = cm["pageInfo"]
    while page["hasNextPage"]:
        r = more_pr(gh, repo, num, "comments", page["endCursor"], AU)
        if r is None: ok = False; break
        issue += [who(n) for n in r["nodes"]]; page = r["pageInfo"]
    th = pr["reviewThreads"]; threads = list(th["nodes"]); page = th["pageInfo"]
    while page["hasNextPage"]:
        r = more_pr(gh, repo, num, "reviewThreads", page["endCursor"], f"id comments(first:100){{totalCount {PG} nodes{{{AU}}}}}")
        if r is None: ok = False; break
        threads += r["nodes"]; page = r["pageInfo"]
    inline = []
    for t in threads:
        c = t["comments"]; inline += [who(n) for n in c["nodes"]]; page = c["pageInfo"]
        while page["hasNextPage"]:
            r = more_thread(gh, t["id"], page["endCursor"])
            if r is None: ok = False; break
            inline += [who(n) for n in r["nodes"]]; page = r["pageInfo"]
    rv = pr["reviews"]
    return {"status": "ok" if ok else "error", "issue_comments": issue, "issue_total": cm["totalCount"],
            "inline_comments": inline, "threads_total": th["totalCount"],
            "reviews": [who(n) for n in rv["nodes"]], "reviews_total": rv["totalCount"]}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/refminer_v5.db")
    ap.add_argument("--fetched", default="RQ4/rq4_fetch", help="dir with rq4_*of*.jsonl from rq4_fetch.py (the PRs to fetch)")
    ap.add_argument("--out", default="RQ4/rq4_fetch3"); ap.add_argument("--tokens", default=os.path.expanduser("~/.gh_tokens"))
    ap.add_argument("--token-index", type=int, default=0); ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1); ap.add_argument("--batch", type=int, default=5); ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    toks = [t.strip() for t in open(a.tokens) if t.strip()]
    gh = Gh(toks[a.token_index % len(toks)])
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"rq4c_{a.shard}of{a.of}.jsonl")
    done = set()
    if os.path.exists(path):
        for l in open(path):
            try:
                j = json.loads(l)
                if j.get("status") == "ok": done.add(str(j["pr_id"]))
            except Exception: pass
        if os.path.getsize(path) and open(path, "rb").read()[-1:] != b"\n": open(path, "a").write("\n")
    ids = set()
    for f in glob.glob(f"{a.fetched}/rq4_*of*.jsonl"):
        for l in open(f):
            try: j = json.loads(l)
            except Exception: continue
            if j.get("status") == "ok": ids.add(str(j["pr_id"]))
    import glob as _g
    for _f in _g.glob(os.path.join(a.out, '*.jsonl')):   # PRs fetched by any earlier part are done too
        if os.path.abspath(_f) == os.path.abspath(path): continue
        for l in open(_f):
            try: j = json.loads(l)
            except Exception: continue
            if j.get('status') in ("ok",): done.add(str(j['pr_id']))
    con = sqlite3.connect(a.db)
    rows = [r for r in con.execute("select pr_id,repo,pr_number from pull_requests order by pr_id").fetchall() if str(r[0]) in ids]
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
                rec = build(gh, repo, num, pr); rec["pr_id"] = pid
                out.write(json.dumps(rec) + "\n")
            out.flush(); n += len(b)
            if (s // a.batch) % 20 == 0:
                log(f"{n}/{len(rows)} ~{int(n / max(time.time() - t0, 1) * 3600)} PRs/h, limit left {gh.left}")
    log("shard finished")
main()
