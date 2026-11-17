# v6 run plan (JARVIS)

Nothing here has been run on the real data yet. Everything below was tested offline on small emitted outputs (see Tests).

## 0. Before anything
- Create **new** GitHub tokens and revoke the old ones (the old ones were exposed). Put the new ones, one per line, in `~/.gh_tokens` on JARVIS (never print them).
- `scp` the code zip to JARVIS and unpack to `~/aidev-v6` (keep the old `~/aidev-v3-pipeline` untouched until the new run is validated).
- Work folder: `export W=~/labels_v6_work; mkdir -p $W; cp ~/labels_v4_work/prs.csv.gz ~/labels_v4_work/pr_commits.csv.gz $W/; cp -r ~/labels_v4_work/out_v2 $W/` (existing schema-2 commit records are reused; parents are added next).

## 1. Tests (all must pass; needs pandas)
```
cd ~/aidev-v6
python3 labels/tests/test_cases.py && python3 labels/tests/test_verifier.py
python3 tools/test_build_snapshot.py && python3 tools/test_chain.py && python3 tools/test_runner.py
```

## 2. Parent counts and drift check (GitHub, ~hours; 9 tokens = 9 shards)
```
cd ~/aidev-v6/labels/scripts
for k in 0 1 2 3 4 5 6 7 8; do python3 fetch_parents.py --input $W/prs.csv.gz --fetched $W/out_v2 --token-index $k --shard $k --of 9 & done; wait
```
Candidate PRs only (Agent openers and dataset-Human). Records whose head/base/count differ from the sidecar are classified with `parents_source=drift` and are not RM-eligible.

## 3. Classify (strict) and verify
```
python3 classify.py --input $W/prs.csv.gz --fetched $W/out_v2 --dataset-commits $W/pr_commits.csv.gz --strict \
  --result $W/v3_classified.csv --summary $W/v3_classification_summary.txt --commit-audit $W/v3_commit_audit.csv.gz --rm-commits $W/v3_rm_commits.csv.gz --unmapped $W/v3_unmapped_accounts.csv
python3 verify_output.py --classified $W/v3_classified.csv --audit $W/v3_commit_audit.csv.gz --strict      # must print VERIFIED and a full coverage table
python3 fetch_status.py --input $W/prs.csv.gz --out $W/status_out --join $W/v3_classified.csv --result $W/v3_classified_merge.csv
```
The summary shows how many PRs change label under the old rule (sensitivity) and the parent-count source (record / sidecar / none / drift).

## 4. Snapshot (one route, one database)
```
cd ~/aidev-v6/tools
python3 build_snapshot.py --labels $W/v3_classified_merge.csv --rm-commits $W/v3_rm_commits.csv.gz --db ~/aidev-v3-pipeline/data/refminer_v3.db --out $W/snapshot
```
It STOPS if the same GitHub PR is Agent in one source record and Human in another (writes `cross_cohort_conflicts.csv`). After the study decision, rerun with `--conflicts exclude` (both records leave the cohorts and are reported separately).

## 5. RefactoringMiner on the measurement set
```
mkdir -p ~/aidev-v6/pipeline/data && cp $W/snapshot/snapshot.db ~/aidev-v6/pipeline/data/refminer_v3.db
ln -s ~/aidev-v3-pipeline/data/raw ~/aidev-v6/pipeline/data/raw        # old results: reused ONLY where the commit SHAs match the measurement set exactly
cd ~/aidev-v6/pipeline && ./2_setup_refminer.sh                        # or copy ~/aidev-v3-pipeline/tools
```
**First check the CLI once** (the runner uses `RefactoringMiner -c <repo> <sha> -json out.json`, one commit against its actual parent): clone one repository, run that command on one SHA and look at the JSON. Then a pilot: `python3 3_run_refminer.py --limit 200 --timeout 900` and read the statuses. Then `sbatch run_refminer.sbatch` (resubmit until all shards print Done; `--retry-failed` for partial/timeout/error).
```
python3 4_build_db.py          # reports selected / attempted / complete / analysed separately
```

## 6. Tables, verification, bundle
```
bash ~/aidev-v6/tools/collect_on_jarvis.sh      # builds tables 1-12, runs both verifiers, writes SHA256SUMS, makes ~/aidev_v6_bundle.tar.gz
```
Tables 1-8 (source records) and 9-14 (selected unique PRs, RefactoringMiner results, commit accounting, exclusions) come from the same snapshot database; both verifiers must say ALL PASS.

## Tests that exist
| script | what it proves |
|---|---|
| labels/tests/test_cases.py | 41 classification cases incl. merge handling, negation, word boundaries, strict metadata, null/duplicate OIDs |
| labels/tests/test_verifier.py | the verifier FAILS on missing audit rows, blank snapshot flag, wrong counters, invalid pairs, duplicates, zero rows |
| tools/test_build_snapshot.py | selection == independent derivation, conflict stop / exclude, contract and version checks, atomic migration |
| tools/test_runner.py | stub RefactoringMiner on real git repos: merges never analysed, partial/stale/inconsistent never "ok", verified reuse only |
| tools/test_chain.py | snapshot -> loader -> tables -> both independent verifiers -> stats.json -> UI; tampering is detected |
