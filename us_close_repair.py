"""Recover only the latest scheduled US return; preserve historical data.
Yahoo regular-session quote is not an independent official closing auction feed.
When a raw daily close is available, verify against the close-time quote and
exclude corporate-action dates before repairing an unavailable adjusted return.
Quote-only observations are exported separately, never put into training history.
"""
import math
import pandas as pd
import exchange_calendars as xc


def _number(v):
    try:
        n=float(v)
        return n if math.isfinite(n) and n>0 else None
    except (ValueError,TypeError): return None


def _stamp(v):
    try:
        t=pd.to_datetime(v,unit='s',utc=True)
        return t if pd.notna(t) else None
    except (ValueError,TypeError,OverflowError): return None


def _session_date(t):
    return t.tz_convert('America/New_York').date()


def _matches(a,b):
    return a is not None and b is not None and abs(a-b)<=max(0.005,abs(b)*0.00002)


def daily_observation(result, expected, events_requested=False):
    """Capture actual daily arrays, independent of the chosen adjusted series."""
    day=_session_date(expected)
    cal=xc.get_calendar('XNYS')
    prior=cal.previous_session(pd.Timestamp(day)).date()
    q=(result.get('indicators',{}).get('quote') or [{}])[0]
    a=(result.get('indicators',{}).get('adjclose') or [{}])[0]
    raw=q.get('close') or []; adj=a.get('adjclose') or []
    bars={}
    for i,v in enumerate(result.get('timestamp') or []):
        t=_stamp(v)
        if t is not None:
            bars[_session_date(t)]=(_number(raw[i]) if i<len(raw) else None,_number(adj[i]) if i<len(adj) else None)
    last=max(bars,default=None)
    raw_now, adj_now=bars.get(day,(None,None)); raw_prev,adj_prev=bars.get(prior,(None,None))
    meta=result.get('meta') or {}; quote=_number(meta.get('regularMarketPrice')); qt=_stamp(meta.get('regularMarketTime'))
    # after-close timestamps are required; a regular-market quote from before close is not a close.
    time_ok=qt is not None and expected<=qt<=expected+pd.Timedelta(minutes=15)
    # Reject any ambiguous event payload or action on the latest session.
    action=False; events=result.get('events',{})
    if not isinstance(events,dict): action=True
    else:
        for group in events.values():
            if not isinstance(group,dict): action=True; continue
            for key, event in group.items():
                t=_stamp(event.get('date',key)) if isinstance(event,dict) else None
                if t is None:
                    try: t=_stamp(int(key))
                    except (TypeError,ValueError): pass
                if t is None or (_session_date(t)==day or t.date()==day): action=True
    return {'원본마지막봉일':str(last) if last else None,'원본최신봉존재':day in bars,'원본최신일봉종가':raw_now,
            '원본최신수정종가':adj_now,'원본직전일봉종가':raw_prev,'원본직전수정종가':adj_prev,
            '마감시세원본':quote,'마감시세시각':str(qt) if qt is not None else None,'마감시세확인':bool(time_ok),
            '기업행사조회요청':bool(events_requested),'기업행사주의':action,'_meta_previous':_number(meta.get('previousClose')),
            '_has_adj':bool(adj),'_instrument':meta.get('instrumentType')}


def recover_latest(observations, expected, asof):
    """Return (daily repair, quote-only indication, status, observation).
    Never bridge across a missing previous session; never mix raw with adjusted
    levels. For an event-free day raw close/previous raw close is a price return.
    """
    if not observations: return None,None,'원본 응답 없음',{}
    last=observations[-1]
    if pd.Timestamp(asof)<expected: return None,None,'정규장 마감 전',last
    explicit=[o for o in observations if o['기업행사조회요청']]
    if not explicit or any(o['기업행사주의'] for o in observations):
        return None,None,'기업행사 확인 불가 또는 당일 기업행사 존재',last
    valid=[o for o in observations if o['마감시세확인'] and o['마감시세원본'] is not None and o['원본직전일봉종가'] is not None and o['_instrument'] in ('EQUITY','ETF') and (o['_meta_previous'] is None or _matches(o['_meta_previous'],o['원본직전일봉종가']))]
    if not valid: return None,None,'마감 시세 또는 직전 거래일 종가 확인 불가',last
    # Conflict between different responses => fail closed.
    first=valid[0]
    if any(not _matches(o['마감시세원본'],first['마감시세원본']) or not _matches(o['원본직전일봉종가'],first['원본직전일봉종가']) for o in valid):
        return None,None,'응답별 마감 시세/직전 종가 불일치',last
    if any(o['원본최신일봉종가'] is not None and not _matches(o['원본최신일봉종가'],o['마감시세원본']) for o in valid):
        return None,None,'일봉과 정규장 마감 시세 불일치',last
    for o in reversed(valid):
        if o['원본최신일봉종가'] is not None and (not o['_has_adj'] or o['원본직전수정종가'] is not None):
            r=(o['원본최신일봉종가']/o['원본직전일봉종가']-1)*100
            return r,None,'일반 일봉 종가 복구 · 수정종가 누락/수익률 변환 보완',{**o,'마감시세일치응답수':len(valid)}
    # Quote-only: require two responses; keep as reference, not a daily bar.
    if len(valid)>=2:
        o={**valid[-1], '마감시세일치응답수':len(valid)}
        return None,(o['마감시세원본']/o['원본직전일봉종가']-1)*100,'정규장 마감 시세 확인 · 일봉 미확인(참고 전용)',o
    return None,None,'일봉 종가 미확인 · 마감 시세 교차 확인 부족',last


def corroborate_minute_close(result, expected, observation):
    """Regular session's final 1-minute close corroborates a close-time quote.
    Same provider, not independent exchange confirmation; no extended-hours bars.
    """
    meta=result.get('meta') or {}
    if meta.get('instrumentType') not in ('EQUITY','ETF'):
        return False,'분봉 종목 유형 불일치'
    q=(result.get('indicators',{}).get('quote') or [{}])[0]
    values=q.get('close') or []
    final=[]
    for i,v in enumerate(result.get('timestamp') or []):
        t=_stamp(v)
        if t==expected-pd.Timedelta(minutes=1) and i<len(values): final.append(_number(values[i]))
    if len(final)!=1 or final[0] is None: return False,'정규장 마지막 1분봉 미확보'
    if not _matches(final[0],observation.get('마감시세원본')): return False,'마지막 1분봉과 마감 시세 불일치'
    return True,'정규장 마지막 1분봉과 마감 시세 일치'
