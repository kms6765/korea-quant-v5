Korea Quant V8.6.6 — Missing-Reason Diagnostics / UI Clarity

BASE
- Based on the uploaded V8.6.5 project ZIP.
- Existing 100-point candidate score, 12-point US allocation, technical indicators, domestic supply logic, risk gates, stop/target formulas and chart panels are retained.
- This version improves explanation of unavailable values. It does not convert unknown values to zero and does not relax validation thresholds.

WHAT CHANGED
1) Human-readable reasons for missing values
- New missing_reasons.py distinguishes data unavailable, no selected lag, validation failure, trend weakening, observation expiry, domestic response already reflected, date mismatch, insufficient paired history, and missing ETF holdings history.
- UI tables replace literal None/NaN cells with '미산정' and add a '미산정 사유' column when needed.
- Stock cards show why the legacy US score or current lag score is not applied.
- Diagnostic rows include '미산정 사유'; current value strings use '미산정' instead of 'None'.
- Machine-readable CSV numeric fields remain blank/null; explanatory reason columns are added separately. No null is fabricated into a numeric zero.

2) More specific research explanations
- flow_research.py adds selection and validation reasons for cumulative windows and first-day-unreflected delayed windows.
- delay_engine.py adds reasons for lag score, provisional score, observation score, selected lag and US/KR gap score.
- ETF engine explains why weighted holdings analysis is unavailable (empty file, stale/publication timing, or insufficient verified US weight/price coverage).

3) US close timing label clarified
- Existing boolean '미국종가잠정' is preserved for compatibility.
- UI explains it as '최근 확정 미국 종가 사용 · 다음 한국장 전 미국장 추가 종가 가능(잠정 적용)'. It does NOT mean the stored US close itself is unconfirmed.

4) Exports
- Top '전체 검증 ZIP 다운로드' creates Korea_Quant_V866_Review.zip.
- Bundle includes quant_snapshot.csv, lead_lag_all_v866.csv, korea_quant_v866_issues.csv, korea_quant_v866_all_checks.csv, score_comparison_v866.csv and manifest.txt.
- Exported data retains original numeric/null values and adds a row-level '미산정 사유' field.

INSTALLATION
- Unzip the archive.
- Upload every file inside V8.6.6 to the root of the existing GitHub repository, replacing prior project files.
- Keep existing Streamlit Secrets/configuration.
- Preserve any populated etf_holdings_history.csv. The distributed CSV is a blank template; do not overwrite a populated user file with the blank template.
- Reboot/redeploy Streamlit and run a fresh scan. Do not reuse V8.6.5 CSVs to evaluate V8.6.6 reason fields.
- Local run: python -m pip install -r requirements.txt; streamlit run app.py.

TESTS
- 45 automated tests pass (existing regression tests plus new missing-reason/export tests).
- Python compilation passed for all project .py files.
- Streamlit browser/runtime and live external APIs were not executed in this build environment.

IMPORTANT INTERPRETATION
- '미산정' means no valid numeric result was calculated; see the adjacent reason.
- '0점' is a valid calculated score where the input exists but the signal/condition is inactive or weak.
- '미검증' means the predefined training/holdout/walk-forward criteria did not pass; it is not a missing-data error.
- '관찰 만료' means the predefined observation window elapsed.
- '국내 반영 확인' means the Korean sector already met the response condition, so it is no longer an unreflected lead signal.
- 'ETF 구성 이력 미제공' means no point-in-time historical holdings/weights file was supplied; ETF weighted returns cannot be calculated.

LIMITATIONS
- ETF historical holdings are still user-supplied; automatic historical holdings retrieval is not implemented.
- No new trading signal or score weight was added by this version. It improves interpretation and diagnostics only.
- No real-money profitability, live data API stability, or Streamlit browser behavior is claimed as validated.
