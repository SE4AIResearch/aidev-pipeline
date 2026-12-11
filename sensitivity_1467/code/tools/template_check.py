"""Counts how many PR descriptions use the 'Type of Change' checkbox template (the onlook template) and,
among them, how many have 'Refactor' checked vs unchecked.

  python3 tools/template_check.py --prs prs.csv.gz --labels v3_classified_merge.csv --out template_out

Template, strict : heading 'Type of Change' AND the six options Bug fix / New feature / Documentation update / Release / Refactor / Other, each as a checkbox.
Template, loose  : heading 'Type of Change' AND a checkbox option that starts with 'Refactor' (wording may differ).
Checked = '- [x]' or '- [X]' ; unchecked = '- [ ]'. Reads the file in chunks (safe for the whole dataset)."""
import argparse, re, sys
from collections import Counter
import pandas as pd

HEAD = re.compile(r"type\s+of\s+change", re.I)
BOX = re.compile(r"^[ \t>]*[-*+][ \t]*\[([ xX])\][ \t]*(.+?)[ \t]*$", re.M)
SIX = ["bug fix", "new feature", "documentation update", "release", "refactor", "other"]


def scan(body):
    """-> (strict, loose, refactor_state) ; refactor_state in checked / unchecked / none"""
    if not body or not HEAD.search(body):
        return False, False, "none"
    items = [(m.group(1).lower() == "x", m.group(2).strip().lower()) for m in BOX.finditer(body)]
    if not items:
        return False, False, "none"
    ref = [c for c, t in items if t.startswith("refactor")]
    state = "none" if not ref else ("checked" if any(ref) else "unchecked")
    names = {SIX[i] for i in range(len(SIX)) for _, t in items if t.startswith(SIX[i])}
    return len(names) == len(SIX), bool(ref), state


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prs", required=True)
    ap.add_argument("--labels", default="")
    ap.add_argument("--out", default="template_out")
    ap.add_argument("--chunk", type=int, default=50000)
    a = ap.parse_args()
    import os
    os.makedirs(a.out, exist_ok=True)
    cat = {}
    if a.labels:
        lab = pd.read_csv(a.labels, usecols=["pr_id", "category"], dtype=str)
        cat = dict(zip(lab.pr_id, lab.category))
    total = 0
    cnt = Counter()
    rows = []
    for ch in pd.read_csv(a.prs, usecols=["pr_id", "owner", "repo", "number", "html_url", "body"], dtype=str, chunksize=a.chunk):
        for pid, own, rep, num, url, body in zip(ch.pr_id, ch.owner, ch.repo, ch.number, ch.html_url, ch["body"].fillna("")):
            total += 1
            strict, loose, st = scan(body)
            c = cat.get(pid, "n/a")
            cnt[("all", "all")] += 1
            if loose:
                cnt[("loose", c)] += 1; cnt[("loose", "ALL")] += 1
                cnt[("loose_" + st, c)] += 1; cnt[("loose_" + st, "ALL")] += 1
            if strict:
                cnt[("strict", c)] += 1; cnt[("strict", "ALL")] += 1
                cnt[("strict_" + st, c)] += 1; cnt[("strict_" + st, "ALL")] += 1
            if loose or strict:
                rows.append((pid, f"{own}/{rep}", num, url, c, "strict" if strict else "loose", st))
    df = pd.DataFrame(rows, columns=["pr_id", "repo", "number", "html_url", "category", "template", "refactor"])
    df.to_csv(f"{a.out}/template_prs.csv", index=False)
    cats = ["agent", "human", "hybrid", "unclassified", "n/a", "ALL"]
    out = [f"PRs scanned: {total:,}", ""]
    for kind, desc in (("strict", "STRICT template (all six options)"), ("loose", "LOOSE template (Type of Change + a Refactor checkbox)")):
        out.append(desc)
        out.append(f"{'group':14}{'with template':>15}{'Refactor checked':>18}{'Refactor unchecked':>20}{'% checked':>11}")
        for c in cats:
            n = cnt[(kind, c)]
            if n == 0 and c != "ALL":
                continue
            k, u = cnt[(f"{kind}_checked", c)], cnt[(f"{kind}_unchecked", c)]
            out.append(f"{c:14}{n:>15,}{k:>18,}{u:>20,}{(100*k/n if n else 0):>10.1f}%")
        out.append("")
    if len(df):
        top = df.groupby("repo").size().sort_values(ascending=False).head(15)
        out.append("Top repositories using the template:")
        out += [f"  {r:50}{n:>8,}" for r, n in top.items()]
    txt = "\n".join(out)
    open(f"{a.out}/template_summary.txt", "w").write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    main()
