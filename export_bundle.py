"""Single-scan, reproducible diagnostics export (no network). V10.0.0."""
MODULE_RELEASE = 'V10.0.0'
import json
from release_contract import RELEASE, validate_scan, verify_review, ReleaseError
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import pandas as pd
from score_policy import FIELDS
from missing_reasons import append_reason_column

FLOW_COLS=(
     '흐름미국추세점수','흐름추세상태','흐름미국5일상대_%p','흐름한국5일상대_%p',
    '흐름격차Z','흐름격차회귀계수','흐름미반영점수','흐름미반영점수상태','흐름미반영점수사유',
    '흐름누적선택기간','흐름누적검증통과','흐름지연선택기간','흐름지연검증통과','흐름누적통과구간','흐름지연통과구간',
    '흐름누적선택사유','흐름누적검증사유','흐름지연선택사유','흐름지연검증사유','흐름배점반영'
)
REASON_FIELDS=(
     '기존미국배점12','미국섹터배점12','미국시차배점2','미국미반영예약2',
    '미국추세배점5','미국확산배점3','시차선행점수','시차잠정점수','시차관찰점수','시차유효일',
     '흐름누적선택기간','흐름지연선택기간','흐름미반영점수','국내섹터배점8','수급점수15',
    '미국연계점수','미국선행연계점수60','국내섹터점수40','국내수급점수','섹터연계점수','수급연계점수',
    'ETF가중1일_%','ETF가중5일_%','돌파경과일','확인거래량배수','확인봉거래량배수','최초상단거래량배수','거래량확인경과일','근접저항','저항까지손익비','비용차감손익비','진입위험_ATR','구조저항기준가격상한'
)


def lead_rows(links):
    rows=[]
    for info in links:
        base={'섹터':info.get('섹터'),**{k:info.get(k) for k in (
            '시차검증통과','시차유효일','시차신호상태','시차장기표본수','시차선행점수','시차잠정점수','시차관찰점수',
            '시차선행점수사유','시차잠정점수사유','시차관찰점수사유','시차유효일사유',
            'ETF구성상태','ETF가중분석사유','ETF가중표본수','미국연계검증','미국선행검증사유','미국검증강세개선_pp','미국검증평균한국초과수익개선_pp',*FLOW_COLS,*FIELDS,'미국예상확정종가시각','미국참고종가시각','미국참고기초배점8','미국최신성사유','미국종가수집출처')}}
        rows.append({**base,'유형':'요약'})
        for r in info.get('시차일별검증',[]):
            for part in ('학습','검증'):
                rows.append({**base,'유형':'정확시차','시차':r['시차'],'구간':part,**r[part]})
        for key,label in (('시차누적검증','누적반응'),('시차워크포워드','워크포워드'),('흐름검증상세','흐름연구')):
            rows.extend({**base,'유형':label,**r} for r in info.get(key,[]))
    frame=pd.DataFrame(rows)
    return append_reason_column(frame, REASON_FIELDS + ('기간','시차','시작행','종료행','평균수익률_%','평균초과수익률_%p','비용차감평균_%'))


