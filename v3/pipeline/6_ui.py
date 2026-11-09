"""Step 6: browse the whole v3 dataset and its refactorings in a web page (SpecMine Search layout).
   python3 6_ui.py   then open http://127.0.0.1:8001"""
import argparse
import json
import sqlite3
import sys
import threading
import webbrowser
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from common import DB_PATH, ROOT

WEB = ROOT / "web"
STATIC = {"style.css": "text/css", "extra.css": "text/css", "app.js": "application/javascript"}
LABELS = ["pure_agent", "pure_human", "hybrid", "automation_nonai", "no_commits", "deleted"]
AGENT_ORDER = ["OpenAI_Codex", "Copilot", "Cursor", "Devin", "Claude_Code", "(human table)"]
WHY = {
    "pure_agent": "An AI-agent account opened this pull request and authored every commit (a human Co-authored-by trailer is ignored).",
    "pure_human": "A human opened it and wrote every commit, and no AI signature was found in the text, branch, labels or commits.",
    "hybrid": "A human and an AI agent both took part, or an AI signature appears in the title, body, branch, labels or commits.",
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


def search(qs, db):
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
        mer = con.execute("SELECT COUNT(*) FROM pull_requests WHERE label=? AND merged_at IS NOT NULL", (lab,)).fetchone()[0]
        refs = con.execute("SELECT COUNT(*) FROM v_refactorings WHERE label=?", (lab,)).fetchone()[0]
        run.append(dict(label=lab, total=tot, merged=mer, selected=sum(c.values()), ok=c.get("ok", 0),
                        skipped=c.get("skipped", 0), failed=c.get("error", 0) + c.get("timeout", 0), waiting=c.get("not run", 0), refactorings=refs))
    out = dict(labels=LABELS, table=table, run=run, meta=meta(con, db))
    con.close()
    return out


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
        note = ("Not analysed: RefactoringMiner runs only on merged pull requests in Java, Kotlin, Python or JavaScript repositories"
                + ("" if r["merged_at"] else " (this one was not merged)") + ".")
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
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if not Path(a.db).exists():
        sys.exit("No database yet. Run steps 1 and 4 first (python3 1_select.py, python3 4_build_db.py).")
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(a.db))
    url = f"http://127.0.0.1:{a.port}"
    print(f"Results browser running at {url}  (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
