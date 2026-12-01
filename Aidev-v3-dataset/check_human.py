import pandas as pd
from huggingface_hub import HfApi, hf_hub_download
R, REV = "hao-li/AIDev", "v3"
files = HfApi().list_repo_files(R, repo_type="dataset", revision=REV)
print("files with 'human' or 'repo' in the name:", [f for f in files if "human" in f.lower() or "repo" in f.lower()])
get = lambda n: pd.read_parquet(hf_hub_download(R, n, repo_type="dataset", revision=REV))
cur, arepo = get("pull_request.parquet"), get("all_repository.parquet")
hum_name = next(f for f in files if "human" in f.lower() and "pull" in f.lower() and f.endswith(".parquet"))
hum = get(hum_name)
print("\nhuman table:", hum_name, "| rows:", len(hum), "| columns:", list(hum.columns))
rc = next(c for c in ("repo_url", "repository_url") if c in hum)
cur_repos = set(cur["repo_url"])
pop = set(arepo.loc[arepo["stars"] > 100, "url"])
pop_ge = set(arepo.loc[arepo["stars"] >= 100, "url"])
print("\ncurated repos:", len(cur_repos), "| repos with stars > 100:", len(pop), "| stars >= 100:", len(pop_ge))
for name, S in (("2,807 curated repos", cur_repos), ("2,836 repos with stars > 100", pop), ("stars >= 100", pop_ge)):
    m = hum[hum[rc].isin(S)]
    print(f"human PRs in {name}: {len(m)} | distinct repos: {m[rc].nunique()}")
print("\nhuman PRs in repos NOT in all_repository:", int((~hum[rc].isin(set(arepo['url']))).sum()),
      "| distinct such repos:", hum.loc[~hum[rc].isin(set(arepo['url'])), rc].nunique())
for f in [f for f in files if "human" in f.lower() and "repo" in f.lower() and f.endswith(".parquet")]:
    hr = get(f); print("\nhuman repository file", f, "rows:", len(hr), "| columns:", list(hr.columns))
    if "stars" in hr:
        uc = next(c for c in ("url", "html_url", "repo_url") if c in hr)
        print("  repos with stars > 100:", int((hr["stars"] > 100).sum()),
              "| human PRs in them:", int(hum[rc].isin(set(hr.loc[hr["stars"] > 100, uc])).sum()))
