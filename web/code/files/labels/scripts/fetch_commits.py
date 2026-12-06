"""Collect every PR-contributed commit from GitHub GraphQL (schema v2): full identities, OIDs, parents, full messages, full PR body.
Tokens are read from ~/.gh_tokens (one per line); a token is never printed. Resumable.
  python3 fetch_commits.py --input prs.csv.gz --out out_v2/ --token-index 0 --shard 0 --of 3 [--scope candidates] [--retry] [--limit 300]
Record status:  ok          every page read and unique OIDs == totalCount (complete)
                incomplete  pages read but OIDs != totalCount, or a later page failed (partial)
                not_found   GitHub answered NOT_FOUND (deleted / private)      [retried only with --retry]
                error       GraphQL error / null without a NOT_FOUND error      [always retried on the next run]
Nothing is truncated. A record keeps collected_at, headRefOid and baseRefOid as the snapshot the commits belong to.
--scope candidates: only PRs that can still matter under the definitions (opener is a mapped coding agent, or the dataset says Human).
"""
import argparse, csv, gzip, json, os, sys, time, urllib.request, urllib.error
from identity import Resolver, norm

csv.field_size_limit(10**9)
ACTOR = "name email user{login __typename}"
COMMIT_FULL = ("commit{oid message authoredDate committedDate author{%s} committer{%s} authors(first:10){nodes{%s}}}" % (ACTOR, ACTOR, ACTOR))
COMMIT_LIGHT = ("commit{oid message authoredDate committedDate author{%s} committer{%s}}" % (ACTOR, ACTOR))   # for non-candidate PRs: authors(first:10) costs 1 API point per PR, co-authors come from the full message trailers instead
COMMIT = COMMIT_FULL
def pr_fields(commit):
    return "author{login __typename} createdAt title body headRefName baseRefName headRefOid baseRefOid commits(first:100){totalCount pageInfo{hasNextPage endCursor} nodes{" + commit + "}}"


PR_FIELDS = pr_fields(COMMIT_FULL)


def log(*a): print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


class Gh:
    def __init__(self, token): self.token = token; self.last = {}

    def run(self, query, tries=8):
        body = json.dumps({"query": query}).encode()
        for t in range(tries):
            req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
                "Authorization": "bearer " + self.token, "Content-Type": "application/json", "User-Agent": "aidev-v3-fetch"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r: d = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 401: log("token rejected (401): stopping this worker"); sys.exit(2)
                wait = int(e.headers.get("Retry-After") or 0) or min(30 * (t + 1), 300)
                if e.code in (403, 429, 500, 502, 503, 504): log("http", e.code, "- waiting", wait, "s"); time.sleep(wait); continue
                raise
            except Exception as e:
                log("net error", type(e).__name__, "- retry"); time.sleep(10 * (t + 1)); continue
            rl = (d.get("data") or {}).get("rateLimit") or {}
            self.last = rl
            if query.startswith("query{rateLimit"): self.batch_cost = rl.get("cost")
            if rl and rl.get("remaining", 9999) < 100:
                wait = max(5, int(time.mktime(time.strptime(rl["resetAt"], "%Y-%m-%dT%H:%M:%SZ")) - time.mktime(time.gmtime())) + 5)
                log("rate limit low, sleeping", wait, "s"); time.sleep(wait)
            if d.get("data") is None: log("empty data:", str(d.get("errors"))[:200]); time.sleep(20); continue
            return d
        return None


def build(batch, commit=COMMIT_FULL):
    q = ["query{rateLimit{cost remaining resetAt}"]
    for i, r in enumerate(batch):
        q.append(f'p{i}:repository(owner:{json.dumps(r["owner"])},name:{json.dumps(r["repo"])}){{pullRequest(number:{int(r["number"])}){{{pr_fields(commit)}}}}}')
    q.append("}")
    return "".join(q)


def alias_errors(d):
    """alias -> set of GraphQL error types (NOT_FOUND, FORBIDDEN, ...). Per-alias errors may come next to data."""
    out = {}
    for e in d.get("errors") or []:
        p = (e.get("path") or [None])[0]
        out.setdefault(p, set()).add(e.get("type") or "OTHER")
    return out


