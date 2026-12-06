"""Build the downloadable files for the Replication Package tab of the v5 section (Agent PRs only).

   python3 build_downloads_v5.py --db data/refminer_v5.db --out downloads

Writes, into --out:
   v5_<key>.db.gz       one gzipped SQLite file per subset (same tables, views and indexes as the full database,
                        holding only the matching pull requests and their refactorings, commits and runs)
   v5_<key>_csv.zip     for the smaller subsets: one CSV file per table of that SQLite file
   v5_full.db.gz        the complete database, gzipped
   manifest.json        what the website lists: title, description, PR count, refactoring count, size
Same layout as the v3 downloads (build_downloads.py), without the Human group.
"""
import argparse, csv, gzip, io, json, os, shutil, sqlite3, tempfile, zipfile

# the PR set used by RQ1, RQ2 and RQ3 (the same selection as rq1_v5.py and rq4_fetch_v5.py)
RQ_BASE = "selected=1 AND analysed=1 AND status IN ('ok','partial') AND label='pure_agent' AND n_ref>0"
LANGS = [("java", "Java"), ("kotlin", "Kotlin"), ("python", "Python"), ("typescript", "TypeScript"), ("javascript", "JavaScript"), ("c", "C"), ("cpp", "C++")]

SUBSETS = [
    # key, title, description, where-clause on pull_requests, also as CSV
    ("analysed", "Analysed PRs", "Every Agent PR that RefactoringMiner analysed, with all their refactorings.", "analysed=1", False),
    ("rq1_rq2_rq3", "RQ1, RQ2 and RQ3", "The PRs used in RQ1, RQ2 and RQ3: every Agent PR that RefactoringMiner analysed with at least one refactoring.", RQ_BASE, True),
    ("rq4", "RQ4", "The PRs used in RQ4: the RQ1 to RQ3 set restricted to merged PRs.", RQ_BASE + " AND merge_status='merged'", True),
] + [("lang_" + k, L, "Every Agent PR of %s selected for RefactoringMiner, with all its refactorings." % L, "selected=1 AND language='%s'" % L, True) for k, L in LANGS] + [
    ("agent_merged", "Agent PRs, merged", "Agent PRs whose merge status is merged.", "label='pure_agent' AND merge_status='merged'", False),
    ("agent_unmerged", "Agent PRs, unmerged", "Agent PRs whose merge status is unmerged.", "label='pure_agent' AND merge_status='unmerged'", False),
]


def counts(path):
    c = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    prs = c.execute("SELECT COUNT(*) FROM pull_requests").fetchone()[0]
    refs = c.execute("SELECT COUNT(*) FROM refactorings").fetchone()[0]
    labs = dict(c.execute("SELECT label, COUNT(*) FROM pull_requests GROUP BY label").fetchall())
    c.close()
    return prs, refs, labs


def build_subset(src, out_path, where):
    if os.path.exists(out_path):
        os.remove(out_path)
    s = sqlite3.connect("file:%s?mode=ro" % src, uri=True)
    objs = s.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'").fetchall()
    pr_tables = [name for t, name, _tb, _sql in objs if t == "table" and any(r[1] == "pr_id" for r in s.execute('PRAGMA table_info("%s")' % name))]
    s.close()
    o = sqlite3.connect("file:%s" % out_path, uri=True)
    o.execute("PRAGMA journal_mode=OFF"); o.execute("PRAGMA synchronous=OFF")
    o.execute("ATTACH DATABASE ? AS src", ("file:%s?mode=ro" % src,))
    for typ, name, _tb, sql in objs:
        if typ == "table":
            o.execute(sql)
    o.execute("CREATE TEMP TABLE ids(pr_id INTEGER PRIMARY KEY)")
    o.execute("INSERT INTO ids SELECT pr_id FROM src.pull_requests WHERE %s" % where)
    for t in pr_tables:
        o.execute('INSERT INTO main."%s" SELECT * FROM src."%s" WHERE pr_id IN (SELECT pr_id FROM ids)' % (t, t))
    for typ, name, _tb, sql in objs:          # tables without pr_id (lookup tables) are copied whole
        if typ == "table" and name not in pr_tables:
            o.execute('INSERT INTO main."%s" SELECT * FROM src."%s"' % (name, name))
    o.commit()
    for typ, name, _tb, sql in objs:          # indexes and views last (faster inserts)
        if typ in ("index", "view"):
            o.execute(sql)
    o.commit()
    o.execute("DETACH DATABASE src")
    o.execute("ANALYZE"); o.commit()
    o.execute("VACUUM")
    o.close()


