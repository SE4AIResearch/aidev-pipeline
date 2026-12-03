import argparse, csv, html, os, re
from collections import Counter
import pandas as pd

GROUPS = {
    "Internal Quality Attribute": """inheritance
abstraction
complexity
composition
coupling
encapsulation
design size
polymorphism
cohesion
dependency | dependencies
messaging
size""",
    "External Quality Attribute": """
compatibility | compatib
performance
readability | readab
stability
usability | usab
flexibility | flexib
extensibility | extensib
efficiency | effeciency
accuracy
accessibility | accessib
robustness
testability | testab
correctness
scalability | scalab
configurability | configurab
simplicity
reusability | reusab
reliability | reliab
modularity | modular
maintainability | maintainab
traceability | traceab
interoperability | interoperab
fault-tolerance | fault tolerance | fault-tolerant | fault tolerant
repeatability | repeatab
understandability | understandab
effectiveness | effectivesness
productivity
modifiability | modifiab
functionality
reproducibility | reproducib
adaptability | adaptab
manageability | manageab""",
    "Code Smell": """duplicate code | duplicated code | code duplication
redundancy
code repetition
dead code | unnesssary code | unnecessary code
data class
long method
switch statement
lazy class
too many parameters
primitive obsession
feature envy
blob class
blob operation
useless class
antipattern | anti-pattern | anti pattern
design flaw
code smell
temporary field
old comment
large class
long parameter list
data clumps
refused bequest
divergent change
shotgun surgery | shotgan surgery
speculative generality
message chain
inappropriate intimacy | inapproperiate intimacy
middle man | middleman | middle-man
incomplete library class
technical debt
complex class""",
}

ENTRIES = []
for g, block in GROUPS.items():
    for line in block.strip().splitlines():
        terms = [t.strip().lower() for t in line.split("|") if t.strip()]
        ENTRIES.append((g, terms[0], terms))
PAT0 = {(g, lab): re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in terms) + ")") for g, lab, terms in ENTRIES}
OPEN = set("compatib readab usab flexib extensib accessib testab scalab configurab reusab reliab maintainab traceab interoperab understandab modifiab reproducib repeatab adaptab manageab modular".split())
_rx = lambda t: re.escape(t) if t in OPEN else re.escape(t) + "(?:s|es)?(?![a-z0-9])"
PAT = {(g, lab): re.compile("(?<![a-z0-9])(?:" + "|".join(_rx(t) for t in terms) + ")") for g, lab, terms in ENTRIES}

ap = argparse.ArgumentParser()
ap.add_argument("--v3", default=os.environ.get("AIDEV_V3", "/home/vsanghra/aidev/v3/"))
ap.add_argument("--rq1", default=".", help="folder with rq1_analysed_prs.csv and rq1_filled_text.csv")
ap.add_argument("--out", default=".")
ap.add_argument('--all-prs', action='store_true', help='use all analysed PRs instead of only those with n_ref > 0 (sensitivity run)')
ap.add_argument('--keep-structure', action='store_true', help='also count headings and checklist lines (sensitivity run)')
A = ap.parse_args()
P = lambda name: os.path.join(A.out, name)
FIELDS = ["title", "description", "both"]
FNAME = {"title": "Title", "description": "Description", "both": "Title and Description"}


def empty(x):
    return not isinstance(x, str) or not x.strip()


ids = pd.read_csv(os.path.join(A.rq1, "rq1_analysed_prs.csv"))[["pr_id", "label", "agent", "repo", "pr_number"]]
_nr = pd.read_csv(os.path.join(A.rq1, 'rq1_analysed_prs.csv'), usecols=['pr_id', 'n_ref'])
ids = ids if A.all_prs else ids[ids.pr_id.isin(_nr[_nr.n_ref > 0].pr_id)]
_d = os.path.dirname(os.path.abspath(__file__)); _ex = next((p for p in (os.path.join(_d, 'excluded_326.csv'), os.path.join(A.rq1, 'excluded_326.csv'), os.path.join(_d, '..', 'RQ3', 'excluded_326.csv'), os.path.join(_d, '..', 'rq3', 'excluded_326.csv')) if os.path.exists(p)), None)
if not _ex: raise SystemExit('excluded_326.csv not found: put it next to rq2_run_all.py')
ids = ids[~ids.pr_id.isin(pd.read_csv(_ex).pr_id)]  # drop the 326 excluded Human PRs
ids["_key"] = ids["repo"].str.lower() + "#" + ids["pr_number"].astype(str)
_c = ids.groupby("_key").label.nunique()
assert (_c <= 1).all(), "same repo+PR number has conflicting labels: " + ", ".join(_c[_c > 1].index[:5])
print("rows:", len(ids), "| unique pr_id:", ids.pr_id.nunique(), "| unique repo+PR number:", ids["_key"].nunique(), "| duplicates dropped:", len(ids) - ids["_key"].nunique(), flush=True)
ids = ids.sort_values("pr_id").drop_duplicates("_key", keep="first").drop(columns="_key").reset_index(drop=True)
print("analysed PRs:", len(ids), ids.label.value_counts().to_dict(), flush=True)

