# Reproducing the AIDev v3 refactoring study, from scratch to RQ4

This is the one guide. It follows the study in the order it was run. Every step says what to run and, in one line, what you get.

**Two ways to use it**
- **Full rerun:** do steps 1 to 14. Steps 2 and 6 need a Slurm cluster, GitHub tokens and days of compute.
- **Quick check from the released data:** download the database from the website, skip to step 8 (tables) and step 10 (RQs).

GitHub data changes over time (repositories move or are deleted). A fresh full rerun can differ slightly from the published numbers. The released data files reproduce them exactly.

## Contents
1. Set up the folders and tools
2. Get the main dataset
3. Classify every PR (Agent, Human, Hybrid, Unclassified)
4. Build the snapshot database
5. Install RefactoringMiner 3.1.6
6. Run RefactoringMiner
6a. The RefactoringMiner code we use
7. Load the results into the database
8. Build Tables 1 to 12 (Statistics page)
9. Authorship check (the 1,141 Human PRs)
10. RQ1 to RQ4
11. Check your numbers
12. Versions used
13. Which script does what

---

## 1. Set up the folders and tools

Download the code from the website (Database tab, Scripts section, `aidev-v3-code.zip`) and unzip it in your home folder. It creates `~/aidev-v6` with everything the steps below use:
```bash
unzip aidev-v3-code.zip -d ~                   # creates ~/aidev-v6/{labels,pipeline,tools,sql,rq1,rq2,rq3,rq4}
R=~/aidev-v6 && cd $R
mkdir -p ~/aidev-v3-data                       # the dataset goes here (step 2)
python3 -m venv ~/aidev/.venv && source ~/aidev/.venv/bin/activate
pip install numpy==2.0.2 pandas==2.3.3 pyarrow==21.0.0 scipy==1.13.1
```
Run every command from `~/aidev-v6` unless a step says `cd`. The scripts' default paths point here.
GitHub tokens: put one token per line in `~/.gh_tokens` (read access to public repositories is enough). Fetch steps use one token per worker. Tokens are never printed.

**Output:** the folders exist and `python3 -c "import numpy, pandas, pyarrow, scipy"` runs without an error.

## 2. Get the main dataset

