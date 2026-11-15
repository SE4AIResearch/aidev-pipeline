#!/bin/bash
# Run ON YOUR MAC after downloading AiDev-v3_code.zip and aidev_v3_bundle.tar.gz into ~/Downloads.
# Sets the old Desktop folder aside (renamed, not deleted) and builds a fresh ~/Desktop/AiDev-v3.
set -e
D=~/Desktop; Z=~/Downloads/AiDev-v3_code.zip; B=~/Downloads/aidev_v3_bundle.tar.gz
[ -f "$Z" ] && [ -f "$B" ] || { echo "Missing $Z or $B"; exit 1; }
if [ -d "$D/AiDev-v3" ]; then mv "$D/AiDev-v3" "$D/AiDev-v3_OLD_$(date +%Y%m%d_%H%M)"; echo "old folder renamed"; fi
cd "$D" && unzip -q "$Z"
tar xzf "$B" -C /tmp
cp -R /tmp/aidev_v3_bundle/pipeline/. "$D/AiDev-v3/pipeline/"
cp -R /tmp/aidev_v3_bundle/results/. "$D/AiDev-v3/results/"
rm -rf /tmp/aidev_v3_bundle
du -sh "$D/AiDev-v3"
echo "Done. Start the UI:  cd ~/Desktop/AiDev-v3/pipeline && python3 6_ui.py"