cols = ["id", "title", "body"]
txt = pd.concat([pd.read_parquet(os.path.join(A.v3, "all_pull_request.parquet"), columns=cols),
                 pd.read_parquet(os.path.join(A.v3, "human_pull_request.parquet"), columns=cols)]).drop_duplicates("id")
df = ids.merge(txt, left_on="pr_id", right_on="id", how="left", indicator=True)
assert len(df) == len(ids) and (df["_merge"] == "both").all(), "some analysed PRs have no title/description row"
fill = os.path.join(A.rq1, "rq1_filled_text.csv")
if os.path.exists(fill):
    fl = pd.read_csv(fill, keep_default_na=False).set_index("pr_id")
    for i in df.index:
        pid = df.at[i, "pr_id"]
        if pid in fl.index:
            if empty(df.at[i, "title"]) and fl.at[pid, "gh_title"].strip(): df.at[i, "title"] = fl.at[pid, "gh_title"]
            if empty(df.at[i, "body"]) and fl.at[pid, "gh_body"].strip(): df.at[i, "body"] = fl.at[pid, "gh_body"]
print("still empty: titles", int(df.title.map(empty).sum()), "| descriptions", int(df.body.map(empty).sum()), "(matched on what exists)", flush=True)


def norm(s):
    return re.sub(r"\s+", " ", s.lower()) if isinstance(s, str) else ""


TIPS = re.compile("(?:<!-- start copilot coding agent tips -->|you can make copilot smarter).*", re.S)
BOILER = re.compile('\\bfix(?:es|ed)?\\s*:?\\s+(?:[\\w.-]+/[\\w.-]+)?#\\d+\\.?|this pull request contains changes made by a background agent\\.?')
SKIP = re.compile('^\\s*#{1,6}\\s|^\\s*(?:[-*+]\\s*)?(?:\\u2705|\\u2714\\ufe0f?|\\u2713|\\u2611\\ufe0f?|\\[[xX ]\\])')
STRUCT = lambda t: t if A.keep_structure or chr(10) not in t else chr(10).join(l for l in t.split(chr(10)) if not SKIP.match(l))
norm = lambda s: " ".join(BOILER.sub(" ", STRUCT(TIPS.sub("", s.lower()))).split()) if isinstance(s, str) else ""
def count(text):
    c = Counter()
    if text:
        for key, pat in PAT.items():
            n = len(pat.findall(text))
            if n: c[key] = n
    return c


rows, hits = [], []
print("entries:", {g: sum(1 for e in ENTRIES if e[0] == g) for g in GROUPS}, flush=True)
for i, r in enumerate(df.itertuples(index=False), 1):
    ct, cd = count(norm(r.title)), count(norm(r.body))
    cb = ct + cd
    row = {"pr_id": r.pr_id, "label": r.label, "agent": r.agent, "desc_empty": empty(r.body)}
    for g in GROUPS:
        for f, c in (("title", ct), ("description", cd), ("both", cb)):
            sel = {k[1]: n for k, n in c.items() if k[0] == g}
            tag = g.split()[0].lower() + "_" + f
            row[tag + "_distinct"] = len(sel)
            row[tag + "_keywords"] = "|".join(sorted(sel))
            for lab, n in sel.items():
                hits.append((r.pr_id, r.label, g, f, lab, n))
    rows.append(row)
    if i % 5000 == 0: print(i, "PRs searched", flush=True)
pm = pd.DataFrame(rows); pm.to_csv(P("rq2_pr_matches.csv"), index=False)
hits = pd.DataFrame(hits, columns=["pr_id", "label", "group", "field", "keyword", "count"])
hits.to_csv(P("rq2_keyword_hits.csv"), index=False)

size = pm.groupby("label").size()
n = {"Human": int(size.get("pure_human", 0)), "Agent": int(size.get("pure_agent", 0))}
hits["who"] = hits["label"].map({"pure_human": "Human", "pure_agent": "Agent"})
sm = []
for g in GROUPS:
    tag = g.split()[0].lower()
    for lab, who in (("pure_human", "Human"), ("pure_agent", "Agent")):
        gg = pm[pm.label == lab]
        for f in FIELDS:
            has = gg[f"{tag}_{f}_distinct"] > 0
            sm.append({"group": g, "who": who, "field": f, "PRs": len(gg), "PRs_with_match": int(has.sum()),
                       "pct_with_match": round(100 * has.mean(), 1), "avg_distinct_entries": round(gg[f"{tag}_{f}_distinct"].mean(), 2)})
