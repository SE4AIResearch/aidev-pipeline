"""Parent counts for PRs that already have a schema-2 commit record (no need to re-read messages/authors). Writes parents_v2_<shard>of<N>.jsonl next to the commit records:
  {pr_id, status ok|error, head_oid, base_oid, total_commits, parents:{oid: parent_count}, collected_at}
classify.py attaches them only if head/base/count and the OID set match the record exactly (otherwise parents_source=drift and the PR is not RM-eligible).
  python3 fetch_parents.py --input prs.csv.gz --fetched out_v2 --ids selected_ids.txt --token-index 0 --shard 0 --of 3
--ids: optional file with one pr_id per line (e.g. the selected cohort); default = every candidate PR that has an ok record.  Resumable.
"""
import argparse, csv, glob, gzip, json, os, time
from fetch_commits import Gh, parent_pass, candidate, log
from identity import Resolver
csv.field_size_limit(10**9)
ap = argparse.ArgumentParser()
ap.add_argument("--input", required=True); ap.add_argument("--fetched", required=True); ap.add_argument("--ids")
ap.add_argument("--token-index", type=int, default=0); ap.add_argument("--shard", type=int, default=0); ap.add_argument("--of", type=int, default=1)
ap.add_argument("--tokens", default=os.path.expanduser("~/.gh_tokens")); ap.add_argument("--overrides")
a = ap.parse_args()
rs = Resolver(a.overrides)
toks = [t.strip() for t in open(a.tokens) if t.strip()]; gh = Gh(toks[a.token_index % len(toks)])
want = {l.strip() for l in open(a.ids)} if a.ids else None
have = set()   # ids only: the commit records are 1.5 GB and must not be held in memory
for f in glob.glob(a.fetched.rstrip("/") + "/commits_v2_*.jsonl"):
    for l in open(f, encoding="utf-8"):
        try: j = json.loads(l)
        except Exception: continue
        if j.get("status") == "ok": have.add(str(j["pr_id"]))
path = os.path.join(a.fetched, f"parents_v2_{a.shard}of{a.of}.jsonl"); done = set()
if os.path.exists(path):
    for l in open(path, encoding="utf-8"):
        try:
            j = json.loads(l)
            if j.get("status") == "ok": done.add(str(j["pr_id"]))
        except Exception: pass
rows = []
with gzip.open(a.input, "rt", encoding="utf-8", newline="") as f:
    for i, r in enumerate(csv.DictReader(f)):
        k = str(r["pr_id"])
        if i % a.of == a.shard and k in have and k not in done and (want is None or k in want) and (want is not None or candidate(r, rs)): rows.append(r)
log(f"shard {a.shard}/{a.of}: {len(rows)} PRs need parent counts")
with open(path, "a", encoding="utf-8") as out:
    for n, r in enumerate(rows, 1):
        p = parent_pass(gh, r)
        out.write(json.dumps(dict(pr_id=r["pr_id"], status="ok", collected_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **p) if p else dict(pr_id=r["pr_id"], status="error")) + "\n")
        if n % 500 == 0: out.flush(); log(f"{n}/{len(rows)}")
log("finished")