def build_zip(data):
    if data.get("release_id") is not None:validate_scan(data)
    snapshot=pd.DataFrame(data.get('kr_all',[])).drop(columns=['점수상세'],errors='ignore')
    snapshot['스캔시각']=data.get('updated_at')
    snapshot=append_reason_column(snapshot, REASON_FIELDS)
    quality=data.get('data_quality',{})
    issue_cols=['영역','검사항목','현재값','기준','판정','상세','미산정 사유','권장조치']
    issues=pd.DataFrame(quality.get('문제목록',[]))
    if issues.empty:
        issues=pd.DataFrame(columns=issue_cols)
    else:
        for c in issue_cols:
            if c not in issues: issues[c]='해당 없음' if c=='미산정 사유' else ''
        issues=issues[issue_cols]
    checks=pd.DataFrame(quality.get('검사결과',[]))
    if checks.empty:
        checks=pd.DataFrame(columns=issue_cols)
    else:
        for c in issue_cols:
            if c not in checks: checks[c]='해당 없음' if c=='미산정 사유' else ''
        checks=checks[issue_cols]
    comparison_cols=['섹터','종목코드','종목명','기준일','미국배점품질','미국배점기준시각','미국보완티커수','미국최신커버리지','미국보완사유','미국확정종가시각','미국종가잠정','미국종가적용상태',
        '미국추세배점5','미국확산배점3','미국시차배점2','미국미반영예약2','미국섹터배점12','미국배점미반영사유','국내섹터배점8','국내섹터배점8사유',
        '기존미국배점12','기존미국배점미반영사유','기존통합점수','통합점수','신규기존점수차','기존최종우선순위',
        '최종우선순위','점수커버리지_점','기존점수커버리지','미국흐름상태','위험주의','진입검토상태','진입검토사유','비용차감손익비','진입위험_ATR','구조저항기준가격상한','가격상한사유','홈진입후보','고정원점수100','확인범위환산점수','확인범위환산통합점수','미국예상확정종가시각','미국참고종가시각','미국참고기초배점8','미국최신성사유','미국종가수집출처','시장위험근거','실제저항순손익비','순1.5R필요가격','구조손익비상태']
    comparison=append_reason_column(snapshot.reindex(columns=comparison_cols), REASON_FIELDS)
    frames={
        'quant_snapshot.csv':snapshot,
        'lead_lag_all_v1000.csv':pd.DataFrame(lead_rows(data.get('us_links',[]))),
        'korea_quant_v1000_issues.csv':issues,
        'korea_quant_v1000_all_checks.csv':checks,
        'score_comparison_v1000.csv':comparison,
    }
    if 'us_freshness' in data: frames['us_ticker_freshness_v1000.csv']=pd.DataFrame(data['us_freshness'])
    if 'macro_checks' in data: frames['market_risk_v1000.csv']=pd.DataFrame(data['macro_checks'])
    for key in ("etf_research","etf_comparison","etf_pairs","etf_holdings","etf_collection","etf_archive","etf_identity_checks","regime_stats","regime_pairs","regime_calendar","integration_stats","integration_pairs","integration_current","supply_observations","pattern_rows","pattern_summary","pattern_ohlcv"):
        if key in data: frames[f"{key}_v1000.csv"]=pd.DataFrame(data[key])
    if 'regime_current' in data: frames['regime_current_v1000.csv']=pd.DataFrame([data['regime_current']])
    if "integration_status" in data: frames["integration_status_v1000.csv"]=pd.DataFrame([{"상태":data["integration_status"]}])
    if "pattern_status" in data: frames["pattern_status_v1000.csv"]=pd.DataFrame([{"상태":data["pattern_status"]}])
    for key in ("backtest_summary","backtest_trades","backtest_equity","backtest_decisions","backtest_signals","backtest_diagnostics"):
        if key in data: frames[f"{key}_v1000.csv"]=pd.DataFrame(data[key])
    if "backtest_status" in data: frames["backtest_status_v1000.csv"]=pd.DataFrame([{"상태":data["backtest_status"]}])
    for key in ("optimization_walkforward","optimization_folds","optimization_comparison","optimization_selection","optimization_replay","optimization_trades","optimization_equity","optimization_decisions"):
        if key in data: frames[f"{key}_v1000.csv"]=pd.DataFrame(data[key])
    if "optimization_status" in data: frames["optimization_status_v1000.csv"]=pd.DataFrame([{"상태":data["optimization_status"]}])
    if "persistence_status" in data: frames["persistence_status_v1000.csv"]=pd.DataFrame(data["persistence_status"])
    for key in ("rank_current_audit","rank_research_summary","rank_research_daily","rank_research_observations","rank_research_meta"):
        if key in data: frames[f"{key}_v1000.csv"]=pd.DataFrame(data[key])
    if "rank_research_status" in data: frames["rank_research_status_v1000.csv"]=pd.DataFrame([{"상태":data["rank_research_status"]}])
    for key in ("stage_summary","stage_daily"):
        if key in data: frames[f"{key}_v1000.csv"]=pd.DataFrame(data[key])
    if "stage_status" in data: frames["stage_status_v1000.csv"]=pd.DataFrame([{"상태":data["stage_status"]}])
    for key in ("decision_rows","decision_summary"):
        if key in data: frames[f"{key}_v1000.csv"]=pd.DataFrame(data[key])
    if "decision_status" in data: frames["decision_status_v1000.csv"]=pd.DataFrame([{"상태":data["decision_status"]}])
    from operations_audit import audit
    frames["operations_audit_v1000.csv"]=pd.DataFrame(audit(data))
    state=data.get("forward_state")
    if state is not None:
        for key in ("plans","decisions","trades","equity","observations","supply","sector_observations","news_observations","stock_observations","etf_observations"):
            frames[f"forward_{key}_v1000.csv"]=pd.DataFrame(state.get(key,[]))
        frames["forward_summary_v1000.csv"]=pd.DataFrame(data.get("forward_summary",[]))
    out=BytesIO()
    with ZipFile(out,'w',ZIP_DEFLATED) as z:
        for name,frame in frames.items():
            z.writestr(name,frame.to_csv(index=False).encode('utf-8-sig'))
        if state is not None:
            from forward_research import dump_state
            z.writestr("forward_ledger_v1000.json",dump_state(state))
        z.writestr('release_info.json',json.dumps({'release':RELEASE,'scanner_release':data.get('release_id'),'exporter_release':MODULE_RELEASE,'scan':data.get('updated_at')},ensure_ascii=False))
        z.writestr('manifest.txt',(
            f"version=V10.0.0\nscan={data.get('updated_at')}\n"
            "Operations audit: operational evidence and research validation separated; authenticated ledger digest only; no automatic investment approval.\n"
            "Decision overview: read-only current evidence, no live score/entry/paper changes. Same-day supply explicitly distinguished.\n"
            "Stage research: six policies, three tie methods, matched common observations, cash for unfilled slots, no live ranking change, previously explored period.\n"
            "Rank research: partial trend20/RS5/sector price proxy8/US joint signal proxy8; no full historical score, 5-session nonoverlap, next open to fifth close, 0.33% fixed cost assumption; replay only, no live rank change. Current audit distinguishes stale supply.\n"
            "Forward: fixed seven separate paper accounts; user checkpoint before next open; no retroactive plans; 30-minute close buffer; automatic checkpoint after explicit init; local SQLite or configured external Supabase; optional external runner, not automatically deployed; no broker. No historical supply reconstruction. Frozen V930 strategy IDs retained.\n"
            "Optimization: fixed 4 risk/exit policies x 5 US filters x 4 patterns; three chronological development subwindows; selected on development only; final 30% already observed, replay only; no live rank or orders. Fixed gross 2R is not observed resistance.\n"
            "Backtest: fixed four patterns with optional pre-open US joint strength; chronological 70/30, cash-constrained next-open conditional fills, same-bar stop first, cost assumptions, no historical supply/macro/news/full rank. Current universe and previously explored period. Research only.\n"
            "Pattern strategy research: four fixed hypotheses; completed OHLC only, nearest actual resistance, costs, no rank or existing entry changes; next possible open is after scan, no P&L validation.\n"
            "ETF research is comparison only; current holdings observation never backfilled. ETF archive local; export for durable backup. Historical comparison is close-to-close excess return, not executable P&L.\n"
            "Integration research: D1 and D1-D3/D5 summed daily excess; delayed D2-D3/D5 conditional on D1 <= 0, split boundaries excluded, overlapping samples, no historical supply, no rank input. Current supply observation only; archive exports for forward testing.\n"
            "Market regime research: prior completed KRX session, current watchlist benchmark, exploratory only, no rank input. ETF identity metadata checks current observation only.\n"
            "Experimental flow ranking; no profit validation.\nRecovered close returns may use raw daily closes or regular-session final 1-minute prices corroborated with Yahoo close-time quotes; see source and observation time in freshness CSV. Same provider, not an independent exchange confirmation.\n"
            "Quote-only same-provider corroborated close may contribute current 5+3 base with explicit provisional quality; no historical research, lag bonus or home entry. Provider daily/minute-confirmed history remains separate.\nFixed 100-point candidate ranking; normalized score retained separately. Stale US base score is reference only. Existing stop/target unchanged. Conditional price ceiling is not an order price.\n"
            "Current target score: US sector 12 + domestic sector 8; legacy 60/40 and 100-point linkage columns are comparison-only.\n"
            "Missing numeric values are retained as blanks in machine-readable columns; see '미산정 사유'. Legacy columns unused by current scoring are labeled '구형·현행 미사용' in UI.\n"
            "Gap score 0 is a measured zero with a specific state/reason; blank means the required inputs or regression sample are unavailable.\n"
            "미국종가잠정 means the next KRX session may receive a newer US close before its open; it does not mean the stored US close is unconfirmed.\n"
        ))
    return out.getvalue()


def build_verified_review(data):
    validate_scan(data)
    if not data.get('persistence_status'):raise ReleaseError('저장소 상태 누락 · 새 스캔 필요')
    p=data['persistence_status'][0]
    if '인증완료' in p:
        import hashlib
        from forward_research import dump_state
        state=data.get('forward_state')
        if state is not None and (p['인증완료'] is not True or p.get('원장SHA256')!=hashlib.sha256(dump_state(state)).hexdigest()):
            raise ReleaseError('원장 인증/해시 불일치')
        if state is None and p.get('계좌초기화') is True:
            raise ReleaseError('초기화된 원장 누락')
    raw=build_zip(data)
    verify_review(raw,data['updated_at'])
    return raw
