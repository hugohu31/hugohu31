# Setup guide

This project is for the special GitHub Profile repository **`hugohu31/hugohu31`**.
It is separate from your Docusaurus blog repository `hugohu31.github.io` and any project repository.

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

- Codeforces uses the official public `user.info`, `user.rating`, and `user.status` API methods. Accepted problems are deduplicated by contest ID and problem index.
- AtCoder submissions use the community-maintained AtCoder Problems API. The script caches submissions and incrementally requests new records, with a one-day overlap. Its submissions endpoint returns at most 500 records per request.
- AtCoder rating history is read from the public `/users/{username}/history/json` endpoint.
- AtCoder estimated difficulty comes from AtCoder Problems `problem-models.json`; it is not an official AtCoder difficulty rating.
- Codeforces tags are counted once for each uniquely solved problem. AtCoder tags are not shown because this implementation does not have a reliable matching tag source.
- All public submissions are scanned on the first run. Later Codeforces runs page from newest submissions until cached history is encountered. AtCoder submissions are incrementally fetched and merged by submission ID.

## 6. Troubleshooting

- **Workflow is missing:** confirm `.github/workflows/update-stats.yml` is committed to the default branch.
- **Permission denied on push:** set Actions workflow permissions to **Read and write permissions**.
- **API/network error:** inspect the Actions log and rerun later. AtCoder Problems is community-maintained and its API may change or be temporarily unavailable.
- **No README changes:** there may be no new data, or GitHub may have delayed the scheduled run.
- **Long first run:** a large submission history requires multiple API pages. Later daily runs are incremental.

The script stops on API errors before replacing the README statistics section, avoiding publishing partially collected statistics.
