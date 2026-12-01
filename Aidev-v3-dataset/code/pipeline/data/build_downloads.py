"""Build the downloadable SQLite files for the website's Database tab.

   python3 build_downloads.py --db refminer_v3.db --human-ids human_1141_ids.csv --out downloads

Writes, into --out:
   v3_<name>.db.gz      one gzipped SQLite file per subset (same tables, views and indexes as the full database,
                        holding only the matching pull requests and their refactorings, commits and runs)
   v3_full.db.gz        the complete database, gzipped
   manifest.json        what the website lists: title, description, PR count, refactoring count, size
   v3_downloads.tar     all of the above in one file (this is what you upload)
"""
import argparse, csv, gzip, json, os, shutil, sqlite3, sys, tarfile, tempfile

# the PR set used by the RQs (copied from the rq*_run_all.py scripts); the main runs limit the Human group to the 1,141 PRs that pass the authorship check
RQ_BASE = "selected=1 AND analysed=1 AND status IN ('ok','partial') AND label IN ('pure_agent','pure_human') AND n_ref>0"

SUBSETS = [
    # key, title, description, where-clause on pull_requests (uses {ids} for the 1,141 human ids table)
    ("rq1_rq2_rq3", "RQ1, RQ2 and RQ3", "The PRs used in RQ1, RQ2 and RQ3: every Agent PR that RefactoringMiner analysed with at least one refactoring, and the Human PRs that pass the authorship check (the 1,141 in human_1141_ids.csv).",
     "(" + RQ_BASE + ") AND (label='pure_agent' OR pr_id IN (SELECT pr_id FROM human_ids))"),
    ("rq4", "RQ4", "The PRs used in RQ4: the RQ3 set restricted to merged PRs.",
     "(" + RQ_BASE + ") AND (label='pure_agent' OR pr_id IN (SELECT pr_id FROM human_ids)) AND merge_status='merged'"),
    ("analysed", "Analysed PRs", "Every PR that RefactoringMiner analysed (Agent and Human), with all their refactorings.",
     "analysed=1"),
    ("agent", "All Agent PRs", "Every Agent PR (label pure_agent), analysed or not.",
     "label='pure_agent'"),
    ("human", "All Human PRs", "Every Human PR (label pure_human), analysed or not.",
     "label='pure_human'"),
    ("agent_merged", "Agent PRs, merged", "Agent PRs whose merge status is merged.",
     "label='pure_agent' AND merge_status='merged'"),
    ("agent_unmerged", "Agent PRs, unmerged", "Agent PRs whose merge status is unmerged.",
     "label='pure_agent' AND merge_status='unmerged'"),
    ("human_merged", "Human PRs, merged", "Human PRs whose merge status is merged.",
     "label='pure_human' AND merge_status='merged'"),
    ("human_unmerged", "Human PRs, unmerged", "Human PRs whose merge status is unmerged.",
     "label='pure_human' AND merge_status='unmerged'"),
]


def counts(path):
    c = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    prs = c.execute("SELECT COUNT(*) FROM pull_requests").fetchone()[0]
    refs = c.execute("SELECT COUNT(*) FROM refactorings").fetchone()[0]
    labs = dict(c.execute("SELECT label, COUNT(*) FROM pull_requests GROUP BY label").fetchall())
    c.close()
    return prs, refs, labs


