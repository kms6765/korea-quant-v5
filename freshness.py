"""Exchange-session freshness, reference-only stale scores, and macro provenance."""
import math
import pandas as pd
import exchange_calendars as xc


def utc(value):
    t = pd.Timestamp(value)
    return t.tz_localize('UTC') if t.tzinfo is None else t.tz_convert('UTC')


def expected_us_close(asof):
    t = utc(asof)
    schedule = xc.get_calendar('XNYS').schedule.loc[(t-pd.Timedelta(days=20)).date():t.date()]
    closes = pd.DatetimeIndex(schedule['close'])
    eligible = closes[closes <= t]
    return eligible[-1] if len(eligible) else None


def latest_valid(history, asof):
    if history is None or len(history)==0:
        return None
    s = pd.to_numeric(history, errors='coerce')
    idx = pd.DatetimeIndex(pd.to_datetime(s.index, utc=True, errors='coerce'))
    mask = s.map(lambda x: pd.notna(x) and math.isfinite(float(x))).to_numpy() & ~idx.isna() & (idx <= utc(asof))
    return idx[mask].max() if mask.any() else None


def fmt(t):
    return utc(t).tz_convert('Asia/Seoul').strftime('%Y-%m-%d %H:%M KST') if t is not None and pd.notna(t) else None


def session_diagnostic(symbol, history, asof, quote=None):
    expected = expected_us_close(asof)
    latest = latest_valid(history, asof)
    n = len(history) if history is not None else 0
    status = '최신 확정 종가 확보' if latest is not None and latest == expected else ('최신 종가 누락' if latest is not None else '이력 미확보')
    quote = quote or {}
    return {'티커':symbol,'예상미국확정종가':fmt(expected),'수집미국확정종가':fmt(latest),'이력표본수':n,'최신성상태':status,
            '시세시각':quote.get('시세시각'),'재수집상태':quote.get('이력재수집상태','미기록'),'수집상세':quote.get('이력수집상세',''), **{k:quote.get(k) for k in ('일봉수익률출처','최신누락상세','원본마지막봉일','원본최신봉존재','원본최신일봉종가','원본최신수정종가','원본직전일봉종가','원본직전수정종가','마감시세원본','마감시세시각','마감시세확인','기업행사조회요청','기업행사주의','마감시세참고수익률_%','원본응답수','원본응답별상태','분봉교차확인','수집확인시각','마감시세일치응답수','정규장마지막분봉종가','분봉마감가격차')}}


def sector_reference(basket, asof):
    """Latest complete 5+3 point calculation, never an active lag or ranking input."""
    from score_policy import components
    expected=expected_us_close(asof)
    out={'미국예상확정종가시각':fmt(expected),'미국참고종가시각':None,'미국참고기초배점8':None,'미국최신성사유':'미국 바스켓 이력 부족'}
    if basket is None or basket.empty:
        return out
    b=basket.copy(); b.index=pd.to_datetime(b.index,utc=True)
    b=b.loc[b.index<=utc(asof)].sort_index()
    if b.empty: return out
    idx=pd.DatetimeIndex(xc.get_calendar('XNYS').schedule.loc[b.index[0].date():expected.date(),'close'])
    b=b.reindex(idx)
    latest=b.dropna(subset=['US','SPY']).index
    if not len(latest): return out
    last=latest[-1]; out['미국참고종가시각']=fmt(last)
    if last != expected:
        out['미국최신성사유']=f'최신 거래일 종가 누락: 필요 {fmt(expected)} / 바스켓 {fmt(last)}'
    else: out['미국최신성사유']='최신 거래일 확보 · 필수 상대강도/확산도 및 국내 기준일 별도 확인'
    b=b.loc[:last]
    def comp(s,h): return ((1+s.tail(h)/100).prod()-1)*100 if len(s)>=h and s.tail(h).notna().all() else float('nan')
    rel={h:comp(b['US'],h)-comp(b['SPY'],h) for h in (1,3,5,10,20)}
    breadth=[b['US상승비율'].iloc[-1],b['US상승비율_3일'].iloc[-1],b['US상승비율_5일'].iloc[-1]]
    a,c=components(rel,breadth)
    if a is not None and c is not None: out['미국참고기초배점8']=round(a+c,3)
    return out


def macro_diagnostics(quotes, asof):
    """Keep quote timestamp and trigger reason; missing inputs are never zero."""
    by={r.get('티커'):r for r in quotes}; out=[]
    for ticker, field, threshold, direction in [('^VIX','현재가',25,'>= '),('NQ=F','등락률_%',-1.5,'<= '),('KRW=X','등락률_%',1,'>= ')]:
        q=by.get(ticker,{})
        try: val=float(q.get(field)); valid=math.isfinite(val)
        except (ValueError,TypeError): val=None; valid=False
        try:
            stamp=utc(q.get('시세시각')); age=utc(asof)-stamp
            valid=valid and pd.notna(stamp) and -pd.Timedelta(minutes=5)<=age<=pd.Timedelta(days=4) and q.get('상태')=='OK'
            if ticker=='^VIX': valid=valid and stamp>=expected_us_close(asof)-pd.Timedelta(minutes=20)
            elif utc(asof).tz_convert('Asia/Seoul').weekday()<5: valid=valid and age<=pd.Timedelta(hours=24)
        except Exception: valid=False
        hit=bool(valid and (val>=threshold if direction.startswith('>') else val<=threshold))
        out.append({'티커':ticker,'측정항목':field,'측정값':val,'기준':direction+str(threshold),'시세시각':q.get('시세시각'),'상태':'경보' if hit else ('정상' if valid else '미확인·지연'),'경보':hit,'유효':bool(valid)})
    return out
