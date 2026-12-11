# -*- coding: utf-8 -*-
"""
Korea Quant V8.6.11 — Unified US·KR Sector Linkage (US 60% / KR 40%) & Data Quality Module
섹터 순환매, 개별종목 상대강도(RS 5점), 미국→한국 연계 100점·순위,
종목/섹터 수급 랭킹, 단일 100점 최종 합산, 통합 데이터 품질 진단.
"""
from datetime import datetime
import math

import numpy as np
import pandas as pd

from data_fetcher import _as_ns_datetime_index, us_market_session_status
from universe import KST, PRIORITY_RANK, SECTOR_TO_US_ETF, US_SECTOR_CONFIG, US_WATCHLIST
from delay_engine import build_delayed_linkage, FIELDS as DELAY_FIELDS
from freshness import sector_reference, expected_us_close, fmt
from missing_reasons import lag_missing_reason
import exchange_calendars as xc


def build_rotation_ranking(df_kr, charts_map, us_chg_map):
    """Same-date, fixed-cohort rotation for the configured watchlist, no new API calls.

    Current and t-3 RS ranks use identical members. Turnover is close*volume,
    not official trading value. Missing observations never become zero flow.
    """
    if df_kr.empty:
        return [], {"기준일": None, "비교종목": 0, "전체종목": 0}
    latest_dates = [str(r["date"]) for bars in charts_map.values() if bars for r in bars[-1:]]
    latest = max(latest_dates, default=None)
    panels = {}
    # Use a common 27-session calendar from the most frequent latest-date history.
    from collections import Counter
    calendars = Counter(tuple(str(r['date']) for r in bars[-27:]) for bars in charts_map.values()
                        if len(bars)>=27 and str(bars[-1]['date'])==latest)
    calendar = sorted(calendars, key=lambda k:(-calendars[k],k))[0] if calendars else ()
    for _, row in df_kr.iterrows():
        code = str(row['종목코드'])
        bars = charts_map.get(code, [])[-27:]
        if not calendar or pd.isna(row.get('패턴점수')) or row.get('기준일')!=latest or tuple(str(b['date']) for b in bars)!=calendar:
            continue
        try:
            a = pd.DataFrame(bars)[['close','volume','ma20']].astype(float)
            if not np.isfinite(a.to_numpy()).all() or (a[['close','ma20']]<=0).any().any() or (a.volume<0).any() or (a.volume.iloc[-3:]<=0).any():
                continue
            panels[code] = a
        except (KeyError, ValueError, TypeError):
            continue
    total = len(df_kr); count = len(panels)
    meta = {"기준일":latest,"비교종목":count,"전체종목":total,"비교일수":len(calendar),"비교종목코드":list(panels),"기준":"관심종목 동일가중 수익률 / 종가×거래량 추정 거래대금"}
    enough = count >= math.ceil(total*.7)
    groups = {sec:g for sec,g in df_kr.groupby('섹터')}
    members = {sec:[str(code) for code in g['종목코드'] if str(code) in panels] for sec,g in groups.items()}
    valid_secs = [sec for sec, ids in members.items() if enough and len(ids)>=max(2,math.ceil(len(groups[sec])*.6))]
    if len(valid_secs)<2: valid_secs=[]
    closes = pd.DataFrame({k:v.close for k,v in panels.items()})
    turnover = pd.DataFrame({k:v.close*v.volume for k,v in panels.items()})
    def rel(ids,n,lag=0):
        r=closes.iloc[-1-lag]/closes.iloc[-1-lag-n]-1
        return float((r[ids].mean()-r.mean())*100)
    rs3 = {s:rel(members[s],3) for s in valid_secs}
    prev_rs3 = {s:rel(members[s],3,3) for s in valid_secs}
    def ranks(vals):
        return {k:1+sum(x>v+1e-9 for x in vals.values()) for k,v in vals.items()}
    curr_rank, prev_rank = ranks(rs3), ranks(prev_rs3)
    rows=[]
    for sec,g in groups.items():
        ids=members[sec]; valid=g[g['종목코드'].astype(str).isin(ids)]
        aligned_rows=[]; flow_vals=[]
        for _,r in valid.iterrows():
            code=str(r['종목코드']); bars=charts_map.get(code,[])[-27:]
            f,o=r.get('외인3일'),r.get('기관3일')
            dates=r.get('수급일자목록')
            if not isinstance(dates,(list,tuple)) or len(dates)!=3:
                if (r.get('수급기준일')==r.get('기준일') or
                    (r.get('수급기준일') is None and r.get('수급점수') is not None and bars and r.get('기준일')==str(bars[-1]['date']))):
                    dates=[str(x['date']) for x in bars[-3:]]
                else:
                    dates=[]
            date_to_vol={str(x['date']):float(x['volume']) for x in bars}
            positions=[next((i for i,x in enumerate(bars) if str(x['date'])==str(d)),None) for d in dates]
            contiguous=(len(positions)==3 and all(x is not None for x in positions)
                        and positions[1]==positions[0]+1 and positions[2]==positions[1]+1)
            lag=(len(bars)-1-positions[-1]) if contiguous else 999
            denom=sum(date_to_vol.get(str(d),0) for d in dates) if contiguous else 0
            if pd.notna(f) and pd.notna(o) and contiguous and lag<=1 and denom>0:
                flow_vals.append((float(f)+float(o))/denom*100); aligned_rows.append(r)
        known=pd.DataFrame(aligned_rows)
        n=len(flow_vals); buy=sum(1 for r in aligned_rows if r.get('수급방향',0)>0); sell=sum(1 for r in aligned_rows if r.get('수급방향',0)<0)
        flow_ok=bool(ids and n>=math.ceil(len(ids)*.5))
        flow=float(np.mean(flow_vals)) if flow_ok else None
        etf=SECTOR_TO_US_ETF.get(sec,''); chg=us_chg_map.get(etf)
        row={"섹터":sec,"순위":None,"순환점수":None,"가격순환점수":None,"순환단계":"데이터 부족",
             "기준일":latest,"가격확인":f"{len(ids)}/{len(g)}","수급확인":f"{n}/{len(ids)}","수급강도_%":round(flow,2) if flow is not None else None,
             "수급흐름":"수급 확인 부족" if not flow_ok else ("유입 우위" if buy>sell else "이탈 우위" if sell>buy else "혼조"),
             "매수우위":f"{buy}/{len(known)} 확인","수급평균":round(float(known['수급점수'].mean()),2) if flow_ok else None,
             "평균점수":round(float(valid['패턴점수'].mean()),1) if len(valid) else None,
             "5일평균_%":round(float(valid['5일등락_%'].mean()),1) if len(valid) else None,
             "미국선행":f"{etf}({chg:+.2f}%)" if chg is not None and pd.notna(chg) else etf,
             "RS1_%p":None,"RS3_%p":None,"이전RS3_%p":None,"거래대금점유율_%":None,"점유율변화배수":None,"상승비율_%":None,"20일선돌파비율_%":None,"RS순위":None,"3일전RS순위":None,"RS순위개선":None,"점수상세":[]}
        if sec not in valid_secs:
            rows.append(row); continue
        r1,r3=rel(ids,1),rs3[sec]
        share=turnover[ids].sum(axis=1)/turnover.sum(axis=1).replace(0,np.nan)
        recent,base=float(share.iloc[-3:].mean()),float(share.iloc[-23:-3].mean())
        if not np.isfinite(recent) or not np.isfinite(base) or base<=0:
            rows.append(row); continue
        mult=recent/base
        breadth=float((closes[ids].iloc[-1]>closes[ids].iloc[-2]).mean()*100)
        cross_pct=100*sum(bool(((panels[k].close>panels[k].ma20)&(panels[k].close.shift(1)<=panels[k].ma20.shift(1))).tail(3).any()) for k in ids)/len(ids)
        improve=prev_rank[sec]-curr_rank[sec]
        def rs_score(v,mx): return mx if v>=2 else round(mx*.75) if v>=1 else round(mx*.5) if v>0 else 0
        s1=rs_score(r1,8)+rs_score(r3,12)
        s2=25 if mult>=1.5 else 20 if mult>=1.25 else 15 if mult>=1.1 else 8 if mult>1 else 0
        s3=None if flow is None else (20 if flow>=5 else 15 if flow>=2 else 10 if flow>0 else 0)
        s4=10 if breadth>=80 else 7 if breadth>=60 else 4 if breadth>=50 else 0
        s5=10 if cross_pct>=50 else 7 if cross_pct>=30 else 4 if cross_pct>0 else 0
        s6=(15 if improve>=3 else 10 if improve==2 else 6 if improve==1 else 0) if r3>prev_rs3[sec]+1e-9 else 0
        price_score=s1+s2+s4+s5+s6
        full=price_score+s3 if s3 is not None else None
        if r3>0 and r3>prev_rs3[sec] and improve>0 and mult>=1.1 and breadth>=50:
            stage='순환 진입 후보'
        elif r3<=0 and r3>prev_rs3[sec] and improve>0 and mult>=1.1:
            stage='회복 감시'
        elif r3>0 and mult>=1 and breadth>=50:
            stage='주도 유지'
        elif r3<prev_rs3[sec] and (improve<0 or mult<1):
            stage='약화·이탈 주의'
        else: stage='혼조·관찰'
        if flow is None: stage+=' (수급 미확인)'
        elif flow<0: stage+=' (합산 순매도 우위)'
        row.update({"순환점수":full,"가격순환점수":price_score,"순환단계":stage,"RS1_%p":round(r1,2),"RS3_%p":round(r3,2),"이전RS3_%p":round(prev_rs3[sec],2),
                    "거래대금점유율_%":round(recent*100,2),"점유율변화배수":round(mult,3),"상승비율_%":round(breadth,1),"20일선돌파비율_%":round(cross_pct,1),"RS순위":curr_rank[sec],"3일전RS순위":prev_rank[sec],"RS순위개선":improve,
                    "점수상세":[{"항목":a,"배점":m,"획득":p} for a,m,p in [('상대강도',20,s1),('거래대금 점유율 변화',25,s2),('외인·기관 순매수 강도',20,s3),('상승 종목 비율',10,s4),('20일선 돌파 확산',10,s5),('RS순위 개선',15,s6)]]})
        rows.append(row)
    rows.sort(key=lambda r:(r['순환점수'] is not None,r['순환점수'] if r['순환점수'] is not None else -1,r['가격순환점수'] if r['가격순환점수'] is not None else -1),reverse=True)
    for r in rows:
        if r['순환점수'] is not None:
            r['순위']=1+sum(x['순환점수'] is not None and x['순환점수']>r['순환점수'] for x in rows)
    return rows,meta


def lead_pairs(us, kr):
    """
    Match each Korean trading-day open to the latest preceding US close.

    Avoid pandas.merge_asof: mixed or naive timezone dtypes can raise
    pandas.errors.MergeError in some deployment environments. Integer UTC
    nanoseconds make matching timezone-normalized and pandas-version robust.
    """
    columns = ['US', 'KR', 'US시각']
    if us is None or kr is None or len(us) == 0 or len(kr) == 0:
        return pd.DataFrame(columns=columns)

    # Normalize US timestamps to UTC, regardless of source timezone.
    us_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(us.index, errors='coerce', utc=True)))
    us_values = pd.to_numeric(pd.Series(us.to_numpy()), errors='coerce').to_numpy(dtype=float)
    valid_us = (~us_idx.isna()) & np.isfinite(us_values)
    if not valid_us.any():
        return pd.DataFrame(columns=columns)

    us_ns = us_idx.asi8[valid_us]
    us_values = us_values[valid_us]
    order = np.argsort(us_ns, kind='mergesort')
    us_ns = us_ns[order]
    us_values = us_values[order]

    # Naive Korean dates are interpreted as KST exchange dates. Aware dates
    # are converted to KST before extracting their calendar date.
    kr_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr.index, errors='coerce')))
    if kr_idx.tz is None:
        kr_days = _as_ns_datetime_index(kr_idx.normalize())
    else:
        kr_days = _as_ns_datetime_index(kr_idx.tz_convert(KST).tz_localize(None).normalize())

    kr_values = pd.to_numeric(pd.Series(kr.to_numpy()), errors='coerce').to_numpy(dtype=float)
    valid_kr = (~kr_idx.isna()) & np.isfinite(kr_values)
    if not valid_kr.any():
        return pd.DataFrame(columns=columns)

    kr_days = kr_days[valid_kr]
    kr_values = kr_values[valid_kr]
    opens = _as_ns_datetime_index((kr_days + pd.Timedelta(hours=9)).tz_localize(KST).tz_convert('UTC'))
    open_ns = opens.asi8

    # side='left' minus one excludes an exact-time match: US close must
    # strictly precede the Korean open.
    matched = np.searchsorted(us_ns, open_ns, side='left') - 1
    valid = matched >= 0
    if not valid.any():
        return pd.DataFrame(columns=columns)

    safe_matched = np.maximum(matched, 0)
    age_ns = open_ns - us_ns[safe_matched]
    tolerance_ns = pd.Timedelta(days=4).value
    valid &= (age_ns >= 0) & (age_ns <= tolerance_ns)
    if not valid.any():
        return pd.DataFrame(columns=columns)

    selected = matched[valid]
    out = pd.DataFrame({
        'US': us_values[selected],
        'KR': kr_values[valid],
        'US시각': pd.to_datetime(us_ns[selected], utc=True),
    })
    # A US session cannot be reused for multiple Korean trading dates.
    return (
        out.sort_values('US시각')
           .drop_duplicates('US시각', keep='first')
           .reset_index(drop=True)
    )



def _compound_return_pct(series, periods):
    """Compound the latest N completed daily returns; return None if incomplete."""
    if series is None:
        return None
    values = pd.to_numeric(pd.Series(series), errors='coerce').dropna().tail(int(periods))
    if len(values) < int(periods):
        return None
    result = (float(np.prod(1.0 + values.to_numpy(dtype=float) / 100.0)) - 1.0) * 100.0
    return result if np.isfinite(result) else None


def _threshold_points(value, bands):
    if value is None or not np.isfinite(value):
        return None
    for threshold, points in bands:
        if value >= threshold:
            return points
    return 0


