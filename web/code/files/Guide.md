# AIDev v3 Refactoring Study — Replication Package

Reproduce every published result of the AIDev v3 study: **Agent vs Human pull requests (PRs)**, the refactorings
detected by **RefactoringMiner 3.1.6**, **Tables 1–12** and the research questions **RQ1–RQ4**.

**Website:** https://agentic-refactoring.onrender.com (Replication Package tab)

---

## Contents

1. [Quick start](#1-quick-start)
2. [Which route do you need?](#2-which-route-do-you-need)
3. [Requirements](#3-requirements)
4. [Files](#4-files)
5. [Route A — reproduce the published results](#5-route-a--reproduce-the-published-results)
6. [Expected results](#6-expected-results)
7. [Route B — re-collect the GitHub data (optional)](#7-route-b--re-collect-the-github-data-optional)
8. [Route C — full rebuild from the AIDev dataset](#8-route-c--full-rebuild-from-the-aidev-dataset)
9. [Differences that are not errors](#9-differences-that-are-not-errors)

---

## 1. Quick start

Reproduce and check all published results with one script (no GitHub account needed):

```bash
curl -L -o run_route_a.sh https://agentic-refactoring.onrender.com/code/files/run_route_a.sh
bash run_route_a.sh
```

It downloads everything into `~/aidev-v3-replication`, runs every step of
[route A](#5-route-a--reproduce-the-published-results) and ends with **PASS** or **FAIL** for every output file.

**Run time:** about **3 minutes** on a laptop (tested on a MacBook Air with Python 3.13), plus the download time for
about 0.2 GB from the website and the two AIDev files from Hugging Face. Every step prints its elapsed time.

---

## 2. Which route do you need?

| Route | What it does | GitHub needed? | Status |
|---|---|:---:|---|
| **A. Reproduce the published results** *(recommended)* | Rebuilds Tables 1–12 and RQ1–RQ4 from the released, frozen files and checks them against the published outputs | No | Tested end to end |
| **B. Re-collect the GitHub data** | Rebuilds the PR-size and review data used by RQ3 and RQ4 from GitHub | Yes | Commands as they were run |
| **C. Full rebuild** | Re-classifies every PR, re-selects the PRs and re-runs RefactoringMiner | Yes, plus a Slurm cluster | Commands as they were run (days of cluster time) |

> **Note** — Routes B and C collect data from GitHub again. GitHub content changes over time (PRs are edited, deleted
> or made private), so their numbers can differ slightly from the paper. **Use route A to verify the published numbers.**

---

## 3. Requirements

| Needed for | Requirement |
|---|---|
| All routes | **Python 3.11 or newer** (tested on 3.13), `curl`, `unzip`, `gunzip`, about 3 GB of free disk space |
| All routes | Python packages from `requirements.txt` (tested: pandas 3.1.0, numpy 2.5.4, scipy 1.18.1, pyarrow 26.0.0; these versions need Python 3.11+) |
| Routes B and C | GitHub tokens, one per line in `~/.gh_tokens` |
| Route C | Java and a Slurm cluster |

Install the Python packages:

```bash
python3 -m venv aidev-venv
source aidev-venv/bin/activate
pip install -r requirements.txt
```

---

## 4. Files

| File | Contents | Download |
|---|---|---|
| `aidev-v3-code.zip` | All scripts, this guide (`Guide.md`), `run_route_a.sh`, `requirements.txt`, `SHA256SUMS.txt`, and the published outputs in `reference/` | [aidev-v3-code.zip](https://agentic-refactoring.onrender.com/code/aidev-v3-code.zip) · [checksum](https://agentic-refactoring.onrender.com/code/files/aidev-v3-code.zip.sha256) |
| `v3_full.db.gz` | The **full** study database: all 939,409 AIDev v3 PRs, their labels, the RefactoringMiner runs, commits and 199,084 refactorings | [v3_full.db.gz](https://agentic-refactoring.onrender.com/download/v3_full.db.gz) |
| `aidev_github_data.zip` | The frozen GitHub data used in the paper (PR size, PR details and reviews, review-request events, comment and review authors) | [aidev_github_data.zip](https://agentic-refactoring.onrender.com/code/files/data/aidev_github_data.zip) |
| `all_pull_request.parquet`<br>`human_pull_request.parquet` | PR titles and descriptions from the AIDev dataset (Hugging Face `hao-li/AIDev`, revision `68ed5f4b80d27a9e057fc57567f38bd322ac73ec`) | [Hugging Face](https://huggingface.co/datasets/hao-li/AIDev/tree/68ed5f4b80d27a9e057fc57567f38bd322ac73ec) |

**Which database?** Use the **full database** (`v3_full.db.gz`) for every route. The filtered databases on the website
(analysed, RQ1–RQ3, RQ4, Agent, Human, per language) are for browsing only: they do not contain the whole source
population, so they cannot reproduce the totals of Tables 1–12.

**Which AIDev files?** Only the two parquet files above, from the pinned revision. Other AIDev files (for example the
commit parquet) are not needed.

**Checksums.** The SHA-256 of `aidev-v3-code.zip` is published next to its download button and in
[`aidev-v3-code.zip.sha256`](https://agentic-refactoring.onrender.com/code/files/aidev-v3-code.zip.sha256) (a zip cannot contain its own
checksum). Inside the zip, `SHA256SUMS.txt` lists the SHA-256 of every other input file (the database, the GitHub data
and the two AIDev files). `run_route_a.sh` checks all of them automatically.

---

## 5. Route A — reproduce the published results

`run_route_a.sh` runs all of the steps below in order (about 3 minutes plus downloads). They are shown here one by one so each can be understood or run
on its own. Every step writes only inside `$R`.

### Step 0 — Set the folders

```bash
R=~/aidev-v3-replication          # everything goes here
C=$R/code                         # the scripts
V=$R/aidev_v3                     # the two AIDev parquet files
DB=$R/v3_full.db                  # the full study database
G=$R/github_data                  # the frozen GitHub data
O=$R/out                          # all outputs

mkdir -p $R $V $G $O/rq1 $O/rq2 $O/authorship $O/rq3 $O/rq4 $O/tables
```

> The analysis scripts do **not** create their output folders, so the `mkdir -p` line is required.

### Step 1 — Download the files

```bash
cd $R
SITE=https://agentic-refactoring.onrender.com
HF=https://huggingface.co/datasets/hao-li/AIDev/resolve/68ed5f4b80d27a9e057fc57567f38bd322ac73ec

curl -L -o aidev-v3-code.zip      $SITE/code/aidev-v3-code.zip
curl -L -o aidev-v3-code.zip.sha256  $SITE/code/files/aidev-v3-code.zip.sha256
curl -L -o v3_full.db.gz          $SITE/download/v3_full.db.gz
curl -L -o aidev_github_data.zip  $SITE/code/files/data/aidev_github_data.zip
curl -L -o $V/all_pull_request.parquet    $HF/all_pull_request.parquet
curl -L -o $V/human_pull_request.parquet  $HF/human_pull_request.parquet
```

### Step 2 — Unpack and verify

```bash
shasum -a 256 -c aidev-v3-code.zip.sha256     # must print: aidev-v3-code.zip: OK (Linux: sha256sum -c)
unzip -q aidev-v3-code.zip -d code_tmp && mv code_tmp/aidev-v6 $C && rmdir code_tmp
gunzip -c v3_full.db.gz > $DB
unzip -q aidev_github_data.zip -d $G      # creates rq3_size/ rq4_fetch/ rq4_events/ rq4_fetch3/
```

Check the downloads against `SHA256SUMS.txt` (every line must say `OK`; on Linux use `sha256sum -c` instead of `shasum -a 256 -c`):

```bash
(cd $R && grep -E "v3_full.db.gz|aidev_github_data.zip" $C/SHA256SUMS.txt | shasum -a 256 -c)
(cd $V && grep -E "_pull_request.parquet"               $C/SHA256SUMS.txt | shasum -a 256 -c)
```

### Step 3 — Tables 1–12

```bash
(cd $C/sql && python3 make_tables.py $DB $O/tables)
```

### Step 4 — RQ1: refactoring keywords in titles and descriptions

```bash
cp $C/rq1/rq1_filled_text.csv $O/rq1/
python3 $C/rq1/rq1_run_all.py --db $DB --v3 $V --out $O/rq1 --no-github
```

> `rq1_filled_text.csv` holds the titles and descriptions that are **empty** in AIDev, saved from GitHub; `--no-github`
> tells RQ1 to use it instead of looking them up again. It does not replace the two parquet files.

### Step 5 — RQ2: quality attributes and code smells

```bash
python3 $C/rq2/rq2_run_all.py --v3 $V --rq1 $O/rq1 --out $O/rq2
```

> RQ2 reads `rq1_analysed_prs.csv` and `rq1_filled_text.csv` from the RQ1 output folder, so run step 4 first.

### Step 6 — Authorship check (the 1,141 Human PRs)

```bash
python3 $C/rq3/authorship_check.py --db $DB --out $O/authorship
```

> Writes `human_1141_ids.csv` (used by RQ3 and RQ4) and `excluded_326.csv` (the 326 Human PRs left out, with the reason).

### Step 7 — RQ3: refactoring operations

```bash
python3 $C/rq3/rq3_run_all.py --db $DB --v3 $V \
    --human-ids $O/authorship/human_1141_ids.csv \
    --size-dirs $G/rq4_fetch,$G/rq3_size \
    --out $O/rq3
```

### Step 8 — RQ4: review effort

```bash
python3 $C/rq4/rq4_run_all.py --db $DB --v3 $V \
    --human-ids $O/authorship/human_1141_ids.csv \
    --fetched $G/rq4_fetch \
    --events  $G/rq4_events \
    --authors $G/rq4_fetch3 \
    --out $O/rq4
```

### Step 9 — Check the results

```bash
python3 $C/tools/check_results.py --out $O --ref $C/reference
```

> Compares every output CSV with the published one in `reference/` and prints **PASS** or **FAIL** per file.
> Counts and labels must be **identical**; decimal values (means, p-values, effect sizes) must agree within a relative
> tolerance of 1e-9. Rows are compared regardless of order.

---

## 6. Expected results

| Step | What to check | Expected value |
|---|---|---|
| RQ1, RQ2, RQ3 | PRs used | **11,348** (10,207 Agent, 1,141 Human) |
| Authorship check | Human PRs kept / excluded | **1,141 / 326** |
| Authorship check | Reasons for exclusion | ai_evidence 193, unresolved_primary_author 73, agent_primary_author 37, opener_automation 23 |
| RQ3 | PRs with a PR size | **11,295** of 11,348 |
| RQ4 | Population | **7,107** merged PRs |
| RQ4 | Analysed (with review data) | **6,156 Agent, 913 Human** (35 PRs returned no GitHub data, 3 no author data) |
| Step 9 | Every output file | **PASS** |

---

## 7. Route B — re-collect the GitHub data (optional)

Use this only to rebuild `aidev_github_data.zip` from GitHub. Results may differ slightly from the paper.

**Each step must finish before the next one starts.** The commands below start one process per GitHub token and
`wait` for all of them. On a Slurm cluster, use `sbatch --wait` with the `.sbatch` files instead and confirm that every
task finished:

```bash
sacct -j <job id> -X -n --format=State | grep -v COMPLETED     # must print nothing
```

### Setup

```bash
N=$(grep -c . ~/.gh_tokens)                 # one shard per GitHub token
G=$R/github_data_new
mkdir -p $G
cd $C

# start one process per token, wait for EACH of them, and fail if any shard failed
shards() {
  local pids=() rc=0 K p
  for K in $(seq 0 $((N-1))); do "$@" --token-index $K --shard $K --of $N & pids+=($!); done
  for p in "${pids[@]}"; do wait "$p" || rc=1; done
  if [ $rc -eq 0 ]; then echo "OK: all $N shards finished"; else echo "FAILED: a shard failed - run this step again (it resumes)"; fi
  return $rc
}
```

### The six collection steps, in order

1. PR details, reviews and comments (`rq4_fetch/`)
2. The same for the 108 merged PRs that have no merge date in the database
3. Review-request events (`rq4_events/`)
4. Review-request events for the same 108 PRs
5. Author of every comment and review (`rq4_fetch3/`); it reads the output of steps 1 and 2
6. PR size for the PRs not already in `rq4_fetch/` (`rq3_size/`)

The steps are joined with `&&`, so the sequence stops at the first step that fails:

```bash
shards  python3 rq4/rq4_fetch.py        --db $DB --out $G/rq4_fetch                                   && \
python3 rq4/rq4_fetch_extra.py          --db $DB --out $G/rq4_fetch  --token-index 0 --shard 0 --of 1  && \
shards  python3 rq4/rq4_fetch2.py       --db $DB --out $G/rq4_events                                  && \
python3 rq4/rq4_fetch2_extra.py         --db $DB --out $G/rq4_events --token-index 0 --shard 0 --of 1  && \
shards  python3 rq4/rq4_fetch3.py       --db $DB --fetched $G/rq4_fetch --out $G/rq4_fetch3           && \
shards  python3 rq3/rq3_size_fetch.py   --db $DB --skip $G/rq4_fetch --out $G/rq3_size                && \
echo "ALL SIX STEPS FINISHED"
```

Then run steps 7 and 8 of route A with `G=$R/github_data_new`. Every fetch script lists its options with `--help`.

---

## 8. Route C — full rebuild from the AIDev dataset

These are the commands as they were run. A full rebuild takes days of cluster time.

### Step C1 — Classify every PR (Agent, Human, Hybrid, Unclassified)

```bash
cd $C/labels/scripts
V=$V N=$(grep -c . ~/.gh_tokens) W=$R/labels_work bash run_labels.sh
```

> Runs the rule tests, prepares the input, fetches every commit from GitHub, classifies, verifies the result
> (`verify_output.py` must print `VERIFIED`) and adds the merge status. Outputs in `$R/labels_work`:
> `v3_classified_merge.csv`, `v3_rm_commits.csv.gz` (the commits RefactoringMiner measures) and `v3_commit_audit.csv.gz`.

### Step C2 — Select the PRs

```bash
python3 $C/tools/build_snapshot.py \
    --labels     $R/labels_work/v3_classified_merge.csv \
    --rm-commits $R/labels_work/v3_rm_commits.csv.gz \
    --db         $DB \
    --out        $R/labels_work/snapshot
```

> `--db` is the source database: the released full database, which holds all 939,409 AIDev v3 PRs. The script copies
> it, writes the new labels and the selection into the copy, and saves `snapshot/snapshot.db` (40,431 selected PRs).

### Step C3 — Hand the snapshot to the RefactoringMiner runner

```bash
export V3_DATA=$R/pipeline_data
mkdir -p $V3_DATA
cp $R/labels_work/snapshot/snapshot.db $V3_DATA/refminer_v3.db
```

> The runner reads its database from `$V3_DATA/refminer_v3.db`.

### Step C4 — Run RefactoringMiner and load the results

First edit the two Slurm files for your cluster. The lines marked `# EDIT FOR YOUR CLUSTER` in
`pipeline/run_refminer.sbatch` and `pipeline/run_refminer_rerun.sbatch` set the partition, the Java module, the folder
of a recent `git` (`gitbin`) and the Python environment.

```bash
cd $C/pipeline
mkdir -p logs                                              # the jobs write their logs here
bash 2_setup_refminer.sh

# first run: every selected PR (10 shards, limits: 900 s per PR, 300 s per commit, 50 commits per PR)
J=$(sbatch --parsable --wait run_refminer.sbatch)
sacct -j $J -X -n --format=JobID,State | grep -v COMPLETED   # must print nothing; if a shard failed, submit again (it resumes)

# rerun: only the PRs that timed out or were skipped, with no PR time limit and no commit limit
J=$(sbatch --parsable --wait run_refminer_rerun.sbatch)
sacct -j $J -X -n --format=JobID,State | grep -v COMPLETED   # must print nothing

python3 4_build_db.py                                      # loads the results into $V3_DATA/refminer_v3.db
```

> `4_build_db.py` prints `analysed (every measurement commit loaded) …`: **40,239** in the study. A rebuild can end up
> slightly different, because repositories and commits can change or disappear on GitHub.

### Step C5 — Tables and research questions

Run steps 3–9 of route A with `DB=$V3_DATA/refminer_v3.db` (and the route B data for RQ3 and RQ4).

> RQ1 and RQ2 read the `excluded_326.csv` that ships next to their scripts, not the output of the authorship check.
> After a rebuild, run the authorship check (step 6) first, then copy its `excluded_326.csv` into `$C/rq1/` and
> `$C/rq2/` before running RQ1 and RQ2.

---

## 9. Differences that are not errors

| What you may see | Why |
|---|---|
| P-values differ by about 1e-16 (relative) | Different numpy/scipy versions; `check_results.py` allows for this |
| `rq3_A_top10.csv` or the RQ1 keyword-count files list tied rows in a different order | Ties have no fixed order; `check_results.py` compares rows regardless of order |
| RQ4 misses about 98 merge dates under pandas 3 | Only with older copies of `rq4_run_all.py`; the released version works with every pandas version |
