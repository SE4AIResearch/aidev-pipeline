#!/usr/bin/env python3
"""RQ1 - refactoring documentation of AI coding agents vs humans: keyword search over PR title and description, in one script.

Population: PRs analysed by RefactoringMiner (status ok/partial) that are Agent (pure_agent) or Human (pure_human).
Steps
  1. List the analysed PRs (from rq1_analysed_prs.csv, or from the v3 database if that file does not exist yet) and check
     that each PR appears once (pr_id and repo+PR number); duplicates are written to rq1_duplicate_prs.csv.
  2. Take title and description (body) from the AIDev v3 parquet files (all_pull_request = agents, human_pull_request = humans).
     A title/description that is empty in the dataset is looked up once on GitHub (cached in rq1_filled_text.csv);
     what is still empty afterwards stays empty (a PR with no description is matched on its title only).
  3. Search the 546 unique SAR keywords (embedded below) in the title, the description, and title+description.
     Case-insensitive; an entry matches where it starts at the beginning of a word and may continue ('renam' -> renamed),
     phrases match as written. A PR counts once per keyword and field in the PR counts; total matches count every occurrence.
  4. Write the results and the keyword table (Human PRs | Agent PRs; Title / Description / Title and Description).

Run (from ~/aidev-v6):   python3 rq1_run_all.py
Options: --db pipeline/data/refminer_v3.db   --v3 /home/vsanghra/aidev/v3/   --out .   --no-github   --token-index 0   --top 25 60 60
Outputs (in --out):
  rq1_analysed_prs.csv     the PR list         rq1_filled_text.csv   GitHub look-up of empty fields (cache)
  rq1_pr_matches.csv       one row per PR: distinct keywords, total matches and keyword list for title / description / both,
                           and where each text came from (dataset | github | empty)
  rq1_keyword_hits.csv     PR x field x keyword x count         rq1_summary.csv   share of PRs with a match, averages
  rq1_keyword_pr_counts.csv  per keyword: number of Human and Agent PRs (title / description / both), counts and %
  rq1_keyword_table.html / .csv   the keyword table in the paper layout (word and number of PRs containing it)
GitHub tokens (only for step 2, ~640 PRs, ~25 requests) are read from ~/.gh_tokens, one per line, and never printed.
"""
import argparse, csv, html, json, os, re, sqlite3, sys, time, urllib.error, urllib.request
from collections import Counter
import pandas as pd

