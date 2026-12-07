"""Builds stats.json for the v5 section of the website from the six v5 table CSVs (tables/output).
   python3 make_stats_v5.py tables/output stats.json"""
import csv, json, os, re, sys

TITLES = {
    1: "v5 Dataset split (classification)",
    5: "Agent PRs by language",
    6: "Agent PRs by number of commits",
    7: "Agent PRs: merged vs unmerged",
    9: "PRs selected for RefactoringMiner",
    11: "RefactoringMiner results: Agent PRs (top 10 refactoring types per language)",
}


def cell(v):
    if re.fullmatch(r"-?\d+", v or ""):
        return int(v)
    return v if v != "" else None


def main():
    src, out = sys.argv[1], sys.argv[2]
    tables = []
    for f in sorted(os.listdir(src)):
        m = re.match(r"table_(\d+)_.*\.csv$", f)
        if not m:
            continue
        n = int(m.group(1))
        with open(os.path.join(src, f), newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        body = [[cell(v) for v in r] for r in rows[1:]]
        bold = [i for i, r in enumerate(body) if str(r[0]).startswith("Total") or str(r[0]) == "All languages"]
        if n == 11:
            bold = []
        tables.append(dict(n=n, title=TITLES.get(n, f[:-4]), cols=rows[0], rows=body, bold=bold, subs=[], source=f))
    tables.sort(key=lambda t: t["n"])
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(dict(tables=tables, version="v5"), fh, indent=1)
    print("wrote", out, "with tables", [t["n"] for t in tables])


if __name__ == "__main__":
    main()
