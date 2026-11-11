"""Step 1: load the whole v3 dataset (939,409 PRs) with its labels and choose the PRs RefactoringMiner will analyse.

Takes the final v3 labels (stats/v3_final_labels_v3.csv: pure_agent / pure_human / hybrid / automation_nonai / no_commits / deleted),
joins them with the AIDev v3 pull request tables (repository, dates, title) and adds the repository language.  Every PR goes into
the `pull_requests` table.  The ones that RefactoringMiner analyses get selected = 1: label pure_agent or pure_human, merged,
repository language Java, Kotlin, Python or JavaScript.

Use --per-cell N for a pilot (N PRs per label x language, one per repository, instead of all of them).
"""
import argparse
import glob
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

from common import LANGUAGES, VERSION, connect, parse_pr_url

from common import ROOT
HOME = ROOT.parent.parent          # aidev-fresh/  (this pipeline sits in aidev-fresh/v3/pipeline)
V_DIR = ROOT.parent                 # aidev-fresh/v3/
SKIP = ("commit", "review", "comment", "timeline", "issue", "task", "related", "detail", "event")


def find_pr_tables(v3_dir):
    files = sorted(glob.glob(str(Path(v3_dir) / "*pull_request*.parquet")))
    return [f for f in files if not any(s in Path(f).name for s in SKIP)]


def load_prs(files):
    parts = []
    for f in files:
        df = pd.read_parquet(f)
        if "id" not in df.columns or "html_url" not in df.columns:
            print(f"  ignoring {Path(f).name}: no id/html_url column")
            continue
        keep = [c for c in ("id", "html_url", "state", "created_at", "merged_at", "title", "repo_id") if c in df.columns]
        parts.append(df[keep].copy())
        print(f"  {Path(f).name}: {len(df):,} rows")
    out = pd.concat(parts).drop_duplicates("id")
    parsed = out["html_url"].map(parse_pr_url)
    out["repo"] = parsed.map(lambda t: t[0])
    out["pr_number"] = parsed.map(lambda t: t[1])
    return out[out["repo"].notna()]


def load_repo_languages(v3_dir):
    files = [f for f in sorted(glob.glob(str(Path(v3_dir) / "*repository*.parquet"))) if "commit" not in f]
    by_id, by_name = {}, {}
    for f in files:
        r = pd.read_parquet(f)
        if "language" not in r.columns:
            continue
        if "id" in r.columns:
            by_id.update(dict(zip(r["id"], r["language"])))
        for c in ("full_name", "name", "repo_name"):
            if c in r.columns and r[c].astype(str).str.contains("/").any():
                by_name.update(dict(zip(r[c], r["language"])))
                break
        print(f"  {Path(f).name}: {len(r):,} repositories")
    return by_id, by_name