def build_subset(src, out_path, where, human_ids):
    if os.path.exists(out_path):
        os.remove(out_path)
    s = sqlite3.connect("file:%s?mode=ro" % src, uri=True)
    objs = s.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'").fetchall()
    pr_tables = []
    for _t, name, _tb, _sql in objs:
        if _t == "table" and any(r[1] == "pr_id" for r in s.execute('PRAGMA table_info("%s")' % name)):
            pr_tables.append(name)
    s.close()
    o = sqlite3.connect("file:%s" % out_path, uri=True)      # uri mode, so the source can be attached read-only
    o.execute("ATTACH DATABASE ? AS src", ("file:%s?mode=ro" % src,))
    for typ, name, _tb, sql in objs:
        if typ == "table":
            o.execute(sql)
    o.execute("CREATE TEMP TABLE human_ids(pr_id INTEGER PRIMARY KEY)")
    o.executemany("INSERT OR IGNORE INTO human_ids VALUES (?)", [(i,) for i in human_ids])
    o.execute("CREATE TEMP TABLE ids(pr_id INTEGER PRIMARY KEY)")
    o.execute("INSERT INTO ids SELECT pr_id FROM src.pull_requests WHERE %s" % where)
    for t in pr_tables:
        o.execute('INSERT INTO main."%s" SELECT * FROM src."%s" WHERE pr_id IN (SELECT pr_id FROM ids)' % (t, t))
    # tables without pr_id (lookup tables) are copied whole
    for typ, name, _tb, sql in objs:
        if typ == "table" and name not in pr_tables:
            o.execute('INSERT INTO main."%s" SELECT * FROM src."%s"' % (name, name))
    o.commit()
    for typ, name, _tb, sql in objs:          # indexes and views last (faster inserts)
        if typ in ("index", "view"):
            o.execute(sql)
    o.commit()
    o.execute("DETACH DATABASE src")
    o.execute("ANALYZE")
    o.commit()
    o.execute("VACUUM")
    o.close()


def gz(path, level=9):
    out = path + ".gz"
    with open(path, "rb") as f, gzip.open(out, "wb", compresslevel=level) as g:
        shutil.copyfileobj(f, g, 1 << 20)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--human-ids", required=True, help="CSV with a pr_id column (the 1,141 Human PRs of RQ3 and RQ4)")
    ap.add_argument("--out", default="downloads")
    ap.add_argument("--skip-full", action="store_true", help="do not gzip the full database again")
    ap.add_argument("--no-tar", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    with open(a.human_ids, newline="") as fh:
        human_ids = [int(r["pr_id"]) for r in csv.DictReader(fh)]
    print("human ids:", len(human_ids))
    manifest = []
    tmp = tempfile.mkdtemp(prefix="v3dl_", dir=os.environ.get("TMPDIR") or None)
    try:
        for key, title, desc, where in SUBSETS:
            p = os.path.join(tmp, "v3_%s.db" % key)
            build_subset(a.db, p, where, human_ids)
            prs, refs, labs = counts(p)
            g = gz(p)
            final = os.path.join(a.out, os.path.basename(g))
            shutil.move(g, final)
            manifest.append(dict(key=key, title=title, description=desc, file=os.path.basename(final), prs=prs, refactorings=refs,
                                 agent_prs=labs.get("pure_agent", 0), human_prs=labs.get("pure_human", 0),
                                 size_gz=os.path.getsize(final), size_db=os.path.getsize(p)))
            os.remove(p)
            print("%-15s %9d PRs  %9d refactorings  Agent %d / Human %d   %.1f MB gz" % (key, prs, refs, labs.get("pure_agent", 0), labs.get("pure_human", 0), os.path.getsize(final) / 1e6), flush=True)
        prs, refs, labs = counts(a.db)
        full = os.path.join(a.out, "v3_full.db.gz")
        if not (a.skip_full and os.path.exists(full)):
            print("gzipping the full database ...", flush=True)
            with open(a.db, "rb") as f, gzip.open(full, "wb", compresslevel=9) as g:
                shutil.copyfileobj(f, g, 1 << 20)
        manifest.insert(0, dict(key="full", title="Entire database",
                                description="The complete database: all 939,409 pull requests of AIDev v3 with their labels, and every refactoring RefactoringMiner found.",
                                file="v3_full.db.gz", prs=prs, refactorings=refs, agent_prs=labs.get("pure_agent", 0), human_prs=labs.get("pure_human", 0),
                                size_gz=os.path.getsize(full), size_db=os.path.getsize(a.db)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with open(os.path.join(a.out, "manifest.json"), "w") as fh:
        json.dump(dict(files=manifest), fh, indent=1)
    print("manifest.json written:", len(manifest), "files")
    if not a.no_tar:
        tp = os.path.join(a.out, "v3_downloads.tar")
        with tarfile.open(tp, "w") as t:
            for m in manifest:
                t.add(os.path.join(a.out, m["file"]), arcname=m["file"])
            t.add(os.path.join(a.out, "manifest.json"), arcname="manifest.json")
        print("tar:", tp, "%.1f MB" % (os.path.getsize(tp) / 1e6))


if __name__ == "__main__":
    main()