def build_us_sector_leaders(histories, links):
    """US sector leadership board plus sector-basket Korean follow-through validation."""
    benchmark = _clean_us_daily_returns((histories or {}).get("SPY"))
    benchmark_returns = {n: _compound_return_pct(benchmark, n) for n in (1, 3, 5)}
    link_map = {row.get("섹터"): row for row in (links or [])}
    rows = []

    for sector, cfg in US_SECTOR_CONFIG.items():
        etf = cfg["etf"][0]
        etf_hist = _clean_us_daily_returns((histories or {}).get(etf))
        etf_returns = {n: _compound_return_pct(etf_hist, n) for n in (1, 3, 5)}
        leader_data = []
        for symbol, name in cfg.get("leaders", []):
            hist = _clean_us_daily_returns((histories or {}).get(symbol))
            vals = {n: _compound_return_pct(hist, n) for n in (1, 3, 5)}
            if all(vals[n] is not None for n in (1, 3, 5)):
                leader_data.append({
                    "티커": symbol, "명칭": name,
                    **{f"{n}일등락률_%": vals[n] for n in (1, 3, 5)}
                })

        spy_ok = all(benchmark_returns[n] is not None for n in (1, 3, 5))
        etf_ok = all(etf_returns[n] is not None for n in (1, 3, 5))
        score = None
        components = {}
        breadth_1d = breadth_3d = leader_rel_1d = leader_rel_3d = leader_rel_5d = None
        if spy_ok and len(leader_data) >= 2:
            leader_rel_1d = float(np.median([x["1일등락률_%"] for x in leader_data])) - benchmark_returns[1]
            leader_rel_3d = float(np.median([x["3일등락률_%"] for x in leader_data])) - benchmark_returns[3]
            leader_rel_5d = float(np.median([x["5일등락률_%"] for x in leader_data])) - benchmark_returns[5]
            momentum_points = (
                _threshold_points(leader_rel_1d, [(1.5, 20), (0.5, 16), (0.0, 12), (-0.5, 6)])
                + _threshold_points(leader_rel_3d, [(2.5, 20), (1.0, 16), (0.0, 12), (-1.0, 6)])
                + _threshold_points(leader_rel_5d, [(3.0, 20), (1.5, 16), (0.0, 12), (-1.5, 6)])
            )
            breadth_1d = 100.0 * sum(x["1일등락률_%"] > 0 for x in leader_data) / len(leader_data)
            breadth_3d = 100.0 * sum(x["3일등락률_%"] > 0 for x in leader_data) / len(leader_data)
            breadth_points = (
                _threshold_points(breadth_1d, [(80, 20), (60, 16), (50, 12), (40, 6)])
                + _threshold_points(breadth_3d, [(80, 20), (60, 16), (50, 12), (40, 6)])
            )
            score = float(momentum_points + breadth_points)
            components = {
                "미국대표기업상대강도_1·3·5일": int(momentum_points),
                "미국대표기업상승확산_1·3일": int(breadth_points),
            }

        link = link_map.get(sector, {})
        kr_validation = bool(link.get("미국연계검증", False))
        latest_stamps = []
        for symbol in [etf] + [x[0] for x in cfg.get("leaders", [])]:
            hist = _clean_us_daily_returns((histories or {}).get(symbol))
            if len(hist):
                latest_stamps.append(hist.index[-1])
        latest_stamp = max(latest_stamps) if latest_stamps else None
        if score is None:
            state = "미국 대표기업 데이터 부족"
        elif score >= 70:
            state = "미국 선행 강세"
        elif score >= 45:
            state = "미국 선행 중립"
        else:
            state = "미국 선행 약세"

        rows.append({
            "섹터": sector, "미국대표ETF": etf,
            "미국ETF1일_%": round(etf_returns[1], 3) if etf_returns[1] is not None else None,
            "미국ETF3일_%": round(etf_returns[3], 3) if etf_returns[3] is not None else None,
            "미국ETF5일_%": round(etf_returns[5], 3) if etf_returns[5] is not None else None,
            "미국ETF_대SPY_1일_%p": round(etf_returns[1] - benchmark_returns[1], 3) if etf_ok and spy_ok else None,
            "미국대표기업상승비율_1일_%": round(breadth_1d, 1) if breadth_1d is not None else None,
            "미국대표기업상승비율_3일_%": round(breadth_3d, 1) if breadth_3d is not None else None,
            "미국대표기업상대강도_1일_%p": round(leader_rel_1d, 3) if leader_rel_1d is not None else None,
            "미국대표기업상대강도_3일_%p": round(leader_rel_3d, 3) if leader_rel_3d is not None else None,
            "미국대표기업상대강도_5일_%p": round(leader_rel_5d, 3) if leader_rel_5d is not None else None,
            "미국선행점수": round(score, 1) if score is not None else None,
            "미국선행상태": state,
            "미국프록시등급": cfg.get("quality", "미분류"),
            "미국프록시설명": cfg.get("note", ""),
            "미국데이터커버리지": f"ETF {'확인' if etf_ok else '미확인'} · 미국 대표기업 {len(leader_data)}/{len(cfg.get('leaders', []))} · SPY {'확인' if spy_ok else '미확인'}",
            "미국대표기업확인수": len(leader_data),
            "미국대표기업필요수": len(cfg.get("leaders", [])),
            "미국대표기업커버리지_%": round(len(leader_data) / max(1, len(cfg.get("leaders", []))) * 100.0, 1),
            "미국ETF데이터확인": bool(etf_ok),
            "SPY데이터확인": bool(spy_ok),
            "미국선행점수산정사유": (
                "SPY 및 미국 대표기업 2개 이상, 1·3·5일 수익률 확보"
                if score is not None else
                "SPY 1·3·5일 수익률 부족" if not spy_ok else
                f"미국 대표기업 유효 데이터 부족 ({len(leader_data)}/{len(cfg.get('leaders', []))}, 최소 2개 필요)"
            ),
            "한국시차검증": kr_validation,
            "한국시차검증통과종목수": 1 if kr_validation else 0,
            "한국시차검증필요종목수": 1,
            "한국시차검증상태": (
                "미국 섹터 바스켓 → 한국 다음 거래일 후속 강세 검증 통과"
                if kr_validation else link.get("미국선행검증사유", "섹터 바스켓 후속 검증 미통과")
            ),
            "한국시차검증표본": link.get("미국바스켓표본", 0),
            "미국강세신호표본": link.get("미국강세신호표본", 0),
            "미국검증강세신호표본": link.get("미국검증강세신호표본", 0),
            "미국검증후속강세율_%": link.get("미국검증후속강세율_%"),
            "미국검증기본강세율_%": link.get("미국검증기본강세율_%"),
            "미국검증비신호후속강세율_%": link.get("미국검증비신호후속강세율_%"),
            "미국검증강세개선_pp": link.get("미국검증강세개선_pp"),
            "미국검증평균한국수익률개선_pp": link.get("미국검증평균한국수익률개선_pp"),
            "미국검증평균한국초과수익개선_pp": link.get("미국검증평균한국초과수익개선_pp"),
            "미국검증신호일평균한국수익률_%": link.get("미국검증신호일평균한국수익률_%"),
            "연계순위": link.get("연계순위"),
            "연계강도점수": link.get("연계강도점수"),
            "연계등급": link.get("연계등급", "⚪ 데이터 부족"),
            "연계점수구성": link.get("연계점수구성", {}),
            "미국연계관찰등급": link.get("미국연계관찰등급"),
            "미국3일후속진단": link.get("미국3일후속진단"),
            "미국5일후속진단": link.get("미국5일후속진단"),
            "최근한국후속반응": link.get("최근한국후속반응"),
            "최근매칭한국유니버스대비_%p": link.get("최근매칭한국유니버스대비_%p"),
            "국내유니버스벤치마크사용종목수": link.get("국내유니버스벤치마크사용종목수"),
            "미국연계검증": kr_validation,
            "미국신규세션점수반영": bool(link.get("미국신규세션점수반영", False)),
            "미국연계상태": link.get("미국연계상태"),
            "미국현재강세신호": link.get("미국현재강세신호", False),
            "국내섹터최신성지연거래일": link.get("국내섹터최신성지연거래일"),
            "국내섹터최신성확인": link.get("국내섹터최신성확인", False),
            "미국바스켓최근수익률_%": link.get("미국바스켓최근수익률_%"),
            "미국바스켓상대강도_%p": link.get("미국바스켓상대강도_%p"),
            "미국바스켓상승비율_%": link.get("미국바스켓상승비율_%"),
            "미국기준시각": str(latest_stamp.tz_convert(KST)) if latest_stamp is not None else None,
            "미국대표기업상세": leader_data,
            "점수구성": components,
            **{key: link.get(key) for key in DELAY_FIELDS},
            "시차일별검증": link.get("시차일별검증", []),
        })

    rows.sort(key=lambda x: (x["미국선행점수"] is not None, x["미국선행점수"] if x["미국선행점수"] is not None else -1), reverse=True)
    for i, row in enumerate(rows, 1):
        row["미국선행순위"] = i if row["미국선행점수"] is not None else None
    return rows


def lead_pairs_horizon(us, kr, horizon=1):
    """Pair trailing US returns before KRX open with forward KRX returns over 1/3/5 sessions.

    Diagnostic only: it does not alter the existing score-eligibility gate.
    """
    horizon = int(horizon)
    columns = ["US", "KR", "US시각", "한국기준일"]
    if horizon < 1 or us is None or kr is None or len(us) < horizon or len(kr) < horizon:
        return pd.DataFrame(columns=columns)

    us_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(us.index, errors="coerce", utc=True)))
    us_values = pd.to_numeric(pd.Series(us.to_numpy()), errors="coerce").to_numpy(dtype=float)
    valid_us = (~us_idx.isna()) & np.isfinite(us_values)
    us_ns = us_idx.asi8[valid_us]
    us_values = us_values[valid_us]
    if len(us_ns) < horizon:
        return pd.DataFrame(columns=columns)
    order = np.argsort(us_ns, kind="mergesort")
    us_ns, us_values = us_ns[order], us_values[order]

    kr_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr.index, errors="coerce")))
    if kr_idx.tz is None:
        kr_days = _as_ns_datetime_index(kr_idx.normalize())
    else:
        kr_days = _as_ns_datetime_index(kr_idx.tz_convert(KST).tz_localize(None).normalize())
    kr_values = pd.to_numeric(pd.Series(kr.to_numpy()), errors="coerce").to_numpy(dtype=float)
    valid_kr = (~kr_idx.isna()) & np.isfinite(kr_values)
    kr_days, kr_values = kr_days[valid_kr], kr_values[valid_kr]
    if len(kr_values) < horizon:
        return pd.DataFrame(columns=columns)
    kr_order = np.argsort(kr_days.asi8, kind="mergesort")
    kr_days, kr_values = kr_days[kr_order], kr_values[kr_order]
    keep_kr = ~kr_days.duplicated(keep="last")
    kr_days, kr_values = kr_days[keep_kr], kr_values[keep_kr]
    if len(kr_values) < horizon:
        return pd.DataFrame(columns=columns)

    opens = _as_ns_datetime_index((kr_days + pd.Timedelta(hours=9)).tz_localize(KST).tz_convert("UTC")).asi8
    rows = []
    max_age_ns = pd.Timedelta(days=4).value
    for i in range(0, len(kr_values) - horizon + 1):
        j = int(np.searchsorted(us_ns, opens[i], side="left") - 1)
        if j < horizon - 1:
            continue
        age_ns = int(opens[i] - us_ns[j])
        if age_ns < 0 or age_ns > max_age_ns:
            continue
        us_window = us_values[j - horizon + 1:j + 1]
        kr_window = kr_values[i:i + horizon]
        if len(us_window) != horizon or len(kr_window) != horizon:
            continue
        us_comp = (float(np.prod(1.0 + us_window / 100.0)) - 1.0) * 100.0
        kr_comp = (float(np.prod(1.0 + kr_window / 100.0)) - 1.0) * 100.0
        if not np.isfinite(us_comp) or not np.isfinite(kr_comp):
            continue
        rows.append({
            "US": us_comp, "KR": kr_comp,
            "US시각": pd.Timestamp(us_ns[j], tz="UTC"),
            "한국기준일": str(kr_days[i].date()),
        })

    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows).drop_duplicates("US시각", keep="first").reset_index(drop=True)


def _lead_corr_summary(frame):
    """Chronological 70/30 train/holdout diagnostics with explicit sample counts."""
    n = len(frame)
    split = int(n * 0.7)

    def corr(part):
        if len(part) < 8:
            return None
        if part["US"].std() == 0 or part["KR"].std() == 0:
            return None
        value = part["US"].corr(part["KR"])
        return round(float(value), 3) if np.isfinite(value) else None

    train = frame.iloc[:split]
    hold = frame.iloc[split:]
    hold_valid = hold[(hold["US"] != 0) & (hold["KR"] != 0)]
    hit = (
        round(float((np.sign(hold_valid["US"]) == np.sign(hold_valid["KR"])).mean()), 3)
        if len(hold_valid) else None
    )
    return {
        "표본": n, "학습표본": len(train), "검증표본": len(hold),
        "학습상관": corr(train), "검증상관": corr(hold),
        "검증방향일치율": hit,
    }

def _build_sector_kr_return_series(group, charts, latest_global_kr_date=None, include_breadth=False):
    """Build a Korean sector return series from available constituents.

    Each date uses the available constituents for that sector, not a single
    exact global date shared by every stock. Optional breadth is the share of
    available constituents with a positive daily return.
    """
    series_by_code = {}
    latest_by_code = {}
    rejected = []

    for row in group:
        code = str(row.get("종목코드", ""))
        bars = charts.get(code, []) or []
        if not bars:
            rejected.append((code, "차트 없음"))
            continue
        try:
            frame = pd.DataFrame(bars)
            if not {"date", "close"}.issubset(frame.columns):
                rejected.append((code, "date/close 컬럼 없음"))
                continue

            dates = pd.DatetimeIndex(pd.to_datetime(frame["date"], errors="coerce"))
            if dates.tz is not None:
                dates = dates.tz_convert(KST).tz_localize(None)
            dates = dates.normalize()
            close = pd.to_numeric(frame["close"], errors="coerce").to_numpy(dtype=float)
            valid = (~dates.isna()) & np.isfinite(close) & (close > 0)
            if not valid.any():
                rejected.append((code, "유효한 종가 없음"))
                continue

            local = pd.Series(close[valid], index=dates[valid]).sort_index()
            local = local[~local.index.duplicated(keep="last")]
            if len(local) < 31:
                rejected.append((code, f"일봉 이력 부족({len(local)}/31)"))
                continue

            last_date = pd.Timestamp(local.index[-1]).normalize()
            if latest_global_kr_date is not None:
                lag_days = (pd.Timestamp(latest_global_kr_date).normalize() - last_date).days
                if lag_days < -1 or lag_days > 7:
                    rejected.append((code, f"최신일 지연({lag_days}일)"))
                    continue

            expected = xc.get_calendar("XKRX").sessions_in_range(local.index[0], local.index[-1]).tz_localize(None)
            returns = local.reindex(expected).pct_change(fill_method=None) * 100.0
            returns = returns.replace([np.inf, -np.inf], np.nan).dropna()
            if len(returns) < 30:
                rejected.append((code, f"수익률 이력 부족({len(returns)}/30)"))
                continue
            series_by_code[code] = returns
            latest_by_code[code] = str(last_date.date())
        except Exception as exc:
            rejected.append((code, f"파싱 오류({type(exc).__name__})"))

    empty = pd.Series(dtype=float)
    if len(series_by_code) < 2:
        meta = {
            "사용종목수": len(series_by_code),
            "구성종목수": len(group),
            "필요종목수": max(2, math.ceil(len(group) * 0.6)),
            "최신일": max(latest_by_code.values(), default=None),
            "일별표본수": 0,
            "제외사유": rejected,
            "사유": f"국내 섹터 유효 구성종목 부족({len(series_by_code)}/2)",
        }
        return (empty, empty, meta) if include_breadth else (empty, meta)

    frame = pd.concat(series_by_code, axis=1).sort_index()
    min_daily_members = max(2, math.ceil(len(series_by_code) * 0.5))
    counts = frame.notna().sum(axis=1)
    sector_returns = frame.mean(axis=1, skipna=True).where(counts >= min_daily_members).dropna()
    breadth = (
        frame.gt(0).sum(axis=1).div(counts.replace(0, np.nan)).mul(100.0)
        .where(counts >= min_daily_members)
        .reindex(sector_returns.index)
    )

    required_members = max(2, math.ceil(len(group) * 0.6))
    coverage_ok = len(series_by_code) >= required_members
    if len(sector_returns) < 30:
        reason = f"국내 섹터 공통 수익률 표본 부족({len(sector_returns)}/30)"
    elif not coverage_ok:
        reason = f"국내 섹터 구성종목 커버리지 부족({len(series_by_code)}/{required_members})"
    else:
        reason = "국내 섹터 수익률 생성 완료"

    meta = {
        "사용종목수": len(series_by_code),
        "구성종목수": len(group),
        "필요종목수": required_members,
        "최신일": str(pd.Timestamp(sector_returns.index[-1]).date()) if len(sector_returns) else max(latest_by_code.values(), default=None),
        "일별표본수": int(len(sector_returns)),
        "일별최소구성수": min_daily_members,
        "커버리지통과": bool(coverage_ok),
        "제외사유": rejected,
        "사유": reason,
    }
    return (sector_returns, breadth, meta) if include_breadth else (sector_returns, meta)


def _clean_us_daily_returns(series):
    """Normalize a US daily-return series to unique UTC close timestamps."""
    if series is None or len(series) == 0:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    idx = pd.DatetimeIndex(pd.to_datetime(series.index, errors="coerce", utc=True))
    values = pd.to_numeric(pd.Series(series.to_numpy()), errors="coerce").to_numpy(dtype=float)
    valid = (~idx.isna()) & np.isfinite(values)
    out = pd.Series(values[valid], index=idx[valid], dtype=float).sort_index()
    return out[~out.index.duplicated(keep="last")]


def _build_us_sector_basket_series(sector, histories):
    """Build one daily US sector signal from its operating-company leaders.

    The sector signal is the median daily return of the available US-listed
    leaders. ETF returns are deliberately excluded from the signal because
    global thematic ETFs may hold Korean-listed securities.
    """
    cfg = US_SECTOR_CONFIG.get(sector, {})
    leaders = [symbol for symbol, _ in cfg.get("leaders", [])]
    series_by_symbol = {}
    rejected = []
    for symbol in leaders:
        series = _clean_us_daily_returns((histories or {}).get(symbol))
        if len(series) < 30:
            rejected.append(f"{symbol}: 미국 일별 수익률 부족({len(series)}/30)")
            continue
        series_by_symbol[symbol] = series

    required = max(2, math.ceil(len(leaders) * 0.5))
    if len(series_by_symbol) < required:
        return pd.DataFrame(columns=["US", "SPY", "US상대", "US상승비율", "US구성수"]), {
            "사용티커수": len(series_by_symbol), "필요티커수": required,
            "전체티커수": len(leaders), "일별표본수": 0,
            "제외사유": rejected, "사유": f"미국 대표기업 바스켓 구성 부족({len(series_by_symbol)}/{required})",
        }

    panel = pd.concat(series_by_symbol, axis=1).sort_index()
    if not panel.empty:
        schedule = xc.get_calendar("XNYS").schedule.loc[panel.index[0].date():panel.index[-1].date()]
        panel = panel.reindex(pd.DatetimeIndex(schedule["close"]))
    counts = panel.notna().sum(axis=1)
    basket = panel.median(axis=1, skipna=True).where(counts >= required)
    breadth = (
        panel.gt(0).sum(axis=1).div(counts.replace(0, np.nan)).mul(100.0)
        .where(counts >= required)
    )
    breadth_by_horizon = {}
    for horizon in (3, 5):
        # Each leader's compounded return over the trailing US sessions.
        compounded = (
            (1.0 + panel / 100.0)
            .rolling(horizon, min_periods=horizon)
            .apply(np.prod, raw=True)
            .sub(1.0)
            .mul(100.0)
        )
        horizon_counts = compounded.notna().sum(axis=1)
        breadth_by_horizon[horizon] = (
            compounded.gt(0).sum(axis=1)
            .div(horizon_counts.replace(0, np.nan))
            .mul(100.0)
            .where(horizon_counts >= required)
        )
    spy = _clean_us_daily_returns((histories or {}).get("SPY"))
    out = pd.DataFrame({
        "US": basket,
        "SPY": spy.reindex(basket.index),
        "US상승비율": breadth,
        "US상승비율_3일": breadth_by_horizon[3],
        "US상승비율_5일": breadth_by_horizon[5],
        "US구성수": counts,
    })
    out["US상대"] = out["US"] - out["SPY"]
    out = out.replace([np.inf, -np.inf], np.nan).dropna(subset=["US", "SPY", "US상대"])
    meta = {
        "사용티커수": len(series_by_symbol),
        "필요티커수": required,
        "전체티커수": len(leaders),
        "일별표본수": int(len(out)),
        "최신미국종가": str(out.index[-1].tz_convert(KST)) if len(out) else None,
        "제외사유": rejected,
        "사유": "미국 섹터 바스켓 생성 완료" if len(out) >= 30 else f"미국 섹터 바스켓 표본 부족({len(out)}/30)",
    }
    return out, meta


def _build_kr_universe_benchmark(charts_map):
    """Equal-weight return/breadth proxy for the currently monitored KR universe.

    This is explicitly a watchlist-universe benchmark, not an official KOSPI or
    KOSDAQ index. It is used to distinguish a genuinely leading sector from a
    sector that merely rises with the whole monitored list.
    """
    series_by_code = {}
    for code, bars in (charts_map or {}).items():
        if not bars:
            continue
        try:
            frame = pd.DataFrame(bars)
            if not {"date", "close"}.issubset(frame.columns):
                continue
            dates = pd.DatetimeIndex(pd.to_datetime(frame["date"], errors="coerce"))
            if dates.tz is not None:
                dates = dates.tz_convert(KST).tz_localize(None)
            dates = dates.normalize()
            close = pd.to_numeric(frame["close"], errors="coerce").to_numpy(dtype=float)
            valid = (~dates.isna()) & np.isfinite(close) & (close > 0)
            if not valid.any():
                continue
            prices = pd.Series(close[valid], index=dates[valid]).sort_index()
            prices = prices[~prices.index.duplicated(keep="last")]
            if len(prices) < 31:
                continue
            expected = xc.get_calendar("XKRX").sessions_in_range(prices.index[0], prices.index[-1]).tz_localize(None)
            returns = (prices.reindex(expected).pct_change(fill_method=None) * 100.0).replace([np.inf, -np.inf], np.nan).dropna()
            if len(returns) >= 30:
                series_by_code[str(code)] = returns
        except Exception:
            continue

    empty = pd.Series(dtype=float)
    if len(series_by_code) < 2:
        return empty, empty, {
            "사용종목수": len(series_by_code), "일별표본수": 0,
            "사유": f"국내 추적 유니버스 벤치마크 구성 부족({len(series_by_code)}/2)",
        }

    panel = pd.concat(series_by_code, axis=1).sort_index()
    counts = panel.notna().sum(axis=1)
    minimum = max(2, math.ceil(len(series_by_code) * 0.5))
    market_return = panel.mean(axis=1, skipna=True).where(counts >= minimum).dropna()
    market_breadth = (
        panel.gt(0).sum(axis=1).div(counts.replace(0, np.nan)).mul(100.0)
        .where(counts >= minimum).reindex(market_return.index)
    )
    meta = {
        "사용종목수": len(series_by_code),
        "일별최소구성수": minimum,
        "일별표본수": int(len(market_return)),
        "최신일": str(market_return.index[-1].date()) if len(market_return) else None,
        "사유": "국내 추적 유니버스 기준선 생성 완료" if len(market_return) >= 30 else f"국내 추적 유니버스 이력 부족({len(market_return)}/30)",
    }
    return market_return, market_breadth, meta