def more(gh, row, cursor, rec, commit=COMMIT_FULL):
    while cursor:
        q = ("query{repository(owner:%s,name:%s){pullRequest(number:%d){commits(first:100,after:%s){pageInfo{hasNextPage endCursor} nodes{%s}}}}}"
             % (json.dumps(row["owner"]), json.dumps(row["repo"]), int(row["number"]), json.dumps(cursor), commit))
        d = gh.run(q)
        try: c = d["data"]["repository"]["pullRequest"]["commits"]
        except Exception: rec["status"] = "incomplete"; rec["note"] = "a later commit page failed"; return
        rec["commits"] += [n["commit"] for n in c["nodes"]]
        cursor = c["pageInfo"]["endCursor"] if c["pageInfo"]["hasNextPage"] else None


def pack(row, pr, errs):
    if pr is None:
        if "NOT_FOUND" in errs: return {"pr_id": row["pr_id"], "status": "not_found", "schema": 2}   # only an explicit NOT_FOUND error is "not found"
        return {"pr_id": row["pr_id"], "status": "error", "schema": 2, "note": "null result without NOT_FOUND: " + ",".join(sorted(errs)) if errs else "null result without any error"}
    cm = pr["commits"]
    return {"pr_id": row["pr_id"], "status": "ok", "schema": 2, "collected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "pr_author": (pr.get("author") or {}).get("login"), "pr_author_type": (pr.get("author") or {}).get("__typename"),
            "pr_created": pr.get("createdAt"), "title": pr.get("title"), "body": pr.get("body"), "branch": pr.get("headRefName"),
            "base_ref": pr.get("baseRefName"), "head_oid": pr.get("headRefOid"), "base_oid": pr.get("baseRefOid"), "total_commits": cm["totalCount"],
            "commits": [n["commit"] for n in cm["nodes"]]}, cm["pageInfo"]


def parent_pass(gh, row):
    """Parent counts of EVERY commit of the PR plus a final observation of head / base / commit count. -> dict or None if a request failed."""
    par, cursor, obs = {}, None, None
    while True:
        after = "" if cursor is None else ",after:" + json.dumps(cursor)
        q = ("query{repository(owner:%s,name:%s){pullRequest(number:%d){headRefOid baseRefOid commits(first:100%s){totalCount pageInfo{hasNextPage endCursor} nodes{commit{oid parents(first:3){totalCount}}}}}}}"
             % (json.dumps(row["owner"]), json.dumps(row["repo"]), int(row["number"]), after))
        d = gh.run(q)
        try: pr = d["data"]["repository"]["pullRequest"]; c = pr["commits"]
        except Exception: return None
        if obs is None: obs = (pr["headRefOid"], pr["baseRefOid"], c["totalCount"])
        elif obs != (pr["headRefOid"], pr["baseRefOid"], c["totalCount"]): return None          # the PR changed between pages
        for n in c["nodes"]: par[n["commit"]["oid"]] = n["commit"]["parents"]["totalCount"]
        if not c["pageInfo"]["hasNextPage"]: break
        cursor = c["pageInfo"]["endCursor"]
    return {"head_oid": obs[0], "base_oid": obs[1], "total_commits": obs[2], "parents": par}


def fill_parents(gh, row, rec):
    """Parent counts for all commits (not only 'Merge ...' messages: a merge is a commit with more than one parent). The final head/base/count observation must equal
    what the commit pages saw, otherwise the record is marked incomplete (the PR changed while it was being read)."""
    p = parent_pass(gh, row)
    if p is None: rec["status"] = "incomplete"; rec["note"] = "parent lookup failed or the PR changed during collection"; return
    oids = {c.get("oid") for c in rec["commits"]}
    if (p["head_oid"], p["base_oid"], p["total_commits"]) != (rec.get("head_oid"), rec.get("base_oid"), rec.get("total_commits")) or set(p["parents"]) != oids:
        rec["status"] = "incomplete"; rec["note"] = "PR changed during collection (head/base/count/commit set differ from the final observation)"; return
    for c in rec["commits"]: c["parents"] = {"totalCount": p["parents"][c["oid"]]}


def finish(rec):
    """Reconcile what was read with what GitHub says exists."""
    if rec.get("status") != "ok": return rec
    oids = {c.get("oid") for c in rec["commits"]}
    rec["n_unique_oids"] = len(oids)
    if len(oids) != rec["total_commits"]:
        rec["status"] = "incomplete"; rec["note"] = f"{len(oids)} unique OIDs read, GitHub reports {rec['total_commits']}"
    return rec


