"""Fetch the real commit list (author, committer, co-authors, dates, message) of every PR from GitHub GraphQL.
Tokens are read from ~/.gh_tokens (one per line); a token is never printed. Resumable: rerun to continue.
  python3 fetch_commits.py --input prs.csv.gz --out out/ --token-index 0 --shard 0 --of 3 [--limit 300]
"""
import argparse, csv, gzip, json, os, sys, time, urllib.request, urllib.error

COMMIT = ("commit{oid message authoredDate committedDate author{name email user{login}} "
          "committer{name email user{login}} authors(first:10){nodes{name email user{login}}}}")
PR_FIELDS = "author{login __typename} createdAt headRefName commits(first:100%s){totalCount pageInfo{hasNextPage endCursor} nodes{" + COMMIT + "}}"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


class Gh:
    def __init__(self, token):
        self.token = token
        self.last = {}

    def run(self, query, tries=8):
        body = json.dumps({"query": query}).encode()
        for t in range(tries):
            req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
                "Authorization": "bearer " + self.token, "Content-Type": "application/json", "User-Agent": "aidev-v3-fetch"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    d = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    log("token rejected (401): stopping this worker"); sys.exit(2)
                wait = int(e.headers.get("Retry-After") or 0) or min(30 * (t + 1), 300)
                if e.code in (403, 429, 502, 503, 504):
                    log("http", e.code, "- waiting", wait, "s"); time.sleep(wait); continue
                raise
            except Exception as e:
                log("net error", type(e).__name__, "- retry"); time.sleep(10 * (t + 1)); continue
            rl = (d.get("data") or {}).get("rateLimit") or {}
            self.last = rl
            if rl and rl.get("remaining", 9999) < 100:
                wait = max(5, int(time.mktime(time.strptime(rl["resetAt"], "%Y-%m-%dT%H:%M:%SZ")) - time.mktime(time.gmtime())) + 5)
                log("rate limit low, sleeping", wait, "s"); time.sleep(wait)
            if d.get("data") is None:
                log("empty data:", str(d.get("errors"))[:200]); time.sleep(20); continue
            return d
        return None


def build(batch):
    q = ["query{rateLimit{cost remaining resetAt}"]
    for i, r in enumerate(batch):
        q.append(f'p{i}:repository(owner:{json.dumps(r["owner"])},name:{json.dumps(r["repo"])})'
                 f'{{pullRequest(number:{int(r["number"])}){{{PR_FIELDS % ""}}}}}')
    q.append("}")
    return "".join(q)


def pack(row, pr):
    if pr is None:
        return {"pr_id": row["pr_id"], "status": "not_found"}
    cm = pr["commits"]
    for n in cm["nodes"]:
        m = n["commit"].get("message") or ""
        if len(m) > 2000: n["commit"]["message"] = m[:1000] + "\n...\n" + m[-1000:]
    out = {"pr_id": row["pr_id"], "status": "ok", "pr_author": (pr.get("author") or {}).get("login"),
           "pr_author_type": (pr.get("author") or {}).get("__typename"), "pr_created": pr.get("createdAt"),
           "branch": pr.get("headRefName"), "total_commits": cm["totalCount"], "commits": [n["commit"] for n in cm["nodes"]]}
    return out, cm["pageInfo"]


def more(gh, row, cursor, out):
    while cursor:
        q = ("query{repository(owner:%s,name:%s){pullRequest(number:%d){commits(first:100,after:%s){pageInfo{hasNextPage endCursor} nodes{%s}}}}}"
             % (json.dumps(row["owner"]), json.dumps(row["repo"]), int(row["number"]), json.dumps(cursor), COMMIT))
        d = gh.run(q)
        try:
            c = d["data"]["repository"]["pullRequest"]["commits"]
        except Exception:
            out["status"] = "partial"; return
        for n in c["nodes"]:
            m = n["commit"].get("message") or ""
            if len(m) > 2000: n["commit"]["message"] = m[:1000] + "\n...\n" + m[-1000:]
        out["commits"] += [n["commit"] for n in c["nodes"]]
        cursor = c["pageInfo"]["endCursor"] if c["pageInfo"]["hasNextPage"] else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--token-index", type=int, default=0); ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=25); ap.add_argument("--tokens", default=os.path.expanduser("~/.gh_tokens"))
    a = ap.parse_args()
    toks = [t.strip() for t in open(a.tokens) if t.strip()]
    gh = Gh(toks[a.token_index % len(toks)])
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"commits_{a.shard}of{a.of}.jsonl")
    done = set()
    if os.path.exists(path):
        for l in open(path):
            try:
                j = json.loads(l)
                if j.get("status") in ("ok", "not_found"): done.add(str(j["pr_id"]))
            except Exception: pass
        with open(path, "rb") as fb:
            fb.seek(0, 2)
            if fb.tell():
                fb.seek(-1, 2)
                if fb.read(1) != b"\n":
                    with open(path, "a") as fa: fa.write("\n")
    rows = []
    with gzip.open(a.input, "rt", encoding="utf-8", newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if i % a.of == a.shard and str(r["pr_id"]) not in done:
                rows.append(r)
                if a.limit and len(rows) >= a.limit: break
    log(f"shard {a.shard}/{a.of}: {len(rows)} PRs to fetch ({len(done)} already done)")
    t0, n = time.time(), 0
    with open(path, "a", encoding="utf-8") as out:
        for s in range(0, len(rows), a.batch):
            batch = rows[s:s + a.batch]
            d = gh.run(build(batch))
            if d is None:
                for r in batch: out.write(json.dumps({"pr_id": r["pr_id"], "status": "error"}) + "\n")
                continue
            data = d["data"]
            for i, r in enumerate(batch):
                repo = data.get(f"p{i}")
                pr = (repo or {}).get("pullRequest")
                res = pack(r, pr)
                if isinstance(res, tuple):
                    rec, pi = res
                    if pi["hasNextPage"]: more(gh, r, pi["endCursor"], rec)
                else:
                    rec = res
                out.write(json.dumps(rec) + "\n")
            out.flush(); n += len(batch)
            if (s // a.batch) % 20 == 0:
                rate = n / max(time.time() - t0, 1) * 3600
                log(f"{n}/{len(rows)} done, ~{int(rate)} PRs/hour, ETA {(len(rows)-n)/max(rate,1):.1f} h | rate-limit left {gh.last.get('remaining')}, query cost {gh.last.get('cost')}")
    log("shard finished")


if __name__ == "__main__":
    main()
