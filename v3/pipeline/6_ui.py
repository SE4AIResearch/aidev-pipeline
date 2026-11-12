"""Step 6: browse the whole v3 dataset and its refactorings in a web page (SpecMine Search layout).
   python3 6_ui.py   then open http://127.0.0.1:8001"""
import argparse
import json
import os
import math
import sqlite3
import sys
import threading
import time
import webbrowser
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from common import DB_PATH, ROOT

WEB = ROOT / "web"
STATIC = {"style.css": "text/css", "extra.css": "text/css", "app.js": "application/javascript"}
LABELS = ["pure_agent", "pure_human", "hybrid", "unclassifiable"]
AGENT_ORDER = ["OpenAI_Codex", "Copilot", "Cursor", "Devin", "Claude_Code", "(human table)"]
WHY = {
    "pure_agent": "An AI-agent account opened this pull request and authored every commit (a human Co-authored-by trailer is ignored).",
    "pure_human": "A human opened it and wrote every commit, and no AI signature was found in the text, branch, labels or commits.",
    "hybrid": "A human and an AI agent both took part, or an AI signature appears in the title, body, branch, labels or commits.",
    "unclassifiable": "Every action on this pull request came from non-AI bots (for example dependabot or renovate), so it is neither human nor AI-agent work.",
    "automation_nonai": "Opened and committed only by non-AI automation (dependabot, renovate, release or translation bots).",
    "no_commits": "No commits could be read for this pull request, so it cannot be classified further.",
    "deleted": "The pull request or its repository was deleted or is private, so it could not be classified.",
}
SOURCE = {"api": "Labelled from the commits fetched from GitHub.", "text": "Labelled from an AI signature in the title or body (every such PR is hybrid by definition).",
          "dataset_commits": "Labelled from the commit table of AIDev.", "unavailable": "Could not be fetched from GitHub."}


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
    if qs.get("strict") == "1":
        conds.append("NOT (p.label = 'pure_agent' AND p.human_cotrailer = 1)")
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


def _chi2_p(a_yes, a_n, h_yes, h_n):
    """2x2 chi-square (Yates continuity correction) on 'has at least one refactoring', two-sided p."""
    n = a_n + h_n
    yes = a_yes + h_yes
    if not a_n or not h_n or yes in (0, n):
        return None
    cells = [(a_yes, a_n, yes), (a_n - a_yes, a_n, n - yes), (h_yes, h_n, yes), (h_n - h_yes, h_n, n - yes)]
    x = 0.0
    for obs, rown, coln in cells:
        exp = rown * coln / n
        x += (max(abs(obs - exp) - 0.5, 0)) ** 2 / exp
    return math.erfc(math.sqrt(x / 2))


def _mwu(agent_vals, human_vals):
    """Mann-Whitney U (tie corrected, continuity corrected, normal approximation) and Cliff's delta (agent minus human)."""
    n1, n2 = len(agent_vals), len(human_vals)
    if not n1 or not n2:
        return None, None
    ca, ch = Counter(agent_vals), Counter(human_vals)
    allv = sorted(set(ca) | set(ch))
    rank, r1, tie, pos = {}, 0.0, 0.0, 0
    for v in allv:
        t = ca.get(v, 0) + ch.get(v, 0)
        rank[v] = pos + (t + 1) / 2
        r1 += rank[v] * ca.get(v, 0)
        tie += t ** 3 - t
        pos += t
    n = n1 + n2
    u1 = r1 - n1 * (n1 + 1) / 2
    mu = n1 * n2 / 2
    sd = math.sqrt(n1 * n2 / 12 * ((n + 1) - tie / (n * (n - 1)))) if n > 1 else 0
    p = math.erfc(abs(abs(u1 - mu) - 0.5) / sd / math.sqrt(2)) if sd else None
    return p, 2 * u1 / (n1 * n2) - 1


def _ps(p):
    return "–" if p is None else ("<0.001" if p < 0.001 else f"{p:.3f}")