def _pair_us_sector_to_kr(us_basket, kr_returns, kr_breadth, kr_market_returns=None, max_age_days=4):
    """Match the last completed US close before each KRX open to that KRX day."""
    columns = ["US", "KR", "KR시장", "KR상대", "US상대", "US상승비율", "KR상승비율", "US구성수", "US시각", "한국기준일"]
    if us_basket is None or us_basket.empty or kr_returns is None or kr_returns.empty:
        return pd.DataFrame(columns=columns)

    us = us_basket.copy().sort_index()
    us_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(us.index, errors="coerce", utc=True)))
    us_ns = us_idx.asi8
    valid_us = ~us_idx.isna()
    us = us.loc[valid_us]
    us_idx = us_idx[valid_us]
    us_ns = us_idx.asi8
    order = np.argsort(us_ns, kind="mergesort")
    us = us.iloc[order]
    us_idx = us_idx[order]
    us_ns = us_idx.asi8

    kr_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr_returns.index, errors="coerce")))
    if kr_idx.tz is None:
        kr_days = _as_ns_datetime_index(kr_idx.normalize())
    else:
        kr_days = _as_ns_datetime_index(kr_idx.tz_convert(KST).tz_localize(None).normalize())
    kr_values = pd.to_numeric(pd.Series(kr_returns.to_numpy()), errors="coerce").to_numpy(dtype=float)
    valid_kr = (~kr_idx.isna()) & np.isfinite(kr_values)
    kr_days, kr_values = kr_days[valid_kr], kr_values[valid_kr]
    order_kr = np.argsort(kr_days.asi8, kind="mergesort")
    kr_days, kr_values = kr_days[order_kr], kr_values[order_kr]

    breadth_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr_breadth.index, errors="coerce")))
    if breadth_idx.tz is not None:
        breadth_idx = breadth_idx.tz_convert(KST).tz_localize(None)
    breadth_values = pd.to_numeric(pd.Series(kr_breadth.to_numpy()), errors="coerce").to_numpy(dtype=float)
    breadth_valid = (~breadth_idx.isna()) & np.isfinite(breadth_values)
    breadth_map = {
        pd.Timestamp(day).normalize(): float(value)
        for day, value in zip(breadth_idx[breadth_valid], breadth_values[breadth_valid])
    }

    market_map = {}
    if kr_market_returns is not None and len(kr_market_returns):
        market_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr_market_returns.index, errors="coerce")))
        if market_idx.tz is not None:
            market_idx = market_idx.tz_convert(KST).tz_localize(None)
        market_values = pd.to_numeric(pd.Series(kr_market_returns.to_numpy()), errors="coerce").to_numpy(dtype=float)
        market_valid = (~market_idx.isna()) & np.isfinite(market_values)
        market_map = {
            pd.Timestamp(day).normalize(): float(value)
            for day, value in zip(market_idx[market_valid], market_values[market_valid])
        }

    opens = _as_ns_datetime_index((kr_days + pd.Timedelta(hours=9)).tz_localize(KST).tz_convert("UTC")).asi8
    rows = []
    tolerance_ns = pd.Timedelta(days=max_age_days).value
    for i, open_ns in enumerate(opens):
        j = int(np.searchsorted(us_ns, open_ns, side="left") - 1)
        if j < 0:
            continue
        age_ns = int(open_ns - us_ns[j])
        if age_ns < 0 or age_ns > tolerance_ns:
            continue
        day = pd.Timestamp(kr_days[i]).normalize()
        kr_breadth_value = breadth_map.get(day)
        kr_market_value = market_map.get(day)
        us_row = us.iloc[j]
        required_values = [us_row.get("US"), us_row.get("US상대"), us_row.get("US상승비율")]
        if kr_breadth_value is None or kr_market_value is None or not all(pd.notna(value) for value in required_values):
            continue
        rows.append({
            "US": float(us_row["US"]),
            "KR": float(kr_values[i]),
            "KR시장": float(kr_market_value),
            "KR상대": float(kr_values[i] - kr_market_value),
            "US상대": float(us_row["US상대"]),
            "US상승비율": float(us_row["US상승비율"]),
            "KR상승비율": float(kr_breadth_value),
            "US구성수": int(us_row.get("US구성수", 0)),
            "US시각": us_idx[j],
            "한국기준일": str(day.date()),
        })

    if not rows:
        return pd.DataFrame(columns=columns)
    return (
        pd.DataFrame(rows).sort_values("한국기준일")
        .drop_duplicates("US시각", keep="first").reset_index(drop=True)
    )


def _sector_followthrough_summary(frame):
    """Evaluate US-sector strength followed by next-KRX-session sector strength.

    The primary lift compares US-signal days with NON-signal days. The previous
    implementation compared signal days with an all-days baseline that already
    included the signal days, diluting the measured incremental effect.

    The all-days baseline is retained as a separate diagnostic for continuity.
    """
    empty = {
        "표본": 0, "학습표본": 0, "검증표본": 0,
        "미국강세신호표본": 0, "학습강세신호표본": 0, "검증강세신호표본": 0,
        "학습비신호표본": 0, "검증비신호표본": 0,
        "학습후속강세율_%": None, "학습기본강세율_%": None,
        "검증후속강세율_%": None, "검증기본강세율_%": None,
        "학습비신호후속강세율_%": None, "검증비신호후속강세율_%": None,
        "학습강세개선_pp": None, "검증강세개선_pp": None,
        "학습전체기준개선_pp": None, "검증전체기준개선_pp": None,
        "학습신호일평균한국수익률_%": None,
        "학습비신호일평균한국수익률_%": None,
        "학습평균한국수익률개선_pp": None,
        "검증신호일평균한국수익률_%": None,
        "검증비신호일평균한국수익률_%": None,
        "검증평균한국수익률개선_pp": None,
        "학습신호일평균한국초과수익률_%": None,
        "학습비신호일평균한국초과수익률_%": None,
        "학습평균한국초과수익개선_pp": None,
        "검증신호일평균한국초과수익률_%": None,
        "검증비신호일평균한국초과수익률_%": None,
        "검증평균한국초과수익개선_pp": None,
        "학습신호일평균한국수익률중앙값_%": None,
        "검증신호일평균한국수익률중앙값_%": None,
        "전체상관": None, "학습상관": None, "검증상관": None,
        "연계검증": False, "연계관찰등급": "데이터 부족",
        "검증실패사유": "미국·한국 매칭 표본 없음",
    }
    if frame is None or frame.empty:
        return empty

    data = frame.copy().sort_values("한국기준일").reset_index(drop=True)
    numeric_cols = ["US", "KR", "KR상대", "US상대", "US상승비율", "KR상승비율"]
    for col in numeric_cols:
        if col not in data.columns:
            data[col] = np.nan
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=numeric_cols).reset_index(drop=True)
    n = len(data)
    if n < 2:
        out = dict(empty)
        out.update({"표본": n, "검증실패사유": f"매칭 표본 부족({n}/60)"})
        return out

    us_strong = (
        (data["US"] >= 0.5)
        & (data["US상대"] >= 0.3)
        & (data["US상승비율"] >= 60.0)
    )
    kr_strong = (
        (data["KR"] > 0.0)
        & (data["KR상승비율"] >= 50.0)
        & (data["KR상대"] >= 0.2)
    )
    split = max(1, min(n - 1, int(n * 0.7)))
    train = data.iloc[:split].copy()
    hold = data.iloc[split:].copy()
    train_signal = us_strong.iloc[:split].to_numpy(dtype=bool)
    hold_signal = us_strong.iloc[split:].to_numpy(dtype=bool)
    train_response = kr_strong.iloc[:split].to_numpy(dtype=bool)
    hold_response = kr_strong.iloc[split:].to_numpy(dtype=bool)

    def _rate(values):
        return float(np.mean(values)) if len(values) else None

    def _mean(values):
        values = pd.to_numeric(pd.Series(values), errors="coerce").dropna()
        return float(values.mean()) if len(values) else None

    train_signal_n = int(train_signal.sum())
    hold_signal_n = int(hold_signal.sum())
    train_non_n = int((~train_signal).sum())
    hold_non_n = int((~hold_signal).sum())

    train_hit = _rate(train_response[train_signal])
    hold_hit = _rate(hold_response[hold_signal])
    train_base_all = _rate(train_response)
    hold_base_all = _rate(hold_response)
    train_base_non = _rate(train_response[~train_signal])
    hold_base_non = _rate(hold_response[~hold_signal])

    # Incremental predictive value is signal days versus non-signal days.
    train_lift = (
        (train_hit - train_base_non) * 100.0
        if train_hit is not None and train_base_non is not None else None
    )
    hold_lift = (
        (hold_hit - hold_base_non) * 100.0
        if hold_hit is not None and hold_base_non is not None else None
    )
    train_all_lift = (
        (train_hit - train_base_all) * 100.0
        if train_hit is not None and train_base_all is not None else None
    )
    hold_all_lift = (
        (hold_hit - hold_base_all) * 100.0
        if hold_hit is not None and hold_base_all is not None else None
    )

    train_signal_kr = _mean(train.loc[train_signal, "KR"])
    train_non_kr = _mean(train.loc[~train_signal, "KR"])
    hold_signal_kr = _mean(hold.loc[hold_signal, "KR"])
    hold_non_kr = _mean(hold.loc[~hold_signal, "KR"])
    train_kr_lift = (
        train_signal_kr - train_non_kr
        if train_signal_kr is not None and train_non_kr is not None else None
    )
    hold_kr_lift = (
        hold_signal_kr - hold_non_kr
        if hold_signal_kr is not None and hold_non_kr is not None else None
    )

    train_signal_rel = _mean(train.loc[train_signal, "KR상대"])
    train_non_rel = _mean(train.loc[~train_signal, "KR상대"])
    hold_signal_rel = _mean(hold.loc[hold_signal, "KR상대"])
    hold_non_rel = _mean(hold.loc[~hold_signal, "KR상대"])
    train_rel_lift = (
        train_signal_rel - train_non_rel
        if train_signal_rel is not None and train_non_rel is not None else None
    )
    hold_rel_lift = (
        hold_signal_rel - hold_non_rel
        if hold_signal_rel is not None and hold_non_rel is not None else None
    )

    corr_summary = _lead_corr_summary(data[["US", "KR"]])
    if n < 60:
        reason = f"미국·한국 매칭 표본 부족({n}/60)"
    elif train_signal_n < 10:
        reason = f"학습구간 미국 강세 신호 부족({train_signal_n}/10)"
    elif hold_signal_n < 5:
        reason = f"검증구간 미국 강세 신호 부족({hold_signal_n}/5)"
    elif train_lift is None or train_lift <= 0:
        reason = (
            f"학습구간 개선 부족(비신호 대비 {train_lift:.1f}%p)"
            if train_lift is not None else "학습구간 비신호 비교 불가"
        )
    elif hold_lift is None or hold_lift < 5.0:
        reason = (
            f"검증구간 비신호 대비 후속강세 개선 부족({hold_lift:.1f}%p)"
            if hold_lift is not None else "검증구간 비신호 비교 불가"
        )
    elif hold_signal_kr is None or hold_signal_kr <= 0:
        reason = "검증구간 미국 강세일의 한국 평균 수익률 0 이하"
    elif hold_rel_lift is None or hold_rel_lift <= 0:
        reason = "검증구간 미국 강세일의 한국 초과수익이 비신호일보다 낮음"
    else:
        reason = "미국 강세 후 한국 섹터 후속 강세 확인"

    validated = reason == "미국 강세 후 한국 섹터 후속 강세 확인"
    if n < 60 or train_signal_n < 10 or hold_signal_n < 5:
        evidence_grade = "표본 부족"
    elif train_lift is not None and hold_lift is not None and train_lift > 0 and hold_lift > 0 and hold_rel_lift is not None and hold_rel_lift > 0:
        evidence_grade = "선행 후보"
    elif hold_lift is not None and hold_lift < 0:
        evidence_grade = "검증구간 역행"
    else:
        evidence_grade = "관찰"

    def _pct(value):
        return round(value * 100.0, 1) if value is not None else None

    def _r3(value):
        return round(value, 3) if value is not None else None

    return {
        "표본": n,
        "학습표본": len(train),
        "검증표본": len(hold),
        "미국강세신호표본": int(us_strong.sum()),
        "학습강세신호표본": train_signal_n,
        "검증강세신호표본": hold_signal_n,
        "학습비신호표본": train_non_n,
        "검증비신호표본": hold_non_n,
        "학습후속강세율_%": _pct(train_hit),
        "학습기본강세율_%": _pct(train_base_all),
        "검증후속강세율_%": _pct(hold_hit),
        "검증기본강세율_%": _pct(hold_base_all),
        "학습비신호후속강세율_%": _pct(train_base_non),
        "검증비신호후속강세율_%": _pct(hold_base_non),
        "학습강세개선_pp": _r3(train_lift),
        "검증강세개선_pp": _r3(hold_lift),
        "학습전체기준개선_pp": _r3(train_all_lift),
        "검증전체기준개선_pp": _r3(hold_all_lift),
        "학습신호일평균한국수익률_%": _r3(train_signal_kr),
        "학습비신호일평균한국수익률_%": _r3(train_non_kr),
        "학습평균한국수익률개선_pp": _r3(train_kr_lift),
        "검증신호일평균한국수익률_%": _r3(hold_signal_kr),
        "검증비신호일평균한국수익률_%": _r3(hold_non_kr),
        "검증평균한국수익률개선_pp": _r3(hold_kr_lift),
        "학습신호일평균한국초과수익률_%": _r3(train_signal_rel),
        "학습비신호일평균한국초과수익률_%": _r3(train_non_rel),
        "학습평균한국초과수익개선_pp": _r3(train_rel_lift),
        "검증신호일평균한국초과수익률_%": _r3(hold_signal_rel),
        "검증비신호일평균한국초과수익률_%": _r3(hold_non_rel),
        "검증평균한국초과수익개선_pp": _r3(hold_rel_lift),
        "학습신호일평균한국수익률중앙값_%": _r3(_mean(train.loc[train_signal, "KR"].median()) if train_signal_n else None),
        "검증신호일평균한국수익률중앙값_%": _r3(_mean(hold.loc[hold_signal, "KR"].median()) if hold_signal_n else None),
        "전체상관": round(float(data["US"].corr(data["KR"])), 3) if data["US"].std() and data["KR"].std() else None,
        "학습상관": corr_summary.get("학습상관"),
        "검증상관": corr_summary.get("검증상관"),
        "연계검증": bool(validated),
        "연계관찰등급": evidence_grade,
        "검증실패사유": reason,
    }


def _build_sector_horizon_pairs(us_basket, kr_returns, kr_market_returns, horizon):
    """Build aligned US trailing / Korean forward compounded-return pairs.

    US horizon ends at the latest completed US close before the KRX open.
    Korean horizon starts with that KRX session. Used for 3/5-session
    diagnostics only; it does not change the predeclared 1-session score gate.
    """
    columns = ["US", "SPY", "US상대", "US상승비율", "KR", "KR시장", "KR상대", "US시각", "한국기준일"]
    if us_basket is None or us_basket.empty or kr_returns is None or kr_returns.empty:
        return pd.DataFrame(columns=columns)

    us_pair = lead_pairs_horizon(us_basket["US"], kr_returns, horizon)
    spy_pair = lead_pairs_horizon(us_basket["SPY"], kr_returns, horizon)
    market_pair = lead_pairs_horizon(us_basket["US"], kr_market_returns, horizon)
    if us_pair.empty or spy_pair.empty or market_pair.empty:
        return pd.DataFrame(columns=columns)

    keys = ["US시각", "한국기준일"]
    out = us_pair.rename(columns={"US": "US", "KR": "KR"})
    out = out.merge(
        spy_pair[keys + ["US"]].rename(columns={"US": "SPY"}),
        on=keys, how="inner",
    )
    out = out.merge(
        market_pair[keys + ["KR"]].rename(columns={"KR": "KR시장"}),
        on=keys, how="inner",
    )
    if out.empty:
        return pd.DataFrame(columns=columns)

    breadth_col = f"US상승비율_{int(horizon)}일"
    if breadth_col not in us_basket.columns:
        breadth_col = "US상승비율"
    breadth_map = pd.to_numeric(us_basket[breadth_col], errors="coerce")
    out["US상승비율"] = [
        breadth_map.get(pd.Timestamp(stamp), np.nan) for stamp in out["US시각"]
    ]
    out["US상대"] = out["US"] - out["SPY"]
    out["KR상대"] = out["KR"] - out["KR시장"]
    out = out.replace([np.inf, -np.inf], np.nan).dropna(subset=columns)
    return out[columns].sort_values("한국기준일").reset_index(drop=True)


