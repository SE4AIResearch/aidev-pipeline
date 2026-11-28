"""The ONE supported route from classification to RefactoringMiner:  classify.py -> build_snapshot.py -> 3_run_refminer.py -> 4_build_db.py -> build_tables.py.
Reads the v6 classification output and builds an immutable, hashed SNAPSHOT database in one atomic step:
  category / subtype / reason / author type / resolved agent identity / provenance / selected cohort / measurement set  are migrated TOGETHER (never partially).
  python3 build_snapshot.py --labels v3_classified_merge.csv --rm-commits v3_rm_commits.csv.gz --db refminer_v3.db --out snapshot_dir [--conflicts stop|exclude]

Input contract (columns required in --labels, version-checked): pr_id github_url category subtype reason evidence_source completeness snapshot_consistent schema_version head_oid base_oid
  collected_at opener_agent rm_measurement n_contributed n_merge_commits n_rm_eligible merge_status classification_version
Selection (all must hold):  language in the 7 target languages AND evidence complete + snapshot verified + schema 2 + rm_measurement == eligible AND
  (Agent: category agent, subtype agent_primary_authored   |   Human: dataset-classified Human, any tier).
  Unit of analysis = UNIQUE GitHub PR (canonical owner/repo#number); every source dataset id is kept in source_ids. The same PR present as Agent in one source table and as Human in
  another is a CROSS-COHORT CONFLICT: written to cross_cohort_conflicts.csv; --conflicts stop (default) aborts, --conflicts exclude removes both records from the cohorts (reported separately).
Prior RefactoringMiner results are NOT carried into the snapshot: 3_run_refminer.py reuses a stored result only when its commit SHAs equal the snapshot's measurement set.
"""
import argparse, hashlib, json, os, re, shutil, sqlite3, sys, time
from pathlib import Path
import pandas as pd

LANGS = ['Java', 'Kotlin', 'Python', 'TypeScript', 'JavaScript', 'C', 'C++']
MAP = {'agent': 'pure_agent', 'human': 'pure_human', 'hybrid': 'hybrid', 'unclassified': 'unclassified'}
REQUIRED = ['pr_id', 'github_url', 'category', 'subtype', 'reason', 'evidence_source', 'completeness', 'snapshot_consistent', 'schema_version', 'head_oid', 'base_oid', 'collected_at',
            'opener_agent', 'rm_measurement', 'n_contributed', 'n_merge_commits', 'n_rm_eligible', 'merge_status', 'classification_version']
