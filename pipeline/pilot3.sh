#!/bin/bash
export PATH=$HOME/gitbin:$PATH GIT_EXEC_PATH=$HOME/gitbin/core
module load java/mysql-connector-j-9.0.0/jdk23
source ~/aidev/.venv/bin/activate 2>/dev/null
export V3_CLONES=/tmp/rm_clones_vsanghra
cd ~/aidev-v3-pipeline
for L in Java Kotlin C C++ TypeScript; do python3 3_run_refminer.py --language $L --label pure_agent --limit 5 --workers 3; done
for L in Java Kotlin C C++ TypeScript Python JavaScript; do python3 3_run_refminer.py --language $L --label pure_human --limit 4 --workers 3; done
python3 4_build_db.py
