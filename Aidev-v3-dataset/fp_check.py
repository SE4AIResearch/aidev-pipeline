import os, re, sqlite3
import pandas as pd
import pyarrow.parquet as pq
v3 = os.path.expanduser("~/aidev/v3")
con = sqlite3.connect("pipeline/data/refminer_v3.db")
CLEAN = "human-associated opener, complete commit evidence, no detectable AI-production evidence"
W = "selected=1 and analysed=1 and status in ('ok','partial') and n_ref>0"
q = lambda s, p=(): [r[0] for r in con.execute(s, p)]
groups = {"Agent": q(f"select pr_id from pull_requests where {W} and label='pure_agent'"),
          "Human 1,467": q(f"select pr_id from pull_requests where {W} and label='pure_human'"),
          "Human 1,141": q(f"select pr_id from pull_requests where {W} and label='pure_human' and reason=?", (CLEAN,))}
allids = set().union(*map(set, groups.values()))
a = pq.read_table(os.path.join(v3, "all_pull_request.parquet"), columns=["id", "title", "body"], filters=[("id", "in", list(allids))]).to_pandas()
h = pq.read_table(os.path.join(v3, "human_pull_request.parquet"), columns=["id", "title", "body"]).to_pandas()
t = pd.concat([a, h]).drop_duplicates("id").set_index("id").fillna("")
TIPS = re.compile("(?:<!-- start copilot coding agent tips -->|you can make copilot smarter).*", re.S)
SKIP = re.compile('^\\s*#{1,6}\\s|^\\s*(?:[-*+]\\s*)?(?:\\u2705|\\u2714\\ufe0f?|\\u2713|\\u2611\\ufe0f?|\\[[xX ]\\])')
UNCH = re.compile(r'^\s*(?:[-*+]\s*)?\[ \]')
BOX = re.compile(r'\[ \]|\u2610')
KW = re.compile(r'(?<![a-z0-9])refactor')
for name, ids in groups.items():
    found = only_unchecked = inline = inline_only = 0
    for i in ids:
        if i not in t.index: continue
        found += 1
        lines = TIPS.sub("", (t.at[i, "title"] + "\n" + t.at[i, "body"]).lower()).split("\n")
        raw = any(KW.search(l) for l in lines)
        kept = [l for l in lines if not SKIP.match(l)]
        L = [l for l in kept if KW.search(l)]
        if raw and not L and any(UNCH.match(l) and KW.search(l) for l in lines): only_unchecked += 1
        if any(BOX.search(l) for l in L): inline += 1
        if L and all(BOX.search(l) for l in L): inline_only += 1
    print(f"{name}: PRs {len(ids)} | text found {found} | match only through an unchecked line start (removed by the filter) {only_unchecked} | unchecked box still in a matching line {inline} | match only through it {inline_only}")
