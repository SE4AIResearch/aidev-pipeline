#!/bin/bash
# Route A: reproduce the published Tables 1-12 and RQ1-RQ4 of the AIDev v3 study from the released, frozen files.
# Writes only inside $R. Safe to re-run: files already downloaded are reused.
set -euo pipefail
R=${R:-$HOME/aidev-v3-replication}            # everything goes here
PY=${PY:-python3}                             # Python 3.11+ (tested on 3.13) with requirements.txt installed
SITE=${SITE:-https://agentic-refactoring.onrender.com}   # project website
HF=${HF:-https://huggingface.co/datasets/hao-li/AIDev/resolve/68ed5f4b80d27a9e057fc57567f38bd322ac73ec}  # AIDev release used in the study
C=$R/code; V=$R/aidev_v3; DB=$R/v3_full.db; G=$R/github_data; O=$R/out
mkdir -p "$R" "$V" "$G" "$O"/rq1 "$O"/rq2 "$O"/authorship "$O"/rq3 "$O"/rq4 "$O"/tables
cd "$R"; T0=$SECONDS; step() { echo; echo "[$1] $2   (elapsed $(( (SECONDS-T0)/60 )) min)"; }

step 1/9 "download the code, the full database, the frozen GitHub data and the two AIDev files"
get() { [ -s "$2" ] || curl -fL --retry 3 -o "$2.part" "$1" && { [ -s "$2" ] || mv "$2.part" "$2"; }; }
get "$SITE/code/aidev-v3-code.zip"            aidev-v3-code.zip
rm -f aidev-v3-code.zip.sha256 && get "$SITE/code/files/aidev-v3-code.zip.sha256" aidev-v3-code.zip.sha256
get "$SITE/download/v3_full.db.gz"            v3_full.db.gz
get "$SITE/code/files/data/aidev_github_data.zip" aidev_github_data.zip
get "$HF/all_pull_request.parquet"            "$V/all_pull_request.parquet"
get "$HF/human_pull_request.parquet"          "$V/human_pull_request.parquet"

step 2/9 "unpack and check the files against SHA256SUMS.txt"
$PY -c "import hashlib,sys; w=open('aidev-v3-code.zip.sha256').read().split()[0]; h=hashlib.sha256(open('aidev-v3-code.zip','rb').read()).hexdigest(); print('OK       aidev-v3-code.zip' if h==w else 'MISMATCH aidev-v3-code.zip (delete it and run again)'); sys.exit(h!=w)"
rm -rf "$C" code_tmp && unzip -q aidev-v3-code.zip -d code_tmp && mv code_tmp/aidev-v6 "$C" && rmdir code_tmp
$PY - "$C/SHA256SUMS.txt" "$R" "$V" <<'EOF'
import hashlib, os, sys
want = dict(l.split()[::-1] for l in open(sys.argv[1]) if l.strip() and not l.startswith("#"))
bad = 0
for name, h in want.items():
    p = next((os.path.join(d, name) for d in sys.argv[2:] if os.path.exists(os.path.join(d, name))), None)
    if not p: continue
    d = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): d.update(b)
    ok = d.hexdigest() == h; bad += not ok; print(("OK       " if ok else "MISMATCH ") + name)
sys.exit(1 if bad else 0)
EOF
[ -s "$DB" ] || gunzip -c v3_full.db.gz > "$DB"
rm -rf "$G" && mkdir -p "$G" && unzip -q aidev_github_data.zip -d "$G"   # rq3_size/ rq4_fetch/ rq4_events/ rq4_fetch3/

step 3/9 "Tables 1-12 (full database)"
(cd "$C/sql" && $PY make_tables.py "$DB" "$O/tables")      # what sql/run_all.sh runs, with the same Python

step 4/9 "RQ1: refactoring keywords in titles and descriptions"
cp "$C/rq1/rq1_filled_text.csv" "$O/rq1/"     # saved GitHub text for the PRs whose title/description is empty in AIDev
rm -f "$O/rq1/rq1_analysed_prs.csv"
$PY "$C/rq1/rq1_run_all.py" --db "$DB" --v3 "$V" --out "$O/rq1" --no-github

step 5/9 "RQ2: quality attributes and code smells (reads the RQ1 output folder)"
$PY "$C/rq2/rq2_run_all.py" --v3 "$V" --rq1 "$O/rq1" --out "$O/rq2"

step 6/9 "authorship check: the 1,141 Human PRs used by RQ3 and RQ4"
$PY "$C/rq3/authorship_check.py" --db "$DB" --out "$O/authorship"

step 7/9 "RQ3: refactoring operations"
$PY "$C/rq3/rq3_run_all.py" --db "$DB" --v3 "$V" --human-ids "$O/authorship/human_1141_ids.csv" \
    --size-dirs "$G/rq4_fetch,$G/rq3_size" --out "$O/rq3"

step 8/9 "RQ4: review effort"
$PY "$C/rq4/rq4_run_all.py" --db "$DB" --v3 "$V" --human-ids "$O/authorship/human_1141_ids.csv" \
    --fetched "$G/rq4_fetch" --events "$G/rq4_events" --authors "$G/rq4_fetch3" --out "$O/rq4"

step 9/9 "compare every output with the published results"
$PY "$C/tools/check_results.py" --out "$O" --ref "$C/reference"
echo; echo "Route A finished in $(( (SECONDS-T0)/60 )) min. Outputs: $O"
