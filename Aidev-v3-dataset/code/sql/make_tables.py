"""Writes the 12 tables (CSV) from the database. Usage: python3 make_tables.py <database> <output folder>
(python's built-in sqlite3 module, so the sqlite3 command-line tool is not needed)."""
import csv, glob, os, sqlite3, sys
db, out = sys.argv[1], sys.argv[2]
here = os.path.dirname(os.path.abspath(__file__))
con = sqlite3.connect(db)
os.makedirs(out, exist_ok=True)
for f in sorted(glob.glob(os.path.join(here, "table_*.sql"))):
    cur = con.execute(open(f, encoding="utf-8").read())
    with open(os.path.join(out, os.path.basename(f)[:-4] + ".csv"), "w", newline="", encoding="utf-8") as o:
        w = csv.writer(o); w.writerow([d[0] for d in cur.description]); w.writerows(cur.fetchall())
print("wrote", len(glob.glob(out + "/table_*.csv")), "tables to", out)
