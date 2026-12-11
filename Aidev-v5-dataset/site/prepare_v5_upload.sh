#!/usr/bin/env bash
# Builds everything the v5 section of the website reads from the Render disk, in $STAGE (default: v5_site_upload next to Aidev-v5-dataset):
#   stats.json, RQ1-RQ4 (outputs and scripts; files over 5 MB gzipped), code/ (aidev-v5-code.zip and the single scripts),
#   downloads/ (the v5 databases). The v5 database itself is uploaded separately (see upload_v5.sh).
# Run on the Mac:  bash prepare_v5_upload.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="${SRC:-$(dirname "$HERE")}"           # the Aidev-v5-dataset folder
STAGE="${STAGE:-$(dirname "$SRC")/v5_site_upload}"
PY=python3
cd "$SRC"

mkdir -p "$STAGE"
echo "== stats.json"
$PY "$HERE/make_stats_v5.py" tables/output "$STAGE/stats.json"

echo "== RQ1-RQ4"
for n in 1 2 3 4; do
  rm -rf "$STAGE/RQ$n"; mkdir -p "$STAGE/RQ$n"
  find "RQ$n" -maxdepth 1 -type f \( -name "*.py" -o -name "*.csv" -o -name "*.html" -o -name "*.csv.gz" \) | while read -r f; do
    b=$(basename "$f")
    if [[ "$b" == *.csv && $(stat -f%z "$f") -gt 5000000 ]]; then
      [ -f "RQ$n/$b.gz" ] && cp "RQ$n/$b.gz" "$STAGE/RQ$n/" || gzip -6 -c "$f" > "$STAGE/RQ$n/$b.gz"
    elif [[ "$b" == *.csv.gz && -f "RQ$n/${b%.gz}" ]]; then
      :                                          # the plain CSV is there too: handled above
    else
      cp "$f" "$STAGE/RQ$n/"
    fi
  done
done
du -sh "$STAGE"/RQ*

echo "== code"
rm -rf "$STAGE/code"; mkdir -p "$STAGE/code/files"
LIST=$(find . \( -name "*.py" -o -name "*.sql" -o -name "*.sh" -o -name "*.sbatch" \) -not -path "./data/*" -not -path "*/tools/*" -not -path "*__pycache__*" -not -path "./tables/output/*" -not -path "./site/*" | sed 's|^\./||' | sort)
LIST="$LIST
$(find pipeline/web -type f -not -name ".DS_Store" | sort)
RQ1/rq1_filled_text.csv"
echo "$LIST" | zip -q -X "$STAGE/code/aidev-v5-code.zip" -@
echo "$LIST" | while read -r f; do mkdir -p "$STAGE/code/files/$(dirname "$f")"; cp "$f" "$STAGE/code/files/$f"; done
(cd "$STAGE/code" && shasum -a 256 aidev-v5-code.zip > aidev-v5-code.zip.sha256)
echo "$(echo "$LIST" | wc -l | tr -d ' ') files in aidev-v5-code.zip ($(du -h "$STAGE/code/aidev-v5-code.zip" | cut -f1))"

echo "== downloads (this takes a while)"
$PY "$HERE/build_downloads_v5.py" --db data/refminer_v5.db --out "$STAGE/downloads"

echo "== ready"
du -sh "$STAGE" "$STAGE"/*
