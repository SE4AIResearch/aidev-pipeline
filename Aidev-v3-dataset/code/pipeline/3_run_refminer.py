"""Step 3: run RefactoringMiner 3.1.6 on the MEASUREMENT SET of every selected PR (snapshot database built by tools/build_snapshot.py).

Measurement set = the PR's single-parent contributed commits listed in table rm_commits (merge commits are excluded by PARENT COUNT, in both groups; the classification and
the measurement use the same immutable contribution list). Each commit is analysed on its own against its actual parent:   RefactoringMiner -c <repo> <sha> -json <file>.
Nothing here derives commits from today's default-branch history, merge-base or head~1.

Per commit the runner verifies: the SHA exists in the clone, its parent count equals the snapshot's, the output is valid JSON, contains exactly that commit and reports no error.
PR status written to data/runs/shard_K.jsonl:
  ok                     every expected commit analysed, valid output          (the only status counted as analysed)
  partial                some commits analysed, some failed / invalid / missing
  error                  clone / fetch failed or no commit could be analysed
  timeout                the PR exceeded --timeout seconds
  skipped                more than --max-commits contributed commits
  membership_inconsistent  a SHA or its parent count disagrees with the snapshot (the PR changed, or the snapshot is stale)
Reuse: a stored raw result is reused only if its commit SHAs equal the expected set exactly and every commit entry is valid (message 'reused_verified').

Parallel: --shard K --of N processes the repositories whose hash falls in shard K. Safe to stop and restart (finished PRs are appended to the shard file and skipped next time).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from common import DATA, RAW, ROOT, RUNS, connect

BIN = ROOT / "tools/RefactoringMiner/bin/RefactoringMiner"
ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
LOCK = threading.Lock()
REMOTE = os.environ.get("V3_REMOTE", "https://github.com/{repo}.git")


def git(repo_dir, *args, timeout=900, check=True):
    p = subprocess.run(["git", "-C", str(repo_dir), *args], capture_output=True, text=True, timeout=timeout, env=ENV)
    if check and p.returncode:
        raise RuntimeError(f"git {' '.join(args[:2])}: {p.stderr.strip()[-300:]}")
    return p.stdout.strip()


def clone(repo, d):
    if (d / ".git").exists():
        shutil.rmtree(d, ignore_errors=True)
    d.parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(["git", "clone", "-q", "--no-checkout", REMOTE.format(repo=repo), str(d)], capture_output=True, text=True, timeout=3600, env=ENV)
    if p.returncode:
        shutil.rmtree(d, ignore_errors=True)
        raise RuntimeError("clone failed (repository deleted, moved or private?): " + p.stderr.strip()[-200:])


def fetch_refs(d, numbers):
    """Fetch refs/pull/<n>/head for all numbers (so the PR's commits exist locally); return the set that could not be fetched."""
    missing = set()
    for i in range(0, len(numbers), 50):
        chunk = numbers[i:i + 50]
        p = subprocess.run(["git", "-C", str(d), "fetch", "-q", "origin", *[f"+refs/pull/{n}/head:refs/aidev/{n}" for n in chunk]], capture_output=True, text=True, timeout=1800, env=ENV)
        if p.returncode:
            for n in chunk:
                q = subprocess.run(["git", "-C", str(d), "fetch", "-q", "origin", f"+refs/pull/{n}/head:refs/aidev/{n}"], capture_output=True, text=True, timeout=900, env=ENV)
                if q.returncode:
                    missing.add(n)
    return missing


def valid_commit_entries(data, expected):
    """-> (set of valid SHAs, problems). A commit entry is valid if it carries its sha, a refactorings list and no error marker."""
    ok, bad = set(), []
    for c in (data or {}).get("commits", []):
        sha = c.get("sha1") or c.get("sha")
        if sha in expected and isinstance(c.get("refactorings"), list) and not c.get("error"):
            ok.add(sha)
        else:
            bad.append(sha)
    return ok, bad


def reusable(pr_id, expected):
    p = RAW / f"{pr_id}.json"
    if not p.exists():
        return False
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return False
    ok, bad = valid_commit_entries(data, expected)
    got = {c.get("sha1") or c.get("sha") for c in data.get("commits", [])}
    return ok == set(expected) and got == set(expected) and not bad


def run_commit(rm_bin, d, sha, timeout):
    out = d.parent / f"{d.name}__{sha}.json"
    try:
        p = subprocess.run([str(rm_bin), "-c", str(d), sha, "-json", str(out)], capture_output=True, text=True, timeout=timeout, env=ENV)
        if p.returncode or not out.exists():
            return None, (p.stdout + p.stderr).strip()[-300:] or "no output file"
        data = json.loads(out.read_text(encoding="utf-8"))
        ok, bad = valid_commit_entries(data, {sha})
        if ok != {sha} or bad:
            return None, "output does not contain exactly the requested commit, or reports an error"
        return [c for c in data["commits"] if (c.get("sha1") or c.get("sha")) == sha][0], ""
    except subprocess.TimeoutExpired:
        raise
    except (ValueError, OSError) as e:
        return None, "invalid JSON output: " + str(e)[:200]
    finally:
        out.unlink(missing_ok=True)


def run_pr(rm_bin, d, pr, expected, parent_counts, timeout, commit_timeout):
    """-> (status, seconds, message). expected = ordered list of SHAs; parent_counts = {sha: count from the snapshot}."""
    t = time.time(); out = RAW / f"{pr['pr_id']}.json"
    results, failures = [], []
    try:
        for sha in expected:
            if timeout and time.time() - t > timeout:
                raise subprocess.TimeoutExpired("RefactoringMiner", timeout)
            if subprocess.run(["git", "-C", str(d), "cat-file", "-e", f"{sha}^{{commit}}"], capture_output=True, env=ENV).returncode:
                failures.append((sha, "commit not in clone")); continue
            parents = git(d, "rev-list", "--parents", "-n", "1", sha, check=False).split()[1:]
            if len(parents) != parent_counts[sha]:
                return "membership_inconsistent", time.time() - t, f"{sha[:10]} has {len(parents)} parents, snapshot says {parent_counts[sha]}"
            ct = min(commit_timeout, max(10, timeout - (time.time() - t))) if timeout else commit_timeout
            try:
                c, why = run_commit(rm_bin, d, sha, ct)
            except subprocess.TimeoutExpired:
                if timeout:
                    raise
                c, why = None, f"commit exceeded safety cap of {commit_timeout}s"      # unlimited mode: give up on this commit only, keep the others
            if c is None:
                failures.append((sha, why))
            else:
                results.append(c)
    except subprocess.TimeoutExpired:
        out.unlink(missing_ok=True)
        return "timeout", time.time() - t, f"stopped after {timeout}s ({len(results)}/{len(expected)} commits done)"
    except Exception as e:
        out.unlink(missing_ok=True)
        return "error", time.time() - t, str(e)[-300:]
    if not results:
        out.unlink(missing_ok=True)
        return "error", time.time() - t, f"no commit could be analysed; first failure: {failures[0][1] if failures else ''}"[:400]
    out.write_text(json.dumps({"pr_id": pr["pr_id"], "expected": expected, "commits": results}), encoding="utf-8")
    if failures:
        return "partial", time.time() - t, f"{len(results)}/{len(expected)} commits analysed; failed: " + "; ".join(f"{s[:10]} ({w[:60]})" for s, w in failures[:5])
    return "ok", time.time() - t, f"{len(results)}/{len(expected)} commits analysed"


def process_repo(a, key, prs, status_file, clone_root, counter, total):
    repo = prs[0]["repo"]
    def log(pr, status, secs, msg):
        rec = dict(pr_id=pr["pr_id"], status=status, seconds=round(secs, 1), message=msg, n_expected=len(pr["expected"]), finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        with LOCK:
            with open(status_file, "a") as f:
                f.write(json.dumps(rec) + "\n")
            counter[0] += 1
            print(f"[{counter[0]}/{total}] {repo}#{pr['pr_number']}: {status} in {secs:.0f}s  {'' if status == 'ok' else msg[:80]}", flush=True)

    todo = []
    for p in prs:
        if reusable(p["pr_id"], p["expected"]):
            log(p, "ok", 0, "reused_verified"); continue
        if a.max_commits and len(p["expected"]) > a.max_commits:
            log(p, "skipped", 0, f"{len(p['expected'])} measurement commits (limit {a.max_commits})"); continue
        todo.append(p)
    if not todo:
        return
    d = clone_root / key.replace("/", "__").replace("@", "__at__")
    try:
        clone(repo, d)
        missing = fetch_refs(d, [p["pr_number"] for p in todo])
    except Exception as e:
        for p in todo:
            log(p, "error", 0, str(e)[-300:])
        return
    try:
        for p in todo:
            if p["pr_number"] in missing:
                log(p, "error", 0, "pull request ref not available on GitHub")
                continue
            s, secs, msg = run_pr(a.bin, d, p, p["expected"], p["parents"], a.timeout, a.commit_timeout)
            log(p, s, secs, msg)
    finally:
        if not a.keep_clones:
            shutil.rmtree(d, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bin", default=str(BIN))
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--of", type=int, default=1, help="number of shards")
    ap.add_argument("--workers", type=int, default=2, help="repositories processed at the same time")
    ap.add_argument("--timeout", type=int, default=600, help="seconds a whole PR may use")
    ap.add_argument("--commit-timeout", type=int, default=300, help="seconds one commit may use")
    ap.add_argument("--max-commits", type=int, default=50, help="skip PRs with more measurement commits than this")
    ap.add_argument("--limit", type=int, help="only run this many PRs (quick test)")
    ap.add_argument("--only-status", help="comma list (e.g. timeout,skipped): re-run exactly the PRs whose latest status is one of these; --timeout 0 / --max-commits 0 mean no limit")
    ap.add_argument("--split-prs", action="store_true", help="one worker per PR instead of per repository (each PR clones its repo separately); PRs are dealt out round-robin over the shards")
    ap.add_argument("--retry-failed", action="store_true", help="also re-run partial / timeout / error / membership_inconsistent")
    ap.add_argument("--clone-dir", default=os.environ.get("V3_CLONES", str(DATA / "clones")))
    ap.add_argument("--keep-clones", action="store_true")
    a = ap.parse_args()
    if not Path(a.bin).exists():
        sys.exit("RefactoringMiner not found. Run ./2_setup_refminer.sh first.")
    RAW.mkdir(parents=True, exist_ok=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    done = {}
    for f in RUNS.glob("shard_*.jsonl"):
        for line in f.read_text().splitlines():
            try:
                r = json.loads(line)
                done[r["pr_id"]] = r["status"]
            except Exception:
                pass
    skip = {"ok", "skipped"} if a.retry_failed else {"ok", "skipped", "partial", "timeout", "error", "membership_inconsistent"}
    only = set(a.only_status.split(",")) if a.only_status else None
    con = connect()
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'rm_commits'").fetchone():
        sys.exit("The database has no rm_commits table: build it with tools/build_snapshot.py first (one supported route).")
    rows = [dict(r) for r in con.execute("SELECT pr_id, repo, pr_number FROM pull_requests WHERE selected = 1 ORDER BY repo, pr_number")]
    exp, par = defaultdict(list), defaultdict(dict)
    for pr_id, oid, pc in con.execute("SELECT pr_id, oid, parent_count FROM rm_commits ORDER BY pr_id, oid"):
        exp[pr_id].append(oid); par[pr_id][oid] = pc
    con.close()
    by_repo = defaultdict(list)
    cand = []
    for r in rows:
        r["expected"], r["parents"] = exp.get(r["pr_id"], []), par.get(r["pr_id"], {})
        if not r["expected"]:
            continue                                   # a selected PR always has a measurement set (build_snapshot checks this)
        if not ((done.get(r["pr_id"]) in only) if only else (done.get(r["pr_id"]) not in skip)):
            continue
        if a.split_prs:
            cand.append(r)
        elif zlib.crc32(r["repo"].encode()) % a.of == a.shard:
            by_repo[r["repo"]].append(r)
    if a.split_prs:
        for i, r in enumerate(cand):
            if i % a.of == a.shard:
                by_repo[f"{r['repo']}@{r['pr_number']}"].append(r)
    todo = sum(len(v) for v in by_repo.values())
    if a.limit:
        keep, n = {}, 0
        for repo, prs in by_repo.items():
            if n >= a.limit:
                break
            keep[repo] = prs[:a.limit - n]
            n += len(keep[repo])
        by_repo, todo = keep, n
    print(f"shard {a.shard}/{a.of}: {todo} pull requests in {len(by_repo)} repositories, {a.workers} workers", flush=True)
    status_file = RUNS / f"shard_{a.shard}.jsonl"
    clone_root = Path(a.clone_dir) / f"shard_{a.shard}"
    counter = [0]
    with ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(process_repo, a, repo, prs, status_file, clone_root, counter, todo) for repo, prs in by_repo.items()]
        for f in as_completed(futs):
            f.result()
    shutil.rmtree(clone_root, ignore_errors=True)
    print("Done. Next: python 4_build_db.py", flush=True)


if __name__ == "__main__":
    main()
