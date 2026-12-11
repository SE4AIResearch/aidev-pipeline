"""Step 4: merge the shard status files and read the RefactoringMiner results into the snapshot database.
Rebuilds runs / commits / refactorings. A stored result is loaded only if its commit SHAs equal the snapshot's measurement set (table rm_commits) exactly; otherwise the PR is
recorded as membership_inconsistent and not counted as analysed. Sets per PR: attempted, rm_complete (status ok), analysed (ok with every expected commit loaded, OR partial with at least one commit loaded)."""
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


def load_file(con, pr_id, data, expected):
    n = 0
    for c in data.get("commits", []):
        sha = c.get("sha1") or c.get("sha")
        if sha not in expected:
            continue
        refs = []
        for r in c.get("refactorings", []):
            lf, ll = first_loc(r.get("leftSideLocations"))
            rf, rl = first_loc(r.get("rightSideLocations"))
            if file_language(rf or lf) is None:          # keep files of the seven study languages only
                EXCLUDED[0] += 1
                continue
            refs.append((r, lf, ll, rf, rl))
        con.execute("INSERT OR REPLACE INTO commits VALUES (?,?,?,?,?)", (pr_id, sha, c.get("url"), len(refs), c.get("duration")))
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
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'rm_commits'").fetchone():
        raise SystemExit("The database has no rm_commits table: build it with tools/build_snapshot.py first.")
    latest = {}
    for f in sorted(RUNS.glob("shard_*.jsonl")):
        for line in f.read_text().splitlines():
            try:
                r = json.loads(line)
            except Exception:
                continue
            latest[r["pr_id"]] = r                       # a later line (retry) replaces an earlier one
    expected = {}
    for pr_id, oid in con.execute("SELECT r.pr_id, r.oid FROM rm_commits r JOIN pull_requests p USING (pr_id) WHERE p.selected = 1"):
        expected.setdefault(pr_id, set()).add(oid)
    con.execute("DELETE FROM runs")
    con.execute("DELETE FROM refactorings")
    con.execute("DELETE FROM commits")
    total = files = 0
    final = {}
    for pr_id, r in latest.items():
        if pr_id not in expected:
            continue
        status, msg = r["status"], r.get("message")
        if status in ("ok", "partial"):
            p = RAW / f"{pr_id}.json"
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                got = {c.get("sha1") or c.get("sha") for c in data.get("commits", [])}
                if status == "partial":
                    if not got or not got <= expected[pr_id]:
                        status, msg = "invalid_output", "partial result file has no commits or commits outside the measurement set"
                    else:
                        total += load_file(con, pr_id, data, expected[pr_id]); files += 1   # analysed from the commits that passed only
                elif got != expected[pr_id]:
                    status, msg = "membership_inconsistent", f"stored result has {len(got)} commits, the snapshot's measurement set has {len(expected[pr_id])}"
                else:
                    total += load_file(con, pr_id, data, expected[pr_id]); files += 1
            except (OSError, ValueError) as e:
                status, msg = "invalid_output", f"result file unreadable: {str(e)[:150]}"
        final[pr_id] = status
        con.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)", (pr_id, status, r.get("seconds"), msg, r.get("finished_at")))
    con.execute("UPDATE pull_requests SET status = COALESCE((SELECT u.status FROM runs u WHERE u.pr_id = pull_requests.pr_id), 'not run') WHERE selected = 1")
    con.execute("""UPDATE pull_requests SET
        n_commits = (SELECT COUNT(*) FROM commits c WHERE c.pr_id = pull_requests.pr_id),
        n_ref = (SELECT COUNT(*) FROM refactorings r WHERE r.pr_id = pull_requests.pr_id) WHERE selected = 1""")
    con.execute("UPDATE pull_requests SET attempted = (pr_id IN (SELECT pr_id FROM runs)), rm_complete = (status = 'ok'), "
                "analysed = ((status = 'ok' AND n_commits = n_rm_eligible AND n_commits > 0) OR (status = 'partial' AND n_commits > 0)) WHERE selected = 1")
    con.commit()
    counts = {s: n for s, n in con.execute("SELECT status, COUNT(*) FROM runs GROUP BY 1")}
    sel = con.execute("SELECT COUNT(*), SUM(attempted), SUM(rm_complete), SUM(analysed) FROM pull_requests WHERE selected = 1").fetchone()
    print(f"Runs: {counts}")
    print(f"selected {sel[0]:,} | attempted {sel[1]:,} | complete (status ok) {sel[2]:,} | analysed (ok, or partial with at least one commit loaded) {sel[3]:,}")
    print(f"Left out {EXCLUDED[0]:,} refactorings in files of other languages")
    print(f"Loaded {total:,} refactorings from {files:,} PRs into {con.execute('PRAGMA database_list').fetchone()[2]}")


if __name__ == "__main__":
    main()
