"""Current-only regular-session quote overlay. Never pass the overlay to research,
walk-forward, ETF historical metrics or charts. Same Yahoo provider, not official
exchange verification. The provisional score uses only the existing 5+3 base.
"""
import math
import pandas as pd
import exchange_calendars as xc
from freshness import expected_us_close, latest_valid, utc, fmt
from score_policy import components, finite

PROVISIONAL='마감시세 보완 · 일봉 확인 대기'
FIELDS=('미국배점품질','미국배점기준시각','미국보완티커수','미국최신커버리지','미국보완사유')


def quote_overlay(histories, quotes, asof):
    """Build a NEW dict and copy only modified Series. Validate previous session,
    same-provider close-time corroboration, action guard, and date on every scan."""
    now=utc(asof); end=expected_us_close(now); out=dict(histories); accepted={}; status={}
    if end is None: return out,accepted,status
    cal=xc.get_calendar('XNYS'); prior=cal.session_close(cal.previous_session(pd.Timestamp(end.tz_convert('America/New_York').date())))
    for q in quotes:
        sym=q.get('티커'); h=histories.get(sym)
        if sym not in histories or sym=='NQ=F': continue
        if latest_valid(h,now)==end:
            status[sym]='일봉/분봉 수익률 확보'; continue
        status[sym]='보완 조건 미충족'
        try:
            price=float(q['마감시세원본']); previous=float(q['원본직전일봉종가']); adj=float(q['원본직전수정종가'])
            ref=float(q['마감시세참고수익률_%']); stamp=utc(q['마감시세시각']); observed=utc(q['수집확인시각'])
            if not (all(math.isfinite(x) and x>0 for x in (price,previous,adj)) and math.isfinite(ref) and abs((price/previous-1)*100-ref)<1e-5): continue
            if not (end<=stamp<=end+pd.Timedelta(minutes=15) and stamp<=observed<=now): continue
            if not (q.get('마감시세확인') is True and q.get('기업행사조회요청') is True and q.get('기업행사주의') is False and int(q.get('마감시세일치응답수') or 0)>=2): continue
            if q.get('일봉수익률출처')!='정규장 마감 시세만 확보 · 참고 전용': continue
            if latest_valid(h,now)!=prior: continue
            copied=h.copy(); copied.loc[end]=ref; out[sym]=copied.sort_index(); accepted[sym]=ref
            status[sym]=PROVISIONAL
        except (ValueError,TypeError,KeyError,OverflowError): continue
    return out,accepted,status


def apply_live_overlay(links, histories, quotes, asof):
    """Only enrich the current sector flow score when strict inputs did not suffice.
    Preserve all historical diagnostics and lag/gap research; no synthetic history."""
    from linkage_engine import _build_us_sector_basket_series
    from universe import US_SECTOR_CONFIG
    now=utc(asof); end=expected_us_close(now)
    live,accepted,status=quote_overlay(histories,quotes,now)
    if end is None: return accepted,status
    kc=xc.get_calendar('XKRX'); sched=kc.schedule.loc[(now-pd.Timedelta(days=30)).date():(now+pd.Timedelta(days=15)).date()]
    completed=sched.loc[sched['close']+pd.Timedelta(minutes=30)<=now]
    kr_day=str(completed.index[-1].date()) if len(completed) else None
    pending=sched.loc[sched['close']+pd.Timedelta(minutes=30)>now]
    next_open=pending['open'].iloc[0] if len(pending) else now
    next_us=xc.get_calendar('XNYS').schedule.loc[now.date():(now+pd.Timedelta(days=15)).date(),'close']
    next_pending=bool(next_open>now and ((next_us>now)&(next_us<next_open)).any())
    for lk in links:
        members=[s for s,_ in US_SECTOR_CONFIG.get(lk.get('섹터'),{}).get('leaders',[])]
        known=[s for s in members if latest_valid(live.get(s),now)==end]
        used=[s for s in ['SPY']+known if s in accepted]
        lk.update({'미국배점품질':'일봉/분봉 기반' if finite(lk.get('미국흐름배점12')) else '미산정',
                   '미국배점기준시각':lk.get('미국확정종가시각'),'미국보완티커수':0,
                   '미국최신커버리지':f'{sum(latest_valid(histories.get(s),now)==end for s in members)}/{len(members)}' if finite(lk.get('미국흐름배점12')) else f'{len(known)}/{len(members)}','미국보완사유':'기존 일봉/분봉 기반 유지'})
        if finite(lk.get('미국흐름배점12')): continue
        # Stronger latest coverage for the lower-quality path. No relaxation of lag validation.
        if not used or latest_valid(live.get('SPY'),now)!=end or len(known)<max(2,math.ceil(.75*len(members))):
            lk['미국보완사유']='마감시세 보완 근거 또는 SPY·대표기업 최신 커버리지(75%) 부족'; continue
        # Require independently aligned domestic sector and market histories, not merely a stock date.
        if not kr_day or not lk.get('국내섹터최신성확인') or str(lk.get('국내섹터최신일'))!=kr_day or str(lk.get('국내유니버스벤치마크최신일'))!=kr_day or not lk.get('국내섹터진단',{}).get('커버리지통과'):
            lk['미국보완사유']='국내 최신 확정 섹터·벤치마크 일봉 기준일 또는 커버리지 불일치'; continue
        basket,_=_build_us_sector_basket_series(lk['섹터'],live)
        if basket.empty or basket.index[-1]!=end:
            lk['미국보완사유']='마감시세 보완 후 최신 바스켓 미생성'; continue
        idx=pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc[(end-pd.Timedelta(days=45)).date():end.date(),'close'])
        b=basket.reindex(idx)
        def comp(s,h):
            t=s.tail(h); return ((1+t/100).prod()-1)*100 if len(t)==h and t.notna().all() else float('nan')
        rel={h:comp(b['US'],h)-comp(b['SPY'],h) for h in (1,3,5,10,20)}
        breadth=[b[c].iloc[-1] for c in ('US상승비율','US상승비율_3일','US상승비율_5일')]
        a,c=components(rel,breadth)
        if a is None or c is None:
            lk['미국보완사유']='마감시세 보완 후에도 연속 1·3·5·10·20일 또는 확산도 부족'; continue
        reason='최신 정규장 마감시세 반복 응답 일치 · 공급원 일봉 미수신 · 현재 추세/확산만 반영 · 시차/학습/진입 제외'
        lk.update({'미국배점품질':PROVISIONAL,'미국배점기준시각':fmt(end),'미국보완티커수':len(used),'미국보완사유':reason,
                   '미국최신성사유':reason,'미국흐름상태':PROVISIONAL,'미국확정종가시각':None,
                   '미국흐름기준일':kr_day,'미국종가잠정':next_pending,'미국추세배점5':a,'미국확산배점3':c,
                   '미국시차배점2':0.,'미국미반영예약2':0.,'미국흐름배점12':round(a+c,3),
                   **{f'미국흐름{h}일상대_%p':round(v,4) for h,v in rel.items()},
                   **{f'미국흐름{h}일확산_%':round(float(v),4) for h,v in zip((1,3,5),breadth)}})
    return accepted,status
