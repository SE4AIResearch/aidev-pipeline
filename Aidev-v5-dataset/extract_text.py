#!/usr/bin/env python3
"""Run from the Aidev-v5-dataset folder (needs a few GB of memory). Writes data/v5_pr_text.parquet:
id, title, body of the analysed v5 PRs, read from all_pull_request.parquet in the AIDev v5 folder ($AIDEV_V5_RAW, default data/aidev_v5) in batches (low memory).
Prints how many titles/descriptions are empty in the RQ1 set."""
import os, sqlite3
import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
con = sqlite3.connect("data/refminer_v5.db")
rows = con.execute("select pr_id, n_ref from pull_requests where selected=1 and analysed=1 and status in ('ok','partial')").fetchall()
want = pa.array([r[0] for r in rows], type=pa.int64()); ref = {r[0]: r[1] for r in rows}
src = pq.ParquetFile(os.path.join(os.environ.get("AIDEV_V5_RAW", "data/aidev_v5"), "all_pull_request.parquet"))
out, seen, n = None, set(), 0
for b in src.iter_batches(columns=["id", "title", "body"], batch_size=20000):
    b = b.filter(pc.is_in(pc.cast(b.column("id"), pa.int64()), value_set=want))
    if not b.num_rows: continue
    t = pa.Table.from_batches([b])
    if out is None: out = pq.ParquetWriter("data/v5_pr_text.parquet", t.schema)
    out.write_table(t); n += t.num_rows
out.close()
t = pq.read_table("data/v5_pr_text.parquet")
ids, ti, bo = t.column("id").to_pylist(), t.column("title").to_pylist(), t.column("body").to_pylist()
empty = lambda x: x is None or not str(x).strip()
inset = {i: (empty(a), empty(c)) for i, a, c in zip(ids, ti, bo) if ref.get(i, 0) > 0}
rq1 = sum(1 for v in ref.values() if v > 0)
print(f"analysed {len(ref):,} | text rows {n:,} | RQ1 set (n_ref > 0) {rq1:,} | no text row {rq1 - len(inset):,} | "
      f"empty title {sum(a for a, _ in inset.values()):,} | empty description {sum(c for _, c in inset.values()):,}")