def _summarize_sector_horizon(frame):
    """Descriptive 3/5-session signal-vs-nonsignal returns; never score-gated."""
    if frame is None or frame.empty:
        return {
            "표본": 0, "미국강세신호": 0, "검증신호": 0,
            "신호한국수익률_%": None, "비신호한국수익률_%": None,
            "한국수익률개선_pp": None, "신호한국초과수익률_%": None,
            "비신호한국초과수익률_%": None, "한국초과수익개선_pp": None,
            "후속양수익률_%": None, "비신호후속양수익률_%": None,
            "후속양수익개선_pp": None,
        }
    data = frame.copy()
    for col in ["US", "US상대", "US상승비율", "KR", "KR상대"]:
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=["US", "US상대", "US상승비율", "KR", "KR상대"])
    signal = (data["US"] >= 0.5) & (data["US상대"] >= 0.3) & (data["US상승비율"] >= 60.0)
    non = ~signal
    if not signal.any() or not non.any():
        return {
            "표본": len(data), "미국강세신호": int(signal.sum()), "검증신호": 0,
            "신호한국수익률_%": None, "비신호한국수익률_%": None,
            "한국수익률개선_pp": None, "신호한국초과수익률_%": None,
            "비신호한국초과수익률_%": None, "한국초과수익개선_pp": None,
            "후속양수익률_%": None, "비신호후속양수익률_%": None,
            "후속양수익개선_pp": None,
        }
    s_kr = float(data.loc[signal, "KR"].mean())
    n_kr = float(data.loc[non, "KR"].mean())
    s_rel = float(data.loc[signal, "KR상대"].mean())
    n_rel = float(data.loc[non, "KR상대"].mean())
    s_hit = float((data.loc[signal, "KR"] > 0).mean())
    n_hit = float((data.loc[non, "KR"] > 0).mean())
    return {
        "표본": int(len(data)),
        "미국강세신호": int(signal.sum()),
        "검증신호": int(signal.sum()),
        "신호한국수익률_%": round(s_kr, 3),
        "비신호한국수익률_%": round(n_kr, 3),
        "한국수익률개선_pp": round(s_kr - n_kr, 3),
        "신호한국초과수익률_%": round(s_rel, 3),
        "비신호한국초과수익률_%": round(n_rel, 3),
        "한국초과수익개선_pp": round(s_rel - n_rel, 3),
        "후속양수익률_%": round(s_hit * 100.0, 1),
        "비신호후속양수익률_%": round(n_hit * 100.0, 1),
        "후속양수익개선_pp": round((s_hit - n_hit) * 100.0, 1),
    }

def _lead_pair_match_probe(us, kr):
    """Explain whether zero lead pairs come from missing history or date matching."""
    if us is None or kr is None or len(us) == 0 or len(kr) == 0:
        return {"한국개장일수": len(kr) if kr is not None else 0,
                "이전미국종가존재": 0, "4일이내매칭": 0}
    us_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(us.index, errors="coerce", utc=True)))
    us_idx = us_idx[~us_idx.isna()]
    if len(us_idx) == 0:
        return {"한국개장일수": len(kr), "이전미국종가존재": 0, "4일이내매칭": 0}
    us_ns = np.sort(us_idx.asi8)
    kr_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr.index, errors="coerce")))
    if kr_idx.tz is None:
        kr_days = _as_ns_datetime_index(kr_idx.normalize())
    else:
        kr_days = _as_ns_datetime_index(kr_idx.tz_convert(KST).tz_localize(None).normalize())
    valid = ~kr_idx.isna()
    kr_days = kr_days[valid]
    opens = _as_ns_datetime_index((kr_days + pd.Timedelta(hours=9)).tz_localize(KST).tz_convert("UTC")).asi8
    j = np.searchsorted(us_ns, opens, side="left") - 1
    has_previous = j >= 0
    safe = np.maximum(j, 0)
    age = opens - us_ns[safe]
    within = has_previous & (age >= 0) & (age <= pd.Timedelta(days=4).value)
    return {
        "한국개장일수": int(len(opens)),
        "이전미국종가존재": int(has_previous.sum()),
        "4일이내매칭": int(within.sum()),
    }


def _score_us_kr_linkage(summary, horizon_diagnostics, kr_meta):
    """Quantify US->KR sector linkage strength on a transparent 0~100 scale.

    Breakdown (100 points total):
    - ① 학습구간 비신호 대비 개선폭: 20점
    - ② 검증구간 비신호 대비 후속강세 개선폭: 30점
    - ③ 검증구간 한국 초과수익 개선폭: 20점
    - ④ 검증구간 신호일 한국 평균수익률: 15점
    - ⑤ 표본 신뢰도(10점) + 3·5일 지연 동조 보너스(5점): 15점
    """
    n = int(summary.get("표본") or 0)
    tr_sig = int(summary.get("학습강세신호표본") or 0)
    ho_sig = int(summary.get("검증강세신호표본") or 0)
    if n < 20 or not kr_meta.get("커버리지통과", False):
        return {
            "연계강도점수": None,
            "연계등급": "⚪ 데이터 부족",
            "연계점수구성": {},
        }

    tr_lift = summary.get("학습강세개선_pp")
    ho_lift = summary.get("검증강세개선_pp")
    ho_rel = summary.get("검증평균한국초과수익개선_pp")
    ho_ret = summary.get("검증신호일평균한국수익률_%")

    s_train = _threshold_points(tr_lift, [(15.0, 20), (10.0, 16), (5.0, 12), (0.01, 6)]) or 0
    s_hold = _threshold_points(ho_lift, [(15.0, 30), (10.0, 25), (5.0, 20), (0.01, 10)]) or 0
    s_rel = _threshold_points(ho_rel, [(1.0, 20), (0.5, 16), (0.2, 12), (0.01, 6)]) or 0
    s_ret = _threshold_points(ho_ret, [(1.5, 15), (0.8, 12), (0.3, 8), (0.01, 4)]) or 0

    s_sample = 10 if (n >= 60 and tr_sig >= 10 and ho_sig >= 5) else (5 if n >= 30 else 0)
    d3_rel = (horizon_diagnostics.get(3) or {}).get("한국초과수익개선_pp")
    d5_rel = (horizon_diagnostics.get(5) or {}).get("한국초과수익개선_pp")
    best_lag_rel = max(
        [v for v in (d3_rel, d5_rel) if v is not None and np.isfinite(v)],
        default=None,
    )
    s_lag = 5 if (best_lag_rel is not None and best_lag_rel >= 0.5) else (2 if (best_lag_rel is not None and best_lag_rel > 0) else 0)

    total = round(float(s_train + s_hold + s_rel + s_ret + s_sample + s_lag), 1)
    validated = bool(summary.get("연계검증"))
    if validated and total >= 70.0:
        grade = "🔥 핵심 연계 (검증통과)"
    elif validated:
        grade = "🟢 유효 연계 (검증통과)"
    elif total >= 50.0:
        grade = "🟡 근접·지연 연계 (관찰)"
    else:
        grade = "⚪ 독자·약연계 (국내중심)"

    return {
        "연계강도점수": total,
        "연계등급": grade,
        "연계점수구성": {
            "학습개선(20)": int(s_train),
            "검증개선(30)": int(s_hold),
            "검증초과수익(20)": int(s_rel),
            "검증평균수익(15)": int(s_ret),
            "표본신뢰도(10)": int(s_sample),
            "3·5일지연보너스(5)": int(s_lag),
        },
    }


def build_us_links(kr_rows, charts, histories, asof=None):
    """Validate sector-level US strength -> next KRX-session sector follow-through.

    Individual US ticker correlations are retained as secondary diagnostics.
    The primary validation and target-score gate now use a US operating-company
    basket matched to the Korean sector basket on the next KRX trading session.
    """
    now = pd.Timestamp(asof or datetime.now(KST))
    if now.tzinfo is None:
        now = now.tz_localize(KST)
    asof_utc = now.tz_convert("UTC")

    all_kr_days = set()
    for bars in (charts or {}).values():
        for bar in (bars or []):
            try:
                all_kr_days.add(pd.Timestamp(bar["date"]).normalize())
            except Exception:
                continue
    latest_kr_day = max(all_kr_days) if all_kr_days else None
    latest_kr_date = str(latest_kr_day.date()) if latest_kr_day is not None else None
    latest_us = max(
        (series.index[-1] for series in histories.values()
         if series is not None and not series.empty),
        default=None,
    )
    market_state = us_market_session_status(asof_utc, latest_us)
    kr_market_returns, kr_market_breadth, kr_market_meta = _build_kr_universe_benchmark(charts)
    result = []

    # Emit every configured US sector, even when the domestic universe has no
    # mapped constituents. Missing Korean coverage must be visible, not silently
    # omitted from the 19-sector diagnostics.
    configured_sectors = set(US_SECTOR_CONFIG)
    observed_sectors = {r["섹터"] for r in (kr_rows or []) if r.get("섹터")}
    sector_order = sorted(observed_sectors) + sorted(configured_sectors - observed_sectors)
    for sector in sector_order:
        group = [r for r in (kr_rows or []) if r.get("섹터") == sector]
        kr, kr_breadth, kr_meta = _build_sector_kr_return_series(
            group, charts, latest_kr_date, include_breadth=True
        )
        us_basket, us_meta = _build_us_sector_basket_series(sector, histories)
        paired = _pair_us_sector_to_kr(us_basket, kr, kr_breadth, kr_market_returns)
        summary = _sector_followthrough_summary(paired)
        horizon_diagnostics = {
            horizon: _summarize_sector_horizon(
                _build_sector_horizon_pairs(us_basket, kr, kr_market_returns, horizon)
            )
            for horizon in (3, 5)
        }
        linkage_eval = _score_us_kr_linkage(summary, horizon_diagnostics, kr_meta)
        delay = build_delayed_linkage(us_basket, kr, kr_breadth, kr_market_returns, asof_utc,
                                      coverage_ok=bool(kr_meta.get("커버리지통과", False)))

        delay.update(sector_reference(us_basket,asof_utc))
        if delay.get('미국흐름배점12') is None and delay.get('미국참고종가시각') != delay.get('미국예상확정종가시각'):
            delay['미국흐름상태']='미산정 · '+delay['미국최신성사유']
            if delay.get('시차신호상태')=='미국 데이터 미확인':
                delay['시차선행점수사유']=delay['미국최신성사유']
        sector_cfg = US_SECTOR_CONFIG.get(sector, {})
        symbols = [symbol for symbol, _ in sector_cfg.get("leaders", [])]
        if not symbols:
            symbols = [symbol for watch_sector, symbol, _ in US_WATCHLIST if watch_sector == sector]

        # Per-ticker statistics remain available for debugging, but they are
        # not the primary sector-link gate.
        detail_rows = []
        for symbol in symbols:
            us = _clean_us_daily_returns((histories or {}).get(symbol))
            paired_by_horizon = {
                horizon: lead_pairs_horizon(us, kr, horizon).tail(180)
                for horizon in (1, 3, 5)
            } if len(us) and len(kr) else {
                horizon: pd.DataFrame(columns=["US", "KR", "US시각", "한국기준일"])
                for horizon in (1, 3, 5)
            }
            paired_ticker = paired_by_horizon[1]
            stats_by_horizon = {h: _lead_corr_summary(frame) for h, frame in paired_by_horizon.items()}
            one = stats_by_horizon[1]
            sample_n = one["표본"]
            train_corr = one["학습상관"]
            hold_corr = one["검증상관"]
            full_corr = None
            if sample_n >= 8 and paired_ticker["US"].std() > 0 and paired_ticker["KR"].std() > 0:
                c = paired_ticker["US"].corr(paired_ticker["KR"])
                full_corr = round(float(c), 3) if np.isfinite(c) else None
            multi_horizon_note = " · ".join(
                f"{h}일 n={stats_by_horizon[h]['표본']}, 학습={stats_by_horizon[h]['학습상관']}, "
                f"검증={stats_by_horizon[h]['검증상관']}, 방향일치={stats_by_horizon[h]['검증방향일치율']}"
                for h in (1, 3, 5)
            )

            ticker_valid = bool(
                sample_n >= 30
                and train_corr is not None and hold_corr is not None
                and train_corr >= 0.2 and hold_corr > 0
            )
            match_probe = _lead_pair_match_probe(us, kr)
            if not group:
                ticker_reason = "국내 섹터 유니버스 미구성"
            elif not len(us):
                ticker_reason = "미국 가격 이력 없음 또는 유효 수익률 0건"
            elif not len(kr):
                ticker_reason = kr_meta.get("사유", "국내 섹터 수익률 생성 불가")
            elif sample_n < 30:
                ticker_reason = f"개별 티커 상관 참고 표본 부족({sample_n}/30)"
            elif train_corr is None:
                ticker_reason = "개별 티커 학습 상관 계산 불가"
            elif train_corr < 0.2:
                ticker_reason = f"개별 티커 학습 상관 기준 미달({train_corr:.3f}<0.200)"
            elif hold_corr is None:
                ticker_reason = "개별 티커 검증 상관 계산 불가"
            elif hold_corr <= 0:
                ticker_reason = f"개별 티커 검증 상관 0 이하({hold_corr:.3f})"
            else:
                ticker_reason = "개별 티커 참고 상관 통과"

            detail_rows.append({
                "섹터": sector, "미국티커": symbol, "표본": sample_n,
                "학습표본": one["학습표본"], "검증표본": one["검증표본"],
                "학습상관": train_corr, "검증상관": hold_corr, "전체상관": full_corr,
                "검증방향일치율": one["검증방향일치율"],
                "표본_3일": stats_by_horizon[3]["표본"],
                "학습상관_3일": stats_by_horizon[3]["학습상관"],
                "검증상관_3일": stats_by_horizon[3]["검증상관"],
                "검증방향일치율_3일": stats_by_horizon[3]["검증방향일치율"],
                "표본_5일": stats_by_horizon[5]["표본"],
                "학습상관_5일": stats_by_horizon[5]["학습상관"],
                "검증상관_5일": stats_by_horizon[5]["검증상관"],
                "검증방향일치율_5일": stats_by_horizon[5]["검증방향일치율"],
                "다중기간진단": multi_horizon_note,
                "검증실패사유": ticker_reason,
                "개별티커참고검증": ticker_valid,
                "연계확인": ticker_valid,
                "검증기준": "보조 진단: 표본>=30, 학습상관>=0.20, 검증상관>0",
                "미국이력수": int(len(us)),
                "국내섹터사용종목수": kr_meta.get("사용종목수", 0),
                "국내섹터구성종목수": kr_meta.get("구성종목수", 0),
                "국내섹터이력표본수": kr_meta.get("일별표본수", 0),
                "국내섹터생성사유": kr_meta.get("사유"),
                "매칭후보진단": match_probe,
                "검증참고설명": "섹터 바스켓의 1일 후속 반응을 주 검증으로 사용; 개별 티커 상관은 참고",
                "미국종가시각": str(us.index[-1].tz_convert(KST)) if len(us) else None,
                "신규세션확인": False,
                "점수반영가능": False,
                "미반영미국수익률_%": None,
                "최근미국수익률_%": round(float(us.iloc[-1]), 3) if len(us) else None,
            })

        # Latest US basket close that has not yet been reflected in the latest
        # completed Korean sector close is the pre-market signal for the next KRX session.
        latest_stamp = us_basket.index[-1] if not us_basket.empty else None
        last_kr_close = None
        if not kr.empty:
            last_kr_day = pd.Timestamp(kr.index[-1]).normalize()
            last_kr_close = (
                last_kr_day + pd.Timedelta(hours=15, minutes=30)
            ).tz_localize(KST).tz_convert("UTC")

        kr_lag_sessions = None
        if latest_kr_date is not None and not kr.empty:
            try:
                global_day = pd.Timestamp(latest_kr_date).normalize()
                sector_day = pd.Timestamp(kr.index[-1]).normalize()
                if sector_day <= global_day:
                    kr_lag_sessions = sum(
                        1 for observed_day in all_kr_days
                        if sector_day < observed_day <= global_day
                    )
                else:
                    kr_lag_sessions = 0
            except Exception:
                kr_lag_sessions = None
        kr_data_fresh = bool(kr_lag_sessions is not None and kr_lag_sessions <= 1)

        reference_fresh = bool(
            latest_stamp is not None
            and pd.Timedelta(0) <= asof_utc - latest_stamp <= pd.Timedelta(days=4)
        )
        post_kr_close = bool(
            reference_fresh and last_kr_close is not None and latest_stamp > last_kr_close
        )
        historical_valid = bool(summary.get("연계검증") and kr_meta.get("커버리지통과", False))
        fresh_validated = bool(historical_valid and post_kr_close and kr_data_fresh)

        latest_us_row = us_basket.iloc[-1] if not us_basket.empty else None
        current_us_return = float(latest_us_row["US"]) if latest_us_row is not None else None
        current_us_relative = float(latest_us_row["US상대"]) if latest_us_row is not None else None
        current_us_breadth = float(latest_us_row["US상승비율"]) if latest_us_row is not None else None
        current_us_strong = bool(
            current_us_return is not None and current_us_relative is not None and current_us_breadth is not None
            and current_us_return >= 0.5 and current_us_relative >= 0.3 and current_us_breadth >= 60.0
        )

        latest_pair = paired.iloc[-1] if not paired.empty else None
        if latest_pair is not None:
            paired_us_strong = bool(
                latest_pair["US"] >= 0.5
                and latest_pair["US상대"] >= 0.3
                and latest_pair["US상승비율"] >= 60.0
            )
            paired_kr_strong = bool(
                latest_pair["KR"] > 0.0
                and latest_pair["KR상승비율"] >= 50.0
                and latest_pair["KR상대"] >= 0.2
            )
            if paired_us_strong and paired_kr_strong:
                latest_followthrough = "미국 섹터 강세 → 다음 한국 거래일 후속 강세 확인"
            elif paired_us_strong:
                latest_followthrough = "미국 섹터 강세 → 다음 한국 거래일 후속 강세 미확인"
            elif paired_kr_strong:
                latest_followthrough = "미국 강세 신호 없이 한국 섹터 독자 강세"
            else:
                latest_followthrough = "최근 매칭일 양 시장 동시 강세 미확인"
            latest_pair_kr_date = latest_pair["한국기준일"]
            latest_pair_us_return = round(float(latest_pair["US"]), 3)
            latest_pair_kr_return = round(float(latest_pair["KR"]), 3)
            latest_pair_kr_relative = round(float(latest_pair["KR상대"]), 3)
        else:
            latest_followthrough = "매칭된 한국 후속 거래일 없음"
            latest_pair_kr_date = None
            latest_pair_us_return = None
            latest_pair_kr_return = None
            latest_pair_kr_relative = None

        if not group:
            validation_reason = "국내 섹터 유니버스 미구성"
        elif not len(us_basket):
            validation_reason = us_meta.get("사유", "미국 대표기업 바스켓 데이터 없음")
        elif not len(kr):
            validation_reason = kr_meta.get("사유", "국내 섹터 수익률 생성 불가")
        elif not len(kr_market_returns):
            validation_reason = kr_market_meta.get("사유", "국내 추적 유니버스 기준선 생성 불가")
        elif not kr_meta.get("커버리지통과", False):
            validation_reason = kr_meta.get("사유", "국내 섹터 구성종목 커버리지 부족")
        else:
            validation_reason = summary.get("검증실패사유", "시차 검증 미확인")

        if not group:
            state = "국내 섹터 유니버스 미구성 · 미국 선행 데이터 참고만"
        elif historical_valid and fresh_validated:
            state = "미국 섹터 바스켓 선행성 검증 통과 · 신규 미국 종가 (다음 한국 거래일 점수 반영)"
        elif historical_valid and post_kr_close and not kr_data_fresh:
            state = "한국 섹터 가격 데이터 지연 · 신규 미국 종가 점수 반영 보류"
        elif historical_valid:
            state = "미국 섹터 바스켓 선행성 검증 통과 · 신규 미반영 종가 없음 (참고)"
        elif len(us_basket) and len(kr) and not len(kr_market_returns):
            state = "국내 추적 유니버스 기준선 미확인 · 시차 검증 보류"
        elif len(us_basket) and len(kr):
            state = "미국·한국 섹터 후속 관계 미검증 (점수 제외)"
        elif len(us_basket):
            state = "미국 데이터 확보 · 국내 섹터 이력 확인 필요"
        else:
            state = "미국 섹터 바스켓 데이터 미확인"

        result.append({
            "섹터": sector,
            "미국가감점": 0.0,
            "미국연계상태": state,
            "미국시장상태": market_state["상태"],
            "미국시장설명": market_state["설명"],
            "최신미국확정종가": market_state["최신미국확정종가"],
            "미국연계검증": historical_valid,
            "미국신규세션점수반영": fresh_validated,
            "미국선행검증사유": validation_reason,
            "미국바스켓표본": summary.get("표본", 0),
            "미국바스켓학습표본": summary.get("학습표본", 0),
            "미국바스켓검증표본": summary.get("검증표본", 0),
            "미국강세신호표본": summary.get("미국강세신호표본", 0),
            "미국학습강세신호표본": summary.get("학습강세신호표본", 0),
            "미국검증강세신호표본": summary.get("검증강세신호표본", 0),
            "미국학습후속강세율_%": summary.get("학습후속강세율_%"),
            "미국학습기본강세율_%": summary.get("학습기본강세율_%"),
            "미국학습비신호후속강세율_%": summary.get("학습비신호후속강세율_%"),
            "미국학습강세개선_pp": summary.get("학습강세개선_pp"),
            "미국학습전체기준개선_pp": summary.get("학습전체기준개선_pp"),
            "미국학습신호일평균한국수익률_%": summary.get("학습신호일평균한국수익률_%"),
            "미국학습비신호일평균한국수익률_%": summary.get("학습비신호일평균한국수익률_%"),
            "미국학습평균한국수익률개선_pp": summary.get("학습평균한국수익률개선_pp"),
            "미국학습평균한국초과수익개선_pp": summary.get("학습평균한국초과수익개선_pp"),
            "미국검증후속강세율_%": summary.get("검증후속강세율_%"),
            "미국검증기본강세율_%": summary.get("검증기본강세율_%"),
            "미국검증비신호후속강세율_%": summary.get("검증비신호후속강세율_%"),
            "미국검증강세개선_pp": summary.get("검증강세개선_pp"),
            "미국검증전체기준개선_pp": summary.get("검증전체기준개선_pp"),
            "미국검증신호일평균한국수익률_%": summary.get("검증신호일평균한국수익률_%"),
            "미국검증비신호일평균한국수익률_%": summary.get("검증비신호일평균한국수익률_%"),
            "미국검증평균한국수익률개선_pp": summary.get("검증평균한국수익률개선_pp"),
            "미국검증신호일평균한국초과수익률_%": summary.get("검증신호일평균한국초과수익률_%"),
            "미국검증비신호일평균한국초과수익률_%": summary.get("검증비신호일평균한국초과수익률_%"),
            "미국검증평균한국초과수익개선_pp": summary.get("검증평균한국초과수익개선_pp"),
            "미국바스켓전체상관": summary.get("전체상관"),
            "미국바스켓학습상관": summary.get("학습상관"),
            "미국바스켓검증상관": summary.get("검증상관"),
            "미국바스켓최근수익률_%": round(current_us_return, 3) if current_us_return is not None else None,
            "미국바스켓상대강도_%p": round(current_us_relative, 3) if current_us_relative is not None else None,
            "미국바스켓상승비율_%": round(current_us_breadth, 1) if current_us_breadth is not None else None,
            "미국현재강세신호": current_us_strong,
            "미국종가시각": str(latest_stamp.tz_convert(KST)) if latest_stamp is not None else None,
            "미국바스켓이력수": us_meta.get("일별표본수", 0),
            "미국바스켓사용티커수": us_meta.get("사용티커수", 0),
            "미국바스켓필요티커수": us_meta.get("필요티커수", 0),
            "국내섹터구성종목수": kr_meta.get("구성종목수", 0),
            "국내섹터사용종목수": kr_meta.get("사용종목수", 0),
            "국내섹터필요종목수": kr_meta.get("필요종목수", 0),
            "국내섹터이력표본수": kr_meta.get("일별표본수", 0),
            "국내섹터최신일": kr_meta.get("최신일"),
            "국내섹터최신성지연거래일": kr_lag_sessions,
            "국내섹터최신성확인": kr_data_fresh,
            "국내섹터생성사유": kr_meta.get("사유"),
            "최근한국후속반응": latest_followthrough,
            "최근한국후속기준일": latest_pair_kr_date,
            "최근매칭미국수익률_%": latest_pair_us_return,
            "최근매칭한국수익률_%": latest_pair_kr_return,
            "최근매칭한국유니버스대비_%p": latest_pair_kr_relative,
            "국내유니버스벤치마크사용종목수": kr_market_meta.get("사용종목수", 0),
            "국내유니버스벤치마크표본": kr_market_meta.get("일별표본수", 0),
            "국내유니버스벤치마크최신일": kr_market_meta.get("최신일"),
            "국내유니버스벤치마크생성사유": kr_market_meta.get("사유"),
            "미국대표기업": ", ".join(symbols),
            "미국프록시등급": sector_cfg.get("quality", "미분류"),
            "미국프록시설명": sector_cfg.get("note", ""),
            "미국연계관찰등급": "국내 섹터 유니버스 미구성" if not group else summary.get("연계관찰등급", "데이터 부족"),
            "연계강도점수": linkage_eval["연계강도점수"],
            "연계등급": "⚪ 국내 미구성" if not group else linkage_eval["연계등급"],
            "연계점수구성": linkage_eval["연계점수구성"],
            "연계순위": None,
            "미국연계점수25": None,
            "미국선행점수": None,
            "미국3일후속진단": horizon_diagnostics[3],
            "미국5일후속진단": horizon_diagnostics[5],
            "연계상세": detail_rows,
            "섹터선행검증상세": summary,
            "국내섹터진단": kr_meta,
            "미국바스켓진단": us_meta,
            **delay,
        })
    scored_links = [r for r in result if r.get("연계강도점수") is not None]
    scored_links.sort(
        key=lambda r: (
            bool(r.get("미국연계검증")),
            float(r.get("연계강도점수") or -1),
            float(r.get("미국검증강세개선_pp") if r.get("미국검증강세개선_pp") is not None else -999),
        ),
        reverse=True,
    )
    for rank_i, r in enumerate(scored_links, 1):
        r["연계순위"] = rank_i
    return result


