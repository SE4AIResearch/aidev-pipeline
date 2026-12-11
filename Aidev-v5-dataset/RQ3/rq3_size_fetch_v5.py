#!/usr/bin/env python3
"""v5 version of rq3_size_fetch.py (same GitHub GraphQL query: additions, deletions, changedFiles, commits), for the v5 RQ3 PRs:
Agent PRs, analysed, n_ref > 0, in the seven RQ3 languages. Run from the Aidev-v5-dataset folder. Resumable: PRs already written are skipped."""
import argparse, json, os, sqlite3, sys, time, urllib.request, urllib.error

def log(*a): print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)

FIELDS = "number additions deletions changedFiles commits{totalCount}"

class Gh:
    def __init__(self, tok): self.tok = tok; self.left = None
    def run(self, q, tries=8):
        body = json.dumps({"query": q}).encode()
        for t in range(tries):
            req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
                "Authorization": "bearer " + self.tok, "Content-Type": "application/json", "User-Agent": "aidev-rq3size-v5"})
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
    ap.add_argument("--out", default="RQ3/rq3_size"); ap.add_argument("--skip", default=""); ap.add_argument("--tokens", default=os.path.expanduser("~/.gh_tokens"))
    ap.add_argument("--token-index", type=int, default=0); ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1); ap.add_argument("--batch", type=int, default=20); ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    toks = [t.strip() for t in open(a.tokens) if t.strip()]
    gh = Gh(toks[a.token_index % len(toks)])
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"rq3size_{a.shard}of{a.of}.jsonl")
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
      and status in('ok','partial') and label='pure_agent' and n_ref>0
      and language in('Java','Kotlin','Python','TypeScript','JavaScript','C','C++') order by pr_id""").fetchall()
    have = set()   # already fetched for RQ4 (status ok)
    if a.skip and os.path.isdir(a.skip):
        for fn in os.listdir(a.skip):
            if fn.endswith(".jsonl"):
                for l in open(os.path.join(a.skip, fn)):
                    try:
                        j = json.loads(l)
                        if j.get("status") == "ok": have.add(str(j["pr_id"]))
                    except Exception: pass
    log(f"{len(have)} PRs already have size from RQ4")
    rows = [r for r in rows if str(r[0]) not in have]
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
                rec = {"pr_id": pid, "status": "ok", "additions": pr["additions"], "deletions": pr["deletions"],
                       "changed_files": pr["changedFiles"], "commits": pr["commits"]["totalCount"]}
                out.write(json.dumps(rec) + "\n")
            out.flush(); n += len(b)
            if (s // a.batch) % 20 == 0:
                log(f"{n}/{len(rows)} ~{int(n / max(time.time() - t0, 1) * 3600)} PRs/h, limit left {gh.left}")
    log("shard finished")
main()
