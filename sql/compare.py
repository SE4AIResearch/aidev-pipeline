"""Compare output/table_NN_*.csv (from the SQL files) with the study tables in stats.json. Prints OK or the cells that differ."""
import csv, glob, json, sys

def num(x):
    if x is None: return None
    t = str(x).replace(",", "").replace("%", "").replace("−", "-").replace(" ", "").strip()
    if t in ("", "–", "-"): return None
    try: return float(t)
    except ValueError: return t

tables = json.load(open(sys.argv[1]))
tables = tables["tables"] if isinstance(tables, dict) else tables
bad = 0
for t in tables:
    files = glob.glob("output/table_%02d_*.csv" % t["n"])
    if not files:
        print("Table %2d: no output file" % t["n"]); bad += 1; continue
    got = list(csv.reader(open(files[0], encoding="utf-8")))[1:]
    want = [r for i, r in enumerate(t["rows"]) if i not in t.get("subs", [])]
    diffs = []
    if len(got) != len(want): diffs.append("rows: %d in SQL vs %d in study table" % (len(got), len(want)))
    for r, (g, w) in enumerate(zip(got, want)):
        for c in range(1, len(w)):
            a, b = num(g[c]) if c < len(g) else None, num(w[c])
            same = (a == b) if not (isinstance(a, float) and isinstance(b, float)) else abs(a - b) <= 0.051
            if not same: diffs.append("row '%s' col '%s': SQL %s vs study %s" % (w[0], t["cols"][c], g[c] if c < len(g) else "-", w[c]))
    print("Table %2d %-62s %s" % (t["n"], t["title"][:62], "OK" if not diffs else "DIFFERENT"))
    for d in diffs[:8]: print("          ", d)
    bad += bool(diffs)
print("\nAll 12 tables match the study numbers." if not bad else "\n%d table(s) differ - send this output to Claude." % bad)
