# Setup guide

This project powers the special GitHub Profile repository **`hugohu31/hugohu31`**.
The generated profile is **Codeforces-only** and image-first.

## 1. Create the profile repository

1. GitHub → New repository.
2. Repository name: `hugohu31` (exactly your GitHub username).
3. Set it to **Public**.
4. Copy this project's files into the repository root and push the `main` branch.
5. GitHub will display the root `README.md` on your profile page.

## 2. Allow the workflow to push updates

Open the new repository → **Settings → Actions → General → Workflow permissions**.
Select **Read and write permissions**, then save.

The workflow declares `permissions: contents: write` and uses GitHub's built-in
`GITHUB_TOKEN`; no PAT or secret is required.

## 3. Run the first update

Open **Actions → Update Competitive Programming Stats → Run workflow**.
Wait for completion, then refresh your GitHub profile. The scheduled job runs daily at
**00:17 UTC** (GitHub may delay scheduled jobs during busy periods).

## 4. Local run (optional)

Python 3.10+ is required.

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install -r requirements.txt
python scripts/update_profile.py
```

## 5. Data sources and counting rules

- **Codeforces** uses the official public `user.info`, `user.rating`, and `user.status`
  API methods. Accepted problems are deduplicated by contest ID and problem index.
- **Avatar:** the profile card uses the Codeforces `avatar` field (falling back to
  `titlePhoto`). The image is fetched from the equivalent
  `https://codeforces.com/userpic/...` path and embedded as a base64 data URI, so the
  SVG does not depend on an external image request. If the download fails, the card
  falls back to a letter avatar.
- **Heatmap** shows the last 52 weeks. A solved problem contributes to the UTC date of
  its **first accepted submission**, so re-solving a problem does not inflate activity.
- **Problems Solved by Rating** uses 100-point buckets for official Codeforces problem
  ratings. Only rated problems are shown; the number of excluded unrated problems is
  reported under the chart.
- **Tags Distribution** counts each official tag once per solved problem, shows the top
  8 tags, and groups all remaining tags as `Other`. A problem can contribute to more
  than one tag, so the pie represents tag occurrences, not unique solved problems.
- **Contest Stats** covers the rating history: contest count, best/worst rank,
  first/last contest date, and total unique solved problems.
- **No Markdown statistics table** is generated. The numbers are shown in the SVG cards
  and charts. Only the compact Recent Solved Problems table remains.
- Image links include a `?v=` timestamp so GitHub's image proxy picks up regenerated
  SVGs instead of serving a stale cached copy.

## 6. Generated files

- `README.md` — only the block between `<!-- CP-STATS:START -->` and
  `<!-- CP-STATS:END -->` is replaced.
- `assets/codeforces-profile.svg` — profile info card with the real avatar.
- `assets/codeforces-contests.svg` — six contest-statistics cards.
- `assets/codeforces-rating.svg` — rating changes over time with rank-threshold lines.
- `assets/codeforces-difficulty.svg` — problems solved by rating.
- `assets/codeforces-tags.svg` — top-8 tags pie chart with `Other`.
- `assets/codeforces-heatmap.svg` — 52-week activity heatmap.
- `data/*.json` — cached Codeforces API responses and `summary.json`.

## 7. Troubleshooting

- **Workflow is missing:** confirm `.github/workflows/main.yml` is committed to the
  default branch.
- **Permission denied on push:** set Actions workflow permissions to **Read and write
  permissions**.
- **API/network error:** inspect the Actions log and rerun later.
- **No README changes:** there may be no new data, or GitHub may have delayed the
  scheduled run.
- **Long first run:** a large submission history requires multiple API pages. Later
  daily runs are incremental.
- **Avatar missing:** the Codeforces image endpoint may temporarily block automated
  requests. The card then shows the letter fallback; the next run will retry.

The script stops on API errors before replacing the README statistics section,
avoiding publishing partially collected statistics.
