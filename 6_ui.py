"""Step 6: browse the whole v3 dataset and its refactorings in a web page (SpecMine Search layout).
   python3 6_ui.py   then open http://127.0.0.1:8001"""
import argparse
import csv
import http.client
import subprocess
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

from common import DATA, DB_PATH, ROOT, connect as create_db

WEB = ROOT / "web"
STATIC = {"style.css": "text/css", "extra.css": "text/css", "app.js": "application/javascript", "app_v5.js": "application/javascript"}
SITE = os.environ.get("AIDEV_SITE", "v3")       # v3 (the main site) or v5 (started by the main site, served under /v5/)
V5 = SITE == "v5"
INDEX_HTML = "index_v5.html" if V5 else "index.html"
LABELS = ["pure_agent", "pure_human", "hybrid", "unclassified"]  # internal DB values; shown as Agent / Human / Hybrid / Unclassified
AGENT_ORDER = ["OpenAI_Codex", "Copilot", "Cursor", "Devin", "Claude_Code", "(human table)"]
WHY = {
    "pure_agent": "An AI agent opened this pull request and every commit is by an AI agent.",
    "pure_human": "A human opened it and every commit is by a human, with no AI evidence in the text, branch, labels or commits.",
    "hybrid": "Humans and an AI agent both took part, or there is AI evidence in the title, body, branch, labels or commits.",
    "unclassified": "The author or commits could not be established (for example the PR or repository is gone from GitHub, or only non-AI bots are involved).",
}


AN = {"col": "COALESCE({a}analysed, 0) = 1"}      # how "analysed" is tested; the status fallback is for databases built before the analysed column


