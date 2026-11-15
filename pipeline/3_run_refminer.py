"""Step 3: run RefactoringMiner 3.1.6 on every selected PR that has no result yet.

For each repository: clone it once (full history, no working copy), fetch refs/pull/<n>/head for its PRs, find the commits of
each PR (from where its branch left the default branch up to the PR head) and run `RefactoringMiner -bc <repo> <start> <end>`.
The clone is deleted when the repository is finished, so disk use stays small.  No GitHub token or API is used.

Parallel: --shard K --of N processes the repositories whose hash falls in shard K (one SLURM array task per shard).
Safe to stop and restart: every finished PR is appended to data/runs/shard_K.jsonl and skipped next time.
"""
import argparse
import json
import os
import re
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


def git(repo_dir, *args, timeout=900, check=True):
    p = subprocess.run(["git", "-C", str(repo_dir), *args], capture_output=True, text=True, timeout=timeout, env=ENV)
    if check and p.returncode:
        raise RuntimeError(f"git {' '.join(args[:2])}: {p.stderr.strip()[-300:]}")
    return p.stdout.strip()


def clone(repo, d):
    if (d / ".git").exists():
        shutil.rmtree(d, ignore_errors=True)
    d.parent.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(["git", "clone", "-q", "--no-checkout", f"https://github.com/{repo}.git", str(d)],
                       capture_output=True, text=True, timeout=3600, env=ENV)
    if p.returncode:
        shutil.rmtree(d, ignore_errors=True)
        raise RuntimeError("clone failed (repository deleted, moved or private?): " + p.stderr.strip()[-200:])


def fetch_refs(d, numbers):
    """Fetch refs/pull/<n>/head for all numbers; return the set that could not be fetched."""
    missing = set()
    for i in range(0, len(numbers), 50):
        chunk = numbers[i:i + 50]
        p = subprocess.run(["git", "-C", str(d), "fetch", "-q", "origin",
                            *[f"+refs/pull/{n}/head:refs/aidev/{n}" for n in chunk]],
                           capture_output=True, text=True, timeout=1800, env=ENV)
        if p.returncode:
            for n in chunk:       # one of them is gone: try each on its own
                q = subprocess.run(["git", "-C", str(d), "fetch", "-q", "origin", f"+refs/pull/{n}/head:refs/aidev/{n}"],
                                   capture_output=True, text=True, timeout=900, env=ENV)
                if q.returncode:
                    missing.add(n)
    return missing


def commit_range(d, number, created_at, max_commits):
    head = git(d, "rev-parse", f"refs/aidev/{number}")
    tip = git(d, "rev-list", "-1", f"--before={created_at}", "origin/HEAD", check=False) if created_at else ""
    base = git(d, "merge-base", head, tip, check=False) if tip else ""
    if not base or base == head:
        base = git(d, "rev-parse", f"{head}~1", check=False)
    if not base:
        raise RuntimeError("no parent commit to compare with")
    n = int(git(d, "rev-list", "--count", f"{base}..{head}") or 0)
    if n > max_commits:
        raise ValueError(f"skipped: {n} commits (limit {max_commits})")
    return base, head, n


def run_pr(rm_bin, d, row, timeout, max_commits):
    out = RAW / f"{row['pr_id']}.json"
    t = time.time()
    try:
        base, head, n = commit_range(d, row["pr_number"], row["created_at"], max_commits)
        if n == 0:
            out.write_text('{"commits": []}')
            return "ok", time.time() - t, "no commits in range"
        p = subprocess.run([str(rm_bin), "-bc", str(d), base, head, "-json", str(out)],
                           capture_output=True, text=True, timeout=timeout, env=ENV)
        text = p.stdout + p.stderr
        tail = "\n".join(text.strip().splitlines()[-3:])
        m = re.search(r"Commits: (\d+), Errors: (\d+)", text)
        if m and int(m.group(1)) > 0 and int(m.group(2)) == int(m.group(1)):
            out.unlink(missing_ok=True)
            return "error", time.time() - t, "RefactoringMiner could not analyse any commit: " + tail[-300:]
        if p.returncode == 0 and out.exists():
            return "ok", time.time() - t, tail[-300:]
        out.unlink(missing_ok=True)
        return "error", time.time() - t, tail[-500:]
    except subprocess.TimeoutExpired:
        out.unlink(missing_ok=True)
        return "timeout", time.time() - t, f"stopped after {timeout}s"
    except ValueError as e:
        return "skipped", time.time() - t, str(e)
    except Exception as e:
        return "error", time.time() - t, str(e)[-500:]


def process_repo(a, repo, prs, status_file, clone_root, counter, total):
    def log(pr, status, secs, msg):
        rec = dict(pr_id=pr["pr_id"], status=status, seconds=round(secs, 1), message=msg,
                   finished_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        with LOCK:
            with open(status_file, "a") as f:
                f.write(json.dumps(rec) + "\n")
            counter[0] += 1
            print(f"[{counter[0]}/{total}] {repo}#{pr['pr_number']}: {status} in {secs:.0f}s  {'' if status == 'ok' else msg[:80]}", flush=True)

    d = clone_root / repo.replace("/", "__")
    try:
        t = time.time()
        clone(repo, d)
        missing = fetch_refs(d, [p["pr_number"] for p in prs])
    except Exception as e:
        for p in prs:
            log(p, "error", 0, str(e)[-300:])
        return
    try:
        for p in prs:
            if p["pr_number"] in missing:
                log(p, "error", 0, "pull request ref not available on GitHub")
                continue
            s, secs, msg = run_pr(a.bin, d, p, a.timeout, a.max_commits)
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
    ap.add_argument("--timeout", type=int, default=600, help="seconds RefactoringMiner may use per PR")
    ap.add_argument("--max-commits", type=int, default=50, help="skip PRs with more commits than this")
    ap.add_argument("--limit", type=int, help="only run this many PRs (quick test)")
    ap.add_argument("--language", help="only this language (quick test)")
    ap.add_argument("--label", help="only this label, e.g. pure_human (quick test)")
    ap.add_argument("--retry-failed", action="store_true", help="also re-run timeouts and errors")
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
    skip = {"ok", "skipped"} if a.retry_failed else {"ok", "skipped", "timeout", "error"}
    con = connect()
    q = "SELECT pr_id, repo, pr_number, created_at FROM pull_requests WHERE selected = 1"
    qargs = []
    if a.language:
        q += " AND language = ?"; qargs.append(a.language)
    if a.label:
        q += " AND label = ?"; qargs.append(a.label)
    rows = [dict(r) for r in con.execute(q + " ORDER BY repo, pr_number", qargs)]
    con.close()
    by_repo = defaultdict(list)
    for r in rows:
        if zlib.crc32(r["repo"].encode()) % a.of == a.shard and done.get(r["pr_id"]) not in skip:
            by_repo[r["repo"]].append(r)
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