Download these files from the AIDev dataset on Hugging Face (https://huggingface.co/datasets/hao-li/AIDev, author Hao Li) into `~/aidev-v3-data`:
`all_pull_request.parquet`, `human_pull_request.parquet`, `pr_commits.parquet`.

**Output:** 939,409 pull requests in the two PR files (all agent PRs plus the human baseline PRs).

## 3. Classify every PR

The rules: **Agent** = an identified coding agent opened the PR and every contributed commit (merge commits included) has that agent as primary author. **Human** = the dataset's Human label, kept; a stricter "screened" tier also needs a human opener, complete commit evidence and no detectable AI production evidence. **Hybrid** = confirmed human and AI contributions. **Unclassified** = evidence not sufficient. Details: `labels/README.txt`.

One script runs the whole classification (resumable; run it again if interrupted):
```bash
cd $R/labels/scripts
V=~/aidev-v3-data N=9 W=~/labels_work bash run_labels.sh
```
`N` = number of workers = number of tokens used. It runs, in order: `prep_input.py` (all PRs with full text), `export_dataset_commits.py`, `fetch_commits.py` (every commit of every PR from GitHub), `fetch_parents.py`, `classify.py --strict`, `fetch_status.py` (current merge status), and the join.

**Output:** `~/labels_work/v3_classified_merge.csv` (one label and subtype per PR), `v3_rm_commits.csv.gz` (the commits RefactoringMiner will analyse), `v3_classification_summary.txt`.

## 4. Build the snapshot database

Selects the PRs for RefactoringMiner: seven languages (Java, Kotlin, Python, TypeScript, JavaScript, C, C++), complete commit evidence, at least one single-parent commit, Agent or dataset-Human.
```bash
cd $R/tools
python3 build_snapshot.py --labels ~/labels_work/v3_classified_merge.csv \
  --rm-commits ~/labels_work/v3_rm_commits.csv.gz \
  --db $R/pipeline/data/refminer_v3.db --out ~/labels_work/snapshot
```
**Output:** `refminer_v3.db` with 40,431 selected PRs (36,062 Agent, 4,369 Human) and a hashed `snapshot/manifest.json`.

## 5. Install RefactoringMiner 3.1.6
```bash
cd $R/pipeline && bash 2_setup_refminer.sh
```
Needs Java 17 or newer and git (the study ran with the cluster's JDK 23 module).

**Output:** `pipeline/tools/RefactoringMiner/bin/RefactoringMiner` and "Installed RefactoringMiner 3.1.6".

## 6. Run RefactoringMiner

Each selected commit is analysed against its own parent. Runs in 10 shards, safe to stop and restart.
```bash
cd $R/pipeline && mkdir -p logs
sbatch run_refminer.sbatch                     # first run: --timeout 900 --commit-timeout 300 --max-commits 50
# when all shards print "Done", re-run the PRs that timed out or were skipped, with no limits:
sbatch run_refminer_rerun.sbatch               # --only-status timeout,skipped --timeout 0 --max-commits 0
```
Edit the `module load` and partition lines in the `.sbatch` files for your cluster. Without Slurm, run one shard directly: `python3 3_run_refminer.py --shard 0 --of 1 --workers 3`.

**Output:** `pipeline/data/runs/shard_*.jsonl` (one status per PR) and `pipeline/data/raw/` (one RefactoringMiner JSON per PR).

## 6a. The RefactoringMiner code we use

Everything that touches RefactoringMiner is in six small files (also downloadable from the website, Database tab): `3_run_refminer.py` (the runner), `4_build_db.py` (loads the results), `common.py` (paths and database schema), `2_setup_refminer.sh` (installs version 3.1.6), `run_refminer.sbatch` and `run_refminer_rerun.sbatch` (Slurm jobs).

What the runner does for each repository, in order:
1. `git clone --no-checkout https://github.com/<repo>` (no files are checked out).
2. `git fetch origin +refs/pull/<n>/head:refs/aidev/<n>` for every selected PR, so the PR's commits exist locally even if the branch was deleted.
3. For every commit in the PR's measurement set (single-parent contributed commits, from the `rm_commits` table): check the commit exists, check its parent count equals the snapshot's, then run RefactoringMiner on that one commit against its own parent:
```bash
RefactoringMiner -c <clone folder> <commit sha> -json <output>.json
```
4. Accept the output only if it is valid JSON, contains exactly that commit and reports no error. The PR's commits are written to `data/raw/<pr_id>.json`.
5. Write one status per PR to `data/runs/shard_K.jsonl`: `ok` (every commit analysed), `partial`, `error`, `timeout`, `skipped` (more than `--max-commits` commits) or `membership_inconsistent` (the PR no longer matches the snapshot).

The core of it (from `3_run_refminer.py`, shortened):
```python
BIN = ROOT / "tools/RefactoringMiner/bin/RefactoringMiner"        # installed by 2_setup_refminer.sh

def run_commit(rm_bin, d, sha, timeout):
    out = d.parent / f"{d.name}__{sha}.json"
    p = subprocess.run([str(rm_bin), "-c", str(d), sha, "-json", str(out)],
                       capture_output=True, text=True, timeout=timeout, env=ENV)
    data = json.loads(out.read_text(encoding="utf-8"))
    ok, bad = valid_commit_entries(data, {sha})                    # exactly this commit, no error
    return [c for c in data["commits"] if (c.get("sha1") or c.get("sha")) == sha][0]

# per PR: for each sha in the measurement set
#   git cat-file -e <sha>^{commit}                 -> commit must exist in the clone
#   git rev-list --parents -n 1 <sha>              -> parent count must equal the snapshot's
#   run_commit(...)                                -> one RefactoringMiner call per commit
```
Settings: `--timeout 900` per PR and `--commit-timeout 300` per commit and `--max-commits 50` in the first run; the re-run of timed-out and skipped PRs uses `--timeout 0 --max-commits 0 --commit-timeout 14400` (no PR limit, no commit-count limit, 4 hours safety cap per commit). Re-running is safe: a stored result is reused only if its commit SHAs equal the snapshot's set exactly.

Try one commit by hand:
```bash
git clone -q --no-checkout https://github.com/<owner>/<repo> repo && cd repo
git fetch -q origin +refs/pull/<number>/head:refs/aidev/<number>
$R/pipeline/tools/RefactoringMiner/bin/RefactoringMiner -c . <commit sha> -json out.json
```

## 7. Load the results into the database
```bash
cd $R/pipeline && python3 4_build_db.py
```
**Output:** 40,431 selected, **40,239 analysed (99.53%)**, 192 errors, 0 pending; tables `refactorings`, `commits`, `runs` are filled.

## 8. Build Tables 1 to 12 (Statistics page)
```bash
cd $R/tools && python3 build_tables.py --db $R/pipeline/data/refminer_v3.db --out ~/tables
python3 make_stats_json.py --tables-dir ~/tables --out ~/stats.json     # only for the web viewer
```
(`bash $R/sql/run_all.sh <db> <out>` gives the same CSV files from plain SQL.)

**Output:** `table_01_*.csv` to `table_12_*.csv`; Table 9 total 40,431; Tables 10 to 12 analysed 40,239 (Agent 35,922, Human 4,317).

## 9. Authorship check (the 1,141 Human PRs)
```bash
cd $R/rq3 && python3 authorship_check.py --db $R/pipeline/data/refminer_v3.db --out ~/authorship
```
**Output:** `human_1141_ids.csv` (1,141 PRs) and `excluded_326.csv` (37 agent_primary_author, 193 ai_evidence, 73 unresolved_primary_author, 23 opener_automation).

## 10. RQ1 to RQ4

All four use the 11,348 PRs that RefactoringMiner analysed with at least one refactoring: 10,207 Agent and 1,141 Human. `V=~/aidev-v3-data`, `DB=$R/pipeline/data/refminer_v3.db`.

### RQ1: refactoring keywords in the title and description
Copy the released `rq1_analysed_prs.csv` and `rq1_filled_text.csv` (website, RQ1 downloads) into `$R/rq1/out`. They fix the 11,348 PRs and the PR text already fetched from GitHub.
```bash
cd $R/rq1 && python3 rq1_run_all.py --db $DB --v3 $V --out out --no-github
```
Without the two files the script builds the population from the database (1,467 Human PRs, before the authorship check) and fetches empty texts from GitHub. Use `--no-exact` to skip the exact-match sensitivity run.

**Output:** `out/rq1_summary.csv`, `rq1_keyword_hits.csv`, `rq1_pr_matches.csv` and `rq1_keyword_table.html`: how often each refactoring keyword appears in Agent and Human PR titles and descriptions.

### RQ2: quality attributes and code smells
```bash
cd $R/rq2 && python3 rq2_run_all.py --v3 $V --rq1 $R/rq1/out --out out
```
**Output:** `out/rq2_keyword_table.html` and the CSV tables: which quality attributes and code smells the titles and descriptions mention.

### RQ3: refactoring operations
RQ3 needs each PR's size (additions, deletions, changed files, commits) from GitHub. Most of it comes from the RQ4 fetch (RQ4, command 1 below), so run that first; then fetch the rest and run RQ3:
```bash
cd $R/rq4 && sbatch --export=ALL,N=16 rq4_fetch.sbatch         # sizes for the merged PRs (same fetch as RQ4 command 1)
cd $R/rq3 && sbatch rq3_size_fetch.sbatch                       # the remaining PRs (4 workers; skips PRs already in rq4_fetch)
python3 rq3_run_all.py --db $DB --v3 $V --human-ids ~/authorship/human_1141_ids.csv \
  --size-dirs $R/rq4/rq4_fetch,$R/rq3/rq3_size --out out
```
Defaults, keep them to match the paper: `--seed 42 --boot 5000 --strata-draws 1000 --min-matched 20 --min-repos 5 --min-valid-share 0.9 --min-unique 20`.

**Output:** `out/rq3_pr_counts.csv` (10,207 Agent and 1,141 Human PRs), tables A to G (`rq3_A_top10.csv` … `rq3_G_matched.csv`) and `rq3_tables.html`.

### RQ4: code review effort (merged PRs)
Three GitHub fetches, one after the other (16 workers, one token each, resumable), then the analysis:
```bash
cd $R/rq4
sbatch --export=ALL,N=16 rq4_fetch.sbatch      # 1. PR details, reviews, comments  -> rq4_fetch/
sbatch --export=ALL,N=16 rq4_fetch2.sbatch     # 2. review-request events          -> rq4_events/
sbatch --export=ALL,N=16 rq4_fetch3.sbatch     # 3. author of every comment/review -> rq4_fetch3/
python3 rq4_run_all.py --db $DB --v3 $V --fetched rq4_fetch --events rq4_events --authors rq4_fetch3 \
  --human-ids ~/authorship/human_1141_ids.csv --out out
```
(The `rq4_fetch*_extra.py` scripts do the same fetches for the 108 merged PRs that had no merge date in the database.)

**Output:** `out/rq4_table.csv` (ten effort measures, Mann-Whitney U, Cliff's delta, Holm-adjusted p), `rq4_pr_metrics.csv` (6,156 Agent and 913 Human merged PRs), plus the churn-quartile, per-agent and no-independent-review tables. 7,107 merged PRs in the population; 38 are left out because GitHub returned no usable data (35 no data, 3 no author data).

## 11. Check your numbers
```bash
python3 - <<'PY'
import sqlite3; c = sqlite3.connect('/path/to/refminer_v3.db')   # use your database path
q = lambda s: c.execute(s).fetchone()[0]
print('selected', q('select count(*) from pull_requests where selected=1'), '(expect 40431)')
print('analysed', q('select count(*) from pull_requests where selected=1 and analysed=1'), '(expect 40239)')
print('errors  ', q("select count(*) from pull_requests where selected=1 and status='error'"), '(expect 192)')
PY
```
Expected group sizes: RQ1 to RQ3 10,207 Agent and 1,141 Human; RQ4 analysed 6,156 Agent and 913 Human (`rq3_pr_counts.csv` and `rq4_pr_metrics.csv` have a `group` column). All p-values below 0.001 are reported as "< 0.001".

## 12. Versions used

| Tool | Version |
|---|---|
| Python | 3.9.18 |
| numpy / pandas / pyarrow / scipy | 2.0.2 / 2.3.3 / 21.0.0 / 1.13.1 |
| SQLite (Python module) | 3.34.1 |
| git | 2.43.0 |
| Java for RefactoringMiner | 23 (cluster module) |
| RefactoringMiner | 3.1.6 |

Not run by the authors of this guide step by step: steps 2, 3, 6 and the GitHub fetches in RQ3/RQ4 depend on your cluster and tokens. The commands come straight from the scripts' own options and run files.

## 13. Which script does what

Main = needed for the study. Optional = helpers. Everything is in `aidev-v3-code.zip`; each script can also be downloaded on its own from the website (Database tab, Scripts).

### Step 2: Classify the PRs

| Script | | What it does |
|---|---|---|
| `labels/scripts/run_labels.sh` | Main | Runs the whole classification in the right order. Start here. |
| `labels/scripts/prep_input.py` | Main | Lists every PR with its full text (called by run_labels.sh). |
| `labels/scripts/export_dataset_commits.py` | Main | Writes the dataset’s own commit table as a fallback. |
| `labels/scripts/fetch_commits.py` | Main | Downloads every commit of every PR from GitHub. |
| `labels/scripts/fetch_parents.py` | Main | Adds the parent count of every commit (finds merge commits). |
| `labels/scripts/identity.py` | Main | Maps GitHub accounts to coding agents and automation (used by the classifier). |
| `labels/scripts/classify.py` | Main | Applies the Agent / Human / Hybrid / Unclassified rules. |
| `labels/scripts/fetch_status.py` | Main | Reads the current merge status of every PR from GitHub and joins it. |
| `labels/scripts/merge_cases.py` | Optional | Shows how merge commits change the labels. |
| `labels/scripts/review_sample.py` | Optional | Draws a random sample of PRs for manual review. |
| `labels/scripts/subset_prs.py` | Optional | Cuts a subset of the PR list by PR id. |

### Step 3: Select the PRs

| Script | | What it does |
|---|---|---|
| `tools/build_snapshot.py` | Main | Selects the PRs for RefactoringMiner and builds the database. |

### Step 4: Run RefactoringMiner

| Script | | What it does |
|---|---|---|
| `pipeline/2_setup_refminer.sh` | Main | Installs RefactoringMiner 3.1.6. |
| `pipeline/3_run_refminer.py` | Main | Clones each repository and runs RefactoringMiner on every commit. |
| `pipeline/run_refminer.sbatch` | Main | Slurm job: runs 3_run_refminer.py in 10 shards. |
| `pipeline/run_refminer_rerun.sbatch` | Main | Slurm job: re-runs the PRs that timed out, with no limits. |
| `pipeline/common.py` | Main | Paths and the database layout shared by the pipeline. |

### Step 5: Load the results

| Script | | What it does |
|---|---|---|
| `pipeline/4_build_db.py` | Main | Loads the RefactoringMiner results into the database. |

### Step 6a: Statistics tables

| Script | | What it does |
|---|---|---|
| `tools/build_tables.py` | Main | Builds Tables 1 to 12 from the database. |
| `sql/run_all.sh` | Optional | Same 12 tables with plain SQL. |
| `sql/make_tables.py` | Optional | Runs the 12 SQL files (used by run_all.sh). |
| `sql/table_01 to table_12 (.sql)` | Optional | One SQL query per table. |
| `tools/make_stats_json.py` | Optional | Turns the tables into stats.json for the web page. |

### Step 6b: RQ1

| Script | | What it does |
|---|---|---|
| `rq1/rq1_run_all.py` | Main | RQ1: counts refactoring keywords in titles and descriptions. |

### Step 6c: RQ2

| Script | | What it does |
|---|---|---|
| `rq2/rq2_run_all.py` | Main | RQ2: finds quality attributes and code smells in the text. |

### Step 6d: Authorship check

| Script | | What it does |
|---|---|---|
| `rq3/authorship_check.py` | Main | Keeps the Human PRs with no detectable AI involvement. |

### Step 6e: RQ3

| Script | | What it does |
|---|---|---|
| `rq3/rq3_run_all.py` | Main | RQ3: compares refactorings per PR and per commit (tables A to G). |
| `rq3/rq3_size_fetch.py` | Main | Downloads PR size (lines, files, commits) from GitHub. |
| `rq3/rq3_size_fetch.sbatch` | Main | Slurm job for rq3_size_fetch.py. |
| `rq3/rq3_biggest_prs.py` | Optional | Lists the biggest PRs by size and by refactorings. |
| `rq3/rq3_classify_biggest.py` | Optional | Looks up what the biggest PRs are (via GitHub). |
| `rq3/rq3_extreme_prs_check.py` | Optional | Checks extreme PRs for generated or vendored files. |

### Step 6f: RQ4

| Script | | What it does |
|---|---|---|
| `rq4/rq4_fetch.py` | Main | Downloads reviews, comments and size of merged PRs from GitHub. |
| `rq4/rq4_fetch.sbatch` | Main | Slurm job for rq4_fetch.py (16 shards). |
| `rq4/rq4_fetch2.py` | Main | Downloads the review-request events. |
| `rq4/rq4_fetch2.sbatch` | Main | Slurm job for rq4_fetch2.py. |
| `rq4/rq4_fetch3.py` | Main | Downloads who wrote every comment and review (to leave out PR authors and bots). |
| `rq4/rq4_fetch3.sbatch` | Main | Slurm job for rq4_fetch3.py. |
| `rq4/rq4_run_all.py` | Main | RQ4: computes ten review-effort measures and the statistics. |
| `rq4/rq4_fetch_extra.py` | Optional | Same fetch for the 108 merged PRs with no merge date. |
| `rq4/rq4_fetch2_extra.py` | Optional | Same events fetch for those 108 PRs. |

### Step +: Extras

| Script | | What it does |
|---|---|---|
| `tools/lang_report.py` | Optional | Per-language refactoring counts and top-10 types. |
| `tools/rerun_estimate.py` | Optional | Estimates the cost of re-running timed-out PRs. |
| `tools/template_check.py` | Optional | Counts PR descriptions that use a Refactor checkbox template. |
| `tools/compare_versions.py` | Optional | Compares two AIDev dataset folders. |
| `tools/compare_v3_v5.py` | Optional | Compares AIDev v3 with v5. |
| `tools/collect_on_jarvis.sh` | Optional | Bundles database, tables and checks after a full run. |
| `tools/repo_count_by_id.py` | Optional | Counts repositories for a list of PR ids. |
| `pipeline/6_ui.py` | Optional | Local web page to browse the PRs and refactorings. |
