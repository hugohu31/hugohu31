# Setup guide

This project powers the special GitHub Profile repository **`hugohu31/hugohu31`**.
It is separate from the Docusaurus blog repository `hugohu31.github.io` and from any project repository.

## 1. Create the profile repository

1. GitHub → New repository.
2. Repository name: `hugohu31` (exactly your GitHub username).
3. Set it to **Public**.
4. Copy this project's files into the repository root and push the `main` branch.
5. GitHub will display the root `README.md` on your profile page.

## 2. Allow the workflow to push updates

Open the new repository → **Settings → Actions → General → Workflow permissions**.
Select **Read and write permissions**, then save.

The workflow declares `permissions: contents: write` and uses GitHub's built-in `GITHUB_TOKEN`; no PAT or secret is required.

## 3. Run the first update

Open **Actions → Update competitive programming profile → Run workflow**.
Wait for completion, then refresh your GitHub profile. The scheduled job runs daily at **00:17 UTC** (GitHub may delay scheduled jobs during busy periods).

## 4. Local run (optional)

Python 3.10+ is required.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python scripts/update_profile.py
```

## 5. Data sources and counting rules

- **Codeforces** uses the official public `user.info`, `user.rating`, and `user.status` API methods.
  Accepted problems are deduplicated by contest ID and problem index.
- **AtCoder submissions** use the community-maintained AtCoder Problems API.
  The script caches submissions and incrementally requests new records, with a one-day overlap.
  Its submissions endpoint returns at most 500 records per request.
- **AtCoder rating history** is read from the public `/users/{username}/history/json` endpoint.
- **AtCoder estimated difficulty** comes from AtCoder Problems `problem-models.json`;
  it is not an official AtCoder difficulty rating.
- **Problem titles** for AtCoder come from AtCoder Problems `problems.json`.
- **Heatmaps** show the last 52 weeks. A solved problem contributes to the UTC date of its
  **first accepted submission**, so re-solving a problem does not inflate activity.
- **Difficulty histograms** use 200-point buckets for official Codeforces problem ratings and
  400-point buckets for AtCoder Problems estimated difficulty. Problems without a value are
  shown as `Unrated`.
- **Totals** are the sum of each platform's de-duplicated AC count. The same problem solved on
  both platforms is counted once on each platform, not once overall.
- **Category counts** count a problem once per matching canonical category. A problem can appear
  in several categories, so category counts do not add up to the solved total.
- **No contest history list** is rendered. Rating curves remain available without turning the
  profile into a contest log.
- Image links include a `?v=` timestamp so GitHub's image proxy picks up regenerated SVGs instead
  of serving a stale cached copy.

## 6. Optional AtCoder algorithm tags

AtCoder does not publish algorithm tags, and the AtCoder Problems API does not provide them.
This project therefore never guesses a tag:

- Problems with a mapping contribute to the matching canonical categories.
- Problems without a mapping are counted as `Unclassified`.

You can supply a mapping in either of two ways:

1. Commit `data/atcoder_tags.json` with a problem-to-tag map. Keys are AtCoder problem IDs
   (case-insensitive), and values are tag lists:

   ```json
   {
     "abc271_ex": ["DP", "数学"],
     "arc151_c": ["数据结构"]
   }
   ```

2. Set the repository variable `ATCODER_TAGS_URL` to a raw JSON file with the same shape
   (for example a community-maintained mapping). The workflow downloads it into
   `data/atcoder_tags.json` on each run. If the download fails, the cached file is used.

English and Chinese tag names are accepted; see `AC_TAG_CATEGORY` in
`scripts/update_profile.py` for the recognized names. Unrecognized tags are ignored and the
problem becomes `Unclassified` unless another recognized tag maps it. The committed
`data/atcoder_tags.json` currently seeds the problems that have been solved so far; extend it
when you solve new problems and want them categorized.

## 7. Generated files

- `README.md` — only the block between `<!-- CP-STATS:START -->` and `<!-- CP-STATS:END -->`
  is replaced.
- `assets/codeforces-rating.svg`, `assets/atcoder-rating.svg` — rating history curves.
- `assets/codeforces-heatmap.svg`, `assets/atcoder-heatmap.svg` — 52-week heatmaps.
- `assets/codeforces-difficulty.svg`, `assets/atcoder-difficulty.svg` — vertical histograms.
- `assets/codeforces-tags.svg`, `assets/atcoder-tags.svg` — algorithm category charts.
- `data/*.json` — cached public API responses and `summary.json`.

The Codeforces and AtCoder panels are generated independently; only the overall solved total
combines the two platforms.

## 8. Troubleshooting

- **Workflow is missing:** confirm `.github/workflows/update-stats.yml` is committed to the default branch.
- **Permission denied on push:** set Actions workflow permissions to **Read and write permissions**.
- **API/network error:** inspect the Actions log and rerun later. AtCoder Problems is community-maintained and its API may change or be temporarily unavailable.
- **No README changes:** there may be no new data, or GitHub may have delayed the scheduled run.
- **Long first run:** a large submission history requires multiple API pages. Later daily runs are incremental.
- **AtCoder categories all `Unclassified`:** no tag mapping is available yet. Add
  `data/atcoder_tags.json` or configure `ATCODER_TAGS_URL`.

The script stops on API errors before replacing the README statistics section, avoiding publishing
partially collected statistics.