OPTIONAL = ['reason', 'ai_evidence', 'merge_source', 'n_commits']
NEW_COLS = {'subtype': 'TEXT', 'reason': 'TEXT', 'ai_evidence': 'TEXT', 'evidence_source': 'TEXT', 'completeness': 'TEXT', 'classification_version': 'TEXT', 'canonical_pr': 'TEXT',
            'source_ids': 'TEXT', 'agent_resolved': 'TEXT', 'rm_measurement': 'TEXT', 'n_contributed': 'INTEGER', 'n_merge_commits': 'INTEGER', 'n_rm_eligible': 'INTEGER',
            'exclusion_reason': 'TEXT', 'cohort': 'TEXT', 'attempted': 'INTEGER DEFAULT 0', 'rm_complete': 'INTEGER DEFAULT 0', 'analysed': 'INTEGER DEFAULT 0', 'snapshot_id': 'TEXT'}


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--labels', required=True); ap.add_argument('--rm-commits', required=True); ap.add_argument('--db', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--conflicts', choices=['stop', 'exclude'], default='stop'); ap.add_argument('--expect-version', default='v6')
    a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    head = pd.read_csv(a.labels, encoding='utf-8-sig', nrows=0).columns
    miss = [c for c in REQUIRED if c not in head]
    if miss: sys.exit('INPUT CONTRACT VIOLATED: the classification file lacks columns ' + ', '.join(miss) + ' (it must come from classify.py ' + a.expect_version + ' + fetch_status.py --join)')
    lab = pd.read_csv(a.labels, encoding='utf-8-sig', dtype={'pr_id': 'int64', 'schema_version': 'string', 'snapshot_consistent': 'string'}, usecols=lambda c: c in REQUIRED + OPTIONAL)
    vers = set(lab.classification_version.dropna().unique())
    if vers != {a.expect_version}: sys.exit(f'classification_version {vers} != expected {a.expect_version}')
    if lab.pr_id.duplicated().any(): sys.exit('duplicate pr_id in the classification file')
    m = lab.github_url.str.extract(r'github\.com/([^/]+)/([^/]+)/pull/(\d+)')
    if m.isna().any().any(): sys.exit('github_url without owner/repo/number for %d PRs' % int(m.isna().any(axis=1).sum()))
    lab['canonical_pr'] = (m[0].str.lower() + '/' + m[1].str.lower() + '#' + m[2]).values
    lab['merge_status'] = lab.merge_status.astype(str).str.lower().map(lambda s: 'merged' if s == 'merged' else 'unmerged')

    con = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
    db = pd.read_sql_query('SELECT pr_id, language FROM pull_requests', con); con.close()
    df = lab.merge(db, on='pr_id', how='left', validate='one_to_one')
    if df.language.isna().all(): sys.exit('no PR of the classification file is in the database')
    missing_in_db = int(len(lab) - len(db[db.pr_id.isin(lab.pr_id)]))
    if missing_in_db: sys.exit(f'{missing_in_db} classified PRs are not in the database')

    # ---- evidence / cohort gates
    ev = (df.evidence_source == 'github_graphql') & (df.completeness == 'complete') & (df.snapshot_consistent == '1') & (df.schema_version == '2') & df.head_oid.notna() & df.base_oid.notna() & df.collected_at.notna()
    df['cohort'] = None
    df.loc[(df.category == 'agent') & (df.subtype == 'agent_primary_authored'), 'cohort'] = 'Agent'
    df.loc[df.category == 'human', 'cohort'] = 'Human'
    df['exclusion_reason'] = None
    cand = df.cohort.notna()
    df.loc[cand & ~df.language.isin(LANGS), 'exclusion_reason'] = 'language_not_in_target_set'
    df.loc[cand & df.exclusion_reason.isna() & ~ev, 'exclusion_reason'] = 'no_verified_complete_commit_set'
    df.loc[cand & df.exclusion_reason.isna() & (df.rm_measurement != 'eligible'), 'exclusion_reason'] = df.rm_measurement.map(lambda s: 'rm_' + str(s))

    # ---- canonical PR identity: duplicates and cross-cohort conflicts (computed over ALL source records of agent/human category)
    g = df[df.category.isin(['agent', 'human'])].groupby('canonical_pr')
    multi = g.filter(lambda x: x.pr_id.nunique() > 1)
    conflict_keys = set()
    rows = []
    for k, x in multi.groupby('canonical_pr'):
        cats = set(x.category)
        if cats >= {'agent', 'human'}:
            conflict_keys.add(k)
            for r in x.itertuples(): rows.append([k, r.pr_id, r.category, r.subtype, r.language, r.github_url])
    cf = pd.DataFrame(rows, columns=['canonical_pr', 'source_pr_id', 'category', 'subtype', 'language', 'github_url'])
    cf.to_csv(out / 'cross_cohort_conflicts.csv', index=False)
    print(f'canonical PRs present in both the Agent and the Human source records: {len(conflict_keys):,}  -> {out / "cross_cohort_conflicts.csv"}')
    if conflict_keys and a.conflicts == 'stop':
        sys.exit('STOPPED: cross-cohort conflicts need a decision. Review cross_cohort_conflicts.csv, then rerun with --conflicts exclude (both records leave the cohorts and are reported separately).')
    df.loc[df.canonical_pr.isin(conflict_keys) & cand & df.exclusion_reason.isna(), 'exclusion_reason'] = 'cross_cohort_conflict'
    # same-cohort duplicates: keep the lowest pr_id among the PRs that pass every gate; the others are source duplicates
    ok = df[cand & df.exclusion_reason.isna()].sort_values('pr_id')
    dup = ok[ok.duplicated(['canonical_pr', 'cohort'], keep='first')]
    df.loc[df.pr_id.isin(dup.pr_id), 'exclusion_reason'] = 'duplicate_source_record'
    srcids = df.groupby('canonical_pr').pr_id.apply(lambda s: ';'.join(str(i) for i in sorted(s)))
    df['source_ids'] = df.canonical_pr.map(srcids)
    df['selected'] = (cand & df.exclusion_reason.isna()).astype(int)
    print('selected (unique PRs):', df.groupby('cohort').selected.sum().to_dict(), '| excluded among Agent/Human candidates:', df[cand & (df.selected == 0)].exclusion_reason.value_counts().to_dict())

    # ---- measurement set
    rm = pd.read_csv(a.rm_commits, dtype={'pr_id': 'int64'})
    rm = rm[rm.pr_id.isin(df[df.selected == 1].pr_id)]
    exp = df[df.selected == 1].set_index('pr_id').n_rm_eligible
    got = rm.groupby('pr_id').oid.nunique()
    bad = (exp - got.reindex(exp.index).fillna(0)).abs().sum()
    if rm.duplicated(['pr_id', 'oid']).any() or bad: sys.exit('measurement set inconsistent: duplicate rows or n_rm_eligible != rows in the rm-commits file for %s PRs' % int((exp != got.reindex(exp.index).fillna(0)).sum()))

    # ---- identity of this snapshot
    snap_id = hashlib.sha256((sha(a.labels) + sha(a.rm_commits) + a.conflicts).encode()).hexdigest()[:16]
    df['snapshot_id'] = snap_id

    # ---- atomic migration into a NEW database file
    tmp = out / 'snapshot.db.tmp'; final = out / 'snapshot.db'
    if tmp.exists(): tmp.unlink()
    shutil.copyfile(a.db, tmp)
    con = sqlite3.connect(tmp); con.execute('BEGIN')
    have = {r[1] for r in con.execute('PRAGMA table_info(pull_requests)')}
    for c, t in NEW_COLS.items():
        if c not in have: con.execute(f'ALTER TABLE pull_requests ADD COLUMN {c} {t}')
    df['label'] = df.category.map(MAP); df['author_type'] = df.category.map({'agent': 'agent', 'human': 'human'}).fillna('other')
    df['agent_resolved'] = df.opener_agent.fillna('')
    cols = ['label', 'author_type', 'subtype', 'reason', 'ai_evidence', 'evidence_source', 'completeness', 'classification_version', 'canonical_pr', 'source_ids', 'agent_resolved', 'merge_status',
            'rm_measurement', 'n_contributed', 'n_merge_commits', 'n_rm_eligible', 'exclusion_reason', 'cohort', 'selected', 'snapshot_id']
    for c in cols:
        if c not in df.columns: df[c] = None
    if 'merge_source' in df.columns: cols.append('merge_source')
    con.execute('DROP TABLE IF EXISTS snap_labels')
    df[['pr_id'] + cols].to_sql('snap_labels', con, index=False); con.execute('CREATE INDEX sl ON snap_labels(pr_id)')
    con.execute('UPDATE pull_requests SET ' + ', '.join(f'{c}=(SELECT n.{c} FROM snap_labels n WHERE n.pr_id=pull_requests.pr_id)' for c in cols) + ", label_source='classification_' || (SELECT n.classification_version FROM snap_labels n WHERE n.pr_id=pull_requests.pr_id)")
    con.execute('DROP TABLE snap_labels')
    for t in ('refactorings', 'commits', 'runs'): con.execute(f'DELETE FROM {t}')     # results of earlier runs are not part of this snapshot (see 3_run_refminer.py for verified reuse)
    con.execute("UPDATE pull_requests SET status = CASE WHEN selected=1 THEN 'not run' ELSE 'not analysed' END, n_commits=0, n_ref=0, attempted=0, rm_complete=0, analysed=0")
    con.execute('DROP TABLE IF EXISTS rm_commits'); con.execute('CREATE TABLE rm_commits (pr_id INTEGER NOT NULL, oid TEXT NOT NULL, parent_count INTEGER, PRIMARY KEY (pr_id, oid))')
    con.executemany('INSERT INTO rm_commits VALUES (?,?,?)', rm[['pr_id', 'oid', 'parent_count']].itertuples(index=False, name=None))
    con.execute('CREATE INDEX IF NOT EXISTS idx_pr_sel ON pull_requests(selected)'); con.execute('CREATE INDEX IF NOT EXISTS idx_pr_canon ON pull_requests(canonical_pr)')
    # integrity checks inside the transaction
    n_db = con.execute('SELECT COUNT(*) FROM pull_requests WHERE label IS NULL').fetchone()[0]
    n_sel = con.execute('SELECT COUNT(*) FROM pull_requests WHERE selected=1').fetchone()[0]
    n_rm = con.execute('SELECT COUNT(*) FROM rm_commits').fetchone()[0]
    if n_db or n_sel != int(df.selected.sum()) or n_rm != len(rm): con.execute('ROLLBACK'); con.close(); tmp.unlink(); sys.exit(f'integrity check failed (unlabelled {n_db}, selected {n_sel}, rm rows {n_rm}); nothing was written')
    con.execute('COMMIT'); con.execute('VACUUM'); con.close()
    os.replace(tmp, final)

    sel = df[df.selected == 1][['pr_id', 'canonical_pr', 'source_ids', 'cohort', 'language', 'rm_measurement', 'n_contributed', 'n_merge_commits', 'n_rm_eligible', 'snapshot_id']]
    sel.sort_values('pr_id').to_csv(out / 'selected_pre_run.csv', index=False)
    man = dict(snapshot_id=snap_id, created=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), classification_version=a.expect_version, conflict_policy=a.conflicts,
               unit_of_analysis='unique GitHub PR (canonical owner/repo#number); source ids kept in source_ids',
               counts=dict(source_records=int(len(df)), by_category=df.category.value_counts().to_dict(), selected=df[df.selected == 1].cohort.value_counts().to_dict(),
                           selected_total=int(df.selected.sum()), cross_cohort_conflict_prs=len(conflict_keys), measurement_commits=int(len(rm)),
                           excluded=df[cand & (df.selected == 0)].exclusion_reason.value_counts().to_dict()),
               inputs={'labels': dict(file=Path(a.labels).name, sha256=sha(a.labels)), 'rm_commits': dict(file=Path(a.rm_commits).name, sha256=sha(a.rm_commits)), 'source_db': dict(file=Path(a.db).name, sha256=sha(a.db))},
               outputs={'snapshot.db': sha(final), 'selected_pre_run.csv': sha(out / 'selected_pre_run.csv'), 'cross_cohort_conflicts.csv': sha(out / 'cross_cohort_conflicts.csv')})
    (out / 'manifest.json').write_text(json.dumps(man, indent=1))
    print(json.dumps(man['counts'], indent=1)); print('snapshot', snap_id, '->', final)


if __name__ == '__main__':
    main()
