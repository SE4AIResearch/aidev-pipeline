import pandas as pd
from huggingface_hub import hf_hub_download
R, REV = "hao-li/AIDev", "v3"
def get(n): return pd.read_parquet(hf_hub_download(R, n, repo_type="dataset", revision=REV))
cur, allpr, allrepo = get("pull_request.parquet"), get("all_pull_request.parquet"), get("all_repository.parquet")
print("curated pull_request:", len(cur), "| all_pull_request:", len(allpr), "| all_repository:", len(allrepo))
print("curated columns:", list(cur.columns)); print("all_pr columns:", list(allpr.columns)); print("all_repo columns:", list(allrepo.columns))
rc = next(c for c in ("repo_url", "repository_url") if c in cur)
ra = next(c for c in ("repo_url", "repository_url") if c in allpr)
repos = set(cur[rc]); print("\nrepos in curated pull_request:", len(repos))
A = allpr[allpr[ra].isin(repos)]
print("Definition A: all_pull_request in those repos =", len(A))
sc = next((c for c in ("stars", "stargazers_count") if c in allrepo), None)
uc = next((c for c in ("url", "html_url", "repo_url") if c in allrepo), None)
if sc and uc:
    pop = set(allrepo.loc[allrepo[sc] > 100, uc]); B = allpr[allpr[ra].isin(pop)]
    print(f"Definition B: all_pull_request in repos with stars > 100 ({len(pop)} repos) =", len(B))
    C = allpr[allpr[ra].isin(set(allrepo.loc[allrepo[sc] >= 100, uc]))]
    print("Definition C: stars >= 100 =", len(C))
else:
    B = None
extra = {}
for name, D in (("A", A), ("B", B)):
    if D is None: continue
    ids = set(D["id"]) - set(cur["id"]); miss = set(cur["id"]) - set(D["id"])
    print(f"\n{name}: PRs not in curated table = {len(ids)} | curated PRs not in {name} = {len(miss)}")
    extra[name] = D[D["id"].isin(ids)].copy()
e = extra.get("B") if extra.get("B") is not None and len(extra["B"]) else extra.get("A")
if e is not None and len(e):
    e.to_csv("extra_prs_not_in_curated.csv", index=False)
    print("\n== the extra PRs (saved extra_prs_not_in_curated.csv):", len(e))
    t_all = pd.to_datetime(cur["created_at"], utc=True, errors="coerce")
    t = pd.to_datetime(e["created_at"], utc=True, errors="coerce")
    print("curated created_at min/max:", t_all.min(), "/", t_all.max())
    print("extra   created_at min/max:", t.min(), "/", t.max())
    print("extra created before curated min:", int((t < t_all.min()).sum()), "| after curated max:", int((t > t_all.max()).sum()))
    for c in ("agent", "state"):
        if c in e: print(c, "extra:", e[c].value_counts().to_dict(), "| curated:", cur[c].value_counts().to_dict() if c in cur else "")
    print("repos with extra PRs:", e[ra].nunique())