def _flow_points(value, maximum):
    if value is None or not pd.notna(value) or not np.isfinite(value): return None
    return maximum if value>=5 else round(maximum*.8,2) if value>=2 else round(maximum*.6,2) if value>0 else 0


def _rank_supply(rows, field, target):
    values=[r[field] for r in rows if r.get(field) is not None and pd.notna(r[field])]
    for r in rows:
        x=r.get(field)
        r[target]=1+sum(y>x for y in values) if x is not None and pd.notna(x) else None


def build_supply_rankings(kr_rows, charts, rotation, meta, links):
    """Build stock/sector supply scores; US points require an active validated delay signal."""
    latest = meta.get('기준일')
    cohort = set(meta.get('비교종목코드', []))
    sectors = {r['섹터']: r for r in rotation}
    usmap = {r['섹터']: r for r in links}
    stocks = []

    for row in kr_rows:
        code = str(row['종목코드'])
        bars = charts.get(code, [])
        foreign, institution = row.get('외인3일'), row.get('기관3일')
        positive_days = row.get('순매수일수')
        aligned = bool(latest and row.get('기준일') == latest and code in cohort and len(bars) >= 3)
        dates = row.get('수급일자목록')
        if not isinstance(dates, (list, tuple)) or len(dates) != 3:
            dates = [str(bar['date']) for bar in bars[-3:]] if row.get('수급기준일') == latest else []
        price_dates = [str(bar['date']) for bar in bars]
        date_to_volume = {str(bar['date']): float(bar['volume']) for bar in bars}
        positions = [price_dates.index(str(day)) if str(day) in price_dates else None for day in dates]
        contiguous = (
            len(positions) == 3 and all(pos is not None for pos in positions)
            and positions[1] == positions[0] + 1 and positions[2] == positions[1] + 1
        )
        lag = (len(price_dates) - 1 - positions[-1]) if contiguous else 999
        denominator = sum(date_to_volume.get(str(day), 0.0) for day in dates) if contiguous else 0.0
        valid = bool(
            aligned and contiguous and lag <= 1 and np.isfinite(denominator) and denominator > 0
            and pd.notna(foreign) and pd.notna(institution)
            and np.isfinite(foreign) and np.isfinite(institution)
            and row.get('수급기준일') == str(dates[-1])
            and pd.notna(positive_days) and 0 <= int(positive_days) <= 3
        )
        foreign_strength = float(foreign) / denominator * 100 if valid else None
        institution_strength = float(institution) / denominator * 100 if valid else None
        foreign_points = _flow_points(foreign_strength, 15)
        institution_points = _flow_points(institution_strength, 15)
        persistence_points = (
            (0 if foreign_strength + institution_strength <= 0 else
             10 if int(positive_days) == 3 else 7 if int(positive_days) == 2 else
             3 if int(positive_days) == 1 else 0)
            if valid else None
        )
        stock_flow_score = (
            foreign_points + institution_points + persistence_points
            if all(value is not None for value in (foreign_points, institution_points, persistence_points))
            else None
        )

        stock = {key: row.get(key) for key in (
            '섹터', '종목코드', '종목명', '수급상태', '수급기준일', '수급일자목록',
            '수급지연거래일', '수급출처', '외인1일', '기관1일', '외인3일', '기관3일',
            '외인5일', '기관5일', '외인순매수일수', '기관순매수일수', '수급응답최신일',
            '수급응답행수', '수급완전행수', '수급조회경로', '수급오류요약',
            '수급가격일자샘플', '수급응답일자샘플', '거래량배수', '당일거래량배수',
            '거래대금_억', '데이터상태'
        )}
        stock['가격기준일'] = row.get('기준일')
        if not aligned:
            for key in ('당일거래량배수', '거래량배수', '거래대금_억'):
                stock[key] = None
        stock.update({
            '외인강도_%': round(foreign_strength, 4) if foreign_strength is not None else None,
            '기관강도_%': round(institution_strength, 4) if institution_strength is not None else None,
            '외인점수': foreign_points,
            '기관점수': institution_points,
            '수급지속점수': persistence_points,
            '종목수급점수': stock_flow_score,
            '수급합산강도_%': round(foreign_strength + institution_strength, 4) if valid else None,
            '기준일': latest,
            '수급비교가능': valid,
            '수급지연거래일': lag if valid else None,
            '수급상태상세': (
                '외인·기관 동반매수' if valid and foreign_strength > 0 and institution_strength > 0 else
                '외국인 매수 우위' if valid and foreign_strength > 0 and institution_strength <= 0 else
                '기관 매수 우위' if valid and institution_strength > 0 and foreign_strength <= 0 else
                '외인·기관 동반매도' if valid and foreign_strength < 0 and institution_strength < 0 else
                '수급 혼조/중립' if valid else '수급 미확인'
            ),
        })
        stocks.append(stock)

    sector_rows = []
    for sector in sorted({row['섹터'] for row in stocks}):
        members = [row for row in stocks if row['섹터'] == sector]
        known = [row for row in members if row['수급비교가능']]
        rotation_row = sectors.get(sector, {})
        link = usmap.get(sector, {})
        local_complete = (
            len(known) >= max(2, math.ceil(len(members) * 0.6))
            and rotation_row.get('가격순환점수') is not None
            and pd.notna(rotation_row.get('가격순환점수'))
        )
        sector_foreign = float(np.mean([row['외인강도_%'] for row in known])) if local_complete else None
        sector_institution = float(np.mean([row['기관강도_%'] for row in known])) if local_complete else None
        breadth = (
            100.0 * sum(row['수급합산강도_%'] > 0 for row in known) / len(known)
            if local_complete and known else None
        )
        turnover_multiplier = rotation_row.get('점유율변화배수')
        sector_foreign_points = _flow_points(sector_foreign, 10)
        sector_institution_points = _flow_points(sector_institution, 10)
        turnover_points = (
            10 if turnover_multiplier >= 1.5 else 8 if turnover_multiplier >= 1.25
            else 5 if turnover_multiplier >= 1.1 else 2 if turnover_multiplier > 1 else 0
        ) if local_complete and pd.notna(turnover_multiplier) else None
        breadth_points = (
            5 if breadth >= 80 else 3 if breadth >= 60 else 1 if breadth >= 50 else 0
        ) if breadth is not None else None
        local_score = (
            sector_foreign_points + sector_institution_points + turnover_points + breadth_points
            if all(value is not None for value in (sector_foreign_points, sector_institution_points, turnover_points, breadth_points))
            else None
        )

        historical_valid = bool(link.get("시차검증통과", False))
        fresh_valid = bool(link.get("시차점수반영", False))
        leader_score = link.get("시차선행점수")
        # V8.6.2 통합 섹터연계 100점 = 미국 선행 60점(미장 마감 후 & 시차검증 통과 시) + 국내 섹터 40점
        local_score_40 = round(float(local_score) / 35.0 * 40.0, 1) if local_score is not None else None
        us_score_60 = (
            round(float(leader_score) * 0.60, 1)
            if historical_valid and fresh_valid and leader_score is not None and pd.notna(leader_score)
            else None
        )
        us_score = (
            round(float(leader_score) * 0.25, 1)
            if historical_valid and fresh_valid and leader_score is not None and pd.notna(leader_score)
            else None
        )
        reference_return = link.get("미국바스켓최근수익률_%")
        us_score_return = reference_return if fresh_valid else None
        reference_symbols = [symbol for symbol, _ in US_SECTOR_CONFIG.get(sector, {}).get("leaders", [])]
        score_symbols = reference_symbols if us_score_60 is not None else []
        us_state = link.get("미국연계상태", "미국 데이터 미확인")
        # 통합 섹터연계점수 (100점 만점): 미장 마감 후 미국60+국내40 합산, 미장 마감 전에는 None (미장마감대기)
        sector_total = round(local_score_40 + us_score_60, 1) if (local_score_40 is not None and us_score_60 is not None) else None
        sector_rows.append({
            '섹터': sector,
            '국내섹터수급점수': local_score,
            '국내섹터점수40': local_score_40,
            '미국선행연계점수60': us_score_60,
            '섹터외인점수': sector_foreign_points,
            '섹터기관점수': sector_institution_points,
            '섹터거래대금점수': turnover_points,
            '섹터매수확산점수': breadth_points,
            '섹터외인강도_%': round(sector_foreign, 3) if sector_foreign is not None else None,
            '섹터기관강도_%': round(sector_institution, 3) if sector_institution is not None else None,
            '합산순매수종목비율_%': round(breadth, 1) if breadth is not None else None,
            '거래대금점유율변화배수': turnover_multiplier,
            '순환점수': rotation_row.get('순환점수'),
            '가격순환점수': rotation_row.get('가격순환점수'),
            '순환단계': rotation_row.get('순환단계'),
            '순환매순위': rotation_row.get('순위'),
            '수급확인': f'{len(known)}/{len(members)}',
            '미국연계점수': us_score,
            '미국등락률_%': round(reference_return, 3) if reference_return is not None else None,
            '미국점수반영등락률_%': round(us_score_return, 3) if us_score_return is not None else None,
            '미국연계상태': us_state,
            '미국시장상태': link.get('미국시장상태'),
            '미국시장설명': link.get('미국시장설명'),
            '미국연계검증': bool(link.get('미국연계검증')),
            '미국신규세션점수반영': bool(link.get('미국신규세션점수반영')),
            **{key: link.get(key) for key in DELAY_FIELDS},
            '미국티커': ', '.join(score_symbols or reference_symbols),
            '미국기준시각': link.get('미국종가시각'),
            '미국선행점수': link.get('미국선행점수'),
            '미국바스켓최근수익률_%': link.get('미국바스켓최근수익률_%'),
            '미국바스켓상대강도_%p': link.get('미국바스켓상대강도_%p'),
            '미국바스켓상승비율_%': link.get('미국바스켓상승비율_%'),
            '미국바스켓표본': link.get('미국바스켓표본'),
            '미국강세신호표본': link.get('미국강세신호표본'),
            '미국검증강세신호표본': link.get('미국검증강세신호표본'),
            '미국검증후속강세율_%': link.get('미국검증후속강세율_%'),
            '미국검증기본강세율_%': link.get('미국검증기본강세율_%'),
            '미국검증강세개선_pp': link.get('미국검증강세개선_pp'),
            '국내섹터최신성지연거래일': link.get('국내섹터최신성지연거래일'),
            '국내섹터최신성확인': link.get('국내섹터최신성확인', False),
            '섹터가격순환점수': rotation_row.get('가격순환점수'),
            '섹터순환점수출처': (
                '수급 포함 순환점수' if rotation_row.get('순환점수') is not None
                else ('가격 순환 지표 대체 (섹터 수급 미확인)' if rotation_row.get('가격순환점수') is not None else '미확인')
            ),
            '최근한국후속반응': link.get('최근한국후속반응'),
            '최근매칭한국유니버스대비_%p': link.get('최근매칭한국유니버스대비_%p'),
            '국내유니버스벤치마크사용종목수': link.get('국내유니버스벤치마크사용종목수'),
            '연계순위': link.get('연계순위'),
            '연계강도점수': link.get('연계강도점수'),
            '연계등급': link.get('연계등급', '⚪ 데이터 부족'),
            '미국선행검증사유': link.get('미국선행검증사유'),
            '섹터연계점수': sector_total,
            '섹터연계점수구분': (
                '시차 기준 충족' if sector_total is not None and fresh_valid
                else '잠정' if sector_total is not None else '미산정'
            ),
        })

    _rank_supply(sector_rows, '섹터연계점수', '섹터연계순위')
    _rank_supply(sector_rows, '국내섹터수급점수', '국내섹터수급순위')
    sector_map = {row['섹터']: row for row in sector_rows}

    for row in stocks:
        sector_row = sector_map[row['섹터']]
        stock_score = row['종목수급점수']
        domestic_score = sector_row['국내섹터수급점수']
        us_score = sector_row['미국연계점수']
        row.update({key: sector_row.get(key) for key in (
            '국내섹터수급점수', '국내섹터점수40', '미국선행연계점수60', '섹터연계점수', '미국연계점수', '미국연계상태', '미국등락률_%', '섹터순환점수출처', '섹터가격순환점수',
            '미국점수반영등락률_%', '미국티커', '미국기준시각', '미국시장상태', '미국시장설명', '미국연계검증',
            '미국신규세션점수반영', '미국선행점수', '미국바스켓최근수익률_%', '미국바스켓상대강도_%p',
            '미국바스켓상승비율_%', '미국바스켓표본', '미국강세신호표본', '미국검증강세신호표본',
            '미국검증후속강세율_%', '미국검증기본강세율_%', '미국검증강세개선_pp', '국내섹터최신성지연거래일',
            '국내섹터최신성확인', '최근한국후속반응', '최근매칭한국유니버스대비_%p',
            '국내유니버스벤치마크사용종목수', '연계순위', '연계강도점수', '연계등급',
            '미국선행검증사유', '순환매순위', '순환단계', '섹터연계순위', *DELAY_FIELDS
        )})
        row['국내수급점수'] = stock_score + domestic_score if stock_score is not None and domestic_score is not None else None
        row['수급연계점수'] = stock_score + domestic_score + us_score if all(
            value is not None for value in (stock_score, domestic_score, us_score)
        ) else None
        available = [(stock_score, 40, '종목 수급'), (domestic_score, 35, '국내 섹터'), (us_score, 25, '검증된 미국 시차 신호')]
        available = [item for item in available if item[0] is not None and pd.notna(item[0])]
        if stock_score is not None and available:
            points = sum(item[0] for item in available)
            maximum = sum(item[1] for item in available)
            row['수급평가점수'] = round(points / maximum * 100.0, 2)
            row['수급평가범위'] = ' + '.join(item[2] for item in available)
            row['수급평가커버리지'] = f'{maximum}/100'
        else:
            row['수급평가점수'] = None
            row['수급평가범위'] = '종목 수급 미확인'
            row['수급평가커버리지'] = '0/100'
        row['수급연계구분'] = (
            '시차 기준 충족' if sector_row['시차점수반영'] else '잠정'
        ) if row['수급연계점수'] is not None else '미산정'

    for rows_to_rank, field, rank in (
        (stocks, '수급연계점수', '수급연계순위'),
        (sector_rows, '섹터연계점수', '섹터연계순위'),
    ):
        group_key = '수급연계구분' if rows_to_rank is stocks else '섹터연계점수구분'
        for group in ('시차 기준 충족', '잠정', '미산정'):
            _rank_supply([row for row in rows_to_rank if row[group_key] == group], field, rank)

    for row in stocks:
        row['섹터연계순위'] = sector_map[row['섹터']]['섹터연계순위']
    for field, rank in (
        ('외인강도_%', '외인순위'), ('기관강도_%', '기관순위'),
        ('당일거래량배수', '거래량순위'), ('국내수급점수', '국내수급순위')
    ):
        if field == '당일거래량배수':
            _rank_supply([row for row in stocks if row['종목코드'] in cohort], field, rank)
        else:
            _rank_supply(stocks, field, rank)
    return stocks, sector_rows



