#!/usr/bin/env bash
# Replaces the v5 section's data on the Render disk (/var/data/v5). Run on the Mac, after prepare_v5_upload.sh:
#   bash site/upload_v5.sh
# Order: 1. delete the old v5 files and restart the v5 process (so the disk space is freed),
#        2. upload the files from prepare_v5_upload.sh, 3. upload the website database (all 7,685,281 PRs) and check its size,
#        4. restart the v5 process; it rebuilds its search index (about an hour; meanwhile the site shows "loading").
# The v5 section is down from step 1 until step 3 finishes. The rest of the site keeps working.
set -euo pipefail
H="${RENDER_HOST:-srv-dcaq8u8m7kps7396ehfg@ssh.oregon.render.com}"   # the Render service SSH address
KEY="${SSH_KEY:-$HOME/.ssh/id_ed25519_prof}"                          # the SSH key registered on that service
S="ssh -i $KEY $H"
HERE="$(cd "$(dirname "$0")" && pwd)"; SRC="$(dirname "$HERE")"
STAGE="${STAGE:-$(dirname "$SRC")/v5_site_upload}"
DB="${DB:-$SRC/data/refminer_v5_all.db}"                              # the website database (Agent PRs + all other AIDev v5 PRs)
RESTART='pkill -f "6_ui.py --db /var/data/v[5]" || true'               # the v5 process restarts by itself in about 10 s

[ -f "$DB" ] || { echo "missing $DB"; exit 1; }
[ -f "$STAGE/stats.json" ] || { echo "missing $STAGE/stats.json: run site/prepare_v5_upload.sh first"; exit 1; }

echo "== 1. disk before, then delete the old v5 files"
$S 'df -h /var/data; du -sh /var/data/v5/* 2>/dev/null | sort -h'
$S "rm -rf /var/data/v5/* && $RESTART"
sleep 15
$S 'df -h /var/data'

echo "== 2. files ($(du -sh "$STAGE" | cut -f1))"
tar cf - -C "$STAGE" . | $S 'mkdir -p /var/data/v5 && tar xf - -C /var/data/v5'

echo "== 3. database ($(du -h "$DB" | cut -f1)); this is the long part"
$S 'cat > /var/data/v5/refminer_v5.db.part' < "$DB"
LOCAL=$(stat -f%z "$DB")
REMOTE=$($S 'stat -c%s /var/data/v5/refminer_v5.db.part')
if [ "$LOCAL" != "$REMOTE" ]; then echo "SIZE MISMATCH: local $LOCAL, remote $REMOTE - run this script again"; exit 1; fi
$S 'mv /var/data/v5/refminer_v5.db.part /var/data/v5/refminer_v5.db'

echo "== 4. restart the v5 process (it rebuilds the search index)"
$S "rm -f /var/data/v5/search_index.db* && $RESTART"
sleep 15
$S 'du -sh /var/data/v5/* | sort -h; df -h /var/data'
echo "DONE. The v5 search shows 'loading' for about an hour while the index is built."
