"""Step 6: browse the whole v3 dataset and its refactorings in a web page (SpecMine Search layout).
   python3 6_ui.py   then open http://127.0.0.1:8001"""
import argparse
import csv
import io
import json
import os
import re
import math
import zipfile
import sqlite3
import sys
import threading
import time
import webbrowser
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from common import DB_PATH, ROOT, connect as create_db

WEB = ROOT / "web"
STATIC = {"style.css": "text/css", "extra.css": "text/css", "app.js": "application/javascript"}
LABELS = ["pure_agent", "pure_human", "hybrid", "unclassified"]  # internal DB values; shown as Agent / Human / Hybrid / Unclassified
AGENT_ORDER = ["OpenAI_Codex", "Copilot", "Cursor", "Devin", "Claude_Code", "(human table)"]
WHY = {
    "pure_agent": "An AI agent opened this pull request and every commit is by an AI agent.",
    "pure_human": "A human opened it and every commit is by a human, with no AI evidence in the text, branch, labels or commits.",
    "hybrid": "Humans and an AI agent both took part, or there is AI evidence in the title, body, branch, labels or commits.",
    "unclassified": "The author or commits could not be established (for example the PR or repository is gone from GitHub, or only non-AI bots are involved).",
}


def connect(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def csv_set(qs, key):
    return [v for v in qs.get(key, "").split("|") if v]


def conditions(qs, skip=None, use_tmp=False):
    """WHERE clause (on pull_requests p) for the current filters; `skip` leaves one facet out so its own counts stay useful."""
    conds, args = [], []
    for key in ("label", "agent", "language", "status"):
        vals = csv_set(qs, key)
        if key != skip and vals:
            conds.append(f"p.{key} IN ({','.join('?' * len(vals))})")
            args += vals
    types = csv_set(qs, "type")
    if skip != "type" and types:
        conds.append(f"p.pr_id IN (SELECT pr_id FROM refactorings WHERE type IN ({','.join('?' * len(types))}))")
        args += types
    if qs.get("min", "").isdigit() and int(qs["min"]) > 0:
        conds.append("p.n_ref >= ?")
        args.append(int(qs["min"]))
    scope = set(qs.get("in", "repo,file,desc").split(","))
    toks = [t for t in qs.get("q", "").strip().lower().split() if t][:6]
    if use_tmp and toks:
        conds.append("p.pr_id IN (SELECT pr_id FROM m)")       # text matches were computed once into a temporary table
        toks = []
    for tok in toks:
        like = "%" + tok.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        parts, pa = [], []
        if "repo" in scope:
            parts.append("(p.repo LIKE ? ESCAPE '\\' OR p.title LIKE ? ESCAPE '\\')")
            pa += [like, like]
        sub = [c for k, c in (("file", "left_file"), ("file", "right_file"), ("desc", "description")) if k in scope]
        if sub:
            parts.append("p.pr_id IN (SELECT pr_id FROM refactorings WHERE " + " OR ".join(f"{c} LIKE ? ESCAPE '\\'" for c in sub) + ")")
            pa += [like] * len(sub)
        conds.append("(" + " OR ".join(parts) + ")" if parts else "0")
        args += pa
    return (" WHERE " + " AND ".join(conds)) if conds else "", args


_META = {}


def meta(con, db=None):
    key = (db, Path(db).stat().st_mtime) if db else None
    if key and _META.get("key") == key:
        return _META["val"]
    one = lambda sql: con.execute(sql).fetchone()[0] or 0
    by = {r[0]: r[1] for r in con.execute("SELECT label, COUNT(*) FROM pull_requests GROUP BY 1")}
    val = dict(total=sum(by.values()), by_label=by, selected=one("SELECT COUNT(*) FROM pull_requests WHERE selected=1"),
               analysed=one("SELECT COUNT(*) FROM pull_requests WHERE status='ok'"), refactorings=one("SELECT COUNT(*) FROM refactorings"))
    if key:
        _META.update(key=key, val=val)
    return val


_SEARCH = {}


def search(qs, db):
    """Cached wrapper: a repeated query (including the default page) is answered instantly."""
    key = (tuple(sorted(qs.items())), Path(db).stat().st_mtime)
    if key in _SEARCH:
        return _SEARCH[key]
    val = _search(qs, db)
    if len(_SEARCH) > 80:
        _SEARCH.pop(next(iter(_SEARCH)))
    _SEARCH[key] = val
    return val


def _search(qs, db):
    con = connect(db)
    if [t for t in qs.get("q", "").split() if t]:
        qtext = {k: v for k, v in qs.items() if k == "q" or k == "in"}
        w, a = conditions(qtext)
        con.execute("DROP TABLE IF EXISTS temp.m")
        con.execute(f"CREATE TEMP TABLE m AS SELECT p.pr_id FROM pull_requests p{w}", a)
        con.execute("CREATE INDEX temp.m_i ON m(pr_id)")
    where, args = conditions(qs, None, True)
    total = con.execute(f"SELECT COUNT(*) FROM pull_requests p{where}", args).fetchone()[0]
    sort = qs.get("sort", "ref")
    order = {"commits": "p.n_commits DESC, p.repo", "repo": "p.repo, p.pr_number"}.get(sort, "p.n_ref DESC, p.repo, p.pr_number")
    limit = max(1, min(100, int(qs.get("limit", 15) or 15)))
    off = max(0, int(qs.get("offset", 0) or 0))
    rows = [dict(r) for r in con.execute(
        f"""SELECT p.pr_id, p.label, p.agent, p.repo, p.pr_number, p.title, p.language, p.status, p.n_ref, p.n_commits, p.human_cotrailer
            FROM pull_requests p{where} ORDER BY {order} LIMIT ? OFFSET ?""", args + [limit, off])]
    top = defaultdict(list)
    if rows:
        ids = [r["pr_id"] for r in rows]
        for pid, t, n in con.execute(f"SELECT pr_id, type, COUNT(*) FROM refactorings WHERE pr_id IN ({','.join('?' * len(ids))}) GROUP BY 1,2 ORDER BY 3 DESC", ids):
            top[pid].append([t, n])
    for r in rows:
        r["top"] = top[r["pr_id"]][:4]
        r["cotrailer"] = bool(r.pop("human_cotrailer"))
    chosen = {k: csv_set(qs, k) for k in ("label", "agent", "language", "status", "type")}

    def facet(key):
        w, a = conditions(qs, key, True)
        w2 = (w + " AND" if w else " WHERE") + f" p.{key} IS NOT NULL"
        c = {r[0]: r[1] for r in con.execute(f"SELECT p.{key}, COUNT(*) FROM pull_requests p{w2} GROUP BY 1", a)}
        for v in chosen[key]:
            c.setdefault(v, 0)
        return c

    lab = facet("label")
    label_items = [{"name": k, "n": lab.get(k, 0)} for k in LABELS]
    ag = facet("agent")
    agent_items = [{"name": k, "n": ag[k]} for k in sorted(ag, key=lambda k: (AGENT_ORDER.index(k) if k in AGENT_ORDER else 99, k))]
    lg = facet("language")
    lang_items = [{"name": k, "n": n} for k, n in sorted(lg.items(), key=lambda kv: (-kv[1], kv[0]))][:30]
    st = facet("status")
    status_items = [{"name": k, "n": n} for k, n in sorted(st.items(), key=lambda kv: (-kv[1], kv[0]))]
    w, a = conditions(qs, "type", True)
    tw = (w.replace(" WHERE ", " WHERE ", 1) if w else "")
    tc = {r[0]: r[1] for r in con.execute(
        f"SELECT r.type, COUNT(DISTINCT r.pr_id) FROM refactorings r JOIN pull_requests p USING (pr_id){tw} GROUP BY 1 ORDER BY 2 DESC LIMIT 80", a)}
    for v in chosen["type"]:
        tc.setdefault(v, 0)
    out = dict(total=total, offset=off, limit=limit, meta=meta(con, db), rows=rows,
               facets=dict(label=label_items, agent=agent_items, language=lang_items, status=status_items,
                           type=[{"name": k, "n": n} for k, n in sorted(tc.items(), key=lambda kv: (-kv[1], kv[0]))]))
    con.close()
    return out


def results(db):
    """The whole-dataset split: agent table x label, plus how far the RefactoringMiner run has come."""
    con = connect(db)
    cell = {}
    for ag, lab, n in con.execute("SELECT agent, label, COUNT(*) FROM pull_requests GROUP BY 1,2"):
        cell[(ag, lab)] = n
    agents = sorted({k[0] for k in cell}, key=lambda k: (AGENT_ORDER.index(k) if k in AGENT_ORDER else 99, k))
    table = [dict(agent=ag, counts=[cell.get((ag, l), 0) for l in LABELS]) for ag in agents]
    run = []
    for lab in ("pure_agent", "pure_human"):
        c = {r[0]: r[1] for r in con.execute("SELECT status, COUNT(*) FROM pull_requests WHERE selected=1 AND label=? GROUP BY 1", (lab,))}
        tot = con.execute("SELECT COUNT(*) FROM pull_requests WHERE label=?", (lab,)).fetchone()[0]
        mer = con.execute("SELECT COUNT(*) FROM pull_requests WHERE label=? AND merge_status='merged'", (lab,)).fetchone()[0]
        refs = con.execute("SELECT COUNT(*) FROM v_refactorings WHERE label=?", (lab,)).fetchone()[0]
        run.append(dict(label=lab, total=tot, merged=mer, selected=sum(c.values()), ok=c.get("ok", 0),
                        skipped=c.get("skipped", 0), failed=c.get("error", 0) + c.get("timeout", 0), waiting=c.get("not run", 0), refactorings=refs))
    out = dict(labels=LABELS, table=table, run=run, meta=meta(con, db))
    con.close()
    return out


# ---------------------------------------------------------------- statistics (the 12 tables)
TARGET_LANGS = ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++"]
_STATS = {}


SECTIONS = [
    ("A", "Dataset split", [1]),
    ("B", "Human pull requests", [2, 3, 4]),
    ("C", "Agent pull requests", [5, 6, 7]),
    ("D", "Agent and Human together", [8]),
    ("E", "Selected for RefactoringMiner", [9]),
    ("F", "RefactoringMiner results", [10, 11, 12]),
    ("G", "Data used by each research question", [13]),
]


def _num(x):
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return x
    t = str(x).replace(",", "").replace("%", "").replace("−", "-").replace(" ", "").strip()
    try:
        return float(t) if "." in t else int(t)
    except ValueError:
        return None


def make_dash(tables):
    """Headline numbers and chart data for the Results page, read out of the twelve tables."""
    T = {t["n"]: t for t in tables}
    out = {}
    try:
        t1 = T[1]
        ri = t1["cols"].index("Repositories")
        tot = t1["rows"][-1]
        total = _num(tot[1])
        out["split"] = [dict(name=r[0], n=_num(r[1]), pct=round(100.0 * _num(r[1]) / total, 1), repos=_num(r[ri])) for r in t1["rows"][:-1]]
        out["total"] = dict(prs=total, repos=_num(tot[ri]))
        t9 = T[9]
        out["selected"] = dict(prs=_num(t9["rows"][-1][3]), repos=_num(t9["rows"][-1][4]))
        def analysed(n):                          # Tables 10 / 11: the 'All languages' block holds the analysed PR count
            return _num(next(r for r in T[n]["rows"] if r[0] == "All languages")[1])
        out["analysed"] = dict(agent=analysed(11), human=analysed(10))
        sel = t9["rows"][-1]
        out["funnel"] = {who: dict(selected=_num(sel[i]), analysed=out["analysed"][who], missed=_num(sel[i]) - out["analysed"][who]) for who, i in (("agent", 1), ("human", 2))}
    except Exception as e:                      # an incomplete table set never breaks the page
        out["error"] = repr(e)
    return out


def stats(db):
    """The twelve study tables, read from data/stats.json (the verified numbers)."""
    cands = [Path(db).parent / "stats.json", ROOT / "data" / "stats.json"]     # next to the database, then the repo's data folder
    f = next((c for c in cands if c.exists()), cands[0])
    if f.exists():
        key = ("file", f.stat().st_mtime)
        if _STATS.get("key") != key:
            val = json.loads(f.read_text(encoding="utf-8"))
            val = dict(tables=val) if isinstance(val, list) else val
            val["sections"] = [dict(id=i, title=t, tables=ns) for i, t, ns in SECTIONS]
            val["dash"] = make_dash(val["tables"])
            val["source"] = "stats.json"
            val["path"] = str(f)
            _STATS.update(key=key, val=val)
        return _STATS["val"]
    return dict(tables=[], sections=[], dash=dict(error="stats.json not found"), source="missing")


# ---------------------------------------------------------------- RQ1 (keyword search over title and description) and its downloads
RQ1_INFO = {
    "rq1_run_all.py": ("Script", "The script that produced every RQ1 file: it lists the analysed PRs, takes title and description from AIDev, looks up empty ones on GitHub, searches the keywords and builds the tables."),
    "rq1_summary.csv": ("Output", "Share of PRs with at least one keyword, and average keywords per PR, for Agent and Human, in the title, the description and both."),
    "rq1_keyword_table.html": ("Output", "The keyword table (Human PRs | Agent PRs) as a web page."),
    "rq1_keyword_table.csv": ("Output", "The same keyword table as a CSV file."),
    "rq1_keyword_pr_counts.csv": ("Output", "Every keyword with the number and percentage of Human and Agent PRs that contain it, in the title, the description and both."),
    "rq1_pr_matches.csv": ("Output", "One row per PR: how many distinct keywords and total matches in the title, the description and both, and which keywords matched."),
    "rq1_keyword_hits.csv": ("Output", "Every match: PR, field (title / description / both), keyword and the number of times it occurs."),
    "rq1_analysed_prs.csv": ("Input", "The 11,674 Agent and Human PRs with at least one detected refactoring that RQ1 searches."),
    "rq1_filled_text.csv": ("Input", "GitHub look-up of the PRs whose title or description was empty in the dataset."),
}
RQ2_INFO = {
    "rq2_run_all.py": ("Script", "The script that produced every RQ2 file: it takes the same PRs and text as RQ1, searches the quality-attribute and code-smell keywords and builds the table."),
    "rq2_summary.csv": ("Output", "Share of PRs with at least one term of each group (internal quality attribute, external quality attribute, code smell), for Agent and Human, in the title, the description and both."),
    "rq2_keyword_table.html": ("Output", "The table (Human PRs | Agent PRs; three groups; Title / Description / Title and Description) as a web page."),
    "rq2_keyword_table.csv": ("Output", "The same table as a CSV file."),
    "rq2_keyword_pr_counts.csv": ("Output", "Every quality attribute and code smell with the number and percentage of Human and Agent PRs that contain it, in the title, the description and both."),
    "rq2_pr_matches.csv": ("Output", "One row per PR: which entries of each group matched in the title, the description and both."),
    "rq2_keyword_hits.csv": ("Output", "Every match: PR, group, field, entry and the number of times it occurs."),
}
RQ3_INFO = {
    "rq3_run_all.py": ("Script", "The script that produced every RQ3 file: it counts the refactorings in each PR, builds the top-10 operation tables, the per-PR and per-commit table, the uncertainty and outlier checks, the diversity measure, the repository and size checks, the stratified comparison and the matched comparison."),
    "rq3_tables.html": ("Output", "All RQ3 tables on one web page."),
    "rq3_A_top10.csv": ("Output", "Analysis A: the top 10 refactoring operations per language for Human and Agent PRs, with the remaining operations as Others."),
    "rq3_B_table.csv": ("Output", "Analysis B: PRs, mean, median, quartiles, IQR and refactorings per commit, per language and group."),
    "rq3_B3_adjusted.csv": ("Output", "Analysis B3: comparison within repositories that contain both Agent and Human PRs, and a regression adjusted for repository, commits per PR and year."),
    "rq3_C_table.csv": ("Output", "Analysis C: difference in refactorings per PR (Agent minus Human) with 95% bootstrap CI, after outlier removal and after winsorization."),
    "rq3_D_table.csv": ("Output", "Analysis D: refactorings per PR (volume) and distinct refactoring types per PR (diversity), per language. Diversity partly reflects volume."),
    "rq3_E1_repo_overlap.csv": ("Output", "Analysis E1: how many repositories contain Agent PRs, Human PRs or both."),
    "rq3_E2_size.csv": ("Output", "Analysis E2: PR size (lines changed) of Agent and Human PRs per language."),
    "rq3_E3_size_strata.csv": ("Output", "Analysis E3: refactorings per PR within PR-size quartiles."),
    "rq3_F_balanced.csv": ("Output", "Analysis F (supplementary): stratified comparison by language and PR size, with equal numbers of Agent and Human PRs drawn at random in each stratum. CI_low and CI_high come from a repository-level bootstrap; draw_range_low and draw_range_high show only the spread over the draws; the file also lists the repositories contributing and the valid resamples."),
    "rq3_G_matched.csv": ("Output", "Analysis G: matched comparison inside repositories that contain both groups (same repository, PR-size quartile and commit bin). CI_low and CI_high come from a repository-level bootstrap that repeats the matching in every resample; rows with fewer than 20 matched PRs per group show counts only; ci_status says why an interval was withheld."),
    "rq3_G_balance.csv": ("Output", "Analysis G: how similar the Agent and Human PRs are before and after matching (medians and standardized mean difference of size and commits)."),
    "rq3_extreme_prs_check.py": ("Script", "Checks the PRs with the most detected refactorings directly in the database: detections per type, per commit and per file, repeated detections, and the share in generated or vendored paths."),
    "rq3_extreme_prs_check.csv": ("Output", "One row per checked PR (the top PRs per group and per language): detections, types, commits, repeats and generated or vendored share."),
    "README.md": ("Output", "Methodology of RQ3: analyses, uncertainty, matching procedure and its balance."),
    "rq3_sensitivity_no_partial.csv": ("Output", "The Analysis C difference when PRs with only a partial RefactoringMiner run are left out."),
    "rq3_pr_counts.csv": ("Output", "One row per PR: language, group, repository, refactorings, distinct types and commits."),
    "rq3_biggest_prs.csv": ("Output", "The 25 largest PRs by size and the 25 with the most refactorings."),
    "rq3_biggest_prs_classified.csv": ("Output", "The same PRs classified as source work, generated or vendored content, mass rename or mixed."),
    "rq3_classify_biggest.py": ("Script", "Classifies the biggest PRs by looking at the files they change on GitHub."),
    "rq3_size_fetch.py": ("Script", "Fetches the size (additions and deletions) of each PR from GitHub, used for the size analyses."),
    "rq3_size_fetch.sbatch": ("Script", "Slurm job file for rq3_size_fetch.py."),
    "rq3_final2_1301973.log": ("Output", "Log of the final RQ3 run."),
}
RQ4_INFO = {
    "rq4_run_all.py": ("Script", "The script that produced every RQ4 file: it reads the fetched GitHub data, computes the ten review-effort metrics per PR (reviews and comments by the PR author and by bots are left out), and builds the table with Mann-Whitney U and Cliff's delta."),
    "rq4_table.html": ("Output", "The RQ4 table (Agent PRs | Human PRs | statistical analysis) as a web page."),
    "rq4_table.csv": ("Output", "The same table as a CSV file, with the number of PRs behind each row."),
    "rq4_pr_metrics.csv": ("Output", "One row per merged PR: group, repository and the ten review-effort metrics."),
    "rq4_fetch.py": ("Script", "Fetches PR details, reviews and comments from GitHub (GraphQL), one token per shard, resumable."),
    "rq4_fetch2.py": ("Script", "Fetches the review-request events from GitHub, used for reviewer responsiveness."),
    "rq4_fetch3.py": ("Script", "Fetches the author of every issue comment, inline review comment and review from GitHub, used to leave out the PR author and bots."),
    "rq4_fetch3.sbatch": ("Script", "Slurm job file for rq4_fetch3.py."),
    "rq4_no_independent_review.csv": ("Output", "Share of merged PRs that had no review and no comment by a non-author, non-bot account, for Agent and Human PRs."),
    "rq4_by_churn_quartile.csv": ("Output", "Agent and Human PRs compared within quartiles of code churn."),
    "rq4_by_agent.csv": ("Output", "Median review-effort measures for each agent and for humans."),
    "rq4_top_logins.csv": ("Output", "Every reviewer and commenter login with its counts per group, account type and whether it was treated as a bot."),
    "rq4_v2_run.log": ("Output", "Log of the RQ4 run with reviews and comments by the PR author and by bots left out."),
    "rq4_fetch_extra.py": ("Script", "Fetches PR details for the 108 merged PRs that had no merge date in the database."),
    "rq4_fetch2_extra.py": ("Script", "Fetches the review-request events for those 108 PRs."),
    "rq4_ms_1300664.log": ("Output", "Log of the final RQ4 run."),
}
RQ_INFO = {"1": RQ1_INFO, "2": RQ2_INFO, "3": RQ3_INFO, "4": RQ4_INFO}
RQ_SUMMARY = {"1": "rq1_summary.csv", "2": "rq2_summary.csv", "3": "rq3_B_table.csv", "4": "rq4_table.csv"}
RQ_TABLE = {"1": "rq1_keyword_table.csv", "2": "rq2_keyword_table.csv", "3": "rq3_C_table.csv", "4": "rq4_table.csv"}
_RQ = {}


def rq_dir(n):
    for c in (ROOT / "Aidev-v3-dataset" / ("RQ" + n), ROOT / ("RQ" + n), ROOT / "data" / ("rq" + n)):
        if c.is_dir():
            return c
    return None


def _csv(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.reader(fh))


def _rq_names(d):
    return sorted(p.name for p in d.iterdir() if p.is_file() and p.suffix in (".py", ".csv", ".html"))


def rq(n):
    d = rq_dir(n)
    if not d:
        return dict(available=False)
    order, info = list(RQ_INFO[n]), RQ_INFO[n]
    names = sorted(_rq_names(d), key=lambda x: (order.index(x) if x in order else 99, x))
    key = tuple((x, (d / x).stat().st_mtime) for x in names)
    if _RQ.get(n, {}).get("key") == key:
        return _RQ[n]["val"]
    files = [dict(name=x, kind=info.get(x, ("Output", ""))[0], desc=info.get(x, ("", "Output file of the RQ%s script." % n))[1], size=(d / x).stat().st_size) for x in names]
    sm = _csv(d / RQ_SUMMARY[n])
    summary = [dict(zip(sm[0], r)) for r in sm[1:]] if sm else []
    kt = _csv(d / RQ_TABLE[n])
    grid = [r for r in kt[1:]] if kt else []
    val = dict(available=True, files=files, summary=summary, grid=grid)
    if n == "3":
        ca = _csv(d / "rq3_A_top10.csv")
        val["top10"] = [dict(zip(ca[0], r)) for r in ca[1:]] if ca else []
        val["table_c"] = [dict(zip(kt[0], r)) for r in kt[1:]] if kt else []
        for k, f in (("table_d", "rq3_D_table.csv"), ("table_f", "rq3_F_balanced.csv"), ("table_g", "rq3_G_matched.csv"), ("balance_g", "rq3_G_balance.csv")):
            t = _csv(d / f)
            val[k] = [dict(zip(t[0], r)) for r in t[1:]] if t else []
        val.pop("grid", None)
    if n == "4":
        val["table"] = [dict(zip(kt[0], r)) for r in kt[1:]] if kt else []
        val.pop("grid", None); val.pop("summary", None)
    _RQ[n] = dict(key=key, val=val)
    return val


_ZIP = {}


def rq_zip(n):
    d = rq_dir(n)
    names = _rq_names(d) if d else []
    key = tuple((x, (d / x).stat().st_mtime) for x in names)
    if _ZIP.get(n, {}).get("key") != key:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for x in names:
                z.write(d / x, "RQ%s/%s" % (n, x))
        _ZIP[n] = dict(key=key, val=buf.getvalue())
    return _ZIP[n]["val"]


def pr_detail(pr_id, db, q=""):
    con = connect(db)
    r = con.execute("SELECT * FROM pull_requests WHERE pr_id=?", (pr_id,)).fetchone()
    if not r:
        con.close()
        return None
    r = dict(r)
    refs = [dict(x) for x in con.execute(
        "SELECT type, description, left_file, right_file, right_line FROM refactorings WHERE pr_id=? ORDER BY id LIMIT 2000", (pr_id,))]
    types = [list(x) for x in con.execute("SELECT type, COUNT(*) FROM refactorings WHERE pr_id=? GROUP BY 1 ORDER BY 2 DESC", (pr_id,))]
    msg = con.execute("SELECT message FROM runs WHERE pr_id=?", (pr_id,)).fetchone()
    con.close()
    if r["selected"]:
        note = None
    elif r["label"] in ("pure_agent", "pure_human"):
        note = "Not analysed: RefactoringMiner ran only on Agent PRs with complete GitHub commit data and Human PRs, in Java, Kotlin, Python, TypeScript, JavaScript, C or C++ repositories."
    else:
        note = "Not analysed: RefactoringMiner ran only on Agent and Human pull requests."
    return dict(r, refactorings=refs, types=types, truncated=r["n_ref"] > len(refs), message=msg[0] if msg else None,
                why=WHY.get(r["label"], ""), source_text=(("Subtype: %s. " % r["subtype"]) if r.get("subtype") else "") + (r.get("reason") or ""), note=note)


def make_handler(db):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype, extra=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def js(self, obj, code=200):
            self.send(code, json.dumps(obj).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            u = urlparse(self.path)
            qs = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/":
                    return self.send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
                if u.path.startswith("/static/") and u.path[8:] in STATIC:
                    return self.send(200, (WEB / u.path[8:]).read_bytes(), STATIC[u.path[8:]] + "; charset=utf-8")
                if u.path == "/api/search":
                    return self.js(search(qs, db))
                if u.path == "/api/results":
                    return self.js(results(db))
                if u.path == "/api/stats":
                    return self.js(stats(db))
                m = re.match(r"^/api/rq([1234])$", u.path)
                if m:
                    return self.js(rq(m.group(1)))
                m = re.match(r"^/rq([1234])\.zip$", u.path)
                if m:
                    n = m.group(1)
                    if not rq_dir(n):
                        return self.js({"error": "not found"}, 404)
                    return self.send(200, rq_zip(n), "application/zip", {"Content-Disposition": 'attachment; filename="RQ%s.zip"' % n})
                m = re.match(r"^/rq([1234])/([^/\\]+)$", u.path)
                if m:
                    name, d = m.group(2), rq_dir(m.group(1))
                    f = (d / name) if d else None
                    if not f or not f.is_file() or f.suffix not in (".py", ".csv", ".html"):
                        return self.js({"error": "not found"}, 404)
                    ctype = {".html": "text/html; charset=utf-8", ".csv": "text/csv; charset=utf-8", ".py": "text/x-python; charset=utf-8"}[f.suffix]
                    extra = None if (f.suffix == ".html" and qs.get("view")) else {"Content-Disposition": f'attachment; filename="{f.name}"'}
                    return self.send(200, f.read_bytes(), ctype, extra)
                if u.path == "/api/pr":
                    d = pr_detail(int(qs.get("id", "0") or 0), db)
                    return self.js(d) if d else self.js({"error": "not found"}, 404)
                self.js({"error": "not found"}, 404)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                print("error:", repr(e), file=sys.stderr)
                try:
                    self.js({"error": "internal error"}, 500)
                except OSError:
                    pass
    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--host", default=None, help="address to listen on (hosting: 0.0.0.0)")
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if not Path(a.db).exists():
        print("No database found: starting in statistics-only mode (Results and Statistics work; Browse is empty).")
        create_db(a.db).close()                    # creates an empty database so the page still loads
    hosted = "PORT" in os.environ                   # hosting platforms (e.g. Render) set PORT
    host = a.host or os.environ.get("HOST", "0.0.0.0" if hosted else "127.0.0.1")
    port = int(os.environ.get("PORT", a.port))
    srv = ThreadingHTTPServer((host, port), make_handler(a.db))
    url = f"http://{host if host != '0.0.0.0' else '127.0.0.1'}:{port}"
    print(f"Results browser running at {url}  (Ctrl+C to stop)")
    threading.Thread(target=lambda: search({"limit": "15"}, a.db), daemon=True).start()     # warm the default page
    if not a.no_browser and not hosted and host == "127.0.0.1":
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
