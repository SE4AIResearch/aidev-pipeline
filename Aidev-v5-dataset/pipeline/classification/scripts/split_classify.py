"""Builds one classification group for AIDev v5 (a single classify.py run over all 7.7M PRs ran out of memory).
Group g of n takes the fetch shards k with k % n == g: it links their commits_v2_<k>of<N>*.jsonl files into
<work>/grp<g>/out/ and writes the PRs found in them to <work>/grp<g>/prs.csv.gz.
  python3 split_classify.py <g> <n> [work folder, default ./work]      (N = number of fetch shards, env N, default 16)"""
import sys, os, re, csv, gzip, glob
csv.field_size_limit(10**9)
g, n = int(sys.argv[1]), int(sys.argv[2])
W = os.path.abspath(sys.argv[3] if len(sys.argv) > 3 else 'work')
N = int(os.environ.get('N', 16))
shards = [k for k in range(N) if k % n == g]
d = W + '/grp' + str(g)
os.makedirs(d + '/out', exist_ok=True)
rx = re.compile(r'"pr_id": "?(\d+)')
ids = set()
for k in shards:
    for f in glob.glob(W + '/out_v2/commits_v2_' + str(k) + 'of' + str(N) + '*.jsonl'):
        dst = d + '/out/' + os.path.basename(f)
        if not os.path.exists(dst):
            os.symlink(f, dst)
        with open(f, encoding='utf-8') as fh:
            for line in fh:
                m = rx.search(line)
                if m:
                    ids.add(m.group(1))
print('group', g, 'shards', shards, 'pr ids', len(ids))
fi = gzip.open(W + '/prs.csv.gz', 'rt', encoding='utf-8', newline='')
fo = gzip.open(d + '/prs.csv.gz', 'wt', encoding='utf-8', newline='')
r = csv.reader(fi)
w = csv.writer(fo)
h = next(r)
w.writerow(h)
ix = h.index('pr_id')
c = 0
for row in r:
    if len(row) > ix and row[ix] in ids:
        w.writerow(row)
        c += 1
fo.close()
print('subset rows', c)
