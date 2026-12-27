# -*- coding: utf-8 -*-
"""
Korea Quant V10.0.0 Cloud Orchestrator — 10모듈 분리 & 고속 병렬 스캔 지휘자
- 미국 시세+5년이력 단일 호출 통합 (Yahoo HTTP 요청 약 50% 절감)
- HTTP Keep-Alive 연결 풀링 + 독립 뉴스 캐시(news_bundle) 연동
- 시장 국면 브레드스(91종목 중 20일선 상회 비율) & VIX÷16 일일 기대변동폭 계산
"""
MODULE_RELEASE = 'V10.0.0'
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from score_policy import apply_flow_policy, apply_fixed_rank_basis
from freshness import session_diagnostic, macro_diagnostics, expected_us_close, fmt, latest_valid
from entry_review import review_entry
from live_close import apply_live_overlay, quote_overlay, PROVISIONAL
from etf_strategy import collect_holdings, archive_observations, extra_holdings_symbols, build_etf_research, append_etf_quality
from data_fetcher import fetch_us_history
from etf_identity import enrich_holdings
from regime_research import build_regime_research
from etf_engine import load_holdings, holdings_symbols, etf_observation
from datetime import datetime

import pandas as pd

from data_fetcher import (
    calc_nq_kospi_correlation,
    fetch_kospi_night_futures,
    fetch_us_chart_bundle,
    fetch_yahoo_quote,
    us_market_session_status,
)
from linkage_engine import (
    apply_integrated_ranking,
    attach_individual_rs,
    attach_supply_to_targets,
    build_integrated_data_quality,
    build_rotation_ranking,
    build_supply_rankings,
    build_us_links,
    build_us_sector_leaders,
)
from news_engine import build_event_signals, fetch_all_news_bundle
from scoring_engine import (
    analyze_kr_item,
    backtest_history,
    calculate_position_size,
    calculate_trade_plan,
    krx_tick_size,
    mcap_turnover_thresholds,
    run_backtest,
    score_kr_history,
    summarize_backtest,
)
from universe import (
    KR_UNIVERSE,
    KST,
    PRIORITY_RANK,
    SECTOR_TO_US_ETF,
    US_SECTOR_CONFIG,
    US_WATCHLIST,
    parse_universe_csv,
)

__all__ = [
    "KR_UNIVERSE",
    "US_SECTOR_CONFIG",
    "US_WATCHLIST",
    "parse_universe_csv",
    "run_cloud_scan",
    "fetch_all_news_bundle",
    "run_backtest",
    "backtest_history",
    "summarize_backtest",
    "score_kr_history",
    "calculate_trade_plan",
    "calculate_position_size",
    "krx_tick_size",
    "mcap_turnover_thresholds",
]


