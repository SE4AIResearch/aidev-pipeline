"""Step 4: merge the shard status files and read the RefactoringMiner JSON files into the database.
Safe to run any time (also while step 3 is still running); it rebuilds the commits and refactorings tables."""
import json
from common import EXT_LANGUAGE, RAW, RUNS, connect


EXCLUDED = [0]


def file_language(path):
    if not path:
        return None
    i = path.rfind(".")
    return EXT_LANGUAGE.get(path[i:].lower()) if i >= 0 else None


def first_loc(locs):
    for l in locs or []:
        return l.get("filePath"), l.get("startLine")
    return None, None


def load_file(con, pr_id, path):
    data = json.loads(path.read_text(encoding="utf-8"))
    n = 0
    for c in data.get("commits", []):
        sha = c.get("sha1") or c.get("sha")
        refs = []
        for r in c.get("refactorings", []):
            lf, ll = first_loc(r.get("leftSideLocations"))
            rf, rl = first_loc(r.get("rightSideLocations"))
            if file_language(rf or lf) is None:          # keep Java, Kotlin, Python, JavaScript files only
                EXCLUDED[0] += 1
                continue
            refs.append((r, lf, ll, rf, rl))
        con.execute("INSERT OR REPLACE INTO commits VALUES (?,?,?,?,?)",
                    (pr_id, sha, c.get("url"), len(refs), c.get("duration")))
        for r, lf, ll, rf, rl in refs:
            t = r.get("type") or "Unknown"
            op, _, el = t.partition(" ")
            con.execute("""INSERT INTO refactorings (pr_id,sha,type,operation,element,description,left_file,left_line,
                           right_file,right_line,file_language) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                        (pr_id, sha, t, op, el, r.get("description"), lf, ll, rf, rl, file_language(rf or lf)))
            n += 1
    return n


def main():
    con = connect()
    latest = {}
    for f in sorted(RUNS.glob("shard_*.jsonl")):
        for line in f.read_text().splitlines():
            try:
                r = json.loads(line)
            except Exception:
                continue
            latest[r["pr_id"]] = r                       # a later line (retry) replaces an earlier one
    known = {r[0] for r in con.execute("SELECT pr_id FROM pull_requests WHERE selected = 1")}
    con.execute("DELETE FROM runs")
    con.executemany("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)",
                    [(r["pr_id"], r["status"], r["seconds"], r["message"], r["finished_at"]) for r in latest.values() if r["pr_id"] in known])
    con.execute("DELETE FROM refactorings")
    con.execute("DELETE FROM commits")
    total = files = 0
    for pr_id, r in latest.items():
        if r["status"] != "ok" or pr_id not in known:
            continue
        p = RAW / f"{pr_id}.json"
        if not p.exists():
            continue
        try:
            total += load_file(con, pr_id, p)
            files += 1
        except (ValueError, json.JSONDecodeError) as e:
            print(f"skipped {p.name}: {e}")
    con.execute("UPDATE pull_requests SET status = COALESCE((SELECT u.status FROM runs u WHERE u.pr_id = pull_requests.pr_id), 'not run') WHERE selected = 1")
    con.execute("""UPDATE pull_requests SET
        n_commits = (SELECT COUNT(*) FROM commits c WHERE c.pr_id = pull_requests.pr_id),
        n_ref = (SELECT COUNT(*) FROM refactorings r WHERE r.pr_id = pull_requests.pr_id) WHERE selected = 1""")
    con.commit()
    counts = {s: n for s, n in con.execute("SELECT status, COUNT(*) FROM runs GROUP BY 1")}
    print(f"Runs: {counts}")
    print(f"Left out {EXCLUDED[0]:,} refactorings in files of other languages (TypeScript, C#, ...)")
    print(f"Loaded {total:,} refactorings from {files:,} PRs into {con.execute('PRAGMA database_list').fetchone()[2]}")


if __name__ == "__main__":
    main()