KEYWORDS = """
add
chang
cleaned out
cleanup
cleaningup
cleaned up
cleanning up
cleans up
clean-up
creat
decompos
encapsulat
enhanc
extend
extract
factored out
factoring out
fix
improv
inlin
introduc
merg
migrat
modif
modulariz
restructur
mov
organiz
polish
pulling up
pulled up
pullup
push down
pushdown
repackag
re packag
re-packag
redesign
re-design
reduc
refactor
refin
reformat
remov
renam
reorder
reorganiz
re-organiz
replac
rework
rewrit
re-writ
rewrot
simplif
split
tidyup
tidying-up
tidied-up
a bit of refactor
basic code clean up
changed code style
changing code style
changes code style
change code style
ease maintenance moving forward
replace it with
big refactor
big cleanup
cleaning up the code style
cleaned up the code style
clean up the code style
cleans up the code style
ease of code maintenance
extracted out code
better factored out
cleanliness
code style improv
easier to maintain
reduced code dependenc
code refactor
cleaning up unnecessary change
cleaned up unnecessary change
clean up unnecessary change
cleans up unnecessary change
code style unification
simplify future maintenance
pushed down dependenc
code has been refactored extensively
cleanup formatting
fix code style
improve quality
simplify the code
simplify code
extensive refactoring
code clean
improving code style
improved code style
improves code style
improve code style
improvement of code quality
less code
refactoring towards nicer name analysis
code cleanup
minor adjustments to code style
improved style and code quality
changing package
changed package
change package
changes package
heavily refactored code
code cleanliness
modications to code style
maintain quality
cosmetic change
heavy refactor
code clean up
lots of modifications to code style
more quality cleanup
full customization
little refactor
massive cleanup
makes the code easier to program
better name
structure change
lot of refactor
minor cleaning of the code
code review
changing name
changed name
changes name
module structure change
major refactor
housekeeping
code rewrit
changing the name
changes the name
change the name
changed the name
module organization structure change
massive refactor
major rewrite and simplification
code cosmetic
changing the package name
changed the package name
change the package name
changes the package name
polishing code
huge refactor
improving consistency
improved consistency
improves consistency
improve consistency
code revision
changing method name
changed method name
changes method name
improving code quality
improved code quality
improve code quality
improves code quality
minor refactor
some fixing and optimization
some fixes and optimization
code optimization
changed method parameter names for consistency
changing method parameter names for consistency
changes method parameter names for consistency
change method parameter names for consistency
changed package structure
change package structure
changing package structure
changes package structure
more refactor
minors fixes and tweak
minors fix and tweak
minors fixing and tweak
minor fixes and tweak
minor fix and tweak
minor fixing and tweak
code reformatting
enables condensed naming
fix quality flaws
refactored code
refactoring code
refactor code
fixing annoying typo
fixed annoying typo
fix annoying typo
fixes annoying typo
code organization
fix naming convention
fixes naming convention
fixing naming convention
fixed naming convention
get rid of
refactoring existing schema
refactored existing schema
refactor existing schema
refactors existing schema
fix some formatting
fixed some formatting
fixing some formatting
fixes some formatting
code rearrangement
fix naming
fixed naming
fixing naming
changes design
changing design
changed design
change design
refactor out
fixing formatting
fix formatting
fixed formatting
fixes formatting
code formatting
typo in method name
improving naming consistency
improved naming consistency
improves naming consistency
improve naming consistency
small refactor
modification to make it work better
modifications to make it work better
code polishing
maintain convention
removing unused class
removed unused class
removes unused class
remove unused class
some refactor
make it simpler to extend
makes it simpler to extend
making it simpler to extend
made it simpler to extend
code simplification
maintain naming consistency
minor simplification
tactical refactor
fixing regression
fixes regression
fixed regression
fix regression
code adjustment
major rename
major renaming
fixing quality issue
fix quality issue
fixed quality issue
fixes quality issue
moved a lot of stuff
removed the useless
removing the useless
removes the useless
remove the useless
code improvement
name cleanup
naming improvement
fix the tidily
removing unneeded variables
removed unneeded variables
remove unneeded variables
removes unneeded variables
code style
renaming for consistency
rename for consistency
renames for consistency
renamed for consistency
package improvement
further tidying
remove unneeded code
removes unneeded code
removed unneeded code
removing unneeded code
code restructur
renaming according to java naming convension
rename according to java naming convension
renamed according to java naming convension
renames according to java naming convension
structural chang
tidied up and tweaked
removing redundant
removed redundant
removes redundant
remove redundant
code beautifying
renaming classes for consistency
rename classes for consistency
renamed classes for consistency
hierarchy clean
tidied up some code
removing dependency
removed dependency
remove dependency
removes dependency
code tidying
renaming package
rename package
renames package
renamed package
hierarchy reduction
restructuring package
restructrued package
restructure package
removing unused dependencies
removed unused dependencies
removes unused dependencies
remove unused dependencies
code enhancement
resolve naming inconsistency
resolving naming inconsistency
resolved naming inconsistency
resolves naming inconsistency
enhancing architecture
enhanced architecture
enhance architecture
enhances architecture
restructuring code
restructured code
restructures code
restructure code
removing unused
remove unused
removed unused
removes unused
code reshuffling
simpler nam
architecture enhanc
aggregating code
aggregated code
aggregate code
aggregates code
removing unnessary else blocks
code modification
using appropriate variable name
used appropriate variable name
use appropriate variable name
uses appropriate variable name
trim unneeded code
beautifying code
beautify code
removed needless loop
remove needless loop
removing needless loop
removes needless loop
code unification
using more consistent variable name
use more consistent variable name
used more consistent variable name
uses more consistent variable name
tidy code
maintain consistency
code quality
neaten up
more consistent formatting
beautify
customiz
customis
make code clearer
moved more code out of
moving more code out of
moves more code out of
move more code out of
more easily extended
moved all integration code to separate package
moving all integration code to separate package
move all integration code to separate package
moves all integration code to separate package
improve code clarity
code clarity
fix bad merg
makes it more extensible-friendly
make it more extensible-friendly
making it more extensible-friendly
made it more extensible-friendly
improving code
improves code
improved code
cleaning code
clean code
cleaned code
cleans code
cleanup code
cleaning up code
cleaned up code
clean up code
removed poor code practice
removing poor code practice
remove poor code practice
removes poor code practice
pull some code up
pulling some code up
pulled some code up
pulls some code up
making maintenance easier
make maintenance easier
makes maintenance easier
reorganize project structure
reorganizing project structure
reorganized project structure
reorganizes project structure
code maintenance for refactoring
remove redundant code
removing redundant code
removes redundant code
removed redundant code
moved and gave clearer names to
refactor bad designed code
getting code out of
deleting a lot of old stuff
fix technical debt
antipattern bad for performance
major structural chang
minor structural chang
clean up unnecessary code
code reformatting and reordering
nicer code
nicer formatted
nicer structur
simplifying code redundanc
simplify code redundanc
simplifyed code redundanc
added more checks for quality factors
modularize the code
modularized the code
modularizing the code
removing dependenc
remove dependenc
removed dependenc
removes dependenc
enhancing code beauty
enhanced code beauty
enhance code beauty
enhances code beauty
simplify internal design
simplifying internal design
uses a safer method
using a safer method
used a safer method
use a safer method
fixes module structure
fix module structure
fixing module structure
fixed module structure
fixing a design flaw
fix a design flaw
fixed a design flaw
fixes a design flaw
fix code smell
fixed code smell
fixing code smell
fixes code smell
moving unused file away
moved unused file away
moves unused file away
move unused file away
many cosmetic changes
inlined unnecessary class
inline unnecessary class
inlining unnecessary class
code cleansing
major fixes and tweak
major fix and tweak
major fixing and tweak
clean
inheritance
abstraction
complexity
composition
coupling
encapsulation
size
polymorphism
cohesion
messaging
concern separation
separation of concern
dependenc
performance
compatib
readab
stability
usab
flexib
extensib
effecien
accuracy
accessib
robustness
testab
correctness
scalab
configurab
simplicity
reusab
reliab
modularity
maintainab
traceab
interoperab
fault-tolerance
repeatab
understandab
effectivesness
productivity
modifiab
reproducib
adaptab
manageab
easy to read
easy to understand
easy to maintain
easy to reuse
duplica
dead code
data class
long method
switch statement
lazy class
too many parameter
primitive obsession
feature envy
blob class
blob operation
redundancy
useless class
antipattern
design flaw
code smell
temporary field
old comment
Large class
Long Parameter List
Data Clumps
Refused Bequest
Divergent change
Shotgan Surgery
Speculative Generality
Message Chain
Inapproperiate intimacy
Middle Man
Incomplete library class
technical debt
complex class
codesmell
"""
KW = []
for _k in KEYWORDS.strip().splitlines():
    _k = _k.strip().lower()
    if _k and _k not in KW:
        KW.append(_k)
