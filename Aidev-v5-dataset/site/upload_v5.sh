#!/usr/bin/env bash
# Uploads the v5 section's data to the Render disk (/var/data/v5): first the files from prepare_v5_upload.sh,
# then the v5 database (2.7 GB, the slow part). Run on the Mac:  bash upload_v5.sh
set -euo pipefail
H=srv-dbqva4gn74is73b0ruig@ssh.oregon.render.com
STAGE=~/Desktop/v5_site_upload
DB=~/Desktop/aidev-v5-dataset/data/refminer_v5.db

echo "== disk before"
ssh "$H" 'mkdir -p /var/data/v5 && df -h /var/data'

echo "== files ($(du -sh "$STAGE" | cut -f1))"
tar cf - -C "$STAGE" . | ssh "$H" 'tar xf - -C /var/data/v5'

echo "== database ($(du -h "$DB" | cut -f1)); this is the long part"
ssh "$H" 'cat > /var/data/v5/refminer_v5.db.part' < "$DB"
LOCAL=$(stat -f%z "$DB")
REMOTE=$(ssh "$H" 'stat -c%s /var/data/v5/refminer_v5.db.part')
if [ "$LOCAL" != "$REMOTE" ]; then echo "SIZE MISMATCH: local $LOCAL, remote $REMOTE - run this script again"; exit 1; fi
ssh "$H" 'mv /var/data/v5/refminer_v5.db.part /var/data/v5/refminer_v5.db'

echo "== on the disk now"
ssh "$H" 'du -sh /var/data/v5/* ; df -h /var/data'