def attach_individual_rs(kr_rows, charts_map):
    """개별 종목 상대강도(Comparative RS 20일·5일 vs 추적 유니버스 동일가중 평균) 및 5점 배점 산출."""
    ret20_map = {}
    ret5_map = {}
    for row in kr_rows:
        code = str(row.get("종목코드", ""))
        r20 = row.get("20일등락_%")
        r5 = row.get("5일등락_%")
        if r20 is not None and pd.notna(r20) and np.isfinite(float(r20)):
            ret20_map[code] = float(r20)
        if r5 is not None and pd.notna(r5) and np.isfinite(float(r5)):
            ret5_map[code] = float(r5)

    univ_mean_20 = float(np.mean(list(ret20_map.values()))) if len(ret20_map) >= 5 else None
    univ_mean_5 = float(np.mean(list(ret5_map.values()))) if len(ret5_map) >= 5 else None

    for row in kr_rows:
        code = str(row.get("종목코드", ""))
        if univ_mean_20 is not None and code in ret20_map:
            rs20 = round(ret20_map[code] - univ_mean_20, 2)
            rs5 = round(ret5_map[code] - univ_mean_5, 2) if (univ_mean_5 is not None and code in ret5_map) else None
            if rs20 >= 5.0:
                rs_pts, rs_grade = 5.0, "🔥 시장주도"
            elif rs20 >= 2.0:
                rs_pts, rs_grade = 4.0, "🟢 강세우위"
            elif rs20 > 0.0:
                rs_pts, rs_grade = 2.5, "🟢 소폭우위"
            elif rs20 >= -2.0:
                rs_pts, rs_grade = 1.0, "⚪ 중립"
            else:
                rs_pts, rs_grade = 0.0, "🔻 시장열위"
            row["종목RS20_%p"] = rs20
            row["종목RS5_%p"] = rs5
            row["종목RS등급"] = rs_grade
            row["개별RS점수5"] = rs_pts
        else:
            row["종목RS20_%p"] = None
            row["종목RS5_%p"] = None
            row["종목RS등급"] = "미확인"
            row["개별RS점수5"] = None
    return {
        "유니버스20일평균_%": round(univ_mean_20, 2) if univ_mean_20 is not None else None,
        "유니버스5일평균_%": round(univ_mean_5, 2) if univ_mean_5 is not None else None,
        "표본종목수": len(ret20_map),
    }


def attach_supply_to_targets(kr_rows, supply_stocks):
    """V8.6.2 단일 100점 통합:
    기술·자금(60) + 개별RS(5) + 개별수급(15) + 미국·국내 섹터 통합연계(20: 미국12[시차검증후]+국내8) + 과열감점(0~-15).
    미장 마감 전(또는 미검증 섹터)에는 미국 12점을 0점으로 채우지 않고 분모에서 제외해 공정 환산.
    """
    supply_map = {str(row["종목코드"]): row for row in supply_stocks}
    copy_fields = (
        "수급연계점수", "수급연계순위", "수급연계구분", "국내수급점수", "수급평가점수",
        "수급평가범위", "수급평가커버리지", "종목수급점수", "외인점수", "기관점수",
        "수급지속점수", "외인강도_%", "기관강도_%", "수급합산강도_%", "수급비교가능",
        "외인1일", "기관1일", "외인3일", "기관3일", "외인5일", "기관5일",
        "외인순매수일수", "기관순매수일수", "수급기준일", "수급일자목록", "수급지연거래일", "수급출처",
        "수급상태상세", "수급상태", "수급응답최신일", "수급응답행수", "수급완전행수",
        "수급조회경로", "수급오류요약", "수급가격일자샘플", "수급응답일자샘플",
        "국내섹터수급점수", "국내섹터점수40", "미국선행연계점수60", "섹터연계점수", "섹터연계순위",
        "미국연계점수", "미국연계상태", "미국등락률_%",
        "미국점수반영등락률_%", "미국티커", "미국기준시각", "미국연계검증",
        "미국신규세션점수반영", "미국선행점수", "미국바스켓최근수익률_%",
        "미국바스켓상대강도_%p", "미국바스켓상승비율_%", "미국바스켓표본",
        "미국강세신호표본", "미국검증강세신호표본", "미국검증후속강세율_%",
        "미국검증기본강세율_%", "미국검증강세개선_pp", "국내섹터최신성지연거래일",
        "국내섹터최신성확인", "최근한국후속반응", "최근매칭한국유니버스대비_%p",
        "국내유니버스벤치마크사용종목수", "연계순위", "연계강도점수", "연계등급", "미국선행검증사유", *DELAY_FIELDS,
    )

    def finite(value):
        try:
            return value is not None and pd.notna(value) and np.isfinite(float(value))
        except (TypeError, ValueError):
            return False

    for row in kr_rows:
        supply = supply_map.get(str(row["종목코드"]), {})
        for key in copy_fields:
            row[key] = supply.get(key, row.get(key))

        technical = row.get("기술점수60")
        if not finite(technical):
            row.update({
                "수급점수15": None, "섹터점수20": None, "섹터점수10": None,
                "섹터점수확인배점": 0, "과열감점": row.get("과열감점", 0),
                "점수커버리지_점": 0, "점수커버리지_%": 0.0,
                "점수기준범위": "산정 불가", "점수확인범위": "기술 데이터 미확인",
                "타깃수급반영범위": "기술 데이터 미확인", "타깃종합점수": None, "패턴점수": None,
            })
            continue

        penalty = int(row.get("과열감점") or 0)
        rs_5 = float(row["개별RS점수5"]) if finite(row.get("개별RS점수5")) else None

        stock_flow_valid = bool(supply.get("수급비교가능") is True and finite(supply.get("종목수급점수")))
        stock_flow_40 = supply.get("종목수급점수") if stock_flow_valid else None
        stock_score_15 = round(float(stock_flow_40) / 40.0 * 15.0, 1) if stock_flow_valid else None

        # ⑦ 미국·국내 섹터 통합 연계 (총 20점 = 미국 선행 12점[시차검증후] + 국내 섹터 8점)
        domestic_sector_35 = supply.get("국내섹터수급점수")
        rotation_val = row.get("섹터순환점수")
        rotation_src = str(row.get("섹터순환점수출처") or "")
        if finite(domestic_sector_35):
            sector_domestic_score = float(domestic_sector_35) / 35.0 * 8.0
            sector_source = "국내 섹터 수급"
        elif finite(rotation_val):
            rot_denom = 80.0 if "가격 순환 지표" in rotation_src else 100.0
            sector_domestic_score = min(8.0, float(rotation_val) / rot_denom * 8.0)
            sector_source = "가격 순환 지표 대체(80점 환산)" if rot_denom == 80.0 else "섹터 순환 점수"
        else:
            sector_domestic_score = None
            sector_source = "국내 섹터 미확인"

        us_60 = supply.get("미국선행연계점수60")
        us_fresh_valid = bool(supply.get("시차점수반영") is True and finite(us_60)
                              and row.get("기준일") is not None
                              and str(row.get("기준일")) == str(supply.get("시차직전국내기준일")))
        sector_us_score = float(us_60) / 60.0 * 12.0 if us_fresh_valid else None

        sector_parts = [value for value in (sector_domestic_score, sector_us_score) if value is not None]
        sector_score_20 = round(sum(sector_parts), 1) if sector_parts else None
        sector_available = (8.0 if sector_domestic_score is not None else 0.0) + (12.0 if sector_us_score is not None else 0.0)

        coverage_points = 60.0 + (5.0 if rs_5 is not None else 0.0) + (15.0 if stock_score_15 is not None else 0.0) + sector_available
        raw_points = float(technical) + (rs_5 or 0.0) + (stock_score_15 or 0.0) + (sector_score_20 or 0.0)
        final_score = round(float(np.clip(raw_points / coverage_points * 100.0 + penalty, 0.0, 100.0)), 1)

        coverage_parts = ["기술·자금 60/60"]
        coverage_parts.append("개별RS 5/5" if rs_5 is not None else "개별RS 미확인")
        coverage_parts.append("개별수급 15/15" if stock_score_15 is not None else "개별수급 미확인")
        coverage_parts.append(f"{sector_source} 8/8" if sector_domestic_score is not None else "국내 섹터 미확인")
        if sector_us_score is not None:
            coverage_parts.append("미국 선행연계 12/12 (시차 신호 반영)")
        else:
            coverage_parts.append("미국 선행 12점 (유효 시차 내 반영)")
        coverage_text = " · ".join(coverage_parts)
        scope_text = f"{int(coverage_points)}/100점 확인 기준으로 100점 환산"
        sector_text = (
            f"미국 {sector_us_score:.1f}/12 (시차 신호 반영)" if sector_us_score is not None else "미국 시차 신호 비활성·미검증(12점 제외)"
        ) + " + " + (
            f"{sector_source} {sector_domestic_score:.1f}/8" if sector_domestic_score is not None else "국내 섹터 미확인"
        )

        row.update({
            "수급점수15": stock_score_15,
            "섹터점수20": sector_score_20,
            "섹터점수10": sector_score_20,
            "국내섹터배점8": round(sector_domestic_score, 1) if sector_domestic_score is not None else None,
            "미국섹터배점12": round(sector_us_score, 1) if sector_us_score is not None else None,
            "섹터점수확인배점": int(sector_available),
            "섹터점수출처": sector_source,
            "점수커버리지_점": int(coverage_points),
            "점수커버리지_%": round(coverage_points, 1),
            "점수기준범위": scope_text,
            "점수확인범위": coverage_text,
            "타깃수급반영범위": scope_text,
            "타깃종합점수": final_score,
            "패턴점수": final_score,
            "점수산출식": f"({technical:.1f}+{rs_5 if rs_5 is not None else 0:.1f}+{stock_score_15 if stock_score_15 is not None else 0:.1f}+{sector_score_20 if sector_score_20 is not None else 0:.1f})/{coverage_points:.0f}×100{penalty:+d}",
            "타깃점수상태": "전 항목 확인 (시차 신호 반영)" if coverage_points >= 99.9 else f"부분 환산 · 확인 {int(coverage_points)}/100점 (시차 신호 미반영)",
            "개별수급점수상태": "검증 완료" if stock_score_15 is not None else "미확인·환산 제외",
            "미국신규세션점수상태": "검증된 시차 신호 12점 배점 적용" if sector_us_score is not None else "시차 신호 비활성 또는 미검증",
        })

        details = row.get("점수상세")
        if isinstance(details, list):
            for detail in details:
                title = str(detail.get("항목", ""))
                if title.startswith("⑤"):
                    rs20 = row.get("종목RS20_%p")
                    rs5 = row.get("종목RS5_%p")
                    detail["현재 수치"] = (
                        f"20일 RS {rs20:+.2f}%p / 5일 RS {f'{rs5:+.2f}%p' if rs5 is not None else '-'} ({row.get('종목RS등급', '-')})"
                        if rs20 is not None else "미확인"
                    )
                    detail["획득"] = f"+{rs_5:.1f}" if rs_5 is not None else "미확인 (환산 제외)"
                    detail["확인배점"] = 5 if rs_5 is not None else 0
                elif title.startswith("⑥"):
                    detail["현재 수치"] = supply.get("수급상태상세", row.get("수급상태", "수급 미확인"))
                    detail["획득"] = f"+{stock_score_15:.1f}" if stock_score_15 is not None else "미확인 (환산 제외)"
                    detail["확인배점"] = 15 if stock_score_15 is not None else 0
                elif title.startswith("⑦"):
                    detail["현재 수치"] = sector_text
                    detail["획득"] = f"+{sector_score_20:.1f}" if sector_score_20 is not None else "미확인 (환산 제외)"
                    detail["확인배점"] = int(sector_available)
                elif title.startswith("⑧"):
                    detail["획득"] = f"{penalty}" if penalty < 0 else "0"
                    detail["확인배점"] = "감점 항목"
    return kr_rows


def apply_integrated_ranking(rows, links, event_scores, market_risk=False, market_known=True):
    """Apply a small news adjustment to the single 100-point score; enforce RS, supply & risk gates."""
    link_map = {row["섹터"]: row for row in links}
    technical_candidates = ("🔥 발사 대기(선취매 명당)", "📈 밴드 워킹(추세 지속)")

    def finite(value):
        try:
            return value is not None and pd.notna(value) and np.isfinite(float(value))
        except (TypeError, ValueError):
            return False

    for row in rows:
        sector = row["섹터"]
        base = row.get("타깃종합점수")
        news = event_scores.get(sector, 0)
        if finite(row.get("5일등락_%")) and float(row["5일등락_%"]) > 12:
            news = min(0, news)
        if not finite(base):
            final_score = None
        else:
            final_score = round(float(np.clip(float(base) + float(news), 0.0, 100.0)), 1)

        stock_flow_valid = bool(row.get("수급비교가능") is True and finite(row.get("종목수급점수")))
        net_flow = row.get("수급합산강도_%")
        flow_positive = bool(stock_flow_valid and finite(net_flow) and float(net_flow) > 0)
        supply_score = row.get("수급평가점수")
        risk_too_wide = bool(row.get("손절폭경고"))
        reward_too_low = row.get("리스크상태") == "보상 여력 부족"
        rs_ok = (not finite(row.get("종목RS20_%p"))) or (float(row["종목RS20_%p"]) >= 0.0)

        row.update({
            "미국가감점": link_map.get(sector, {}).get("미국가감점", 0.0),
            "미국가감점별도반영": False,
            "뉴스정책가감점": news,
            "통합점수": final_score,
            "패턴점수": final_score,
            "시장위험상태": "시장 위험/신규 진입 보류 후보" if market_risk else ("시장 위험 경보 없음" if market_known else "시장 위험 미확인"),
            "개별진입위험": "손절폭 과다" if risk_too_wide else ("보상 여력 부족" if reward_too_low else str(row.get("리스크상태") or "미확인")),
            "위험주의": " · ".join(["시장 위험" if market_risk else ("시장 위험 미확인" if not market_known else "시장 경보 없음"), "손절폭 과다" if risk_too_wide else ("보상 여력 부족" if reward_too_low else str(row.get("리스크상태") or "개별 위험 미확인"))]),
        })

        current_status = row.get("상태분류", "")
        if current_status == "👀 관심 관찰(에너지 축적)" and row.get("가격패턴충족") is True and final_score is not None and final_score >= 68:
            if stock_flow_valid:
                current_status = "📈 밴드 워킹(추세 지속)" if row.get("밴드워킹") else "🔥 발사 대기(선취매 명당)"
            else:
                current_status = "⚠️ 수급 확인 대기"
            row["상태분류"] = current_status

        if current_status in technical_candidates:
            if risk_too_wide:
                row["최종우선순위"] = "⚠️ 손절폭 과다·진입 보류"
            elif reward_too_low:
                row["최종우선순위"] = "⚠️ 보상 여력 부족·진입 보류"
            elif not stock_flow_valid:
                row["최종우선순위"] = "⚠️ 수급 확인 대기"
            elif not flow_positive:
                row["최종우선순위"] = "⚠️ 수급 우위 미확인"
            else:
                row["최종우선순위"] = current_status
        else:
            row["최종우선순위"] = current_status

        if (
            current_status == "🔥 발사 대기(선취매 명당)"
            and row.get("최종우선순위") == current_status
            and row.get("거래량확인") is True
            and final_score is not None and final_score >= 70
            and flow_positive and finite(supply_score) and float(supply_score) >= 50
            and finite(row.get("섹터순환점수")) and float(row["섹터순환점수"]) >= 55
            and rs_ok and news >= 0 and not market_risk and market_known
        ):
            row["최종우선순위"] = "👑 최우선 타깃"

        if market_risk and row.get("최종우선순위") in technical_candidates + ("👑 최우선 타깃",):
            row["최종우선순위"] = "⚠️ 시장 위험 확인 대기"
        row["_rank"] = PRIORITY_RANK.get(row.get("최종우선순위"), 6 if market_risk else 9)
    return rows