PAT = {k: re.compile(r"(?<![a-z0-9])" + re.escape(k)) for k in KW}

ap = argparse.ArgumentParser()
ap.add_argument("--db", default="pipeline/data/refminer_v3.db")
ap.add_argument("--v3", default=os.environ.get("AIDEV_V3", "/home/vsanghra/aidev/v3/"))
ap.add_argument("--out", default=".")
ap.add_argument("--no-github", action="store_true", help="skip the GitHub look-up of empty fields (uses rq1_filled_text.csv if it exists)")
ap.add_argument("--token-index", type=int, default=0)
ap.add_argument("--tokens", default=os.path.expanduser("~/.gh_tokens"))
ap.add_argument("--top", type=int, nargs=3, default=[25, 60, 60], metavar=("TITLE", "DESC", "BOTH"))
A = ap.parse_args()
OUT = A.out
P = lambda name: os.path.join(OUT, name)
FIELDS = ["title", "description", "both"]


def empty(x):
    return not isinstance(x, str) or not x.strip()


# ---------------------------------------------------------------- 1. analysed PRs
if not os.path.exists(P("rq1_analysed_prs.csv")):
    con = sqlite3.connect(A.db)
    q = """SELECT pr_id,label,agent,repo,pr_number,pr_url,language,title,merge_status,status,n_commits,n_ref FROM pull_requests
           WHERE selected=1 AND analysed=1 AND status IN ('ok','partial') AND label IN ('pure_agent','pure_human') ORDER BY pr_id"""
    cur = con.execute(q)
    with open(P("rq1_analysed_prs.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow([d[0] for d in cur.description]); w.writerows(cur.fetchall())
ids = pd.read_csv(P("rq1_analysed_prs.csv"))[["pr_id", "label", "agent", "repo", "pr_number"]]
print("analysed PRs:", len(ids), ids.label.value_counts().to_dict(), flush=True)

# ---- duplicate check: every PR must appear once. Identity = pr_id, and also (repo, pr_number) compared case-insensitively.
ids["_key"] = ids["repo"].str.lower() + "#" + ids["pr_number"].astype(str)
print("rows:", len(ids), "| unique pr_id:", ids.pr_id.nunique(), "| unique repo+PR number:", ids["_key"].nunique(), flush=True)
dup = ids[ids.duplicated("pr_id", keep=False) | ids.duplicated("_key", keep=False)].sort_values(["_key", "pr_id"])
if len(dup):
    dup.drop(columns="_key").to_csv(P("rq1_duplicate_prs.csv"), index=False)
    conflict = dup.groupby("_key").agg(n_label=("label", "nunique"), n_agent=("agent", "nunique"))
    conflict = conflict[(conflict.n_label > 1) | (conflict.n_agent > 1)]
    print("DUPLICATES:", len(dup), "rows in", dup["_key"].nunique(), "PRs (written to rq1_duplicate_prs.csv) | with conflicting label/agent:", len(conflict), flush=True)
    if len(conflict):
        sys.exit("duplicate PRs with conflicting label/agent: resolve them by a documented rule first (see rq1_duplicate_prs.csv)")
    # rule when the duplicates agree on label and agent: keep the record with the smallest pr_id
    ids = ids.sort_values("pr_id").drop_duplicates("_key", keep="first")
    print("kept one record per PR (smallest pr_id):", len(ids), flush=True)
else:
    print("no duplicate PRs", flush=True)
ids = ids.drop(columns="_key").reset_index(drop=True)

# ---------------------------------------------------------------- 2. title and description
cols = ["id", "title", "body"]
txt = pd.concat([pd.read_parquet(A.v3 + "all_pull_request.parquet", columns=cols),
                 pd.read_parquet(A.v3 + "human_pull_request.parquet", columns=cols)]).drop_duplicates("id")
df = ids.merge(txt, left_on="pr_id", right_on="id", how="left", indicator=True)
assert len(df) == len(ids) and (df["_merge"] == "both").all(), "some analysed PRs have no title/description row"
df["t_empty"] = df["title"].map(empty)
df["b_empty"] = df["body"].map(empty)
print("empty in dataset: title", int(df.t_empty.sum()), "| description", int(df.b_empty.sum()), flush=True)

FILL = P("rq1_filled_text.csv")
if not os.path.exists(FILL) and not A.no_github and (df.t_empty | df.b_empty).any():
    token = [t.strip() for t in open(A.tokens) if t.strip()][A.token_index]

    def gql(query, tries=6):
        body = json.dumps({"query": query}).encode()
        for t in range(tries):
            req = urllib.request.Request("https://api.github.com/graphql", data=body, headers={
                "Authorization": "bearer " + token, "Content-Type": "application/json", "User-Agent": "aidev-rq1"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 401: sys.exit("token rejected (401)")
                if e.code in (403, 429, 502, 503, 504): time.sleep(min(30 * (t + 1), 300)); continue
                raise
            except Exception:
                time.sleep(10 * (t + 1))
        return None

    todo = df[df.t_empty | df.b_empty].reset_index(drop=True)
    rows = []
    for s in range(0, len(todo), 25):
        chunk = todo.iloc[s:s + 25]
        q = ["query{"]
        for i, r in enumerate(chunk.itertuples(index=False)):
            owner, name = r.repo.split("/", 1)
            q.append(f'p{i}:repository(owner:{json.dumps(owner)},name:{json.dumps(name)}){{pullRequest(number:{int(r.pr_number)}){{title body}}}}')
        q.append("}")
        d = gql("".join(q))
        for i, r in enumerate(chunk.itertuples(index=False)):
            pr = (((d or {}).get("data") or {}).get(f"p{i}") or {}).get("pullRequest")
            status = "ok" if pr else ("not_found" if d and d.get("data") is not None else "error")
            rows.append({"pr_id": r.pr_id, "repo": r.repo, "number": r.pr_number, "dataset_title_empty": int(r.t_empty),
                         "dataset_body_empty": int(r.b_empty), "gh_status": status,
                         "gh_title": (pr or {}).get("title") or "", "gh_body": (pr or {}).get("body") or ""})
        print("GitHub look-up", min(s + 25, len(todo)), "/", len(todo), flush=True)
    pd.DataFrame(rows).to_csv(FILL, index=False)

df["title_src"] = df["t_empty"].map(lambda e: "empty" if e else "dataset")
df["desc_src"] = df["b_empty"].map(lambda e: "empty" if e else "dataset")
if os.path.exists(FILL):
    fl = pd.read_csv(FILL, keep_default_na=False).set_index("pr_id")
    for i in df.index:
        pid = df.at[i, "pr_id"]
        if pid in fl.index:
            if df.at[i, "title_src"] == "empty" and fl.at[pid, "gh_title"].strip():
                df.at[i, "title"], df.at[i, "title_src"] = fl.at[pid, "gh_title"], "github"
            if df.at[i, "desc_src"] == "empty" and fl.at[pid, "gh_body"].strip():
                df.at[i, "body"], df.at[i, "desc_src"] = fl.at[pid, "gh_body"], "github"
print("text from GitHub:", int((df.title_src == "github").sum()), "titles,", int((df.desc_src == "github").sum()), "descriptions |",
      "still empty:", int((df.title_src == "empty").sum()), "titles,", int((df.desc_src == "empty").sum()), "descriptions", flush=True)


# ---------------------------------------------------------------- 3. keyword search
def norm(s):
    return re.sub(r"\s+", " ", s.lower()) if isinstance(s, str) else ""


def count(text):
    c = Counter()
    if not text:
        return c
    for k in KW:
        if k in text:                                   # fast pre-check, then the exact word-start match
            n = len(PAT[k].findall(text))
            if n:
                c[k] = n
    return c


rows, hits = [], []
print("keywords:", len(KW), flush=True)
for i, r in enumerate(df.itertuples(index=False), 1):
    ct, cd = count(norm(r.title)), count(norm(r.body))
    cb = ct + cd
    row = {"pr_id": r.pr_id, "label": r.label, "agent": r.agent, "title_source": r.title_src, "description_source": r.desc_src}
    for f, c in (("title", ct), ("description", cd), ("both", cb)):
        row[f + "_distinct"] = len(c)
        row[f + "_total"] = sum(c.values())
        row[f + "_keywords"] = "|".join(sorted(c))
        for k, n in c.items():
            hits.append((r.pr_id, r.label, f, k, n))
    rows.append(row)
    if i % 5000 == 0:
        print(i, "PRs searched", flush=True)
pm = pd.DataFrame(rows)
pm.to_csv(P("rq1_pr_matches.csv"), index=False)
hits = pd.DataFrame(hits, columns=["pr_id", "label", "field", "keyword", "count"])
hits.to_csv(P("rq1_keyword_hits.csv"), index=False)

sm = []
for name, sub in (("", pm), (" (non-empty description only)", pm[pm.description_source != "empty"])):
    for lab, g in sub.groupby("label"):
        for f in FIELDS:
            has = g[f + "_distinct"] > 0
            sm.append({"label": lab + name, "field": f, "PRs": len(g), "PRs_with_match": int(has.sum()),
                       "pct_with_match": round(100 * has.mean(), 1), "avg_distinct_keywords": round(g[f + "_distinct"].mean(), 2),
                       "avg_total_matches": round(g[f + "_total"].mean(), 2)})
sm = pd.DataFrame(sm)
sm.to_csv(P("rq1_summary.csv"), index=False)
print("\n" + sm.to_string(index=False), flush=True)

# ---------------------------------------------------------------- 4. keyword tables
size = pm.groupby("label").size()
n = {"Human": int(size.get("pure_human", 0)), "Agent": int(size.get("pure_agent", 0))}
hits["group"] = hits["label"].map({"pure_human": "Human", "pure_agent": "Agent"})
cnt = hits.groupby(["label", "field", "keyword"]).pr_id.nunique()        # PRs containing the keyword, once per PR

c = hits.groupby(["keyword", "group", "field"]).pr_id.nunique().unstack(["group", "field"]).fillna(0).astype(int)
cc = [(g, f) for g in ("Human", "Agent") for f in FIELDS]
for col in cc:
    if col not in c.columns: c[col] = 0
c = c[cc]
tab = pd.DataFrame(index=c.index)
for g, f in cc: tab[f"{g} {f}"] = c[(g, f)]
for g, f in cc: tab[f"{g} {f} %"] = (100 * c[(g, f)] / max(n[g], 1)).round(1)
tab["_t"] = c[("Human", "both")] + c[("Agent", "both")]
tab = tab.sort_values("_t", ascending=False).drop(columns="_t")
tab.index.name = "keyword"
tab.to_csv(P("rq1_keyword_pr_counts.csv"))

SECTIONS = [("title", "Title"), ("description", "Description"), ("both", "Title and Description")]
tops = dict(zip(FIELDS, A.top))
COLS = 5


def ranked(lab, field, top):
    try: s = cnt.loc[(lab, field)]
    except KeyError: return []
    s = s.reset_index().sort_values(["pr_id", "keyword"], ascending=[False, True]).head(top)
    return [(k, int(v)) for k, v in zip(s.keyword, s.pr_id)]


def grid(items):
    rws = [items[i:i + COLS] for i in range(0, len(items), COLS)]
    return [r + [None] * (COLS - len(r)) for r in rws]


h = ['<!doctype html><meta charset="utf-8"><title>RQ1 keywords</title><style>',
     'body{font-family:Georgia,serif;margin:24px;color:#111}table{border-collapse:collapse;width:100%;font-size:13px}',
     'th{background:#000;color:#fff;padding:5px;font-size:15px}td{padding:2px 8px;white-space:nowrap}',
     'tr.sec td{font-style:italic;font-weight:bold;border-top:2px solid #000;border-bottom:1px solid #000;padding:5px 8px}',
     'tr.r:nth-child(even) td{background:#eee}td.d{border-left:2px solid #888}b{font-weight:600}span{color:#555}',
     '</style><table>',
     f'<tr><th colspan="{COLS}">Human PRs (n = {n["Human"]:,})</th><th colspan="{COLS}">Agent PRs (n = {n["Agent"]:,})</th></tr>']
flat = []
for field, name in SECTIONS:
    left = grid(ranked("pure_human", field, tops[field])); right = grid(ranked("pure_agent", field, tops[field]))
    h.append(f'<tr class="sec"><td colspan="{COLS}">{name}</td><td colspan="{COLS}" class="d">{name}</td></tr>')
    for i in range(max(len(left), len(right))):
        l = left[i] if i < len(left) else [None] * COLS
        r = right[i] if i < len(right) else [None] * COLS
        cells = []
        for j, it in enumerate(l + r):
            cells.append(f'<td{" class=d" if j == COLS else ""}>' + (f'<b>{html.escape(it[0])}</b> <span>{it[1]:,}</span>' if it else "") + "</td>")
        h.append('<tr class="r">' + "".join(cells) + "</tr>")
        flat.append([name] + [f"{x[0]} ({x[1]})" if x else "" for x in l + r])
h.append("</table><p>Each cell: keyword and the number of PRs containing it. Ranked by PR count within group and field.</p>")
open(P("rq1_keyword_table.html"), "w", encoding="utf-8").write("\n".join(h))
with open(P("rq1_keyword_table.csv"), "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["Section"] + [f"Human {i + 1}" for i in range(COLS)] + [f"Agent {i + 1}" for i in range(COLS)])
    w.writerows(flat)
for field, name in SECTIONS:
    for lab, g in (("pure_human", "Human"), ("pure_agent", "Agent")):
        print(f"{name:22s} {g:6s} top 5:", ", ".join(f"{k} {v:,}" for k, v in ranked(lab, field, 5)))
print("\nwritten to", os.path.abspath(OUT), ": rq1_analysed_prs.csv, rq1_pr_matches.csv, rq1_keyword_hits.csv, rq1_summary.csv, "
      "rq1_keyword_pr_counts.csv, rq1_keyword_table.html, rq1_keyword_table.csv")