def connect(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    cols = {r[1] for r in con.execute("PRAGMA table_info(pull_requests)")}
    AN["col"] = "COALESCE({a}analysed, 0) = 1" if "analysed" in cols else "{a}status = 'ok'"
    return con


def an_sql(alias="p."):
    """SQL test for 'RefactoringMiner analysed this PR' (the final run: the analysed column set by 4_build_db.py)."""
    return AN["col"].format(a=alias)


def csv_set(qs, key):
    return [v for v in qs.get(key, "").split("|") if v]


def conditions(qs, skip=None, use_tmp=False):
    """WHERE clause (on pull_requests p) for the current filters; `skip` leaves one facet out so its own counts stay useful."""
    conds, args = [], []
    for key in ("label", "agent", "language"):
        vals = csv_set(qs, key)
        if key != skip and vals:
            conds.append(f"p.{key} IN ({','.join('?' * len(vals))})")
            args += vals
    st = set(csv_set(qs, "status")) if skip != "status" else set()      # Run status: only "analysed" / "not analysed"
    if st == {"analysed"}:
        conds.append(an_sql())
    elif st == {"not analysed"}:
        conds.append("NOT (" + an_sql() + ")")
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
    val = dict(total=sum(by.values()), by_label=by, selected=one("SELECT COUNT(*) FROM pull_requests WHERE selected=1"), rm_version=RM_VERSION,
               analysed=one("SELECT COUNT(*) FROM pull_requests WHERE " + an_sql("")), refactorings=one("SELECT COUNT(*) FROM refactorings"))
    if key:
        _META.update(key=key, val=val)
    return val



# ---------------------------------------------------------------- fast search: an in-memory index built once at start-up
V5_PORT = int(os.environ.get("AIDEV_V5_PORT", "8105"))   # the v5 server listens here, on this machine only
RM_VERSION = "3.1.6"                         # shown once, top right
NOTREC = "Not recorded"                      # the bucket for PRs whose agent / language is empty, so every filter adds up to its total
MAX_LIMIT = 5000                             # the page's "Max" option shows up to this many PRs at once
IDX = {"key": None, "con": None, "ready": False, "building": False, "lock": threading.RLock(), "meta": None, "aux": None}
DEFAULT_SCOPE = "repo,file,desc"


def _aux_sql(src):
    """Two small tables that keep Browse fast on a cold disk: tcube pre-counts the refactoring-type list for every
    attribute filter, and rslim holds only the PRs that have refactorings (the only PRs a type filter can match)."""
    return f"""
      CREATE TABLE tcube AS SELECT pt.type, p.label, p.agent, p.language, p.an, p.n_ref, COUNT(*) AS n
                            FROM {src}ptype pt JOIN {src}slim p ON p.pr_id = pt.pr_id GROUP BY 1,2,3,4,5,6;
      CREATE TABLE rslim(pr_id INTEGER PRIMARY KEY, label TEXT, agent TEXT, language TEXT, an INTEGER, n_ref INTEGER,
                         n_commits INTEGER, repo TEXT, pr_number INTEGER, cot INTEGER);
      INSERT INTO rslim SELECT pr_id, label, agent, language, an, n_ref, n_commits, repo, pr_number, cot
                        FROM {src}slim WHERE pr_id IN (SELECT pr_id FROM {src}ptype);
    """


def build_aux(ifile, skey):
    """Build (once) or open the aux tables. v5 keeps them in a file next to the index, so a redeploy opens them at once."""
    try:
        t0 = time.time()
        if not ifile:                                                   # v3: the index is in memory, so are the aux tables
            with IDX["lock"]:
                m = IDX["con"]
                m.executescript(_aux_sql(""))
                IDX["aux"] = ""
        else:
            afile = ifile + ".aux"
            ok = False
            if Path(afile).exists():
                try:
                    c = sqlite3.connect(f"file:{afile}?mode=ro", uri=True)
                    ok = c.execute("SELECT v FROM aux_key").fetchone()[0] == skey
                    c.close()
                except Exception:
                    ok = False
            if not ok:
                tmpf = afile + ".building"
                if os.path.exists(tmpf):
                    os.remove(tmpf)
                w = sqlite3.connect(f"file:{tmpf}", uri=True)
                w.execute("PRAGMA journal_mode=OFF"); w.execute("PRAGMA synchronous=OFF")
                w.execute("ATTACH DATABASE ? AS ix", (f"file:{ifile}?mode=ro",))
                w.executescript(_aux_sql("ix."))
                w.execute("CREATE TABLE aux_key(v TEXT)"); w.execute("INSERT INTO aux_key VALUES (?)", (skey,)); w.commit()
                w.execute("DETACH DATABASE ix"); w.close()
                os.replace(tmpf, afile)
            with IDX["lock"]:
                IDX["con"].execute("ATTACH DATABASE ? AS aux", (f"file:{afile}?mode=ro",))
                IDX["aux"] = "aux."
        with IDX["lock"]:
            _SEARCH.clear()
        print("browse aux tables ready in %.1fs" % (time.time() - t0), file=sys.stderr, flush=True)
    except Exception as e:                    # without them Browse still works, only slower
        IDX["aux"] = None
        print("browse aux tables not built:", repr(e), file=sys.stderr, flush=True)


def index_meta(m):
    """The header numbers, read from the index's pre-counted cube in a moment (v5: counting the 6 GB database takes minutes)."""
    by = {r[0]: r[1] for r in m.execute("SELECT label, SUM(n) FROM cube GROUP BY 1")}
    an = m.execute("SELECT COALESCE(SUM(n), 0) FROM cube WHERE an = 1").fetchone()[0]
    refs = m.execute("SELECT COALESCE(MAX(rowid), 0) FROM rtxt").fetchone()[0]
    return dict(total=sum(by.values()), by_label=by, selected=an, rm_version=RM_VERSION, analysed=an, refactorings=refs)


def build_index(db):
    """Copy the few small columns the Browse page needs into memory (about 250 MB): a narrow PR table, the distinct
    (PR, refactoring type) pairs, lower-cased text for searching, and a pre-counted 'cube' that answers every filter count at once."""
    p = Path(db)
    key = (str(p), p.stat().st_mtime, p.stat().st_size)
    if IDX["ready"] and IDX["key"] == key:
        return True
    with IDX["lock"]:
        if IDX["ready"] and IDX["key"] == key:
            return True
        IDX["building"] = True
        try:
            t0 = time.time()
            ifile = os.environ.get("AIDEV_INDEX")              # v5: the index is kept in a file on disk (too big for memory)
            skey = repr(key)
            if ifile and Path(ifile).exists():
                try:
                    m = sqlite3.connect(f"file:{ifile}?mode=ro", uri=True, check_same_thread=False)
                    if m.execute("SELECT v FROM idx_key").fetchone()[0] == skey:
                        m.row_factory = sqlite3.Row
                        m.execute("ATTACH DATABASE ? AS src", (f"file:{db}?mode=ro",))
                        if V5:                                    # v5: counts from the small index tables, not a full scan of the big database
                            IDX["meta"] = index_meta(m)
                        else:
                            con = connect(db); IDX["meta"] = meta(con, db); con.close()
                        old = IDX["con"]; _TK.clear(); _SEARCH.clear()
                        IDX.update(key=key, con=m, ready=True, aux=None, ifile=ifile, skey=skey)
                        if old is not None:
                            old.close()
                        print("search index opened from", ifile, file=sys.stderr, flush=True)
                        return True
                    m.close()
                except Exception:
                    pass
            tmpf = None
            if ifile:
                tmpf = ifile + ".building"
                if os.path.exists(tmpf):
                    os.remove(tmpf)
                m = sqlite3.connect(f"file:{tmpf}", uri=True, check_same_thread=False)
                m.execute("PRAGMA journal_mode=OFF"); m.execute("PRAGMA synchronous=OFF")
            else:
                m = sqlite3.connect(":memory:", uri=True, check_same_thread=False)
            m.row_factory = sqlite3.Row
            m.execute("ATTACH DATABASE ? AS src", (f"file:{db}?mode=ro",))
            have = {r[1] for r in m.execute("PRAGMA src.table_info(pull_requests)")}
            an = "COALESCE(analysed,0)=1" if "analysed" in have else "status='ok'"
            m.executescript(f"""
              CREATE TABLE slim(pr_id INTEGER PRIMARY KEY, label TEXT, agent TEXT, language TEXT, an INTEGER, n_ref INTEGER, n_commits INTEGER,
                                repo TEXT, pr_number INTEGER, cot INTEGER, lo TEXT);
              INSERT INTO slim SELECT pr_id, label, agent, language, CASE WHEN {an} THEN 1 ELSE 0 END, COALESCE(n_ref,0), COALESCE(n_commits,0),
                                      repo, pr_number, COALESCE(human_cotrailer,0), lower(COALESCE(repo,'') || ' ' || COALESCE(title,'')) FROM src.pull_requests;
              CREATE INDEX slim_ref ON slim(n_ref DESC, repo, pr_number);
              CREATE INDEX slim_com ON slim(n_commits DESC, repo, pr_number);
              CREATE INDEX slim_repo ON slim(repo, pr_number);
              CREATE TABLE cube AS SELECT label, agent, language, an, n_ref, COUNT(*) AS n FROM slim GROUP BY 1,2,3,4,5;
              CREATE TABLE ptype(pr_id INTEGER, type TEXT);
              INSERT INTO ptype SELECT DISTINCT pr_id, type FROM src.refactorings;
              CREATE INDEX pt_type ON ptype(type, pr_id);
              CREATE INDEX pt_pr ON ptype(pr_id);
              CREATE TABLE rtxt AS SELECT pr_id, lower(COALESCE(description,'')) AS d, lower(COALESCE(left_file,'') || ' ' || COALESCE(right_file,'')) AS f FROM src.refactorings;
            """)
            if tmpf:                                          # finish the file, then reopen it read-only
                m.execute("CREATE TABLE idx_key(v TEXT)"); m.execute("INSERT INTO idx_key VALUES (?)", (skey,)); m.commit()
                m.execute("DETACH DATABASE src"); m.close()
                os.replace(tmpf, ifile)
                m = sqlite3.connect(f"file:{ifile}?mode=ro", uri=True, check_same_thread=False)
                m.row_factory = sqlite3.Row
                m.execute("ATTACH DATABASE ? AS src", (f"file:{db}?mode=ro",))
            if V5:
                IDX["meta"] = index_meta(m)
            else:
                con = connect(db)
                IDX["meta"] = meta(con, db)
                con.close()
            old = IDX["con"]
            _TK.clear(); _SEARCH.clear()
            IDX.update(key=key, con=m, ready=True, aux=None, ifile=ifile, skey=skey)
            if old is not None:
                old.close()
            print("search index ready in %.1fs" % (time.time() - t0), file=sys.stderr, flush=True)
            return True
        except Exception as e:                    # an empty or older database: the normal (slower) search still works
            IDX["ready"] = False
            print("search index not built:", repr(e), file=sys.stderr, flush=True)
            return False
        finally:
            IDX["building"] = False


warm = build_index


def _fcond(qs, skip=None):
    """Attribute filters as SQL on alias p (works on both the cube and the slim table). `skip` leaves one facet out."""
    conds, args = [], []
    for key in ("label", "agent", "language"):
        vals = csv_set(qs, key)
        if key == skip or not vals:
            continue
        real = [v for v in vals if v != NOTREC]
        parts = []
        if real:
            parts.append(f"p.{key} IN ({','.join('?' * len(real))})")
            args += real
        if NOTREC in vals and key != "label":
            parts.append(f"p.{key} IS NULL")
        conds.append("(" + " OR ".join(parts) + ")")
    st = set(csv_set(qs, "status")) if skip != "status" else set()
    if st == {"analysed"}:
        conds.append("p.an = 1")
    elif st == {"not analysed"}:
        conds.append("p.an = 0")
    if qs.get("min", "").isdigit() and int(qs["min"]) > 0:
        conds.append("p.n_ref >= ?")
        args.append(int(qs["min"]))
    if qs.get("max", "").isdigit():
        conds.append("p.n_ref <= ?")
        args.append(int(qs["max"]))
    return conds, args


_TK = {}          # (word, scope) or (types) -> temp table of matching pr_ids; scanned once, then reused by every later search


def _keep_tk(m, key, name):
    while len(_TK) >= 24:                                            # keep memory bounded: drop the least recently used set
        k0 = next(iter(_TK)); m.execute(f"DROP TABLE IF EXISTS temp.{_TK.pop(k0)}")
    _TK[key] = name
    return name


def _new_tk():
    return "tk%d" % (len(_TK) + int(time.time() * 1000) % 100000000)


def _tok_table(m, tok, scope):
    key = (tok, tuple(sorted(scope & {"repo", "file", "desc"})))
    name = _TK.pop(key, None)
    if name is None:
        name = _new_tk()
        u, ua = [], []
        if "repo" in scope:
            u.append("SELECT pr_id FROM slim WHERE instr(lo, ?) > 0"); ua.append(tok)
        fc = [c for k, c in (("file", "instr(f, ?) > 0"), ("desc", "instr(d, ?) > 0")) if k in scope]
        if fc:
            u.append("SELECT pr_id FROM rtxt WHERE " + " OR ".join(fc)); ua += [tok] * len(fc)
        if not u:
            u, ua = ["SELECT pr_id FROM slim WHERE 0"], []
        m.execute(f"CREATE TEMP TABLE {name}(pr_id INTEGER PRIMARY KEY)")
        m.execute(f"INSERT OR IGNORE INTO {name} " + " UNION ".join(u), ua)
    return _keep_tk(m, key, name)


def _type_table(m, types):
    """PRs with at least one of the chosen refactoring types, read from the (type, pr_id) index: no scan of the PR table."""
    key = ("\x00type",) + tuple(sorted(types))
    name = _TK.pop(key, None)
    if name is None:
        name = _new_tk()
        m.execute(f"CREATE TEMP TABLE {name}(pr_id INTEGER PRIMARY KEY)")
        m.execute(f"INSERT OR IGNORE INTO {name} SELECT pr_id FROM ptype WHERE type IN ({','.join('?' * len(types))})", list(types))
    return _keep_tk(m, key, name)


def _fast(qs):
    m = IDX["con"]
    aux = IDX.get("aux")                                             # None until the aux tables are ready
    scope = set(qs.get("in", DEFAULT_SCOPE).split(","))
    toks = [t for t in qs.get("q", "").strip().lower().split() if t][:6]
    types = csv_set(qs, "type")
    with IDX["lock"]:
        names = [_tok_table(m, tok, scope) for tok in toks]          # PRs whose repo/title, files or descriptions contain every word
        if types:
            names.append(_type_table(m, types))                      # ... and that have one of the chosen refactoring types
        matched = bool(names)
        if matched:
            if len(names) == 1:                                      # one set: its cached table is already the match set
                mtn = names[0]
            else:
                mtn = "mt"
                m.execute("DROP TABLE IF EXISTS temp.mt")
                m.execute("CREATE TEMP TABLE mt(pr_id INTEGER PRIMARY KEY)")
                m.execute("INSERT OR IGNORE INTO mt " + " INTERSECT ".join(f"SELECT pr_id FROM {n}" for n in names))
            # the matched PRs, copied once, so every count and the result page below scan only them. A PR with a refactoring
            # type is always in the small rslim table, so a type-only search never touches the big PR table.
            base = f"{aux}rslim" if (aux is not None and types and not toks) else "slim"
            m.execute("DROP TABLE IF EXISTS temp.ms")
            m.execute(f"CREATE TEMP TABLE ms AS SELECT p.pr_id, p.label, p.agent, p.language, p.an, p.n_ref, p.n_commits, p.repo, p.pr_number, p.cot "
                      f"FROM {mtn} t CROSS JOIN {base} p ON p.pr_id = t.pr_id")
        simple = not matched                                         # attribute filters only: answered from the small pre-counted cube

        def where(skip=None):
            c, a = _fcond(qs, skip)
            return (" WHERE " + " AND ".join(c)) if c else "", a

        src_t = "ms" if matched else "cube"
        cnt = "COUNT(*)" if matched else "SUM(n)"

        def group(key, skip=None):
            w, a = where(skip)                                       # every count is taken inside the current result, so each filter adds up to the total; skip=key leaves that filter out (multi-select)
            return {r[0]: r[1] for r in m.execute(f"SELECT p.{key}, {cnt} FROM {src_t} p{w} GROUP BY 1", a)}

        w, a = where()
        total = m.execute(f"SELECT COALESCE({cnt}, 0) FROM {src_t} p{w}", a).fetchone()[0]
        sort = qs.get("sort", "ref")
        order = {"commits": "p.n_commits DESC, p.repo, p.pr_number", "repo": "p.repo, p.pr_number"}.get(sort, "p.n_ref DESC, p.repo, p.pr_number")
        limit = max(1, min(MAX_LIMIT, int(qs.get("limit", 15) or 15)))
        off = max(0, int(qs.get("offset", 0) or 0))
        base = [dict(r) for r in m.execute(
            f"SELECT p.pr_id, p.label, p.agent, p.repo, p.pr_number, p.language, p.an, p.n_ref, p.n_commits, p.cot FROM {'ms' if matched else 'slim'} p{w} ORDER BY {order} LIMIT ? OFFSET ?", a + [limit, off])]
        ids = [r["pr_id"] for r in base]
        titles, top = {}, defaultdict(list)
        for i in range(0, len(ids), 500):                            # in chunks, so "Max" (thousands of PRs) stays under SQLite's variable limit
            part = ids[i:i + 500]
            q = ",".join("?" * len(part))
            titles.update({r[0]: r[1] for r in m.execute(f"SELECT pr_id, title FROM src.pull_requests WHERE pr_id IN ({q})", part)})
            for pid, t, n in m.execute(f"SELECT pr_id, type, COUNT(*) FROM src.refactorings WHERE pr_id IN ({q}) GROUP BY 1,2 ORDER BY 3 DESC", part):
                top[pid].append([t, n])
        rows = [dict(pr_id=r["pr_id"], label=r["label"], agent=r["agent"], repo=r["repo"], pr_number=r["pr_number"], title=titles.get(r["pr_id"]),
                     language=r["language"], analysed=bool(r["an"]), n_ref=r["n_ref"], n_commits=r["n_commits"], top=top[r["pr_id"]][:4], cotrailer=bool(r["cot"])) for r in base]

        chosen = {k: csv_set(qs, k) for k in ("label", "agent", "language", "status", "type")}
        lab = group("label")
        label_items = [{"name": k, "n": lab.get(k, 0)} for k in LABELS]

        def with_none(c):
            c = dict(c)
            if None in c:
                c[NOTREC] = c.pop(None)
            for v in chosen_all:
                c.setdefault(v, 0)
            return c
        chosen_all = chosen["agent"]
        ag = with_none(group("agent"))
        agent_items = [{"name": k, "n": ag[k]} for k in sorted(ag, key=lambda k: (k == NOTREC, AGENT_ORDER.index(k) if k in AGENT_ORDER else 99, k))]
        chosen_all = chosen["language"]
        lg = with_none(group("language", "language"))      # counts without the language filter itself, so more languages can be added
        ranked = sorted(lg.items(), key=lambda kv: (kv[0] == NOTREC, -kv[1], kv[0]))
        keep = [kv for kv in ranked[:40]] + [kv for kv in ranked[40:] if kv[0] in chosen["language"]]
        lang_items = [{"name": k, "n": n} for k, n in keep]
        rest = sum(n for k, n in ranked) - sum(n for k, n in keep)
        if rest > 0:
            lang_items.append({"name": "Other languages", "n": rest, "static": True})
        w, a = where(None)
        n_an, n_all = m.execute(f"SELECT COALESCE(SUM(CASE WHEN p.an = 1 THEN {'1' if matched else 'n'} ELSE 0 END), 0), COALESCE({cnt}, 0) FROM {src_t} p{w}", a).fetchone()
        status_items = [{"name": "analysed", "n": n_an}, {"name": "not analysed", "n": n_all - n_an}]
        if matched:                                                  # types inside the matched PRs: start from them, never from the PR table
            tq = f"SELECT pt.type, COUNT(*) FROM ms p CROSS JOIN ptype pt ON pt.pr_id = p.pr_id{w} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 80"
        elif aux is not None:                                        # attribute filters only: the pre-counted type cube
            tq = f"SELECT p.type, SUM(p.n) FROM {aux}tcube p{w} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 80"
        else:                                                        # aux tables not built yet (first start after an update)
            tq = f"SELECT pt.type, COUNT(*) FROM ptype pt JOIN slim p ON p.pr_id = pt.pr_id{w} GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 80"
        tc = {r[0]: r[1] for r in m.execute(tq, a)}
        for v in chosen["type"]:
            tc.setdefault(v, 0)
        type_items = [{"name": k, "n": n} for k, n in sorted(tc.items(), key=lambda kv: (-kv[1], kv[0]))]
        if matched:
            m.execute("DROP TABLE IF EXISTS temp.mt")
            m.execute("DROP TABLE IF EXISTS temp.ms")
    return dict(total=total, offset=off, limit=limit, meta=IDX["meta"], rows=rows,
                facets=dict(label=label_items, agent=agent_items, language=lang_items, status=status_items, type=type_items))


_SEARCH = {}


def _norm(qs):
    """The same search always gets the same cache key, however the page spells it (empty values, default scope, sort, offset)."""
    out = {}
    q = " ".join(qs.get("q", "").split())
    if q:
        out["q"] = q
        out["in"] = qs.get("in", DEFAULT_SCOPE)
    for k in ("label", "agent", "language", "status", "type"):
        v = "|".join(sorted(csv_set(qs, k)))
        if v:
            out[k] = v
    for k in ("min", "max"):
        v = qs.get(k, "").strip()
        if v.isdigit() and not (k == "min" and int(v) == 0):
            out[k] = str(int(v))
    if qs.get("sort", "ref") in ("commits", "repo"):
        out["sort"] = qs["sort"]
    lim = qs.get("limit", "15") or "15"
    out["limit"] = lim if lim.isdigit() else "15"
    off = qs.get("offset", "0") or "0"
    if off.isdigit() and int(off) > 0:
        out["offset"] = str(int(off))
    return out


def search(qs, db):
    """Cached wrapper: a repeated query (including the default page) is answered instantly."""
    qs = _norm(qs)
    key = (tuple(sorted(qs.items())), Path(db).stat().st_mtime)
    if key in _SEARCH:
        return _SEARCH[key]
    ready = IDX["ready"] and IDX["key"] and IDX["key"][0] == str(Path(db))
    if V5 and not ready:                                             # v5: never scan the big database; the page waits and asks again
        return dict(loading=True)
    val = _fast(qs) if ready else _search(qs, db)
    if len(_SEARCH) > 80:
        _SEARCH.pop(next(iter(_SEARCH)))
    _SEARCH[key] = val
    return val


WARM = [{}, {"limit": "1", "label": "pure_agent"}, {"label": "pure_agent"}]    # the default Browse page and the agent chart


def warm_all(db):
    """At start-up: open (or build) the index, answer the default page, build the aux tables once, then answer it again."""
    if not build_index(db):
        return
    for q in WARM:
        search(q, db)
    build_aux(IDX.get("ifile"), IDX.get("skey"))
    for q in WARM:
        search(q, db)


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
    limit = max(1, min(250, int(qs.get("limit", 15) or 15)))
    off = max(0, int(qs.get("offset", 0) or 0))
    rows = [dict(r) for r in con.execute(
        f"""SELECT p.pr_id, p.label, p.agent, p.repo, p.pr_number, p.title, p.language, (CASE WHEN {an_sql()} THEN 1 ELSE 0 END) AS analysed, p.n_ref, p.n_commits, p.human_cotrailer
            FROM pull_requests p{where} ORDER BY {order} LIMIT ? OFFSET ?""", args + [limit, off])]
    top = defaultdict(list)
    if rows:
        ids = [r["pr_id"] for r in rows]
        for pid, t, n in con.execute(f"SELECT pr_id, type, COUNT(*) FROM refactorings WHERE pr_id IN ({','.join('?' * len(ids))}) GROUP BY 1,2 ORDER BY 3 DESC", ids):
            top[pid].append([t, n])
    for r in rows:
        r["top"] = top[r["pr_id"]][:4]
        r["cotrailer"] = bool(r.pop("human_cotrailer"))
        r["analysed"] = bool(r["analysed"])
    chosen = {k: csv_set(qs, k) for k in ("label", "agent", "language", "status", "type")}

    def facet(key):
        if key == "status":                      # Run status has two values, counted under the other filters
            w, a = conditions(qs, "status", True)
            n_an, n_all = con.execute(f"SELECT COALESCE(SUM(CASE WHEN {an_sql()} THEN 1 ELSE 0 END), 0), COUNT(*) FROM pull_requests p{w}", a).fetchone()
            return {"analysed": n_an, "not analysed": n_all - n_an}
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
    status_items = [{"name": k, "n": st.get(k, 0)} for k in ("analysed", "not analysed")]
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


SECTIONS_V5 = [
    ("A", "Dataset split", [1]),
    ("C", "Agent pull requests", [5, 6, 7]),
    ("E", "Selected for RefactoringMiner", [9]),
    ("F", "RefactoringMiner results", [11]),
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


def make_dash_v5(tables):
    """v5 (Agent PRs only): headline numbers for the Overview page, read out of Tables 1, 9 and 11."""
    T = {t["n"]: t for t in tables}
    out = {}
    try:
        t1 = T[1]                                    # the whole AIDev v5 split (Agent, Hybrid, Unclassified, Total); this study uses the Agent row
        ri = t1["cols"].index("Repositories")
        mi = t1["cols"].index("Merged")
        tot = t1["rows"][-1]
        ag = next((r for r in t1["rows"] if str(r[0]).startswith("Agent")), tot)
        dtotal = _num(tot[1])
        out["split"] = [dict(name=r[0], n=_num(r[1]), pct=round(100.0 * _num(r[1]) / dtotal, 1), repos=_num(r[ri]), merged=_num(r[mi])) for r in t1["rows"][:-1]]
        out["dataset"] = dict(prs=dtotal, repos=_num(tot[ri]), merged=_num(tot[mi]))
        out["total"] = dict(prs=_num(ag[1]), repos=_num(ag[ri]), merged=_num(ag[mi]))
        t9 = T[9]
        out["selected"] = dict(prs=_num(t9["rows"][-1][1]), repos=_num(t9["rows"][-1][2]))
        a = _num(next(r for r in T[11]["rows"] if r[0] == "All languages")[1])
        out["analysed"] = dict(agent=a, human=0)
        out["funnel"] = dict(agent=dict(selected=out["selected"]["prs"], analysed=a, missed=out["selected"]["prs"] - a))
    except Exception as e:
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
            val["sections"] = [dict(id=i, title=t, tables=ns) for i, t, ns in (SECTIONS_V5 if V5 else SECTIONS)]
            val["dash"] = make_dash_v5(val["tables"]) if V5 else make_dash(val["tables"])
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
    "rq1_analysed_prs.csv": ("Input", "The 11,348 Agent and Human PRs with at least one detected refactoring that RQ1 searches."),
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
# v5 (Agent PRs only): the same research questions, run on AIDev v5
RQ1_INFO_V5 = {
    "rq1_v5.py": ("Script", "The script that produced every RQ1 file: it lists the analysed Agent PRs with at least one refactoring, takes title and description from AIDev v5, looks up empty ones on GitHub, searches the keywords and builds the tables."),
    "rq1_summary.csv": ("Output", "Share of Agent PRs with at least one keyword, and average keywords per PR, in the title, the description and both."),
    "rq1_keyword_table.html": ("Output", "The keyword table (Agent PRs) as a web page."),
    "rq1_keyword_table.csv": ("Output", "The same keyword table as a CSV file."),
    "rq1_keyword_pr_counts.csv": ("Output", "Every keyword with the number and percentage of Agent PRs that contain it, in the title, the description and both."),
    "rq1_pr_matches.csv.gz": ("Output", "One row per PR: how many distinct keywords and total matches in the title, the description and both, and which keywords matched (gzipped CSV)."),
    "rq1_keyword_hits.csv.gz": ("Output", "Every match: PR, field (title / description / both), keyword and the number of times it occurs (gzipped CSV)."),
    "rq1_analysed_prs.csv.gz": ("Input", "The Agent PRs with at least one detected refactoring that RQ1 searches, with their title and description (gzipped CSV)."),
    "rq1_filled_text.csv": ("Input", "GitHub look-up of the PRs whose title or description was empty in the dataset."),
    "rq1_summary_exact.csv": ("Output", "Sensitivity check: the summary with exact word matching instead of word-start matching."),
    "rq1_keyword_pr_counts_exact.csv": ("Output", "Sensitivity check: keyword counts with exact word matching."),
    "rq1_pr_matches_exact.csv.gz": ("Output", "Sensitivity check: per-PR matches with exact word matching (gzipped CSV)."),
    "rq1_summary_main_vs_exact.csv": ("Output", "The main and the exact-matching results side by side."),
}
RQ2_INFO_V5 = {
    "rq2_v5.py": ("Script", "The script that produced every RQ2 file: it takes the same PRs and text as RQ1, searches the quality-attribute and code-smell terms and builds the table."),
    "rq2_summary.csv": ("Output", "Share of Agent PRs with at least one term of each group (internal quality attribute, external quality attribute, code smell), in the title, the description and both."),
    "rq2_keyword_table.html": ("Output", "The table (Agent PRs; three groups; Title / Description / Title and Description) as a web page."),
    "rq2_keyword_table.csv": ("Output", "The same table as a CSV file."),
    "rq2_keyword_pr_counts.csv": ("Output", "Every quality attribute and code smell with the number and percentage of Agent PRs that contain it, in the title, the description and both."),
    "rq2_pr_matches.csv.gz": ("Output", "One row per PR: which entries of each group matched in the title, the description and both (gzipped CSV)."),
    "rq2_keyword_hits.csv.gz": ("Output", "Every match: PR, group, field, entry and the number of times it occurs (gzipped CSV)."),
}
RQ3_INFO_V5 = {
    "rq3_v5.py": ("Script", "The script that produced every RQ3 file: it counts the refactorings in each PR and builds the top-10 operation table, the per-PR and per-commit table, the diversity measure, the size table and the partial-run check."),
    "rq3_size_fetch_v5.py": ("Script", "Fetches the size (additions, deletions and changed files) of each PR from GitHub, used for the size analysis."),
    "rq3_tables.html": ("Output", "All RQ3 tables on one web page."),
    "rq3_A_top10.csv": ("Output", "Analysis A: the top 10 refactoring operations per language for Agent PRs, with the remaining operations as Others."),
    "rq3_B_table.csv": ("Output", "Analysis B: PRs, mean, median, quartiles, IQR and refactorings per commit, per language."),
    "rq3_D_table.csv": ("Output", "Analysis D: refactorings per PR (volume) and distinct refactoring types per PR (diversity), per language."),
    "rq3_E2_size.csv": ("Output", "Analysis E2: PR size (lines changed and files changed) per language, and how strongly refactorings per PR follow size and commits (Spearman)."),
    "rq3_sensitivity_no_partial.csv": ("Output", "Mean refactorings per PR when PRs with only a partial RefactoringMiner run are left out."),
    "rq3_pr_counts.csv.gz": ("Output", "One row per PR: language, repository, refactorings, distinct types and commits (gzipped CSV)."),
}
RQ4_INFO_V5 = {
    "rq4_v5.py": ("Script", "The script that produced every RQ4 file: it reads the fetched GitHub data, computes the ten review-effort measures per merged Agent PR (reviews and comments by the PR author and by bots are left out) and builds the tables."),
    "rq4_fetch_v5.py": ("Script", "Fetches PR details, reviews and comments from GitHub (GraphQL), one token per shard, resumable."),
    "rq4_fetch2_v5.py": ("Script", "Fetches the review-request events from GitHub, used for reviewer responsiveness."),
    "rq4_fetch3_v5.py": ("Script", "Fetches the author of every issue comment, inline review comment and review from GitHub, used to leave out the PR author and bots."),
    "rq4_table.html": ("Output", "The RQ4 table (Agent PRs: minimum, quartiles, mean, maximum of each measure) as a web page."),
    "rq4_table.csv": ("Output", "The same table as a CSV file, with the number of PRs behind each row."),
    "rq4_pr_metrics.csv.gz": ("Output", "One row per merged PR: agent, repository and the ten review-effort measures (gzipped CSV)."),
    "rq4_no_independent_review.csv": ("Output", "Share of merged Agent PRs that had no review and no comment by a non-author, non-bot account."),
    "rq4_by_churn_quartile.csv": ("Output", "The review-effort medians within quartiles of code churn."),
    "rq4_by_agent.csv": ("Output", "Median review-effort measures and the share without independent review, for each agent."),
    "rq4_top_logins.csv": ("Output", "Every reviewer and commenter login with its counts, account type and whether it was treated as a bot."),
}
if V5:
    RQ1_INFO, RQ2_INFO, RQ3_INFO, RQ4_INFO = RQ1_INFO_V5, RQ2_INFO_V5, RQ3_INFO_V5, RQ4_INFO_V5
RQ_INFO = {"1": RQ1_INFO, "2": RQ2_INFO, "3": RQ3_INFO, "4": RQ4_INFO}
RQ_SUMMARY = {"1": "rq1_summary.csv", "2": "rq2_summary.csv", "3": "rq3_B_table.csv", "4": "rq4_table.csv"}
RQ_TABLE = {"1": "rq1_keyword_table.csv", "2": "rq2_keyword_table.csv", "3": "rq3_C_table.csv", "4": "rq4_table.csv"}
_RQ = {}


def rq_dir(n):
    if V5:                                                   # v5: the RQ folders sit next to the database on the disk
        c = DATA / ("RQ" + n)
        return c if c.is_dir() else None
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
    return sorted(p.name for p in d.iterdir() if p.is_file() and (p.suffix in (".py", ".csv", ".html") or (V5 and p.name.endswith(".csv.gz"))))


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
    if V5 and n in ("1", "3", "4"):                            # the extra v5 tables shown on the page
        extra = {"1": (("exact", "rq1_summary_main_vs_exact.csv"),),
                 "3": (("table_e2", "rq3_E2_size.csv"), ("sens", "rq3_sensitivity_no_partial.csv")),
                 "4": (("by_agent", "rq4_by_agent.csv"), ("by_churn", "rq4_by_churn_quartile.csv"), ("no_review", "rq4_no_independent_review.csv"))}[n]
        for k, f in extra:
            t = _csv(d / f)
            val[k] = [dict(zip(t[0], r)) for r in t[1:]] if t else []
    _RQ[n] = dict(key=key, val=val)
    return val


_ZIP = {}


def rq_zip(n):
    d = rq_dir(n)
    names = _rq_names(d) if d else []
    key = tuple((x, (d / x).stat().st_mtime) for x in names)
    if _ZIP.get(n, {}).get("key") != key:
        if V5:                                               # v5: the RQ files are large, so the zip is written to the disk, not kept in memory
            out = DATA / (".RQ%s.zip" % n)
            tmp = out.with_suffix(".tmp")
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for x in names:
                    z.write(d / x, "RQ%s/%s" % (n, x), compress_type=zipfile.ZIP_STORED if x.endswith(".gz") else zipfile.ZIP_DEFLATED)
            os.replace(tmp, out)
            _ZIP[n] = dict(key=key, val=out)
        else:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for x in names:
                    z.write(d / x, "RQ%s/%s" % (n, x))
            _ZIP[n] = dict(key=key, val=buf.getvalue())
    return _ZIP[n]["val"]


_RQ4N = {}


def rq4_set_size(db):
    """v5: the PRs RQ4 starts from (the same selection as rq4_fetch_v5.py): merged, analysed Agent PRs with at least one refactoring."""
    k = (db, Path(db).stat().st_mtime)
    if _RQ4N.get("k") != k:
        con = connect(db)
        n = con.execute("SELECT COUNT(*) FROM pull_requests WHERE selected=1 AND analysed=1 AND status IN ('ok','partial') AND label='pure_agent' AND n_ref>0 AND merge_status='merged'").fetchone()[0]
        con.close()
        _RQ4N.update(k=k, n=n)
    return _RQ4N["n"]


def pr_detail(pr_id, db, q=""):
    con = connect(db)
    r = con.execute("SELECT * FROM pull_requests WHERE pr_id=?", (pr_id,)).fetchone()
    if not r:
        con.close()
        return None
    r = dict(r)
    r["analysed"] = bool(r.get("analysed")) if "analysed" in r else r.get("status") == "ok"
    refs = [dict(x) for x in con.execute(
        "SELECT type, description, left_file, right_file, right_line FROM refactorings WHERE pr_id=? ORDER BY id LIMIT 2000", (pr_id,))]
    types = [list(x) for x in con.execute("SELECT type, COUNT(*) FROM refactorings WHERE pr_id=? GROUP BY 1 ORDER BY 2 DESC", (pr_id,))]
    msg = con.execute("SELECT message FROM runs WHERE pr_id=?", (pr_id,)).fetchone()
    con.close()
    if r["selected"]:
        note = None
    elif V5:
        note = "Not analysed: RefactoringMiner ran only on Agent PRs in Java, Kotlin, Python, TypeScript, JavaScript, C or C++ repositories."
    elif r["label"] in ("pure_agent", "pure_human"):
        note = "Not analysed: RefactoringMiner ran only on Agent PRs with complete GitHub commit data and Human PRs, in Java, Kotlin, Python, TypeScript, JavaScript, C or C++ repositories."
    else:
        note = "Not analysed: RefactoringMiner ran only on Agent and Human pull requests."
    return dict(r, refactorings=refs, types=types, truncated=r["n_ref"] > len(refs), message=msg[0] if msg else None,
                why=WHY.get(r["label"], ""), source_text=(("Subtype: %s. " % r["subtype"]) if r.get("subtype") else "") + (r.get("reason") or ""), note=note)


DL_DIR = DATA / "downloads"                    # the SQLite downloads of the Database tab (made by build_downloads.py)
DL_NAME = re.compile(r"^%s_[a-z0-9_]+(\.db\.gz|\.csv|_csv\.zip)$" % ("v5" if V5 else "v3"))
CODE_DIR = (DATA / "code") if V5 else (WEB / "code")     # the Replication Package scripts (v5: on the data disk)


def downloads():
    """The Database tab: the files listed in downloads/manifest.json that are really on the disk."""
    mp = DL_DIR / "manifest.json"
    if not mp.exists():
        return dict(available=False, files=[])
    try:
        items = json.loads(mp.read_text(encoding="utf-8")).get("files", [])
    except (OSError, ValueError):
        return dict(available=False, files=[])
    out = []
    for m in items:
        f = DL_DIR / m.get("file", "")
        if DL_NAME.match(m.get("file", "")) and f.is_file():
            e = dict(m, size_gz=f.stat().st_size)
            c = DL_DIR / str(m.get("csv", ""))
            if m.get("csv") and DL_NAME.match(m["csv"]) and c.is_file():
                e["size_csv"] = c.stat().st_size
            else:
                e.pop("csv", None)
            out.append(e)
    return dict(available=bool(out), files=out)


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

        def send_file(self, path, ctype, filename):
            size = path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % filename)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with open(path, "rb") as fh:
                while True:
                    chunk = fh.read(1 << 20)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

        def proxy_v5(self, u):
            """The v5 section: everything under /v5/ is passed on to the v5 server (a second copy of this script) and streamed back."""
            if u.path == "/v5":
                return self.send(301, b"", "text/plain", {"Location": "/v5/" + ("?" + u.query if u.query else "")})
            path = u.path[3:] + ("?" + u.query if u.query else "")
            try:
                c = http.client.HTTPConnection("127.0.0.1", V5_PORT, timeout=600)
                c.request("GET", path)
                r = c.getresponse()
            except OSError:
                msg = ("<!doctype html><meta charset=utf-8><title>AIDev v5</title><body style='font:16px system-ui;padding:40px'>"
                       "<meta http-equiv='refresh' content='20'><h2>AIDev v5 is starting</h2><p>The v5 section is loading its data. This is a large dataset, so it can take a few minutes; this page reloads by itself.</p><p><a href='/'>Back to v3</a></p>")
                return self.send(503, msg.encode(), "text/html; charset=utf-8", {"Retry-After": "30"})
            try:
                self.send_response(r.status)
                for k, v in r.getheaders():
                    if k.lower() not in ("connection", "transfer-encoding", "date", "server"):
                        self.send_header(k, v)
                self.end_headers()
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                c.close()

        def js(self, obj, code=200):
            self.send(code, json.dumps(obj).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            u = urlparse(self.path)
            qs = {k: v[0] for k, v in parse_qs(u.query).items()}
            if not V5 and (u.path == "/v5" or u.path.startswith("/v5/")):
                return self.proxy_v5(u)
            try:
                if u.path == "/":
                    return self.send(200, (WEB / INDEX_HTML).read_bytes(), "text/html; charset=utf-8")
                if u.path.startswith("/static/") and u.path[8:] in STATIC:
                    return self.send(200, (WEB / u.path[8:]).read_bytes(), STATIC[u.path[8:]] + "; charset=utf-8")
                if u.path == "/api/search":
                    return self.js(search(qs, db))
                if u.path == "/api/results":
                    return self.js(results(db))
                if u.path == "/api/downloads":
                    return self.js(downloads())
                m = re.match(r"^/download/([^/\\]+)$", u.path)
                if m:
                    name = m.group(1)
                    f = DL_DIR / name
                    if not DL_NAME.match(name) or not f.is_file():
                        return self.js({"error": "not found"}, 404)
                    return self.send_file(f, "text/csv; charset=utf-8" if name.endswith(".csv") else "application/zip" if name.endswith(".zip") else "application/gzip", name)
                m = re.match(r"^/code/(.+)$", u.path)  # CODE_ROUTE
                if m:
                    from urllib.parse import unquote
                    root = CODE_DIR.resolve(); f = (root / unquote(m.group(1))).resolve()
                    if root not in f.parents or not f.is_file():
                        return self.js({"error": "not found"}, 404)
                    return self.send_file(f, "application/zip" if f.suffix == ".zip" else "text/plain; charset=utf-8", f.name)
                if u.path == "/api/stats":
                    return self.js(stats(db))
                m = re.match(r"^/api/rq([1234])$", u.path)
                if m:
                    v = rq(m.group(1))
                    if V5 and m.group(1) == "4" and v.get("available"):
                        v = dict(v, set_size=rq4_set_size(db))
                    return self.js(v)
                m = re.match(r"^/rq([1234])\.zip$", u.path)
                if m:
                    n = m.group(1)
                    if not rq_dir(n):
                        return self.js({"error": "not found"}, 404)
                    z = rq_zip(n)
                    if isinstance(z, Path):
                        return self.send_file(z, "application/zip", "RQ%s.zip" % n)
                    return self.send(200, z, "application/zip", {"Content-Disposition": 'attachment; filename="RQ%s.zip"' % n})
                m = re.match(r"^/rq([1234])/([^/\\]+)$", u.path)
                if m:
                    name, d = m.group(2), rq_dir(m.group(1))
                    f = (d / name) if d else None
                    if not f or not f.is_file() or f.name not in _rq_names(d):
                        return self.js({"error": "not found"}, 404)
                    if f.suffix == ".gz":
                        return self.send_file(f, "application/gzip", f.name)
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


def start_v5(v3_db):
    """Start the v5 server (this script with AIDEV_SITE=v5) when the v5 data is on the disk; restart it if it stops."""
    v5_dir = Path(os.environ.get("V5_DATA", Path(v3_db).resolve().parent / "v5"))
    v5_db = v5_dir / "refminer_v5.db"
    if not v5_db.exists():
        print("v5: no database at %s, the /v5/ section stays off" % v5_db, file=sys.stderr, flush=True)
        return
    env = {k: v for k, v in os.environ.items() if k != "PORT"}
    env.update(AIDEV_SITE="v5", V3_DATA=str(v5_dir), AIDEV_INDEX=str(v5_dir / "search_index.db"))
    cmd = [sys.executable, str(Path(__file__).resolve()), "--db", str(v5_db), "--port", str(V5_PORT), "--host", "127.0.0.1", "--no-browser"]

    def keep():
        while True:
            p = subprocess.Popen(cmd, env=env, cwd=str(ROOT))
            print("v5: server started (pid %d)" % p.pid, file=sys.stderr, flush=True)
            p.wait()
            print("v5: server stopped (exit %s), restarting in 10 s" % p.returncode, file=sys.stderr, flush=True)
            time.sleep(10)
    threading.Thread(target=keep, daemon=True).start()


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
    threading.Thread(target=warm_all, args=(a.db,), daemon=True).start()     # build the index, warm the default page, then build the aux tables
    if not V5:
        start_v5(a.db)
    if not a.no_browser and not hosted and host == "127.0.0.1":
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