_t = lambda g, f: g.split()[0].lower() + "_" + f + "_distinct"
sm.extend({"group": g, "who": who + " (non-empty description only)", "field": f, "PRs": len(gg), "PRs_with_match": int((gg[_t(g, f)] > 0).sum()), "pct_with_match": round(100 * (gg[_t(g, f)] > 0).mean(), 1), "avg_distinct_entries": round(gg[_t(g, f)].mean(), 2)} for g in GROUPS for lab, who in (("pure_human", "Human"), ("pure_agent", "Agent")) for gg in [pm[(pm.label == lab) & (~pm.desc_empty)]] for f in FIELDS)
sm = pd.DataFrame(sm); sm.to_csv(P("rq2_summary.csv"), index=False)
print("\n" + sm.to_string(index=False), flush=True)

cnt = hits.groupby(["group", "who", "field", "keyword"]).pr_id.nunique()
recs = []
for g, lab, terms in ENTRIES:
    rec = {"group": g, "keyword": lab, "terms": " | ".join(terms)}
    for who in ("Human", "Agent"):
        for f in FIELDS:
            v = int(cnt.get((g, who, f, lab), 0))
            rec[f"{who} {f}"] = v
            rec[f"{who} {f} %"] = round(100 * v / max(n[who], 1), 1)
    recs.append(rec)
pd.DataFrame(recs).to_csv(P("rq2_keyword_pr_counts.csv"), index=False)

COLS = 3


def ranked(who, g, f):
    items = [(lab, int(cnt.get((g, who, f, lab), 0))) for _, lab, _ in (e for e in ENTRIES if e[0] == g)]
    return sorted([x for x in items if x[1] > 0], key=lambda x: (-x[1], x[0]))


def rows_of(items):
    return [items[i:i + COLS] + [None] * (COLS - len(items[i:i + COLS])) for i in range(0, len(items), COLS)]


h = ['<!doctype html><meta charset="utf-8"><title>RQ2 quality attributes</title><style>',
     'body{font-family:Georgia,serif;margin:24px;color:#111}table{border-collapse:collapse;width:100%;font-size:13px}',
     'th{background:#000;color:#fff;padding:5px;font-size:15px}td{padding:2px 8px;white-space:nowrap}',
     'tr.grp td{text-align:center;font-weight:bold;font-size:14px;border-top:2px solid #000;border-bottom:1px solid #000;padding:6px 8px}',
     'tr.sec td{font-style:italic;font-weight:bold;padding:4px 8px}tr.r:nth-child(even) td{background:#eee}',
     'td.d{border-left:2px solid #888}span{color:#555}',
     '</style><table>',
     f'<tr><th colspan="{COLS}">Human PRs (n = {n["Human"]:,})</th><th colspan="{COLS}">Agent PRs (n = {n["Agent"]:,})</th></tr>']
flat = []
for g in GROUPS:
    h.append(f'<tr class="grp"><td colspan="{COLS}">{g}</td><td colspan="{COLS}" class="d">{g}</td></tr>')
    for f in FIELDS:
        h.append(f'<tr class="sec"><td colspan="{COLS}">{FNAME[f]}</td><td colspan="{COLS}" class="d">{FNAME[f]}</td></tr>')
        L, R = ranked("Human", g, f), ranked("Agent", g, f)
        lr = rows_of(L) or [["(No matching patterns)"] + [None] * (COLS - 1)]
        rr = rows_of(R) or [["(No matching patterns)"] + [None] * (COLS - 1)]
        for i in range(max(len(lr), len(rr))):
            a = lr[i] if i < len(lr) else [None] * COLS
            b = rr[i] if i < len(rr) else [None] * COLS
            cells = []
            for j, it in enumerate(a + b):
                if isinstance(it, tuple): s = f'{html.escape(it[0])} <span>({it[1]:,})</span>'
                else: s = html.escape(it) if it else ""
                cells.append(f'<td{" class=d" if j == COLS else ""}>{s}</td>')
            h.append('<tr class="r">' + "".join(cells) + "</tr>")
            fm = lambda x: f"{x[0]} ({x[1]})" if isinstance(x, tuple) else (x or "")
            flat.append([g, FNAME[f]] + [fm(x) for x in a + b])
h.append("</table><p>Each cell: quality attribute / code smell and the number of PRs whose text contains it. Ranked by PR count within group and field.</p>")
open(P("rq2_keyword_table.html"), "w", encoding="utf-8").write("\n".join(h))
with open(P("rq2_keyword_table.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["Group", "Field"] + [f"Human {i + 1}" for i in range(COLS)] + [f"Agent {i + 1}" for i in range(COLS)])
    w.writerows(flat)
for g in GROUPS:
    for f in FIELDS:
        for who in ("Human", "Agent"):
            print(f"{g[:8]:8s} {f:11s} {who:6s} top 5:", ", ".join(f"{k} {v:,}" for k, v in ranked(who, g, f)[:5]))
print("\nwritten to", os.path.abspath(A.out), ": rq2_pr_matches.csv, rq2_keyword_hits.csv, rq2_keyword_pr_counts.csv, rq2_summary.csv, rq2_keyword_table.html/.csv")