def build_integrated_data_quality(
    universe, kr_rows, charts_map, us_quotes, histories,
    us_sector_leaders, us_links, supply_stocks, supply_sectors,
    sector_ranking, us_news=None, kr_news=None, policy_news=None,
    news_diagnostics=None, asof=None,
):
    """Build a read-only, end-to-end data-quality report for the current scan.

    This report does not alter ranking or score values. It distinguishes
    structural failures from expected market-data gaps/latency.
    """
    now = pd.Timestamp(asof or datetime.now(KST))
    if now.tzinfo is None:
        now = now.tz_localize(KST)
    else:
        now = now.tz_convert(KST)

    checks = []
    issues = []

    def finite(value):
        try:
            return value is not None and pd.notna(value) and np.isfinite(float(value))
        except (TypeError, ValueError, OverflowError):
            return False

    def add(category, item, actual, expected, status, detail, action="", missing_reason=""):
        row = {
            "영역": str(category), "검사항목": str(item),
            "현재값": str(actual), "기준": str(expected),
            "판정": status, "상세": str(detail), "미산정 사유": str(missing_reason or "해당 없음"),
            "권장조치": str(action),
        }
        checks.append(row)
        if status in ("FAIL", "WARN"):
            issues.append(row.copy())

    # 1) Universe and mapping integrity.
    universe = list(universe or [])
    codes = [str(item[1]).zfill(6) for item in universe if len(item) >= 4]
    sectors = {str(item[0]) for item in universe if len(item) >= 4}
    duplicate_codes = sorted({code for code in codes if codes.count(code) > 1})
    expected_sectors = set(US_SECTOR_CONFIG)
    missing_sectors = sorted(expected_sectors - sectors)
    extra_sectors = sorted(sectors - expected_sectors)
    add("유니버스·매핑", "국내 종목코드 중복", len(duplicate_codes), 0,
        "FAIL" if duplicate_codes else "PASS",
        ", ".join(duplicate_codes[:10]) if duplicate_codes else "중복 종목코드 없음",
        "중복 코드를 제거하고 종목별 섹터를 하나로 확정")
    add("유니버스·매핑", "기본 19개 섹터 매핑", f"{len(expected_sectors - set(missing_sectors))}/{len(expected_sectors)}",
        f"{len(expected_sectors)}/{len(expected_sectors)}",
        "FAIL" if missing_sectors else "PASS",
        f"누락: {', '.join(missing_sectors) if missing_sectors else '없음'}; 사용자 추가 섹터: {', '.join(extra_sectors) if extra_sectors else '없음'}",
        "기본 섹터 누락 시 유니버스 CSV의 섹터명을 확인")
    add("유니버스·매핑", "미국 선행 섹터 설정", len(US_SECTOR_CONFIG), 19,
        "PASS" if len(US_SECTOR_CONFIG) == 19 else "FAIL",
        f"설정된 섹터: {len(US_SECTOR_CONFIG)}개",
        "US_SECTOR_CONFIG의 섹터 정의를 확인")
    add("유니버스·매핑", "미국 감시 티커 중복", len(set(x[1] for x in US_WATCHLIST)), len(US_WATCHLIST),
        "PASS" if len(set(x[1] for x in US_WATCHLIST)) == len(US_WATCHLIST) else "FAIL",
        "티커 중복 없음" if len(set(x[1] for x in US_WATCHLIST)) == len(US_WATCHLIST) else "중복 티커가 존재함",
        "US_WATCHLIST에서 중복 티커 제거")

    # 2) Korean price and chart coverage.
    kr_rows = list(kr_rows or [])
    charts_map = charts_map or {}
    kr_total = len(universe)
    kr_price_ok = [r for r in kr_rows if finite(r.get("기술점수60")) and finite(r.get("현재가"))]
    chart_ok = []
    chart_missing = []
    chart_bad = []
    latest_kr_dates = []
    for row in kr_rows:
        code = str(row.get("종목코드", ""))
        bars = charts_map.get(code, []) or []
        if not bars:
            chart_missing.append(code)
            continue
        try:
            frame = pd.DataFrame(bars)
            if not {"date", "close", "volume"}.issubset(frame.columns):
                chart_bad.append(code)
                continue
            frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
            frame["volume"] = pd.to_numeric(frame["volume"], errors="coerce")
            dates = pd.to_datetime(frame["date"], errors="coerce")
            if frame.empty or dates.isna().any() or frame["close"].isna().any() or (frame["close"] <= 0).any() or frame["volume"].isna().any() or (frame["volume"] < 0).any():
                chart_bad.append(code)
                continue
            if dates.duplicated().any() or not dates.is_monotonic_increasing:
                chart_bad.append(code)
                continue
            if len(frame) < 30:
                chart_bad.append(code)
                continue
            latest_date = dates.iloc[-1].strftime("%Y-%m-%d")
            latest_kr_dates.append(latest_date)
            if str(row.get("기준일", "")) and str(row.get("기준일")) != latest_date:
                chart_bad.append(code)
                continue
            chart_ok.append(code)
        except Exception:
            chart_bad.append(code)

    add("국내 가격·차트", "기술점수 산출 종목", len(kr_price_ok), kr_total,
        "PASS" if kr_total and len(kr_price_ok) == kr_total else "WARN",
        f"전체 {kr_total}종목 중 {len(kr_price_ok)}종목의 기술점수와 현재가 확인",
        "가격 API 실패 종목은 네이버·Yahoo 대체 경로와 종목코드를 확인")
    add("국내 가격·차트", "차트 데이터 유효성", len(chart_ok), len(kr_rows),
        "PASS" if kr_rows and len(chart_ok) == len(kr_rows) else "WARN",
        f"차트 없음 {len(chart_missing)}종목 · 형식/날짜/가격 오류 {len(chart_bad)}종목",
        "차트 날짜·종가·거래량과 종목 기준일을 대조")
    for code in chart_missing:
        add("국내 가격·차트", f"차트 누락 {code}", "미수집", "30개 이상 유효 일봉", "WARN",
            "해당 종목의 차트 데이터가 비어 있음", "네이버 OHLCV 및 Yahoo 대체 경로 응답 확인")
    for code in chart_bad:
        add("국내 가격·차트", f"차트 형식/기준일 오류 {code}", "검증 실패", "날짜·종가·거래량 정상 및 기준일 일치", "WARN",
            "중복 날짜, 비정상 값, 짧은 이력 또는 종목 기준일과 차트 마지막 날짜 불일치", "원천 일봉을 다시 수집하고 기준일 정렬 확인")
    unique_kr_dates = sorted(set(latest_kr_dates))
    add("국내 가격·차트", "국내 가격 기준일 일치", len(unique_kr_dates), 1,
        "PASS" if len(unique_kr_dates) == 1 else ("WARN" if unique_kr_dates else "FAIL"),
        f"확인된 최신 기준일: {', '.join(unique_kr_dates[-5:]) if unique_kr_dates else '없음'}",
        "동일 거래일 기준의 종목만 섹터 순환·수급 비교에 사용")
    latest_kr = max((pd.Timestamp(x) for x in latest_kr_dates), default=None)
    kr_age = (now.normalize().tz_localize(None) - latest_kr).days if latest_kr is not None else None
    add("국내 가격·차트", "국내 가격 최신성", kr_age if kr_age is not None else "미확인", "7 calendar days 이하",
        "PASS" if kr_age is not None and 0 <= kr_age <= 7 else "WARN",
        f"최근 확정 일봉 {latest_kr.date() if latest_kr is not None else '없음'}",
        "휴장일을 감안해도 7일 초과면 원천 데이터 지연을 확인")

    # 3) US quotes and historical price coverage.
    us_quotes = list(us_quotes or [])
    quote_map = {str(row.get("티커")): row for row in us_quotes}
    expected_quote_symbols = {str(row[1]) for row in US_WATCHLIST}
    quote_ok = {sym for sym in expected_quote_symbols if quote_map.get(sym, {}).get("상태") == "OK"
                and finite(quote_map.get(sym, {}).get("현재가")) and float(quote_map.get(sym, {}).get("현재가")) > 0}
    quote_missing = sorted(expected_quote_symbols - quote_ok)
    add("미국 가격 데이터", "미국 감시 티커 현재가", f"{len(quote_ok)}/{len(expected_quote_symbols)}",
        f"{len(expected_quote_symbols)}/{len(expected_quote_symbols)}",
        "PASS" if len(quote_ok) == len(expected_quote_symbols) else "WARN",
        f"미확인 티커: {', '.join(quote_missing[:15]) if quote_missing else '없음'}",
        "티커별 상태·시세시각을 확인하고 실패 티커만 재조회")
    for symbol in quote_missing:
        quote_row = quote_map.get(symbol, {})
        add("미국 가격 데이터", f"현재가 누락 {symbol}", quote_row.get("상태", "응답 없음"), "상태 OK 및 양수 현재가", "WARN",
            f"티커 {symbol}의 현재가가 유효하지 않음", "해당 티커의 Yahoo 응답 상태·정규장 시각 확인")
    histories = histories or {}
    expected_history_symbols = {str(row[1]) for row in US_WATCHLIST if row[0] != "매크로"} | {"SPY"}
    history_ok = {}
    history_short = []
    history_stale = []
    for symbol in sorted(expected_history_symbols):
        series = histories.get(symbol)
        if series is None or len(series) < 6:
            history_short.append(symbol)
            continue
        try:
            idx = pd.DatetimeIndex(pd.to_datetime(series.index, errors="coerce", utc=True))
            valid = idx[~idx.isna()]
            if len(valid) < 6:
                history_short.append(symbol)
                continue
            latest_stamp = valid.max()
            age = now.tz_convert("UTC") - latest_stamp
            if age < pd.Timedelta(minutes=-5):
                history_stale.append(f"{symbol}(미래시각)")
                continue
            if age > pd.Timedelta(days=4):
                history_stale.append(f"{symbol}({age.days}일)")
                continue
            history_ok[symbol] = latest_stamp
        except Exception:
            history_short.append(symbol)
    add("미국 가격 데이터", "미국 종목·ETF 이력", f"{len(history_ok)}/{len(expected_history_symbols)}",
        f"{len(expected_history_symbols)}/{len(expected_history_symbols)}",
        "PASS" if len(history_ok) == len(expected_history_symbols) else "WARN",
        f"이력 부족 {len(history_short)}개 · 최신성 초과 {len(history_stale)}개",
        "이력 부족·지연 티커를 별도로 재수집하고 점수는 확인된 티커만 사용")
    for symbol in history_short:
        add("미국 가격 데이터", f"이력 부족 {symbol}", len(histories.get(symbol, [])) if histories.get(symbol) is not None else 0,
            "최소 6개 일간 수익률", "WARN", f"{symbol}의 1·3·5일 수익률 산출용 이력이 부족함",
            "티커·거래정지·상장일·Yahoo chart 응답 확인")
    for item in history_stale:
        add("미국 가격 데이터", f"이력 최신성 초과 {item}", "최신성 기준 초과", "최근 4일 이내 확정 종가", "WARN",
            "주말·공휴일·조기폐장 캘린더와 실제 최신 종가를 대조해야 함",
            "시장 휴장 여부를 확인하고 휴장이 아닌 경우 이력 재수집")
    if history_stale:
        add("미국 가격 데이터", "미국 이력 최신성 초과", len(history_stale), 0, "WARN",
            ", ".join(history_stale[:15]), "주말·공휴일·조기폐장 여부와 마지막 정규장 종가를 대조")

    expected_close=expected_us_close(now)
    exact_ok=[k for k,v in history_ok.items() if v==expected_close]
    delayed=sorted(expected_history_symbols-set(exact_ok))
    add('미국 가격 데이터','최신 NYSE 확정 거래일 일치',f'{len(exact_ok)}/{len(expected_history_symbols)}',f'{len(expected_history_symbols)}/{len(expected_history_symbols)}',
        'PASS' if not delayed else 'WARN',f'기대 {fmt(expected_close)} · 지연/누락 {", ".join(delayed)}','미국 티커별 최신성 CSV 확인; 과거 종가는 참고 전용')

    # 4) US sector leader board and US->KR historical link validation.
    leaders = list(us_sector_leaders or [])
    leader_map = {str(row.get("섹터")): row for row in leaders}
    leader_sectors = set(leader_map)
    missing_leader_sectors = sorted(expected_sectors - leader_sectors)
    score_ready = sum(finite(row.get("미국선행점수")) for row in leaders)
    leader_data_ready = sum(int(row.get("미국대표기업확인수") or 0) >= 2 and bool(row.get("SPY데이터확인")) for row in leaders)
    add("미국 섹터 선행", "19개 섹터 보드 생성", f"{len(leader_sectors & expected_sectors)}/19", "19/19",
        "PASS" if not missing_leader_sectors and len(leader_sectors) == 19 else ("WARN" if leader_sectors else "FAIL"),
        f"누락 섹터: {', '.join(missing_leader_sectors) if missing_leader_sectors else '없음'}",
        "US_SECTOR_CONFIG와 미국 선행 보드 생성 결과의 섹터 키를 대조")
    add("미국 섹터 선행", "미국 선행점수 산출", f"{score_ready}/{len(leaders)}", f"{len(leaders)}/{len(leaders)}",
        "PASS" if leaders and score_ready == len(leaders) else "WARN",
        f"미국 대표기업·SPY 데이터 요건 충족 {leader_data_ready}/{len(leaders)}개 섹터",
        "섹터별 대표기업 데이터 커버리지와 SPY 이력을 확인")
    for sector in sorted(expected_sectors):
        leader = leader_map.get(sector, {})
        available_n = int(leader.get("미국대표기업확인수") or 0)
        required_n = int(leader.get("미국대표기업필요수") or len(US_SECTOR_CONFIG[sector].get("leaders", [])))
        leader_status = "PASS" if finite(leader.get("미국선행점수")) else "WARN"
        add("미국 섹터 선행", f"대표기업 데이터 {sector}", f"{available_n}/{required_n}",
            "최소 2개 기업 + SPY 1·3·5일 이력", leader_status,
            leader.get("미국선행점수산정사유", "섹터 데이터 없음"),
            "해당 섹터 미국 대표기업의 상장상태·티커·가격 이력 확인")
    links = list(us_links or [])
    link_map = {str(row.get("섹터")): row for row in links}
    link_sectors = set(link_map)
    validated_sectors = sum(
        bool(link.get("미국연계검증")) for link in links
    )
    fresh_sectors = sum(
        bool(link.get("미국신규세션점수반영")) for link in links
    )
    domestic_mapped = sum(
        int(link.get("국내섹터구성종목수") or 0) > 0 for link in links
        if str(link.get("섹터")) in expected_sectors
    )
    paired_sectors = sum(
        int(link.get("미국바스켓표본") or 0) > 0 for link in links
        if str(link.get("섹터")) in expected_sectors
    )
    add("미국→한국 시차", "19개 섹터 연계 진단 행 생성", f"{len(link_sectors & expected_sectors)}/19", "19/19",
        "PASS" if expected_sectors.issubset(link_sectors) else "WARN",
        f"섹터별 진단 행 {len(link_sectors & expected_sectors)}/19 · 국내 종목 매핑 {domestic_mapped}/19 · 실제 매칭 표본 생성 {paired_sectors}/19",
        "국내 종목이 없는 섹터는 빈 행으로 명시하고, 매칭 표본이 생성된 섹터만 별도 집계")
    add("미국→한국 시차", "미국 강세 후 한국 후속 강세 검증", validated_sectors, f"최대 {len(expected_sectors)}",
        "PASS" if validated_sectors > 0 else "WARN",
        "개별 미국 종목의 상관 통과 개수가 아니라 미국 섹터 바스켓 강세일의 한국 후속 강세율과 기본 상승률을 비교",
        "표본·검증구간 신호 수·후속 강세 개선폭을 확인하고 검증 기준은 임의 완화하지 않음")

    for sector in sorted(expected_sectors):
        link = link_map.get(sector, {})
        passed = bool(link.get("미국연계검증"))
        actual = (
            f"매칭 n={link.get('미국바스켓표본', 0)} "
            f"(학습 {link.get('미국바스켓학습표본', 0)} / 검증 {link.get('미국바스켓검증표본', 0)}) · "
            f"US강세 신호={link.get('미국강세신호표본', 0)} "
            f"(학습 {link.get('미국학습강세신호표본', 0)} / 검증 {link.get('미국검증강세신호표본', 0)}) · "
            f"학습 후속={link.get('미국학습후속강세율_%')}% · "
            f"학습 기본={link.get('미국학습기본강세율_%')}% · "
            f"학습 개선(비신호 대비)={link.get('미국학습강세개선_pp')}%p · "
            f"학습 비신호 후속={link.get('미국학습비신호후속강세율_%')}% · "
            f"검증 후속={link.get('미국검증후속강세율_%')}% · "
            f"검증 전체기준={link.get('미국검증기본강세율_%')}% · "
            f"검증 비신호={link.get('미국검증비신호후속강세율_%')}% · "
            f"검증 개선(비신호 대비)={link.get('미국검증강세개선_pp')}%p · "
            f"검증 평균 KR수익률 개선={link.get('미국검증평균한국수익률개선_pp')}%p · "
            f"검증 평균 KR초과수익 개선={link.get('미국검증평균한국초과수익개선_pp')}%p · "
            f"KR 최신성 지연={link.get('국내섹터최신성지연거래일', '미확인')}거래일 · "
            f"KR 추적 유니버스 기준선={link.get('국내유니버스벤치마크사용종목수', 0)}종목"
        )
        reason = link.get("미국선행검증사유") or link.get("미국연계상태", "연계 데이터 없음")
        latest_detail = (
            f"최근 매칭일={link.get('최근한국후속기준일', '미확인')} · "
            f"US={link.get('최근매칭미국수익률_%')}% · "
            f"KR={link.get('최근매칭한국수익률_%')}% · "
            f"KR 유니버스 대비={link.get('최근매칭한국유니버스대비_%p')}%p"
        )
        add("미국→한국 섹터 바스켓", f"미국 강세 → 한국 후속 반응 {sector}",
            actual,
            "매칭 ≥60 · 학습 신호 ≥10 · 검증 신호 ≥5 · 학습 개선 >0%p · 검증 개선 ≥+5%p · 검증 신호일 평균 KR수익률 >0%",
            "PASS" if passed else "WARN",
            f"{reason} · 프록시={link.get('미국프록시등급', '미분류')} · 국내 구성종목 {link.get('국내섹터사용종목수', 0)}/{link.get('국내섹터구성종목수', 0)} · {latest_detail} · 최근 반응: {link.get('최근한국후속반응', '미확인')} · 관찰등급={link.get('미국연계관찰등급', '미확인')} · 3일진단={link.get('미국3일후속진단', {})} · 5일진단={link.get('미국5일후속진단', {})}",
            "1일 주검증: 미국 바스켓 +0.5% 이상·SPY 대비 +0.3%p 이상·미국 상승비율 60% 이상; 한국 후속 기준: 섹터 수익률 0% 초과·상승비율 50% 이상·국내 추적 유니버스 대비 +0.2%p 이상. 개선폭은 미국 강세일과 비신호일을 비교. 3·5일은 진단용이며 점수 반영에 사용하지 않음")

    long_count = sum(len(charts_map.get(str(r.get("종목코드")), [])) >= 750 for r in kr_rows)
    add("장기 이력", "국내 750일 이상", f"{long_count}/{len(kr_rows)}", f"{len(kr_rows)}/{len(kr_rows)}", "PASS" if long_count==len(kr_rows) and kr_rows else "WARN", "800일 요청, 실제 수신 길이 기준", "신규상장 및 공급원 응답 제한 확인")
    # New delay engine: independent from legacy one-day diagnostics.
    for sector in sorted(expected_sectors):
        link = link_map.get(sector, {})
        passed = bool(link.get("시차검증통과"))
        active = bool(link.get("시차점수반영"))
        score = link.get("시차선행점수")
        consistent = (not active and score is None) or (active and passed and finite(score) and 0 <= float(score) <= 100 and 1 <= link.get("시차경과일", 0) <= link.get("시차유효일", 0) <= 5)
        reason = link.get("시차선행점수사유") or lag_missing_reason(link)
        score_text = f"{float(score):.1f}" if finite(score) else "미산정"
        actual_text = f"검증={passed} · 반영={active} · 점수={score_text} · 경과={link.get('시차경과일') if link.get('시차경과일') is not None else '미산정'} · 선택={link.get('시차유효일') if link.get('시차유효일') is not None else '미선정'}"
        add("미국→한국 지연신호", f"정확 시차 1~5일 {sector}",
            actual_text,
            "학습 선택·독립 검증 + 워크포워드 2구간 이상 + 확정 데이터", "FAIL" if not consistent else "PASS" if passed else "WARN",
            f"{link.get('시차신호상태', '미확인')} · {reason}", "일별 시차 검증표와 거래소 달력·커버리지 확인", reason if not active else "해당 없음")

    # Actual new flow score is independent of the legacy lag gate.
    flow_known = [r for r in us_links if finite(r.get('미국흐름배점12'))]
    if any(r.get('미국흐름상태') is not None for r in us_links):
        add('미국 산업 흐름 후보','최신 미국 분석 배점 확보(일봉/마감시세 보완 분리)',f'{len(flow_known)}/{len(us_links)}',f'{len(us_links)}/{len(us_links)}','PASS' if len(flow_known)==len(us_links) else 'WARN','추세 5·확산 3·시차 최대 2; 마감시세 보완 시 시차 0, 예약 0','확정 거래일·SPY·대표기업 커버리지 확인')
        broken=[]
        for r in flow_known:
            vals=[r.get(k) for k in ('미국추세배점5','미국확산배점3','미국시차배점2','미국미반영예약2')]
            if (not all(finite(v) and 0<=float(v)<=cap for v,cap in zip(vals,(5,3,2,0))) or abs(sum(float(v) for v in vals)-float(r['미국흐름배점12']))>.01 or not (r.get('미국확정종가시각') or (r.get('미국배점품질')=='마감시세 보완 · 일봉 확인 대기' and r.get('미국배점기준시각') and float(vals[2])==0))):
                broken.append(r.get('섹터','-'))
        add('미국 산업 흐름 후보','신규 배점 구성 및 범위',len(broken),0,'FAIL' if broken else 'PASS',str(broken) if broken else '확인 가능한 배점 합산 일치','추세와 확산 중복·예약점·합산 확인')
        provisional=[r for r in flow_known if r.get('미국배점품질')=='마감시세 보완 · 일봉 확인 대기']
        add('미국 산업 흐름 후보','마감시세 보완 배점',f'{len(provisional)}/{len(us_links)}','별도 품질 표시','WARN' if provisional else 'PASS','현재 분석 5+3점만 사용 · 과거 검증·시차·진입 제외','일봉 갱신 후 재스캔')
        aligned_bad=[]
        flow_map={r['섹터']:r for r in us_links}
        for r in kr_rows:
            if r.get('점수체계버전')!='V8.6.11_FLOW_100_EXPERIMENTAL' or not finite(r.get('기술점수60')): continue
            lk=flow_map.get(r['섹터'],{})
            expected=lk.get('미국흐름배점12') if str(r.get('기준일'))==str(lk.get('미국흐름기준일')) else None
            actual=r.get('미국섹터배점12')
            if finite(expected)!=finite(actual) or (finite(expected) and abs(round(float(expected),1)-float(actual))>.01): aligned_bad.append(str(r.get('종목코드')))
        add('미국 산업 흐름 후보','섹터→종목 신규 배점 전달',len(aligned_bad),0,'FAIL' if aligned_bad else 'PASS',str(aligned_bad) if aligned_bad else '동일 기준일 종목의 미국 배점 정합','미국 흐름 점수와 국내 종목 기준일 확인')

    # 5) Korean investor supply and sector rotation coverage.
    supply_stocks = list(supply_stocks or [])
    supply_sectors = list(supply_sectors or [])
    supply_valid = sum(row.get("수급비교가능") is True for row in supply_stocks)
    add("국내 수급", "종목별 외인·기관 수급", f"{supply_valid}/{len(supply_stocks)}",
        f"{len(supply_stocks)}/{len(supply_stocks)}",
        "PASS" if supply_stocks and supply_valid == len(supply_stocks) else "WARN",
        "각 종목의 수급 기준일·응답 최신일·가격 기준일을 비교",
        "수급 미확인 종목은 원천 응답과 날짜 정합성 진단을 확인")
    for row in supply_stocks:
        if row.get("수급비교가능") is not True:
            code = str(row.get("종목코드", ""))
            add("국내 수급", f"수급 미확인 {row.get('종목명', code)}({code})",
                row.get("수급상태", "미확인"), "외인·기관 3거래일 연속 + 가격일자 정합",
                "WARN", row.get("수급오류요약") or row.get("수급상태상세") or "수급 미확인",
                "수급 응답 최신일·가격일자 샘플·조회경로를 확인")
    sector_supply_valid = sum(finite(row.get("국내섹터수급점수")) for row in supply_sectors)
    add("국내 수급", "국내 섹터 수급 점수", f"{sector_supply_valid}/{len(supply_sectors)}",
        f"{len(supply_sectors)}/{len(supply_sectors)}",
        "PASS" if supply_sectors and sector_supply_valid == len(supply_sectors) else "WARN",
        "섹터별 최소 수급 표본과 거래대금·매수 확산 확인",
        "표본이 부족한 섹터는 미산정으로 유지하고 종목별 수급 커버리지를 확인")
    for row in supply_sectors:
        if not finite(row.get("국내섹터수급점수")):
            add("국내 수급", f"섹터 수급 미산정 {row.get('섹터', '-')}",
                row.get("수급확인", "미확인"), "섹터 최소 표본·외인·기관·거래대금 확인",
                "WARN", "섹터 구성 종목의 수급 표본 또는 가격 기준일이 부족함",
                "해당 섹터 종목 수급 커버리지와 동일 기준일 여부 확인")
    rotation_valid = sum(finite(row.get("가격순환점수")) for row in (sector_ranking or []))
    add("국내 섹터 순환", "가격 순환 지표", f"{rotation_valid}/{len(sector_ranking or [])}",
        f"{len(sector_ranking or [])}/{len(sector_ranking or [])}",
        "PASS" if sector_ranking and rotation_valid == len(sector_ranking) else "WARN",
        "동일 기준일·동일 종목 코호트·거래대금 점유율 기반",
        "동일 기준일의 국내 종목 가격·거래량 커버리지를 확인")

    # 6) Target score and risk-plan integrity.
    scored = [row for row in kr_rows if finite(row.get("기술점수60"))]
    score_range_bad = []
    coverage_bad = []
    coverage_formula_bad = []
    base_formula_bad = []
    final_score_bad = []
    formula_bad = []
    risk_bad = []
    risk_missing = 0
    risk_valid = 0
    for row in kr_rows:
        code = str(row.get("종목코드", ""))
        tech = row.get("기술점수60")
        if finite(tech) and not (0 <= float(tech) <= 60):
            score_range_bad.append(code)
        coverage = row.get("점수커버리지_점")
        if finite(tech) and (not finite(coverage) or not 60 <= float(coverage) <= 100):
            coverage_bad.append(code)
        if finite(tech) and finite(coverage):
            expected_coverage = 60.0
            if finite(row.get("개별RS점수5")):
                expected_coverage += 5.0
            if finite(row.get("수급점수15")):
                expected_coverage += 15.0
            sector_confirmed = row.get("섹터점수확인배점", 0)
            if finite(sector_confirmed):
                expected_coverage += float(sector_confirmed)
            if abs(expected_coverage - float(coverage)) > 0.01:
                coverage_formula_bad.append(code)
        final = row.get("통합점수", row.get("타깃종합점수"))
        if finite(final) and not (0 <= float(final) <= 100):
            final_score_bad.append(code)
        target_base = row.get("타깃종합점수")
        news_adjustment = row.get("뉴스정책가감점", 0)
        if finite(target_base) and finite(final):
            expected_final = float(np.clip(float(target_base) + (float(news_adjustment) if finite(news_adjustment) else 0.0), 0, 100))
            if abs(expected_final - float(final)) > 0.11:
                formula_bad.append(code)
        if finite(tech) and finite(coverage) and finite(target_base):
            raw_points = float(tech)
            if finite(row.get("개별RS점수5")):
                raw_points += float(row.get("개별RS점수5"))
            if finite(row.get("수급점수15")):
                raw_points += float(row.get("수급점수15"))
            if finite(row.get("섹터점수20")):
                raw_points += float(row.get("섹터점수20"))
            penalty = float(row.get("과열감점") or 0)
            expected_base = float(np.clip(raw_points / (100.0 if row.get("고정100점적용") else float(coverage)) * 100.0 + penalty, 0, 100))
            if abs(expected_base - float(target_base)) > 0.11:
                base_formula_bad.append(code)

        entry = row.get("기준진입가")
        stop = row.get("손절가")
        target1 = row.get("목표가")
        target2 = row.get("목표2가")
        if all(finite(x) for x in (entry, stop, target1, target2)):
            risk_valid += 1
            if not (float(stop) < float(entry) < float(target1) < float(target2)):
                risk_bad.append(code)
            else:
                calculated_rr = (float(target1) - float(entry)) / (float(entry) - float(stop))
                if finite(row.get("손익비")) and abs(calculated_rr - float(row.get("손익비"))) > 0.05:
                    risk_bad.append(code)
                if finite(row.get("손익비2")):
                    calculated_rr2 = (float(target2) - float(entry)) / (float(entry) - float(stop))
                    if abs(calculated_rr2 - float(row.get("손익비2"))) > 0.05:
                        risk_bad.append(code)
                if finite(row.get("현재가")) and abs(float(row.get("현재가")) - float(entry)) > max(2.0, float(entry) * 0.001):
                    risk_bad.append(code)
        else:
            risk_missing += 1

    add("타깃 점수", "기술점수 범위", len(score_range_bad), 0,
        "FAIL" if score_range_bad else "PASS",
        f"오류 종목: {', '.join(score_range_bad[:10]) if score_range_bad else '없음'}",
        "기술·자금점수는 0~60 범위로 유지")
    add("타깃 점수", "확인 배점 커버리지", len(coverage_bad), 0,
        "FAIL" if coverage_bad else "PASS",
        f"커버리지 오류 종목: {', '.join(coverage_bad[:10]) if coverage_bad else '없음'}",
        "확인 배점은 60~100 범위, 실제 미확인 항목은 분모에서 제외; 신규 미국 배점의 비활성 시차 및 예약점은 0점 유지")
    add("타깃 점수", "확인 배점 합산식", len(coverage_formula_bad), 0,
        "FAIL" if coverage_formula_bad else "PASS",
        f"배점 합산 오류 종목: {', '.join(coverage_formula_bad[:10]) if coverage_formula_bad else '없음'}",
        "커버리지 = 기술·자금 60 + 개별RS 5 + 개별수급 15 + 미국·국내 섹터 통합(최대 20)")
    add("타깃 점수", "기본 종합점수 산식", len(base_formula_bad), 0,
        "FAIL" if base_formula_bad else "PASS",
        f"산식 불일치 종목: {', '.join(base_formula_bad[:10]) if base_formula_bad else '없음'}",
        "타깃종합점수 = 고정100점 적용 시 확인 원점수 + 과열감점; 기존 전략은 커버리지 환산")
    add("타깃 점수", "최종 점수 범위", len(final_score_bad), 0,
        "FAIL" if final_score_bad else "PASS",
        f"0~100 범위 초과: {', '.join(final_score_bad[:10]) if final_score_bad else '없음'}",
        "뉴스·정책 가감점 적용 후 0~100으로 제한")
    add("타깃 점수", "기본점수와 뉴스 조정 정합성", len(formula_bad), 0,
        "FAIL" if formula_bad else "PASS",
        f"불일치 종목: {', '.join(formula_bad[:10]) if formula_bad else '없음'}",
        "통합점수 = clip(타깃종합점수 + 뉴스정책가감점, 0, 100)")
    add("위험관리", "손절·목표 가격 순서 및 손익비", len(risk_bad), 0,
        "FAIL" if risk_bad else "PASS",
        f"검증 가능 {risk_valid}종목 · 미산정 {risk_missing}종목 · 오류 {len(risk_bad)}종목",
        "손절 < 기준진입가 < 목표1 < 목표2 및 손익비 재계산")
    if risk_missing:
        add("위험관리", "위험관리 데이터 커버리지", risk_valid, len(kr_rows),
            "PASS" if risk_valid == len(kr_rows) else ("WARN" if risk_valid else "FAIL"),
            f"손절·목표 시나리오 미산정 {risk_missing}종목",
            "가격·ATR·지지선 데이터 부족 종목은 위험관리 점수/진입 우선순위에서 제외")

    # 7) News collection is contextual, so absence is a warning rather than a score failure.
    us_news_count = len(us_news or [])
    kr_news_count = len(kr_news or [])
    policy_count = len(policy_news or [])
    add("뉴스·정책", "미국 뉴스 수집", us_news_count, "0건 초과",
        "PASS" if us_news_count > 0 else "WARN",
        f"{us_news_count}건 수집", "뉴스 공급원·검색 기간·중복 필터 확인")
    add("뉴스·정책", "국내 메인뉴스·정책 수집", f"{kr_news_count}/{policy_count}", "각 0건 초과",
        "PASS" if kr_news_count > 0 and policy_count > 0 else "WARN",
        f"국내 메인뉴스 {kr_news_count}건 · 정책 {policy_count}건",
        "검색 실패와 실제 기사 부재를 구분")
    for diag in list(news_diagnostics or []):
        status = str(diag.get("상태", "UNKNOWN"))
        kept = int(diag.get("최종수집") or 0)
        if status == "OK" and kept > 0:
            continue
        source_query = f"{diag.get('출처', '뉴스 공급원')} / {diag.get('검색어', '')}"
        actual = f"상태={status} · 원시={diag.get('원시항목', 0)} · 후보={diag.get('필터후후보', 0)} · 수집={kept}"
        add("뉴스·정책 공급원 진단", source_query, actual, "공급원 응답 및 유효 기사 확보",
            "WARN", diag.get("상세") or "검색 결과 없음 또는 필터 후 기사 0건",
            "요청 오류면 연결·HTTP 상태를 확인하고, 응답은 정상이나 필터 후 0건이면 검색어·제외 키워드를 점검")

    # Summaries.
    status_counts = {status: sum(row["판정"] == status for row in checks) for status in ("PASS", "WARN", "FAIL")}
    categories = []
    for category in dict.fromkeys(row["영역"] for row in checks):
        group = [row for row in checks if row["영역"] == category]
        fail_n = sum(row["판정"] == "FAIL" for row in group)
        warn_n = sum(row["판정"] == "WARN" for row in group)
        pass_n = sum(row["판정"] == "PASS" for row in group)
        category_status = "FAIL" if fail_n else ("WARN" if warn_n else "PASS")
        categories.append({
            "영역": category, "판정": category_status,
            "통과": pass_n, "주의": warn_n, "오류": fail_n,
            "검사항목": len(group),
        })
    overall = "FAIL" if status_counts["FAIL"] else ("WARN" if status_counts["WARN"] else "PASS")
    return {
        "전체판정": overall,
        "생성시각": now.strftime("%Y-%m-%d %H:%M:%S KST"),
        "요약": status_counts,
        "영역별요약": categories,
        "검사결과": checks,
        "문제목록": issues,
        "범위": {
            "국내종목": len(universe), "국내분석행": len(kr_rows),
            "미국감시티커": len(expected_quote_symbols),
            "미국이력티커": len(expected_history_symbols),
            "미국섹터": len(expected_sectors),
        },
    }
