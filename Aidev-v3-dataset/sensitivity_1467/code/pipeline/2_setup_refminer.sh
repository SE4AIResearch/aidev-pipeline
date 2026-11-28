#!/usr/bin/env bash
# Step 2: download RefactoringMiner 3.1.6 into tools/ (needs Java 17 or newer and git).
set -euo pipefail
cd "$(dirname "$0")"
VER=3.1.6
mkdir -p tools
if [ -x tools/RefactoringMiner/bin/RefactoringMiner ]; then echo "RefactoringMiner already installed."; exit 0; fi
java -version 2>&1 | head -1
command -v git >/dev/null || { echo "git is required"; exit 1; }
curl -fL -o tools/RefactoringMiner.zip "https://github.com/tsantalis/RefactoringMiner/releases/download/${VER}/RefactoringMiner-${VER}.zip"
(cd tools && unzip -q -o RefactoringMiner.zip && rm RefactoringMiner.zip)
d=$(find tools -maxdepth 1 -type d -name 'RefactoringMiner*' | head -1)
[ "$d" = "tools/RefactoringMiner" ] || mv "$d" tools/RefactoringMiner
chmod +x tools/RefactoringMiner/bin/RefactoringMiner
tools/RefactoringMiner/bin/RefactoringMiner -h 2>&1 | head -3 || true
echo "Installed RefactoringMiner ${VER}."
