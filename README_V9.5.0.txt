V9.5.0 partial rank research / score audit
Upload files at repository root; retain Secrets and existing ETF/history/ledger data.
New rank_research.py and release_manifest_v950.json are mandatory.
Existing live ranking, risk rules and frozen forward accounts unchanged.
Storage status in V941 Review: QUANT_LEDGER_PASSWORD not configured; set only in Streamlit Secrets.
SQLite local storage may disappear on redeploy. Supabase optional; see README_V9.4.0.txt.
Research: trend20 exact formula, RS5 existing thresholds, domestic price-only proxy (positive sector mean 20d return minus watchlist mean, capped 8), US joint ETF/basket positive absolute and relative return signal proxy (8/0; missing excluded). Not a replay of technical60, domestic supply8, US12 or supply15. No historical market cap or news. 5-session non-overlap, equal weight top5/10/20, next-open to fifth close, fixed 0.33% assumed round-trip cost, deterministic code tie order, common known candidate pool, missing outcomes invalidate period comparisons without changing selection. Current universe and reused historical periods; no independent validation, no portfolio equity.
V941 actual replay: 71467 OHLCV, 14668 US pairs, 8879 stock-window observations, 131 scheduled windows, 27 insufficient common candidates, 104 evaluated windows, 95 complete windows (76 development,19 replay). 42 summary rows. All 91 current raw point sums match; all 91 supply dates prior day.
158 tests passed; 1 existing pandas FutureWarning. Streamlit browser, real external storage and scheduled runner not exercised.
