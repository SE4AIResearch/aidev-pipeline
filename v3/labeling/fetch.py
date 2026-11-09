import os, re, csv, json, time, threading, datetime, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
import pyarrow.parquet as pq
TOKEN = os.environ.get("GITHUB_TOKEN", "")
if not TOKEN: raise SystemExit("no token")
M = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)")
OUT = "stats/v3_fetch.jsonl"
cand = {int(r["pr_id"]) for r in csv.DictReader(open("stats/v3_labels_v2.csv")) if r["label_source"] == "commits" or r["label"] != "hybrid"}
urls = {}
for f in ("v3/all_pull_request.parquet", "v3/human_pull_request.parquet"):
    if "html_url" not in pq.ParquetFile(f).schema_arrow.names: continue
    t = pq.read_table(f, columns=["id", "html_url"]).to_pydict()
    for i, u in zip(t["id"], t["html_url"]):
        if i in cand:
            m = M.search(u or "")
            if m: urls[i] = m.groups()
done = set()
if os.path.exists(OUT):
    for line in open(OUT):
        try: done.add(json.loads(line)["pr_id"])
        except Exception: pass
lock = threading.Lock(); out = open(OUT, "a")
for i in cand - set(urls) - done:
    out.write(json.dumps(dict(pr_id=i, status="no_url")) + "\n")
todo = [(i,) + urls[i] for i in urls if i not in done]
print(f"candidates {len(cand):,} | already done {len(done):,} | to fetch {len(todo):,}", flush=True)
state = dict(n=0, t0=time.time())
def gql(q):
    for a in range(6):
        req = urllib.request.Request("https://api.github.com/graphql", data=json.dumps({"query": q}).encode(), headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "aidev-study"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429): time.sleep(int(e.headers.get("Retry-After", "60")) + 1); continue
            if e.code in (502, 503, 504): time.sleep(5 * (a + 1)); continue
            raise
        except Exception: time.sleep(5 * (a + 1))
    return None
def work(batch):
    parts = [f'p{k}: repository(owner:{json.dumps(o)}, name:{json.dumps(r)}) {{ pullRequest(number:{n}) {{ headRefName title body author {{ login __typename }} labels(first:10) {{ nodes {{ name }} }} commits(first:100) {{ totalCount nodes {{ commit {{ message author {{ name user {{ login }} }} }} }} }} }} }}' for k, (i, o, r, n) in enumerate(batch)]
    d = gql("query { rateLimit { remaining resetAt } " + " ".join(parts) + " }")
    if not d or not d.get("data"): print("batch failed, will retry on next run", flush=True); return
    rl = d["data"].get("rateLimit") or {}
    recs = []
    for k, (i, o, r, n) in enumerate(batch):
        node = d["data"].get(f"p{k}"); pr = node.get("pullRequest") if node else None
        if not pr: recs.append(dict(pr_id=i, status="null")); continue
        au = pr.get("author") or {}
        commits = [dict(login=((c["commit"].get("author") or {}).get("user") or {}).get("login") or (c["commit"].get("author") or {}).get("name") or "?", message=(c["commit"].get("message") or "")[:300]) for c in pr["commits"]["nodes"]]
        recs.append(dict(pr_id=i, status="ok", opener=au.get("login"), opener_type=au.get("__typename"), branch=pr.get("headRefName"), labels=[x["name"] for x in pr["labels"]["nodes"]], title=pr.get("title"), body=(pr.get("body") or "")[:2000], n_commits=pr["commits"]["totalCount"], commits=commits))
    with lock:
        for x in recs: out.write(json.dumps(x) + "\n")
        out.flush(); state["n"] += len(recs)
        if state["n"] % 1000 < len(recs):
            el = time.time() - state["t0"]
            print(f"{state['n']:,}/{len(todo):,}  {el/60:.0f} min  ETA {(len(todo)-state['n'])*el/max(state['n'],1)/3600:.1f} h", flush=True)
    if rl.get("remaining", 9999) < 200:
        wait = (datetime.datetime.fromisoformat(rl["resetAt"].replace("Z", "+00:00")) - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
        print(f"quota low, sleeping {wait:.0f}s", flush=True); time.sleep(max(wait, 1) + 5)
batches = [todo[b:b + 50] for b in range(0, len(todo), 50)]
with ThreadPoolExecutor(max_workers=2) as ex: list(ex.map(work, batches))
out.close()
print("finished", flush=True)
