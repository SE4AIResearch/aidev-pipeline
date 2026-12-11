"""Writes the v5 tables (CSV) from the v5 database: 5, 6, 7, 9, 11 (same queries as v3; the Human tables 2, 3, 4, 10
do not apply, and 8 and 12 equal 5 and 11 without a Human group). Table 1 (the whole AIDev v5 split) is not in the database,
which holds only the Agent PRs: it comes from table_01_dataset_split.py, run on the raw AIDev v5 files. Usage, from the Aidev-v5-dataset folder:
  python3 tables/make_tables_v5.py data/refminer_v5.db tables/output"""
import csv, glob, os, sqlite3, sys
db, out = sys.argv[1], sys.argv[2]
here = os.path.dirname(os.path.abspath(__file__))
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
os.makedirs(out, exist_ok=True)
for f in sorted(glob.glob(os.path.join(here, "table_*.sql"))):
    cur = con.execute(open(f, encoding="utf-8").read())
    rows = cur.fetchall()
    with open(os.path.join(out, os.path.basename(f)[:-4] + ".csv"), "w", newline="", encoding="utf-8") as o:
        w = csv.writer(o); w.writerow([d[0] for d in cur.description]); w.writerows(rows)
    print(f"\n== {os.path.basename(f)[:-4]}"); print(" | ".join(d[0] for d in cur.description))
    for r in rows[:40]: print(" | ".join("" if v is None else str(v) for v in r))
print("\nwrote", len(glob.glob(os.path.join(out, "table_*.csv"))), "tables to", out)
