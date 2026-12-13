# Nepal silver morning forecast

Use the XAGUSD quote ending at **09:30 Kathmandu time** on the expected Nepal publication date. Sunday uses the final Friday US session bar, usually early Saturday in Nepal. The workflow starts at 03:28 UTC (09:13 NPT) to allow for queue delays. The target time is 03:45 UTC year-round.

## Install on GitHub

1. Extract the ZIP and put its contents at the repository root on the default branch. Include the hidden `.github/workflows/silver.yml` path. The root should contain `forecast.py` and `replay.json`. Git preserves the hidden folder when you commit it.
2. In the desired Discord channel, open **Edit Channel → Integrations → Webhooks**, create a webhook and copy its URL. In GitHub open **Settings → Secrets and variables → Actions → New repository secret**. Name it `DISCORD_WEBHOOK_URL` and paste the URL as its value.
3. Enable Actions. Select **Actions → Nepal silver → Run workflow** for an immediate update on Discord. Manual runs fetch the newest timestamped XAGUSD quote available from Gold API or the completed 15-minute archive, plus the latest Nepal and FX rates. Only spot provides a time of day. Each attempt includes the run and attempt numbers and a log link.

Manual estimates use the latest available spot and FX, so their accuracy can differ from the 09:30 study. They target the next expected Sunday–Friday publication. If the local feed still lacks today's expected price at noon, the update reports prices and flags uncertain publication status. The same applies when the expected publication is overdue. For offline testing only, use `python3 forecast.py --replay`.

The Action uses Python 3.11+ on Ubuntu and has read-only repository permissions. It may wait on the runner for about 17 minutes on each scheduled day. Scheduled jobs can be delayed or dropped. Review the Actions logs if a message is missing. A successful forecast produces a JSON artifact with the previous and current spot, FX and quote timestamps.

## What the alert means

The local rate is an estimate in NPR per tola for an expected publication day. Monday through Friday the runner polls [Gold API](https://gold-api.com/) near 09:30 for a quote timestamped in the last 45 seconds before or at cutoff. The archive provider can lag. A late run needs the exact archived 09:30 bar. Sunday uses the archived weekend close. A provider timestamp can differ from the last actual trade time.

If a Nepal quote already appears, Discord receives a publication status. If inputs fail validation or the runner misses the 09:58 deadline, Discord receives a failure message. Local publication mirrors may lag. The holiday calendar and the exact time of release are unknown. A holiday can receive a forecast. Previous Nepal quotes older than seven days and FX more than four days old are rejected.

## Reproduce the analysis

Open `Silver_Timing.ipynb` in the extracted folder or run `python study.py` from the repository root with pandas and NumPy installed. The notebook also uses matplotlib. The research files are optional for the scheduled workflow.

The included CSVs contain the [Nepal silver archive](https://binayabaral.github.io/nepal-market-data/metals/silver/), the USD column from the [NRB mirror](https://github.com/zeutonx/NEPSE-Data), and the subset of [Forex Strategy Builder](https://forexsb.com/historical-forex-data) Dukascopy closes matched to the specified cutoffs. Timestamps denote bar ends in Nepal time, following [Yllvar’s UTC interpretation](https://github.com/yllvar/fx-historical-data). Use the included snapshots for replication because the raw feeds roll forward. The compressed inputs only cover the tested grid.

Each candidate uses the last close at or before its cutoff, with at most 72 hours of carry. Each uses FX dated before the observation's local calendar day. The previous comparison uses the same cutoff relative to the last Nepal publication. Saturday rows are excluded throughout, including 15 changed and 19 unchanged Saturday entries during the main evaluation. This matches the chosen Sunday–Friday schedule. In live use the monitor requires exact weekday archive references and recognizable Saturday closes. Replaying those stricter archive checks reproduced 857 of 882 predictions to the nearest paisa. The other 25 lacked an eligible bar for one of the references. Actual runner availability and cross-provider price differences require forward monitoring.

The clock scan uses 15-minute bars from July 2018, training through 2021 and validating on 2022–23. Each model refits through 2023 for the January 2024 to December 11, 2026 comparison. The 5-minute sensitivity study starts in March 2024, validates on 2025 and tests on 2026. Its coefficients and dates differ. The workflow uses the 15-minute model at 09:30. The model coefficients are frozen. The schedule was chosen after comparing historical results, so the selected schedule still needs forward validation.

In the timing tables, negative minutes count back from midnight on the Nepal target date. MAE is in NPR/tola, r is the Pearson correlation of price changes, flat_mae carries the last local rate forward, and a and b are the intercept and slope. The 10:00 and later rows are descriptive because publication may have begun. The data cannot identify the internal fixing time or distinguish the committee's Indian and global inputs.
