import csv, json, os, re, subprocess, sys, time, urllib.request, urllib.error
import pandas as pd

def token():
    for k in ("GITHUB_TOKEN", "GH_TOKEN", "GITHUB_PAT", "GITHUB_API_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    try:
        t = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20).stdout.strip()
        if t:
            return t
    except Exception:
        pass
    return None

TOK = token()
if not TOK:
    print("NO TOKEN FOUND in environment or gh"); sys.exit(1)

def get(url):
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + TOK, "Accept": "application/vnd.github+json", "User-Agent": "aidev-rq3"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                time.sleep(30 * (attempt + 1)); continue
            return {"error": e.code}
        except Exception:
            time.sleep(5)
    return {"error": "failed"}

GEN = re.compile(r"(^|/)(node_modules|vendor|vendors|third_party|dist|build|out|\.next|coverage|__pycache__|site-packages|venv|\.venv|bower_components|Pods)/|\.min\.(js|css)$|(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|composer\.lock|Gemfile\.lock)$|\.(map|pyc|class|jar|zip|png|jpg|jpeg|gif|svg|ico|woff2?|ttf|pdf|mp4|csv|parquet|sqlite|db|bin|so|dll|exe|wasm)$", re.I)
SRC = re.compile(r"\.(py|js|jsx|ts|tsx|java|kt|c|cc|cpp|h|hpp)$", re.I)

d = pd.read_csv("rq3_out_11k/rq3_biggest_prs.csv").drop_duplicates(subset=["url", "list"])
rows = []
for _, r in d.iterrows():
    m = re.match(r"https://github.com/(.+)/pull/(\d+)", r.url)
    repo, num = m.group(1), m.group(2)
    meta = get(f"https://api.github.com/repos/{repo}/pulls/{num}")
    if "error" in meta:
        rows.append(dict(list=r["list"], group=r.group, repo=repo, pr=num, R=r.R, label="FETCH_FAILED_" + str(meta["error"]))); continue
    files, page = [], 1
    while page <= 30:
        chunk = get(f"https://api.github.com/repos/{repo}/pulls/{num}/files?per_page=100&page={page}")
        if not isinstance(chunk, list) or not chunk:
            break
        files += chunk
        if len(chunk) < 100:
            break
        page += 1
    tot = sum(f["additions"] + f["deletions"] for f in files) or 1
    gen = sum(f["additions"] + f["deletions"] for f in files if GEN.search(f["filename"]))
    src = sum(f["additions"] + f["deletions"] for f in files if SRC.search(f["filename"]) and not GEN.search(f["filename"]))
    ren = sum(1 for f in files if f["status"] == "renamed")
    nf = len(files) or 1
    if gen / tot >= 0.5:
        label = "generated_or_vendored"
    elif ren / nf >= 0.5:
        label = "mass_rename_or_move"
    elif src / tot >= 0.5:
        label = "source_work"
    else:
        label = "mixed_or_other"
    tops = pd.Series([f["filename"].split("/")[0] for f in files]).value_counts().head(3).to_dict() if files else {}
    rows.append(dict(list=r["list"], group=r.group, repo=repo, pr=num, R=r.R, size=r["size"], title=(meta.get("title") or "")[:60],
                     changed_files=meta.get("changed_files"), files_listed=len(files), truncated=len(files) >= 3000,
                     gen_pct=round(100 * gen / tot), src_pct=round(100 * src / tot), renamed_files=ren, label=label, top_dirs=json.dumps(tops)))
    print(repo, num, label, flush=True)
out = pd.DataFrame(rows)
out.to_csv("rq3_out_11k/rq3_biggest_prs_classified.csv", index=False)
pd.set_option("display.width", 250, "display.max_colwidth", 45)
print(out.drop(columns=["top_dirs", "size"], errors="ignore").to_string(index=False))
print(out.groupby(["list", "label"]).size())