def _pct(a, b):
    return round(100.0 * a / b, 1) if b else None


def _repos(rows):
    return len({r["repo"] for r in rows})


SECTIONS = [
    ("A", "Dataset split", [1]),
    ("B", "Pure human pull requests", [2, 3, 4]),
    ("C", "Pure agent pull requests", [5, 6, 7]),
    ("D", "Pure human and pure agent together", [8]),
    ("E", "Selected for RefactoringMiner", [9]),
    ("F", "RefactoringMiner results", [10, 11, 12]),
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
        t12 = T[12]
        out["share"] = [dict(group=r[0], agent=_num(r[5]), human=_num(r[6]), an=_num(r[1]), hn=_num(r[2]),
                             amean=_num(r[8]), hmean=_num(r[9])) for r in t12["rows"][:-1]]
        out["commits"] = dict(zip(("an", "hn", "agent", "human", "amean", "hmean"), (_num(t12["rows"][-1][i]) for i in (1, 2, 5, 6, 8, 9))))
        out["analysed"] = dict(agent=_num(t12["rows"][0][1]), human=_num(t12["rows"][0][2]))
        fun = {}
        for who, n in (("human", 10), ("agent", 11)):
            r = T[n]["rows"]
            fun[who] = dict(selected=_num(r[0][1]), missed=abs(_num(r[1][1])), analysed=_num(r[2][1]))
        out["funnel"] = fun
    except Exception as e:                      # an incomplete table set never breaks the page
        out["error"] = repr(e)
    return out


def stats(db):
    """The twelve tables. Uses data/stats.json when it exists (the locked study numbers), otherwise computes them from the database."""
    f = next((c for c in (Path(db).parent / "stats.json", ROOT / "data" / "stats.json") if c.exists()), Path(db).parent / "stats.json")
    if f.exists():
        key = ("file", f.stat().st_mtime)
        if _STATS.get("key") != key:
            val = json.loads(f.read_text(encoding="utf-8"))
            val = dict(tables=val) if isinstance(val, list) else val
            val["sections"] = [dict(id=i, title=t, tables=ns) for i, t, ns in SECTIONS]
            val["dash"] = make_dash(val["tables"])
            val["source"] = "stats.json"
            _STATS.update(key=key, val=val)
        return _STATS["val"]
    val = compute_stats(db)
    val["sections"] = [dict(id=i, title=t, tables=ns) for i, t, ns in SECTIONS]
    val["dash"] = make_dash(val["tables"])
    val["source"] = "database"
    return val


def compute_stats(db):
    """The twelve tables of the study, computed from the database. Analysed = RefactoringMiner finished (status ok) and commit rows exist."""
    con = connect(db)
    has = {r[1] for r in con.execute("PRAGMA table_info(pull_requests)")}
    mcol = "merge_status" if "merge_status" in has else "NULL"
    prs = [dict(r) for r in con.execute(
        f"SELECT pr_id, label, repo, language, {mcol} AS merge_status, selected, status FROM pull_requests "
        "WHERE label IN ('pure_agent','pure_human')")]
    cm = {r[0]: (r[1], r[2], r[3]) for r in con.execute(
        "SELECT pr_id, COUNT(*), SUM(n_refactorings), SUM(CASE WHEN n_refactorings>0 THEN 1 ELSE 0 END) FROM commits GROUP BY pr_id")}
    split = [tuple(r) for r in con.execute(
        f"SELECT label, COALESCE({mcol},'unknown'), COUNT(*), COUNT(DISTINCT repo) FROM pull_requests GROUP BY 1,2")]
    label_tot = {r[0]: (r[1], r[2]) for r in con.execute("SELECT label, COUNT(*), COUNT(DISTINCT repo) FROM pull_requests GROUP BY 1")}
    ms_tot = {r[0]: (r[1], r[2]) for r in con.execute(f"SELECT COALESCE({mcol},'unknown'), COUNT(*), COUNT(DISTINCT repo) FROM pull_requests GROUP BY 1")}
    all_tot = con.execute("SELECT COUNT(*), COUNT(DISTINCT repo) FROM pull_requests").fetchone()
    con.close()
    for r in prs:
        r["analysed"] = r["status"] == "ok" and r["pr_id"] in cm
        c = cm.get(r["pr_id"])
        r["nc"], r["nref"], r["cwith"] = (c if c and r["analysed"] else (0, 0, 0))
    H = [r for r in prs if r["label"] == "pure_human"]
    A = [r for r in prs if r["label"] == "pure_agent"]
    T = []

    def add(n, title, cols, rows, bold=(), note=""):
        T.append(dict(n=n, title=title, cols=cols, rows=rows, bold=list(bold), note=note))

    nm = {"pure_agent": "Pure agent", "pure_human": "Pure human", "hybrid": "Hybrid", "unclassifiable": "Unclassifiable"}
    rows = []
    for lab in LABELS:
        mm = {k: (n, rp) for l, k, n, rp in split if l == lab}
        rows.append([nm[lab], label_tot.get(lab, (0, 0))[0], label_tot.get(lab, (0, 0))[1],
                     mm.get("merged", (0, 0))[0], mm.get("merged", (0, 0))[1], mm.get("unmerged", (0, 0))[0], mm.get("unmerged", (0, 0))[1]])
    rows.append(["Total", all_tot[0], all_tot[1], ms_tot.get("merged", (0, 0))[0], ms_tot.get("merged", (0, 0))[1],
                 ms_tot.get("unmerged", (0, 0))[0], ms_tot.get("unmerged", (0, 0))[1]])
    add(1, "v3 dataset split", ["Label", "PRs", "Repositories", "Merged PRs", "Merged repos", "Unmerged PRs", "Unmerged repos"], rows, [len(rows) - 1],
        "Merge status was re-checked on GitHub for most PRs; unmerged means not merged (closed or still open). The repositories column counts distinct repositories, so the rows do not add up to the total.")

    def langs(rs):
        c = Counter(r["language"] or "(unknown)" for r in rs)
        return sorted(c, key=lambda k: (-c[k], k))

    def by_lang(n, title, rs, who):
        rws = []
        for lg in langs(rs):
            sub = [r for r in rs if (r["language"] or "(unknown)") == lg]
            rws.append([lg, len(sub), _repos(sub)])
        rws.append(["Total", len(rs), _repos(rs)])
        add(n, title, ["Language", "PRs", "Repositories"], rws, [len(rws) - 1], f"All {who} PRs, by repository language.")

    by_lang(2, "Pure human PRs", H, "pure human")

    def sizes(n, title, rs, who):
        order = ["1", "2-5", "6-20", "21-50", "none"]
        names = {"1": "1 commit", "2-5": "2 to 5 commits", "6-20": "6 to 20 commits", "21-50": "21 to 50 commits", "none": "No commit count"}
        an = [r for r in rs if r["analysed"]]
        for r in an:
            r["bucket"] = "1" if r["nc"] == 1 else "2-5" if 2 <= r["nc"] <= 5 else "6-20" if r["nc"] <= 20 and r["nc"] > 5 else "21-50" if r["nc"] <= 50 and r["nc"] > 20 else "none"
        rws = []
        for b in order:
            sub = [r for r in an if r["bucket"] == b]
            rws.append([names[b], len(sub), _repos(sub), sum(r["nc"] for r in sub)])
        tc = sum(r["nc"] for r in an)
        rws.append(["Total", len(an), _repos(an), tc])
        add(n, f"{nm[who]} PRs by commit", ["Commits in the PR", "PRs", "Repositories", "Commits"], rws, [len(rws) - 1],
            f"Only PRs analysed by RefactoringMiner have a commit count here ({len(an):,} PRs, {tc:,} commits, {tc / len(an):.1f} commits per PR)." if an else "")

    sizes(3, "Pure human PRs by commit", H, "pure_human")

    def merged_split(n, title, rs, who):
        tot = len(rs)
        rws = []
        for k, lab in (("merged", "Merged"), ("unmerged", "Unmerged")):
            sub = [r for r in rs if r["merge_status"] == k]
            rws.append([lab, len(sub), _repos(sub), _pct(len(sub), tot)])
        rws.append(["Total", tot, _repos(rs), 100.0])
        add(n, title, ["Status", "PRs", "Repositories", "% of PRs"], rws, [2], f"All {who} PRs. Unmerged includes closed and open PRs.")

    merged_split(4, "Pure human PRs (merged vs unmerged)", H, "pure human")
    by_lang(5, "Pure agent PRs", A, "pure agent")
    sizes(6, "Pure agent PRs by commit", A, "pure_agent")
    merged_split(7, "Pure agent PRs (merged vs unmerged)", A, "pure agent")

    rws = []
    for lg in sorted({r["language"] or "(unknown)" for r in prs}, key=lambda k: (-sum(1 for r in prs if (r["language"] or "(unknown)") == k), k)):
        h = [r for r in H if (r["language"] or "(unknown)") == lg]
        a = [r for r in A if (r["language"] or "(unknown)") == lg]
        rws.append([lg, len(h), _repos(h), len(a), _repos(a), len(h) + len(a), _repos(h + a)])
    rws.append(["Total", len(H), _repos(H), len(A), _repos(A), len(H) + len(A), _repos(H + A)])
    add(8, "Pure human and pure agent PRs by language", ["Language", "Human PRs", "Human repos", "Agent PRs", "Agent repos", "Total PRs", "Total repos"], rws, [len(rws) - 1])

    SH = [r for r in H if r["selected"]]
    SA = [r for r in A if r["selected"]]
    rws = []
    for lg in TARGET_LANGS:
        h = [r for r in SH if r["language"] == lg]
        a = [r for r in SA if r["language"] == lg]
        rws.append([lg, len(h), _repos(h), len(a), _repos(a), len(h) + len(a), _repos(h + a)])
    rws.append(["Total", len(SH), _repos(SH), len(SA), _repos(SA), len(SH) + len(SA), _repos(SH + SA)])
    add(9, "PRs selected for RefactoringMiner", ["Language", "Human PRs", "Human repos", "Agent PRs", "Agent repos", "Total PRs", "Total repos"], rws, [len(rws) - 1],
        "Selected = pure PR with a verified label in Java, Kotlin, Python, TypeScript, JavaScript, C or C++.")

    def groups(rs):
        an = [r for r in rs if r["analysed"]]
        g = [("Analysed PRs", an)]
        g += [("Merged", [r for r in an if r["merge_status"] == "merged"]), ("Unmerged", [r for r in an if r["merge_status"] == "unmerged"])]
        g += [(lg + (" (small n)" if len([r for r in an if r["language"] == lg]) < 30 else ""), [r for r in an if r["language"] == lg]) for lg in TARGET_LANGS]
        return an, g

    def summ(rs):
        n = len(rs)
        yes = sum(1 for r in rs if r["nref"] > 0)
        return n, _repos(rs), _pct(yes, n), (round(sum(r["nref"] for r in rs) / n, 2) if n else None)

    def commit_row(an):
        nc = sum(r["nc"] for r in an)
        yes = sum(r["cwith"] for r in an)
        return nc, _repos(an), _pct(yes, nc), (round(sum(r["nref"] for r in an) / nc, 2) if nc else None)

    def rm_table(n, title, rs, S, who):
        an, g = groups(rs)
        miss = [r for r in S if not r["analysed"]]
        rws = [["Selected for RM (Table 9)", len(S), _repos(S), None, None],
               ["Not analysed (no RM results)", -len(miss), _repos(miss), None, None]]
        b = [2]
        for i, (lab, sub) in enumerate(g):
            s = summ(sub)
            rws.append([f"Analysed {who} PRs" if i == 0 else lab, s[0], s[1], s[2], s[3]])
        cr = commit_row(an)
        rws.append(["All commits (mean per commit)", cr[0], cr[1], cr[2], cr[3]])
        b.append(len(rws) - 1)
        skipped = sum(1 for r in miss if r["status"] == "skipped")
        add(n, f"RefactoringMiner results, {who}", ["Group", "PRs / commits", "Repositories", "% with ≥1 refactoring", "Mean refactorings"], rws, b,
            f"{len(miss):,} selected PRs have no results: {skipped:,} skipped (more than 50 commits) and {len(miss) - skipped:,} timeouts, errors or unreadable files. "
            "Repository counts do not subtract, since a repository can have both. The last row is commit level; all others are PR level.")

    rm_table(10, "RefactoringMiner results, pure human", H, SH, "pure human")
    rm_table(11, "RefactoringMiner results, pure agent", A, SA, "pure agent")

    anA, gA = groups(A)
    anH, gH = groups(H)
    rws = []
    for (lab, sa), (_, sh) in zip(gA, gH):
        a, h = summ(sa), summ(sh)
        p1 = _chi2_p(sum(1 for r in sa if r["nref"] > 0), len(sa), sum(1 for r in sh if r["nref"] > 0), len(sh))
        p2, d = _mwu([r["nref"] for r in sa], [r["nref"] for r in sh])
        gap = round(a[2] - h[2], 1) if a[2] is not None and h[2] is not None else None
        rws.append([lab.replace("Analysed PRs", "All PRs"), a[0], h[0], a[1], h[1], a[2], h[2], gap, a[3], h[3], _ps(p1), _ps(p2), None if d is None else round(d, 3)])
    ca, ch = commit_row(anA), commit_row(anH)
    rws.append(["All commits", ca[0], ch[0], ca[1], ch[1], ca[2], ch[2], (round(ca[2] - ch[2], 1) if ca[2] is not None and ch[2] is not None else None), ca[3], ch[3], "–", "–", None])
    add(12, "RefactoringMiner results, combined (pure agent vs pure human)",
        ["Group", "Agent n", "Human n", "Agent repos", "Human repos", "Agent % ≥1", "Human % ≥1", "Gap (pp)", "Agent mean", "Human mean", "p (share)", "p (count)", "Cliff's δ"],
        rws, [0, len(rws) - 1],
        "Gap is agent minus human in percentage points, so a negative gap means agents refactor less often. p (share) is a chi-square test on the share with at least one refactoring, "
        "p (count) a Mann-Whitney test on refactorings per PR, δ is Cliff's delta (negative = agent lower). Commit-level p-values are not shown because commits are clustered within PRs.")

    val = dict(tables=T)
    return val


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
        note = "Not analysed: RefactoringMiner runs only on pull requests with a verified label in Java, Kotlin, Python, TypeScript, JavaScript, C or C++ repositories."
    else:
        note = "Not analysed: RefactoringMiner runs only on pure agent and pure human pull requests."
    return dict(r, refactorings=refs, types=types, truncated=r["n_ref"] > len(refs), message=msg[0] if msg else None,
                why=WHY.get(r["label"], ""), source_text=SOURCE.get(r["label_source"] or "", ""), note=note)


def make_handler(db):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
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
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"), help="use 0.0.0.0 when hosting online")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8001)))
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if not Path(a.db).exists():
        sys.exit("No database yet. Run steps 1 and 4 first (python3 1_select.py, python3 4_build_db.py).")
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(a.db))
    url = f"http://127.0.0.1:{a.port}" if a.host in ("127.0.0.1", "localhost") else f"http://{a.host}:{a.port}"
    print(f"Results browser running at {url}  (Ctrl+C to stop)")
    threading.Thread(target=lambda: search({"limit": "15"}, a.db), daemon=True).start()     # warm the default page
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