def api_language(con, repo, token):
    row = con.execute("SELECT language FROM repo_language_cache WHERE repo=?", (repo,)).fetchone()
    if row:
        return row[0]
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}", headers={
        "Accept": "application/vnd.github+json", "User-Agent": "refminer-aidev",
        **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            lang = json.load(r).get("language")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            sys.exit("GitHub rate limit reached. Set GITHUB_TOKEN and run again; languages found so far are cached.")
        lang = None
    except Exception:
        return None
    con.execute("INSERT OR REPLACE INTO repo_language_cache VALUES (?,?)", (repo, lang))
    con.commit()
    return lang


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--v3-dir", default=str(V_DIR), help="folder with the AIDev parquet files")
    ap.add_argument("--labels", default=str(V_DIR / "stats" / "v3_classified_merge.csv"))
    ap.add_argument("--languages", default=",".join(LANGUAGES))
    ap.add_argument("--merged-only", action="store_true", help="analyse only merged PRs (default: merged and unmerged)")
    ap.add_argument("--include-inferred", action="store_true", help="also take PRs whose label is only inferred (default: verified labels only)")
    ap.add_argument("--per-cell", type=int, help="pilot: at most N PRs per label x language, one per repository")
    ap.add_argument("--api-languages", action="store_true", help="ask the GitHub API for repositories without a language in AIDev")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    langs = [x.strip() for x in a.languages.split(",") if x.strip()]

    print("Labels:", a.labels)
    lab = pd.read_csv(a.labels, encoding="utf-8-sig", dtype={"pr_id": "int64"})
    if "category" in lab.columns:        # new classification: commit-based labels, merge status taken from GitHub
        lab = lab.rename(columns={"category": "label", "agent_dataset": "group", "confidence": "source"})
        lab["human_cotrailer"] = lab["human_cotrailer"].map({1: "yes", 0: "no"})
        lab["verified"] = lab["source"].astype(str).str.startswith("verified")
    else:
        lab["verified"] = True
        lab["merge_status"] = None
        lab["merge_source"] = None
    print("  " + ", ".join(f"{k}: {v:,}" for k, v in lab["label"].value_counts().items()))
    print("Pull request tables:")
    files = find_pr_tables(a.v3_dir)
    if not files:
        sys.exit(f"No *pull_request*.parquet found in {a.v3_dir}")
    prs = load_prs(files)
    print("Repository tables:")
    by_id, by_name = load_repo_languages(a.v3_dir)

    df = lab.merge(prs, left_on="pr_id", right_on="id", how="left")
    print(f"Labelled PRs with a row in the AIDev tables: {int(df['id'].notna().sum()):,} of {len(lab):,}")
    df["repo"] = df["repo"].fillna("")
    df["pr_number"] = df["pr_number"].fillna(0).astype("int64")
    rid = df["repo_id"] if "repo_id" in df.columns else pd.Series([None] * len(df), index=df.index)
    df["language"] = rid.map(by_id)
    miss = df["language"].isna()
    df.loc[miss, "language"] = df.loc[miss, "repo"].map(by_name)
    con = connect()
    con.execute("CREATE TABLE IF NOT EXISTS repo_language_cache (repo TEXT PRIMARY KEY, language TEXT)")
    for col in ("merge_status TEXT", "merge_source TEXT"):      # databases made by the older version
        try:
            con.execute(f"ALTER TABLE pull_requests ADD COLUMN {col}")
        except Exception:
            pass
    pure = df["label"].isin(["pure_agent", "pure_human"])
    cand = pure & (df["verified"] | a.include_inferred)
    if a.merged_only:
        cand = cand & (df["merge_status"] == "merged")
    miss = df["language"].isna() & cand
    print(f"  pure PRs in repositories without a language in AIDev: {df.loc[miss, 'repo'].nunique():,} repositories ({int(miss.sum()):,} PRs)")
    if a.api_languages and miss.any():
        token = os.environ.get("GITHUB_TOKEN", "")
        for repo in df.loc[miss, "repo"].unique():
            df.loc[df["repo"] == repo, "language"] = api_language(con, repo, token)
    sel = cand & df["language"].isin(langs)
    print(f"  pure agent + pure human: {int(pure.sum()):,}   merged (GitHub): {int((pure & (df['merge_status'] == 'merged')).sum()):,}   "
          f"selected for RefactoringMiner ({'merged only' if a.merged_only else 'merged and unmerged'}, verified labels, {', '.join(langs)}): {int(sel.sum()):,}")
    if a.per_cell:
        pick = df[sel].sample(frac=1, random_state=a.seed).drop_duplicates(["label", "language", "repo"])
        pick = pick.groupby(["label", "language"], group_keys=False).head(a.per_cell)
        sel = df.index.isin(pick.index)
        print(f"  pilot sample: {int(sel.sum()):,}")
    df["selected"] = pd.Series(sel, index=df.index).astype(int)
    df["agent"] = df["group"].where(df["group"] != "Human", "(human table)")
    df["author_type"] = df["label"].map({"pure_agent": "agent", "pure_human": "human"}).fillna("other")
    df["cot"] = df["human_cotrailer"].map({"yes": 1, "no": 0}) if "human_cotrailer" in df.columns else None
    df["status"] = df["selected"].map({1: "not run", 0: "not analysed"})
    df["pr_url"] = df["html_url"]
    for c in ("title", "state", "created_at", "merged_at", "source", "pr_url", "merge_status", "merge_source"):
        if c not in df.columns:
            df[c] = None
    cols = ["pr_id", "label", "author_type", "agent", "cot", "repo", "pr_number", "pr_url", "language", "title", "state",
            "created_at", "merged_at", "merge_status", "merge_source", "source", "selected", "status"]
    for c in ("created_at", "merged_at"):
        df[c] = df[c].map(lambda v: None if v is None or v != v else str(v))
    out = df[cols].astype(object).where(df[cols].notna(), None)
    rows = [(int(r[0]), VERSION, *r[1:]) for r in out.itertuples(index=False, name=None)]
    con.execute("DELETE FROM pull_requests")
    con.executemany("""INSERT INTO pull_requests (pr_id, version, label, author_type, agent, human_cotrailer, repo, pr_number, pr_url,
                       language, title, state, created_at, merged_at, merge_status, merge_source, label_source, selected, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
    con.commit()
    print(f"\nStored {len(rows):,} pull requests ({int(df['selected'].sum()):,} selected for RefactoringMiner).")
    print("Selected PRs (label x language):")
    for r in con.execute("SELECT label, language, COUNT(*) n, COUNT(DISTINCT repo) repos FROM pull_requests WHERE selected=1 GROUP BY 1,2 ORDER BY 1,2"):
        print(f"  {r['label']:11s} {r['language']:11s} {r['n']:7,d} PRs  {r['repos']:6,d} repos")
    print("Next: ./2_setup_refminer.sh, then step 3.")


if __name__ == "__main__":
    main()
