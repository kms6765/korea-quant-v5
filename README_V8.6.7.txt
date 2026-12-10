Korea Quant V8.6.7 — Current Score UI / Explicit Zero-vs-Missing Reasons

BASE
- Based on the V8.6.6 project archive and the uploaded V8.6.6 scan diagnostics.
- Preserves the current 100-point candidate score, US sector 12-point allocation, domestic sector 8-point allocation, technical indicators, investor-flow inputs, stop/target calculations and chart panels.
- Keeps the old US 60 / domestic 40 and legacy 100-point linkage outputs only as comparison fields; the primary UI no longer presents them as current scoring.

WHAT CHANGED
1) Current sector score UI
- Replaces the old primary 60/40 and 100-point sector linkage view with the current US 12 + domestic 8 structure.
- Shows US trend (5), breadth (3), active validated lag (2), and reserved research allocation (2, currently zero).
- Shows domestic sector 8-point contribution and the source/reason when the domestic sector value is unavailable.
- Keeps old 60/40 and 100-point outputs in a clearly labeled collapsed comparison-only section.

2) Stock supply UI
- Uses the current individual supply score (15) and current target fields as the primary table.
- Shows US sector 12, domestic sector 8, total score and score coverage alongside investor-flow inputs.
- Moves legacy supply linkage 100-point fields to a collapsed comparison-only section.

3) Zero versus missing diagnostics
- Adds a specific state/reason for the US/KR unreflected-gap research score:
  * zero because US 5-day relative strength is non-positive;
  * zero because historical US/KR regression beta is non-positive;
  * zero because standardized domestic under-reaction gap is non-positive;
  * missing because US/KR paired observations, date alignment, or regression residual variation is insufficient;
  * positive research score, explicitly not connected to live target scoring.
- Adds domestic sector 8-point reason and current scoring component summary.
- Legacy 60/40 and 100-point fields display as '구형·현행 미사용' when blank, rather than appearing as current missing data.
- Numeric zero remains zero; missing numeric values remain blank in machine-readable exports.

4) Exports and versioning
- Top '전체 검증 ZIP 다운로드' creates Korea_Quant_V867_Review.zip.
- Bundle includes quant_snapshot.csv, lead_lag_all_v867.csv, korea_quant_v867_issues.csv, korea_quant_v867_all_checks.csv, score_comparison_v867.csv and manifest.txt.
- Includes the specific gap-score state/reason, current domestic sector score reason, legacy-field explanations, and US→KR validation evidence.

INSTALLATION
- Unzip the archive.
- Upload every file inside V8.6.7 to the root of the existing GitHub repository, replacing prior project files.
- Keep existing Streamlit Secrets/configuration.
- Preserve any populated etf_holdings_history.csv. The distributed CSV is a template; do not overwrite a populated user file with an empty template.
- Redeploy/restart Streamlit and run a fresh full scan. Do not reuse V8.6.6 CSVs to evaluate V8.6.7 UI and reason fields.
- Local run: python -m pip install -r requirements.txt; streamlit run app.py.

TESTS
- 52 automated tests pass (all existing regression tests plus V8.6.7-specific tests).
- Python compilation passed for all 19 project .py files.
- ZIP integrity checked.
- Streamlit browser/runtime and live external APIs were not executed in this build environment.
- Real trading performance/profitability is not validated.

IMPORTANT INTERPRETATION
- '0점' is a valid calculated result; it is not missing data.
- '미산정' means a valid numeric result could not be calculated; read the adjacent reason.
- '미검증' means predefined training/holdout/walk-forward criteria did not pass; it is not a missing-data error.
- '관찰 만료' means the predefined observation window elapsed.
- '국내 반영 확인' means the Korean sector already met the response condition, so it is no longer an unreflected lead signal.
- '구형·현행 미사용' means the field is retained for comparison/compatibility and is not part of the current target score.
- A positive unreflected-gap score is a research indicator only and does not add live target points.

LIMITATIONS
- ETF historical holdings are still user-supplied; automatic point-in-time holdings retrieval is not implemented.
- The reserved 2 points remain zero until independent delayed-response validation is completed.
- No real-money profitability, live API stability, or Streamlit browser behavior is claimed as validated.
