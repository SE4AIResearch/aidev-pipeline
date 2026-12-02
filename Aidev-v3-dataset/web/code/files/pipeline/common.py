"""Shared helpers for the RefactoringMiner x AIDev v3 pipeline."""
import os
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("V3_DATA", ROOT / "data"))
DB_PATH = DATA / "refminer_v3.db"
RAW = DATA / "raw"                 # one RefactoringMiner JSON per pull request
RUNS = DATA / "runs"               # one status file per shard (safe for parallel jobs)
LANGUAGES = ["Java", "Kotlin", "Python", "TypeScript", "JavaScript", "C", "C++"]
EXT_LANGUAGE = {".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".py": "Python",
                ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
                ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript",
                ".c": "C", ".h": "C", ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++", ".hh": "C++", ".hxx": "C++"}
PR_URL = re.compile(r"github\.com/([^/]+/[^/]+)/pull/(\d+)")
VERSION = ROOT.parent.name if re.fullmatch(r"v\d+", ROOT.parent.name) else "v3"   # v3, v4, v5: the folder the pipeline sits in

SCHEMA = """
CREATE TABLE IF NOT EXISTS pull_requests (
  pr_id          INTEGER PRIMARY KEY,   -- AIDev id of the pull request (all 939,409 v3 PRs are stored)
  version        TEXT NOT NULL,
  label          TEXT NOT NULL,         -- pure_agent (=Agent) | pure_human (=Human) | hybrid | unclassified
  author_type    TEXT NOT NULL,         -- agent, human, other
  agent          TEXT,                  -- AIDev agent table (OpenAI_Codex, Copilot, Cursor, Devin, Claude_Code, (human table))
  human_cotrailer INTEGER,              -- 1 if an agent commit carries a human Co-authored-by trailer
  repo           TEXT NOT NULL,
  pr_number      INTEGER NOT NULL,
  pr_url         TEXT,
  language       TEXT,
  title          TEXT,
  state          TEXT,
  created_at     TEXT,
  merged_at      TEXT,
  merge_status   TEXT,                  -- merged | unmerged (current status, taken from GitHub)
  merge_source   TEXT,                  -- github | aidev (not re-checked)
  label_source   TEXT,                  -- api | text | dataset_commits | unavailable
  selected       INTEGER NOT NULL DEFAULT 0,   -- 1 = RefactoringMiner runs on it (Agent with complete GitHub data, or Human; target language)
  status         TEXT DEFAULT 'not analysed',  -- ok | skipped | timeout | error | not run | not analysed
  n_commits      INTEGER DEFAULT 0,
  n_ref          INTEGER DEFAULT 0,
  subtype        TEXT,                  -- classification subtype (added by add_classification_to_db.py)
  reason         TEXT,                  -- short reason for the classification
  ai_evidence    TEXT
);
CREATE TABLE IF NOT EXISTS rm_commits (        -- the measurement set: single-parent contributed commits of every selected PR (written by build_snapshot.py)
  pr_id        INTEGER NOT NULL,
  oid          TEXT NOT NULL,
  parent_count INTEGER,
  PRIMARY KEY (pr_id, oid)
);
CREATE TABLE IF NOT EXISTS runs (
  pr_id        INTEGER PRIMARY KEY,
  status       TEXT NOT NULL,
  seconds      REAL,
  message      TEXT,
  finished_at  TEXT
);
CREATE TABLE IF NOT EXISTS commits (
  pr_id        INTEGER NOT NULL,
  sha          TEXT NOT NULL,
  url          TEXT,
  n_refactorings INTEGER NOT NULL,
  exec_seconds REAL,
  PRIMARY KEY (pr_id, sha)
);
CREATE TABLE IF NOT EXISTS refactorings (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  pr_id        INTEGER NOT NULL,
  sha          TEXT NOT NULL,
  type         TEXT NOT NULL,
  operation    TEXT,
  element      TEXT,
  description  TEXT,
  left_file    TEXT,
  left_line    INTEGER,
  right_file   TEXT,
  right_line   INTEGER,
  file_language TEXT
);
"""
NEW_COLUMNS = {"label_source": "TEXT", "selected": "INTEGER NOT NULL DEFAULT 0", "status": "TEXT DEFAULT 'not analysed'",
               "n_commits": "INTEGER DEFAULT 0", "n_ref": "INTEGER DEFAULT 0",
               "subtype": "TEXT", "reason": "TEXT", "ai_evidence": "TEXT",
               # snapshot columns (tools/build_snapshot.py; 4_build_db.py sets attempted / rm_complete / analysed)
               "evidence_source": "TEXT", "completeness": "TEXT", "classification_version": "TEXT", "canonical_pr": "TEXT", "source_ids": "TEXT", "agent_resolved": "TEXT",
               "rm_measurement": "TEXT", "n_contributed": "INTEGER", "n_merge_commits": "INTEGER", "n_rm_eligible": "INTEGER", "exclusion_reason": "TEXT", "cohort": "TEXT",
               "attempted": "INTEGER DEFAULT 0", "rm_complete": "INTEGER DEFAULT 0", "analysed": "INTEGER DEFAULT 0", "snapshot_id": "TEXT"}
SCHEMA2 = """
CREATE INDEX IF NOT EXISTS idx_ref_pr ON refactorings(pr_id);
CREATE INDEX IF NOT EXISTS idx_ref_type ON refactorings(type);
CREATE INDEX IF NOT EXISTS idx_pr_label ON pull_requests(label);
CREATE INDEX IF NOT EXISTS idx_pr_agent ON pull_requests(agent);
CREATE INDEX IF NOT EXISTS idx_pr_lang ON pull_requests(language);
CREATE INDEX IF NOT EXISTS idx_pr_status ON pull_requests(status);
CREATE INDEX IF NOT EXISTS idx_pr_nref ON pull_requests(n_ref DESC, repo);
CREATE INDEX IF NOT EXISTS idx_pr_sel ON pull_requests(selected);
DROP VIEW IF EXISTS v_refactorings;
CREATE VIEW v_refactorings AS
  SELECT r.id, p.pr_id, p.label, p.author_type, p.agent, p.human_cotrailer, p.repo, p.pr_number, p.language AS repo_language,
         r.file_language, r.sha, r.type, r.operation, r.element, r.description,
         r.left_file, r.left_line, r.right_file, r.right_line
  FROM refactorings r JOIN pull_requests p USING (pr_id);
DROP VIEW IF EXISTS v_pr_summary;
CREATE VIEW v_pr_summary AS
  SELECT pr_id, label, author_type, agent, human_cotrailer, repo, pr_number, language, status, n_commits, n_ref AS n_refactorings
  FROM pull_requests WHERE selected = 1;
"""


def connect(path=None):
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path or DB_PATH, timeout=60)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(pull_requests)")}
    for col, typ in NEW_COLUMNS.items():          # open a database made by an older version of the pipeline
        if col not in have:
            con.execute(f"ALTER TABLE pull_requests ADD COLUMN {col} {typ}")
    con.executescript(SCHEMA2)
    return con


def parse_pr_url(url):
    m = PR_URL.search(url or "")
    return (m.group(1), int(m.group(2))) if m else (None, None)