def gz(path, out, level):
    with open(path, "rb") as f, gzip.open(out, "wb", compresslevel=level) as g:
        shutil.copyfileobj(f, g, 1 << 20)


def csv_zip(db, out):
    """One CSV per table of the SQLite file, every row and column."""
    c = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for t in tables:
            cur = c.execute('SELECT * FROM "%s"' % t)
            with z.open(t + ".csv", "w", force_zip64=True) as raw:
                fh = io.TextIOWrapper(raw, encoding="utf-8", newline="")
                w = csv.writer(fh)
                w.writerow([d[0] for d in cur.description])
                while True:
                    rows = cur.fetchmany(20000)
                    if not rows:
                        break
                    w.writerows(rows)
                fh.flush(); fh.detach()
    c.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default="downloads")
    ap.add_argument("--only", default="", help="comma-separated subset keys to build (default: all); 'full' is the whole database")
    ap.add_argument("--level", type=int, default=6, help="gzip level (6 is much faster than 9 and nearly as small)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    only = set(x for x in a.only.split(",") if x)
    mp = os.path.join(a.out, "manifest.json")
    old = {m["key"]: m for m in json.load(open(mp)).get("files", [])} if os.path.exists(mp) else {}
    manifest = dict(old)
    tmp = tempfile.mkdtemp(prefix="v5dl_", dir=os.environ.get("TMPDIR") or None)
    try:
        if not only or "full" in only:
            prs, refs, labs = counts(a.db)
            full = os.path.join(a.out, "v5_full.db.gz")
            print("gzipping the full database ...", flush=True)
            gz(a.db, full, a.level)
            manifest["full"] = dict(key="full", title="Entire database",
                                    description="The complete database: all %s Agent pull requests of AIDev v5, and every refactoring RefactoringMiner found." % format(prs, ","),
                                    file="v5_full.db.gz", prs=prs, refactorings=refs, agent_prs=labs.get("pure_agent", 0), human_prs=0,
                                    size_gz=os.path.getsize(full), size_db=os.path.getsize(a.db))
            print("%-15s %9d PRs  %9d refactorings  %.0f MB gz" % ("full", prs, refs, os.path.getsize(full) / 1e6), flush=True)
        for key, title, desc, where, with_csv in SUBSETS:
            if only and key not in only:
                continue
            p = os.path.join(tmp, "v5_%s.db" % key)
            build_subset(a.db, p, where)
            prs, refs, labs = counts(p)
            final = os.path.join(a.out, "v5_%s.db.gz" % key)
            gz(p, final, a.level)
            e = dict(key=key, title=title, description=desc, file=os.path.basename(final), prs=prs, refactorings=refs,
                     agent_prs=labs.get("pure_agent", 0), human_prs=0, size_gz=os.path.getsize(final), size_db=os.path.getsize(p))
            if with_csv:
                cz = os.path.join(a.out, "v5_%s_csv.zip" % key)
                csv_zip(p, cz)
                e["csv"] = os.path.basename(cz); e["size_csv"] = os.path.getsize(cz)
            os.remove(p)
            manifest[key] = e
            print("%-15s %9d PRs  %9d refactorings  %.0f MB gz%s" % (key, prs, refs, e["size_gz"] / 1e6, ("  %.0f MB csv" % (e["size_csv"] / 1e6)) if with_csv else ""), flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    order = ["full"] + [s[0] for s in SUBSETS]
    files = [manifest[k] for k in order if k in manifest]
    with open(mp, "w") as fh:
        json.dump(dict(files=files), fh, indent=1)
    total = sum(m["size_gz"] + m.get("size_csv", 0) for m in files)
    print("manifest.json written: %d entries, %.2f GB in all" % (len(files), total / 1e9))


if __name__ == "__main__":
    main()