def candidate(row, rs):
    if (row.get("agent") or "").strip().lower() == "human": return True
    return norm(row.get("user")) in rs.agents      # ambiguous names (Copilot, ...) are kept; classify decides with the real account type


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--token-index", type=int, default=0); ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=25); ap.add_argument("--tokens", default=os.path.expanduser("~/.gh_tokens"))
    ap.add_argument("--scope", choices=["all", "candidates", "rest"], default="candidates", help="candidates = PRs that can be pure_agent/dataset_human (full query); rest = all other PRs (light query, cheap); all = both")
    ap.add_argument("--part", type=int, default=0); ap.add_argument("--parts", type=int, default=1); ap.add_argument("--suffix", default="")
    ap.add_argument("--retry", action="store_true", help="also retry PRs recorded as not_found")
    ap.add_argument("--overrides", help="identity_map.json with validated extra mappings")
    a = ap.parse_args()
    rs = Resolver(a.overrides)
    toks = [t.strip() for t in open(a.tokens) if t.strip()]
    gh = Gh(toks[a.token_index % len(toks)])
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, f"commits_v2_{a.shard}of{a.of}{a.suffix}.jsonl")
    final = {"ok", "not_found"} if not a.retry else {"ok"}
    done = set()
    import glob as _g
    for rp in sorted(_g.glob(os.path.join(a.out, f"commits_v2_{a.shard}of{a.of}*.jsonl"))):
        for l in open(rp):
            try:
                j = json.loads(l)
                if j.get("status") in final: done.add(str(j["pr_id"]))
            except Exception: pass
    if os.path.exists(path):
        with open(path, "rb") as fb:
            fb.seek(0, 2)
            if fb.tell():
                fb.seek(-1, 2)
                if fb.read(1) != b"\n":
                    with open(path, "a") as fa: fa.write("\n")
    rows, bad = [], []
    with gzip.open(a.input, "rt", encoding="utf-8", newline="") as f:
        for i, r in enumerate(csv.DictReader(f)):
            if i % a.of == a.shard and (i // a.of) % a.parts == a.part and str(r["pr_id"]) not in done and (a.scope == "all" or (candidate(r, rs) == (a.scope == "candidates"))):
                if not (r.get("owner") and r.get("repo") and str(r.get("number") or "").isdigit()):
                    bad.append(r); continue
                rows.append(r)
                if a.limit and len(rows) >= a.limit: break
    if bad:
        with open(path, "a", encoding="utf-8") as ob:
            for r in bad:
                if r.get("pr_id"): ob.write(json.dumps({"pr_id": r["pr_id"], "status": "not_found", "schema": 2, "note": "unparsable input row (missing owner/repo/number)"}) + "\n")
        log(f"skipped {len(bad)} unparsable input rows")
    qcommit = COMMIT_LIGHT if a.scope == "rest" else COMMIT_FULL
    log(f"shard {a.shard}/{a.of}: {len(rows)} PRs to fetch ({len(done)} already final)")
    t0, n = time.time(), 0
    with open(path, "a", encoding="utf-8") as out:
        pending = [rows[s:s + a.batch] for s in range(0, len(rows), a.batch)]
        pending.reverse(); it = 0
        while pending:
            batch = pending.pop()
            d = gh.run(build(batch, qcommit), tries=(8 if len(batch) == 1 else 3))
            if d is None and len(batch) > 1:
                h = (len(batch) + 1) // 2
                log('batch of', len(batch), 'failed, splitting')
                pending.append(batch[h:]); pending.append(batch[:h])
                continue
            if d is None:
                for r in batch: out.write(json.dumps({"pr_id": r["pr_id"], "status": "error", "schema": 2, "note": "request failed"}) + "\n")
                continue
            errs = alias_errors(d)
            for i, r in enumerate(batch):
                pr = ((d["data"].get(f"p{i}")) or {}).get("pullRequest")
                res = pack(r, pr, errs.get(f"p{i}", set()))
                if isinstance(res, tuple):
                    rec, pi = res
                    if pi["hasNextPage"]: more(gh, r, pi["endCursor"], rec, qcommit)
                    rec = finish(rec)
                    if rec.get("status") == "ok" and candidate(r, rs): fill_parents(gh, r, rec)      # parents for every commit of every candidate PR (Agent / Human cohorts)
                else:
                    rec = res
                out.write(json.dumps(rec) + "\n")
            out.flush(); n += len(batch); it += 1
            if it % 20 == 0:
                rate = n / max(time.time() - t0, 1) * 3600
                log(f"{n}/{len(rows)} done, ~{int(rate)} PRs/hour, ETA {(len(rows)-n)/max(rate,1):.1f} h | rate-limit left {gh.last.get('remaining')}, batch query cost {gh.batch_cost}")
    log("shard finished")


if __name__ == "__main__":
    main()