def run_cloud_scan(universe=None, news_bundle: dict | None = None, *, archive_cfg=None) -> dict:
    universe = tuple(KR_UNIVERSE if universe is None else universe)
    if not universe:
        raise ValueError("관심종목이 비어 있습니다")
    now_str = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST")

    # 5년 이력이 필요한 미국 티커 목록 (섹터 ETF/대표기업 + SPY + NQ=F)
    holdings, holdings_status = load_holdings()
    hist_needed = {sym for sec, sym, _ in US_WATCHLIST if sec != "매크로"} | {"SPY", "NQ=F"}

    with ThreadPoolExecutor(max_workers=12) as ex:
        fut_night = ex.submit(fetch_kospi_night_futures)
        fut_etf = ex.submit(collect_holdings, [cfg["etf"][0] for cfg in US_SECTOR_CONFIG.values()])
        fut_news = ex.submit(fetch_all_news_bundle) if news_bundle is None else None

        # 단일 호출로 시세 + 5년이력을 동시에 가져와 Yahoo 호출 수 절반 감축
        fut_us_tasks = []
        for item in US_WATCHLIST:
            _, sym, _ = item
            if sym in hist_needed:
                fut_us_tasks.append(("bundle", sym, ex.submit(fetch_us_chart_bundle, item)))
            else:
                fut_us_tasks.append(("quote", sym, ex.submit(fetch_yahoo_quote, item)))

        extra_symbols = sorted(holdings_symbols(holdings) - {x[1] for x in US_WATCHLIST})
        extra_tasks = [(sym,ex.submit(fetch_us_chart_bundle,("ETF 구성",sym,sym))) for sym in extra_symbols]
        fut_kr_items = [ex.submit(analyze_kr_item, item) for item in universe]

        us_rows = []
        histories = {}
        for kind, sym, fut in fut_us_tasks:
            if kind == "bundle":
                quote_row, hist_series = fut.result()
                us_rows.append(quote_row)
                histories[sym] = hist_series
            else:
                us_rows.append(fut.result())

        for sym, fut in extra_tasks:
            extra_quote, histories[sym] = fut.result()
            us_rows.append(extra_quote)
        kr_results = [f.result() for f in fut_kr_items]
        night_row = fut_night.result()
        resolved_news = news_bundle if news_bundle is not None else fut_news.result()
        try: etf_holdings, etf_collection = fut_etf.result()
        except Exception as exc:
            etf_holdings=[]; etf_collection=[{"ETF":cfg["etf"][0],"구성수집상태":"미수집","상세":f"ETF 연구 수집 실패: {type(exc).__name__}: {str(exc)[:120]}"} for cfg in US_SECTOR_CONFIG.values()]
        # Current composition only: bounded metadata and short history, no effect on historical or ranking inputs.
        try:
            etf_enriched, etf_extra_histories, etf_identity_checks = enrich_holdings(etf_holdings,datetime.now(KST))
        except Exception as exc:
            etf_enriched=etf_holdings; etf_extra_histories={}; etf_identity_checks=[{'메타검증상태':f'구성 메타 처리 실패: {type(exc).__name__}: {str(exc)[:120]}'}]

    etf_archive, etf_archive_status=archive_observations(etf_holdings)

    kr_main_rows = resolved_news.get("kr_main_news", [])
    us_news_rows = resolved_news.get("us_news", [])
    kr_policy_rows = resolved_news.get("kr_policy_news", [])
    news_diagnostics = resolved_news.get("news_diagnostics", [])

    if night_row.get("상태") == "OK":
        us_rows = [night_row] + us_rows

    from us_archive_repair import recover_scan
    recover_scan(histories, us_rows, datetime.now(KST), universe, archive_cfg)
    df_us = pd.DataFrame(us_rows)
    us_chg_map = df_us.set_index("티커")["등락률_%"].to_dict()
    us_price_map = df_us.set_index("티커")["현재가"].to_dict()
    corr_info = calc_nq_kospi_correlation(20, pre_nq_returns=histories.get("NQ=F"))

    df_kr_main = pd.DataFrame(kr_main_rows)
    df_us_news = pd.DataFrame(us_news_rows)
    df_kr_policy = pd.DataFrame(kr_policy_rows)
    hot_sectors = set(df_us_news.loc[df_us_news["긴급도"] == "🔥 HOT", "섹터"].tolist()) if not df_us_news.empty else set()
    if "반도체·AI" in hot_sectors:
        hot_sectors.add("반도체")

    kr_rows = []
    charts_map = {}
    for res, chart_180d in kr_results:
        sec = res["섹터"]
        if chart_180d:
            charts_map[res["종목코드"]] = chart_180d
        us_etf = SECTOR_TO_US_ETF.get(sec, "")
        us_etf_chg = us_chg_map.get(us_etf)
        us_fire = us_etf_chg is not None and not pd.isna(us_etf_chg) and us_etf_chg >= 1.2
        res["미국선행ETF"] = f"{us_etf}({us_etf_chg:+.2f}%)" if (us_etf_chg is not None and not pd.isna(us_etf_chg)) else us_etf
        res["미국불씨"] = ("ETF 강세(참고)" if us_fire else "ETF 강세 미확인") + (" · 관련 뉴스(방향 미판정)" if sec in hot_sectors else "")
        res["최종우선순위"] = (
            "👑 최우선 타깃"
            if (res.get("상태분류") == "🔥 발사 대기(선취매 명당)" and us_fire)
            else res.get("상태분류", "")
        )
        res["_rank"] = PRIORITY_RANK.get(res["최종우선순위"], 9)
        kr_rows.append(res)

    # 개별 종목 상대강도(20일·5일 RS vs 추적 유니버스 평균) 및 5점 배점 산출
    rs_meta = attach_individual_rs(kr_rows, charts_map)

    # 시장 국면 브레드스: 추적 유니버스 중 20일선 상회 비율
    valid_ma20 = [r for r in kr_rows if r.get("20일선위") in ("O", "X")]
    above_ma20_cnt = sum(r.get("20일선위") == "O" for r in valid_ma20)
    above_ma20_pct = round(above_ma20_cnt / len(valid_ma20) * 100.0, 1) if valid_ma20 else None

    df_kr = pd.DataFrame(kr_rows)
    sector_ranking, rotation_meta = build_rotation_ranking(df_kr, charts_map, us_chg_map)
    sector_map = {r["섹터"]: r for r in sector_ranking}
    for res in kr_rows:
        info = sector_map.get(res["섹터"], {})
        sector_score = info.get("순환점수")
        price_rotation_score = info.get("가격순환점수")
        pattern = res.get("패턴점수")
        aligned = res["종목코드"] in rotation_meta.get("비교종목코드", []) and res.get("기준일") == rotation_meta.get("기준일")
        if aligned and sector_score is not None and pd.notna(sector_score):
            res["섹터순환점수"] = sector_score
            res["섹터순환점수출처"] = "수급 포함 순환점수"
        elif aligned and price_rotation_score is not None and pd.notna(price_rotation_score):
            res["섹터순환점수"] = price_rotation_score
            res["섹터순환점수출처"] = "가격 순환 지표 대체 (섹터 수급 미확인)"
        else:
            res["섹터순환점수"] = None
            res["섹터순환점수출처"] = "미확인"
        res["섹터가격순환점수"] = price_rotation_score if aligned else None
        res["섹터순환단계"] = info.get("순환단계", "데이터 부족") if aligned else "기준일 미확인"
        res["종합정렬점수"] = round(0.7 * pattern + 0.3 * sector_score, 2) if aligned and pattern is not None and sector_score is not None else None

    nq_val = 0.0 if pd.isna(us_chg_map.get("NQ=F")) else float(us_chg_map.get("NQ=F"))
    krw_val = 0.0 if pd.isna(us_chg_map.get("KRW=X")) else float(us_chg_map.get("KRW=X"))
    ewy_chg = us_chg_map.get("EWY")
    night_chg = night_row.get("등락률_%") if night_row.get("상태") == "OK" else None
    vix_val = us_price_map.get("^VIX")
    sox_chg = us_chg_map.get("^SOX")

    kr_night_val = night_chg if night_chg is not None else (float(ewy_chg) if (ewy_chg is not None and not pd.isna(ewy_chg)) else 0.0)
    night_tag = (
        f" · 야간선물({night_chg:+.2f}%)" if night_chg is not None
        else (f" · EWY({ewy_chg:+.2f}%)" if (ewy_chg is not None and not pd.isna(ewy_chg)) else "")
    )
    sox_tag = f" · SOX({sox_chg:+.2f}%)" if (sox_chg is not None and not pd.isna(sox_chg)) else ""

    vix_tag = ""
    vix_implied_daily = None
    if vix_val is not None and not pd.isna(vix_val):
        vix_f = float(vix_val)
        vix_implied_daily = round(vix_f / 16.0, 2)
        if vix_f >= 25.0:
            vix_tag = f" | 🚨 VIX 공포({vix_f:.1f}, 일일±{vix_implied_daily:.2f}%)"
        elif vix_f >= 20.0:
            vix_tag = f" | ⚠️ VIX 경계({vix_f:.1f}, 일일±{vix_implied_daily:.2f}%)"
        else:
            vix_tag = f" | 😌 VIX 안정({vix_f:.1f}, 일일±{vix_implied_daily:.2f}%)"

    nq_tag = f"NQ=F({nq_val:+.2f}%)" if pd.notna(us_chg_map.get("NQ=F")) else "NQ=F(미확인)"
    if pd.isna(us_chg_map.get("KRW=X")) or (pd.isna(us_chg_map.get("NQ=F")) and night_chg is None and pd.isna(ewy_chg)):
        idx_sig = "🟡 [시장 데이터 확인 대기] 주요 지표 조회 실패"
    elif (nq_val >= 0.7 or kr_night_val >= 0.7) and krw_val <= 0.1:
        idx_sig = f"🟢 [지수/시초가 강세] {nq_tag}{night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"
    elif (nq_val <= -0.7 or kr_night_val <= -0.7) and krw_val >= 0.2:
        idx_sig = f"🔴 [코스피 인버스 경보] {nq_tag}{night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"
    else:
        idx_sig = f"🟡 [지수 관망/섹터 선별] {nq_tag}{night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"

    market_regime = {
        "VIX": round(float(vix_val), 2) if (vix_val is not None and not pd.isna(vix_val)) else None,
        "일일기대변동폭_%": vix_implied_daily,
        "20일선상회종목수": above_ma20_cnt,
        "20일선평가종목수": len(valid_ma20),
        "20일선상회비율_%": above_ma20_pct,
        "시장체력판정": (
            "강세 확산" if (above_ma20_pct is not None and above_ma20_pct >= 65.0)
            else ("선별 장세" if (above_ma20_pct is not None and above_ma20_pct >= 40.0)
            else ("약세·방어 국면" if above_ma20_pct is not None else "미확인"))
        ),
        **rs_meta,
    }

    asof=datetime.now(KST)
    links = build_us_links(kr_rows, charts_map, histories, asof=asof)
    accepted_close, close_quality = apply_live_overlay(links, histories, us_rows, asof)
    quote_sources={r.get('티커'):r.get('일봉수익률출처') for r in us_rows}
    for link in links:
        members=['SPY']+[sym for sym,_ in US_SECTOR_CONFIG.get(link.get('섹터'),{}).get('leaders',[])]
        link['미국종가수집출처']=' · '.join(f'{sym}: {quote_sources.get(sym) or "미기록"}' for sym in members)
        link.update(etf_observation(SECTOR_TO_US_ETF.get(link["섹터"], ""), holdings, histories, holdings_status))
    live_etf_histories,_,_=quote_overlay(histories,us_rows,asof)
    try:
        etf_research, etf_comparison, etf_pairs = build_etf_research(links,histories,live_etf_histories,us_rows,etf_enriched,kr_rows,charts_map,asof,etf_extra_histories)
    except Exception as exc:
        etf_research=[{"섹터":lk["섹터"],"ETF":SECTOR_TO_US_ETF.get(lk["섹터"]),"ETF연구배점반영":False,"ETF연구상태":f"연구 처리 실패: {type(exc).__name__}: {str(exc)[:160]}"} for lk in links]; etf_comparison=[]; etf_pairs=[]
    try:
        regime_current, regime_stats, regime_pairs, regime_calendar = build_regime_research(charts_map,etf_pairs,asof)
    except Exception as exc:
        regime_current={'시장국면':'미산정','판정규칙':f'연구 처리 실패: {type(exc).__name__}: {str(exc)[:160]}','연구배점반영':False}; regime_stats=[]; regime_pairs=[]; regime_calendar=[]
    us_sector_leaders = build_us_sector_leaders(histories, links)
    us_leader_map = {row.get("섹터"): row for row in us_sector_leaders}
    for link in links:
        leader = us_leader_map.get(link.get("섹터"), {})
        leader_score = leader.get("미국선행점수")
        link["미국선행점수"] = leader_score
        link["미국선행상태"] = leader.get("미국선행상태")
        delay_score = link.get("시차선행점수") if link.get("시차점수반영") else None
        link["미국연계점수25"] = round(float(delay_score) * .25, 1) if delay_score is not None else None
        link["미국연계점수60"] = round(float(delay_score) * .60, 1) if delay_score is not None else None
    latest_us_close = max((x for sym,series in histories.items() if sym != "NQ=F" and (x:=latest_valid(series,asof)) is not None), default=None)
    us_session_status = us_market_session_status(datetime.now(KST), latest_us_close)
    supply_stocks, supply_sectors = build_supply_rankings(kr_rows, charts_map, sector_ranking, rotation_meta, links)
    attach_supply_to_targets(kr_rows, supply_stocks)
    events, event_scores = build_event_signals(us_news_rows, list(kr_main_rows) + list(kr_policy_rows))
    macro_checks=macro_diagnostics(us_rows,asof)
    market_risk=any(r['경보'] for r in macro_checks)
    market_known=all(r['유효'] for r in macro_checks)
    market_reason=' · '.join(f"{r['티커']} {r['측정값']} ({r['기준']}) {r['상태']}" for r in macro_checks)
    us_quote_lookup={r['티커']:r for r in us_rows}
    freshness_rows=[session_diagnostic(sym,histories.get(sym),asof,us_quote_lookup.get(sym)) for sym in sorted(histories) if sym!='NQ=F']
    for r in freshness_rows:
        r['현재분석수익률출처']=close_quality.get(r['티커'],'미산정')
        r['현재분석보완수익률_%']=accepted_close.get(r['티커'])
    legacy_rows = deepcopy(kr_rows)
    apply_integrated_ranking(legacy_rows, links, event_scores, market_risk, market_known)
    apply_flow_policy(kr_rows, links)
    apply_fixed_rank_basis(kr_rows, links)
    source_by_sector={r.get("섹터"):r.get("미국종가수집출처") for r in links}
    for row in kr_rows: row["미국종가수집출처"]=source_by_sector.get(row.get("섹터"))
    apply_integrated_ranking(kr_rows, links, event_scores, market_risk, market_known)
    old = {str(r['종목코드']):r for r in legacy_rows}
    for r in kr_rows:
        r.update(review_entry(r, market_risk, market_known))
        r['시장위험근거']=market_reason
        r['확인범위환산통합점수']=round(max(0,min(100,float(r['확인범위환산점수'])+float(r.get('뉴스정책가감점') or 0))),1) if pd.notna(r.get('확인범위환산점수')) else None
        r['국내가격시점']='확정 일봉 기준 (장중 가격 아님)'
        if r.get('홈진입후보') and (not pd.notna(r.get('미국섹터배점12'))):
            r.update({'홈진입후보':False,'진입검토상태':'미국 데이터 확인 대기','진입검토사유':'최신 미국 배점 미확인 · 이전 점수 참고만'})
        if r.get('홈진입후보') and r.get('미국배점품질')==PROVISIONAL:
            r.update({'홈진입후보':False,'진입검토상태':'미국 일봉 확인 대기','진입검토사유':'마감시세 보완은 관심순위 전용 · 공급원 일봉 확인 전 진입 보류'})
        prev = old[str(r['종목코드'])]
        r['기존통합점수'] = prev.get('통합점수')
        r['기존최종우선순위'] = prev.get('최종우선순위')
        r['신규기존점수차'] = round(r['통합점수']-prev['통합점수'],1) if pd.notna(r.get('통합점수')) and pd.notna(prev.get('통합점수')) else None
    df_kr = (
        pd.DataFrame(kr_rows)
        .sort_values(["_rank", "통합점수", "기술환산점수", "종목RS20_%p", "수급평가점수", "거래량배수"],
                     ascending=[True, False, False, False, False, False], na_position="last")
        .drop(columns=["_rank"])
        .reset_index(drop=True)
    )
    data_quality = build_integrated_data_quality(
        universe=universe,
        kr_rows=kr_rows,
        charts_map=charts_map,
        us_quotes=df_us.to_dict(orient="records"),
        histories=histories,
        us_sector_leaders=us_sector_leaders,
        us_links=links,
        supply_stocks=supply_stocks,
        supply_sectors=supply_sectors,
        sector_ranking=sector_ranking,
        us_news=us_news_rows,
        kr_news=kr_main_rows,
        policy_news=kr_policy_rows,
        news_diagnostics=news_diagnostics,
        asof=datetime.now(KST),
    )
    append_etf_quality(data_quality,etf_research,etf_collection,etf_archive_status)
    from regime_research import append_regime_quality
    append_regime_quality(data_quality,regime_current,regime_stats,regime_pairs)
    from integration_research import response_research, current_integration, append_integration_quality
    try:
        integration_stats, integration_pairs = response_research(regime_pairs,regime_calendar)
        integration_current, supply_observations = current_integration(kr_rows,charts_map,links,etf_research,regime_current,asof)
        integration_status = "연구 전용 · 과거 수급 미결합"
    except Exception as exc:
        integration_stats=[]; integration_pairs=[]; integration_current=[]; supply_observations=[]
        integration_status=f"연구 처리 실패: {type(exc).__name__}: {str(exc)[:160]}"
    append_integration_quality(data_quality,integration_current,supply_observations,integration_stats,integration_status)
    from pattern_strategy import build_pattern_research, append_pattern_quality, historical_ohlcv
    try:
        pattern_rows, pattern_summary = build_pattern_research(kr_rows,charts_map,supply_observations,integration_current,regime_current,asof,market_risk,market_known)
        pattern_ohlcv=historical_ohlcv(kr_rows,charts_map)
        pattern_status="연구 전용 · 실제 배점/기존 진입 판정 불변"
    except Exception as exc:
        pattern_rows=[]; pattern_summary=[]; pattern_ohlcv=[]
        pattern_status=f"연구 처리 실패: {type(exc).__name__}: {str(exc)[:160]}"
    append_pattern_quality(data_quality,kr_rows,pattern_rows,pattern_status)
    from backtest_research import build_backtest, append_backtest_quality
    try:
        backtest = build_backtest(pattern_ohlcv,regime_calendar,etf_pairs,asof,optimization=True)
    except Exception as exc:
        backtest={"backtest_status":f"연구 처리 실패: {type(exc).__name__}: {str(exc)[:160]}"}
    append_backtest_quality(data_quality,backtest)
    from optimization_research import append_optimization_quality
    append_optimization_quality(data_quality,backtest)
    from rank_research import build_rank_research
    rank_study=build_rank_research(pattern_ohlcv,etf_pairs,df_kr.to_dict(orient="records"),asof)
    from staged_research import build_stage_research
    stage_study=build_stage_research(rank_study.get("rank_research_observations",[]),regime_calendar)
    from decision_overview import build_decision_overview
    decision_study=build_decision_overview(df_kr.to_dict(orient="records"),pattern_rows,integration_current,supply_observations,regime_current,market_risk,market_known,data_quality.get("전체판정"))
    result = {
        **backtest, **rank_study, **stage_study, **decision_study,
        "pattern_rows":pattern_rows,"pattern_summary":pattern_summary,"pattern_status":pattern_status,"pattern_ohlcv":pattern_ohlcv,
        "integration_stats":integration_stats,"integration_pairs":integration_pairs,"integration_current":integration_current,"supply_observations":supply_observations,"integration_status":integration_status,
        "release_id": MODULE_RELEASE,
        "version": "V10.0.0 Cloud · 미국·국내 섹터 통합연계(미국 흐름 후보 12점 · 기존 전략 비교) · 시총대비 매집 패턴",
        "data_quality": data_quality,
        "etf_research":etf_research,"etf_comparison":etf_comparison,"etf_pairs":etf_pairs,
        "etf_holdings":etf_holdings,"etf_collection":etf_collection,"etf_archive":etf_archive,"etf_archive_status":etf_archive_status,
        "market_regime": market_regime,
        "regime_current":regime_current,"regime_stats":regime_stats,"regime_pairs":regime_pairs,"regime_calendar":regime_calendar,
        "etf_identity_checks":etf_identity_checks,
        "us_freshness": freshness_rows,
        "us_expected_close": fmt(expected_us_close(asof)),
        "macro_checks": macro_checks,
        "market_risk_reason": market_reason,
        "us_market_status": us_session_status,
        "supply_stocks": supply_stocks, "supply_sectors": supply_sectors,
        "us_links": links, "us_sector_leaders": us_sector_leaders, "events": events, "event_scores": event_scores,
        "market_risk": bool(market_risk), "market_known": bool(market_known),
        "universe": list(universe),
        "updated_at": now_str,
        "news_updated_at": resolved_news.get("fetched_at", now_str),
        "coverage": {"total": len(kr_rows), "valid": sum(r.get("패턴점수") is not None for r in kr_rows), "investor": sum(r.get("수급비교가능") is True for r in kr_rows)},
        "index_signal": idx_sig,
        "correlation": corr_info,
        "sector_ranking": sector_ranking,
        "rotation_meta": rotation_meta,
        "kr_all": df_kr.to_dict(orient="records"),
        "us_quotes": df_us.to_dict(orient="records"),
        "us_news": us_news_rows,
        "kr_main_news": kr_main_rows,
        "kr_policy_news": kr_policy_rows,
        "news_diagnostics": news_diagnostics,
        "charts_30d": {k: v[-30:] for k, v in charts_map.items()},
        "research_us_return_history": histories,
        "research_etf_member_return_history": etf_extra_histories,
        "research_kr_chart_history": charts_map,
    }
    result['scan_clock']={'start':now_str,'finish':datetime.now(KST).isoformat()}
    return result
