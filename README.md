# Brazil · Country Dashboard

**Question:** Can Brazil's commodity export earnings keep the real and its government borrowing costs stable as public debt rises and El Niño hits the farm belt?

A static dashboard (`docs/index.html`) of 13 series in four groups. A Python script refreshes the data every day through GitHub Actions, and GitHub Pages publishes the page. No API keys are needed.

| Group | Series | Source | Frequency |
|---|---|---|---|
| Growth and inflation | Real GDP growth, % y/y | IBGE SIDRA table 5932 | Quarterly |
| | Real exchange rate vs. USD (index, mean = 100; higher = weaker real) | Computed: BCB PTAX (SGS 1) × US CPI (FRED CPIAUCSL) ÷ IPCA (SGS 433) | Monthly |
| | Headline inflation (IPCA), 12-month % | BCB SGS 433, compounded; cross-checked against SGS 13522 | Monthly |
| Exports | Export commodity-price index IC-Br, USD, Dec 2005 = 100 | BCB SGS 29042 | Monthly |
| | Oil (Brent), $/bbl | IMF via FRED POILBREUSDM | Monthly |
| | Coffee (other mild arabica), ¢/lb | IMF via FRED PCOFFOTMUSDM | Monthly |
| | Beef, ¢/lb | IMF via FRED PBEEFUSDM | Monthly |
| Government | 10-year bond yield, % (NTN-F with maturity closest to 10 years) | Tesouro Nacional, Tesouro Direto rates file | Weekly |
| | Gross general government debt, % of GDP | BCB SGS 13762 | Monthly |
| | Unemployment rate, % (rolling 3 months) | IBGE SIDRA table 6381 (PNAD Contínua) | Monthly |
| Climate | Rainfall anomaly, mm vs. 1991–2020 (3 farm-belt sites) | Open-Meteo historical API (ERA5) | Monthly |
| | Temperature anomaly, °C vs. 1991–2020 (3 farm-belt sites) | Open-Meteo historical API (ERA5) | Monthly |
| | Ocean currents: Oceanic Niño Index (ENSO), °C | NOAA Climate Prediction Center | Monthly (3-month seasons) |

The farm-belt sites are Varginha, MG (coffee), Sorriso, MT (soy and cattle) and Rio Verde, GO (soy and corn).

## Setup (one time, about 5 minutes)

1. Create a new **public** GitHub repository, e.g. `brazil-dashboard`.
2. Upload everything in this folder, keeping the folder structure. The `.github` folder is hidden on Mac: in Finder, press **Cmd + Shift + .** to show it. Or drag the whole folder into GitHub's "upload files" page.
3. **Settings → Actions → General → Workflow permissions:** select **Read and write permissions**, then click Save.
4. **Settings → Pages:** Source = *Deploy from a branch*, Branch = `main`, folder = `/docs`, then click Save.
5. **Actions → Refresh dashboard data → Run workflow.** The first run takes a few minutes, mostly for the 14 MB Treasury file and the 35 years of daily weather data.
6. Open `https://<your-username>.github.io/brazil-dashboard/`.

## How the refresh works

- **Schedule:** `.github/workflows/refresh.yml` runs every day at 11:17 UTC. You can also start it by hand with *Run workflow*.
- **Retrieval:** `scripts/fetch_data.py` downloads every series and writes `docs/data/data.json`. The workflow then commits that file, so GitHub Pages serves the new data.
- **Last successful refresh:** this time is shown at the top of the page. It only moves forward when all 13 series refresh and pass verification.
- **Verification (one observation per series):** after building each series, the script re-requests one observation from the source in a separate, narrower request (for example SGS `/ultimos/1`, SIDRA `last 1`, or FRED for that single date). It then compares that value with the stored one. Inflation is checked against BCB's own published 12-month IPCA. The RER is checked by re-downloading that month's daily PTAX quotes, and the climate series by re-fetching that month's daily weather data. Results appear in the table at the bottom of the dashboard.
- **Failures:** if a source is down, the last good data stays on the chart with a red "stale" flag, and the run is logged in `docs/data/refresh_log.json`.

### Showing that the refresh works

1. Open the **Actions** tab and screenshot a green run. Its log prints the latest observation of each series and `verify OK` for each one.
2. Screenshot the commit history of `docs/data/data.json`, which gets one "Data refresh …" commit per day.
3. Screenshot the dashboard's status bar ("13 of 13 series refreshed and verified") and the verification table.

## Run locally

```bash
pip install -r requirements.txt
python scripts/fetch_data.py          # writes docs/data/data.json
cd docs && python -m http.server 8000  # open http://localhost:8000
python tests/test_offline.py          # offline test with synthetic data (no internet needed)
```

## Notes and limitations

- **Coffee and beef:** these are IMF benchmark prices, not Brazilian export unit values. The coffee series is "other mild arabica", while Brazil mainly ships natural arabica and robusta. The beef series is a world benchmark.
- **10-year yield:** this comes from Tesouro Direto's retail rates on the NTN-F bond closest to 10 years. It tracks the secondary market closely but is not a constant-maturity series, so it jumps slightly when the chosen bond changes.
- **Real exchange rate:** this is a bilateral rate against the dollar only, not a trade-weighted rate. The level is relative to its own sample mean, which is not an equilibrium value.
- **Climate:** rainfall and temperature are reanalysis data for three sites, not national averages. The ONI measures the Pacific (ENSO), which affects Brazilian weather through teleconnections; it does not measure Brazil's own ocean.
- GitHub turns off scheduled workflows after 60 days with no repository activity. If that happens, re-enable the workflow in the Actions tab.
