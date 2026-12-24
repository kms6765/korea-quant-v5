# -*- coding: utf-8 -*-
"""
Korea Quant V8.6.4 — Data Fetcher Module
HTTP Keep-Alive 세션 풀링, 미국 시세·이력 단일 통합 수집(중복 호출 80+건 제거),
네이버 일봉·5중 수급 API, 미국 정규장·조기폐장 캘린더.
안정화된 수집 레이어로 평소에는 수정할 필요가 없습니다.
"""
from datetime import datetime, timedelta
import re
import threading
import urllib.parse

import numpy as np
import pandas as pd
import requests
import exchange_calendars as xc
from requests.adapters import HTTPAdapter

from universe import HEADERS, KST, US_SECTOR_CONFIG

_NAVER_SEMAPHORE = threading.Semaphore(5)
_THREAD_LOCAL = threading.local()


def get_http_session() -> requests.Session:
    """스레드별 HTTP Keep-Alive 세션 재사용 (TCP/TLS 핸드셰이크 오버헤드 절감)."""
    sess = getattr(_THREAD_LOCAL, "session", None)
    if sess is None:
        sess = requests.Session()
        adapter = HTTPAdapter(pool_connections=20, pool_maxsize=20, max_retries=0)
        sess.mount("https://", adapter)
        sess.mount("http://", adapter)
        sess.headers.update(HEADERS)
        _THREAD_LOCAL.session = sess
    return sess


def http_get(url: str, timeout=(3, 7), headers=None):
    sess = get_http_session()
    if headers is not None:
        return sess.get(url, headers=headers, timeout=timeout)
    return sess.get(url, timeout=timeout)


def _as_ns_datetime_index(values):
    """Return a DatetimeIndex whose integer representation is always nanoseconds.

    Pandas 3.x preserves/infer datetime resolutions (s/ms/us/ns), so `.asi8`
    is no longer guaranteed to be nanoseconds. Matching against Timedelta.value
    therefore requires an explicit common unit.
    """
    index = pd.DatetimeIndex(values)
    as_unit = getattr(index, "as_unit", None)
    return as_unit("ns") if callable(as_unit) else index


def _nth_weekday(year, month, weekday, n):
    first = pd.Timestamp(year=year, month=month, day=1).date()
    return first + timedelta(days=(weekday-first.weekday()) % 7 + 7*(n-1))

def _last_weekday(year, month, weekday):
    import calendar
    last = calendar.monthrange(year, month)[1]
    day = pd.Timestamp(year=year, month=month, day=last).date()
    return day - timedelta(days=(day.weekday()-weekday) % 7)

def _easter_sunday(year):
    # Gregorian Easter algorithm (Meeus/Jones/Butcher).
    a = year % 19; b = year // 100; c = year % 100
    d = b // 4; e = b % 4; f = (b + 8) // 25; g = (b - f + 1) // 3
    h = (19*a + b - d - g + 15) % 30; i = c // 4; k = c % 4
    l = (32 + 2*e + 2*i - h - k) % 7; m = (a + 11*h + 22*l) // 451
    month = (h + l - 7*m + 114) // 31
    day = ((h + l - 7*m + 114) % 31) + 1
    return pd.Timestamp(year=year, month=month, day=day).date()

def us_market_holidays(year):
    """Major NYSE full-day holidays. This is a lightweight calendar, not an exchange feed."""
    holidays = set()
    for month, day in ((1, 1), (6, 19), (7, 4), (12, 25)):
        d = pd.Timestamp(year=year, month=month, day=day).date()
        if d.weekday() == 5:
            d -= timedelta(days=1)
        elif d.weekday() == 6:
            d += timedelta(days=1)
        holidays.add(d)
    holidays.update({
        _nth_weekday(year, 1, 0, 3),       # MLK Day
        _nth_weekday(year, 2, 0, 3),       # Presidents Day
        _easter_sunday(year) - timedelta(days=2),  # Good Friday
        _last_weekday(year, 5, 0),         # Memorial Day
        _nth_weekday(year, 9, 0, 1),       # Labor Day
        _nth_weekday(year, 11, 3, 4),      # Thanksgiving
    })
    return holidays

def us_early_close_dates(year):
    """Known recurring 1pm ET early closes used to timestamp daily history."""
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    dates = {thanksgiving + timedelta(days=1)}
    christmas_eve = pd.Timestamp(year=year, month=12, day=24).date()
    if christmas_eve.weekday() < 5 and christmas_eve not in us_market_holidays(year):
        dates.add(christmas_eve)
    return dates

def us_regular_close_hour(day):
    return 13 if day in us_early_close_dates(day.year) else 16

def us_market_session_status(asof=None, latest_us_close=None):
    """Current NYSE session state in ET, with last observed US close date."""
    now = pd.Timestamp(asof or datetime.now(KST))
    if now.tzinfo is None:
        now = now.tz_localize(KST)
    et = now.tz_convert('America/New_York')
    day = et.date()
    if day.weekday() >= 5:
        status = '주말 휴장'
    elif day in us_market_holidays(day.year):
        status = '미국 공휴일 휴장'
    else:
        minute = et.hour * 60 + et.minute
        if minute < 9*60+30:
            status = '정규장 개장 전'
        elif minute < us_regular_close_hour(day)*60:
            status = '정규장 거래 중'
        else:
            status = '정규장 마감 후'
    latest = None
    if latest_us_close is not None:
        try:
            latest = pd.Timestamp(latest_us_close).tz_convert(KST).strftime('%Y-%m-%d %H:%M KST')
        except Exception:
            latest = str(latest_us_close)
    return {
        '상태': status,
        '미국현재시각': et.strftime('%Y-%m-%d %H:%M ET'),
        '최신미국확정종가': latest,
        '설명': f'{status} · 최신 미국 확정 종가 {latest or "미확인"}'
    }


def completed_daily_bars(df, now=None):
    """KST 16시 이전 당일 봉 제외. 휴장/특별 연장장 달력은 별도 연동 필요."""
    if df is None:
        return None
    now = now or datetime.now(KST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    now = now.astimezone(KST)
    today = pd.Timestamp(now.date())
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_convert(KST).tz_localize(None)
    df = df.copy()
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    try:
        schedule=xc.get_calendar('XKRX').schedule.loc[(today-pd.Timedelta(days=20)):today]
        complete=schedule.loc[schedule['close']+pd.Timedelta(minutes=30)<=pd.Timestamp(now).tz_convert('UTC')]
        if len(complete): return df.loc[df.index<=pd.Timestamp(complete.index[-1]).tz_localize(None)]
    except Exception:
        pass
    return df.loc[df.index < today] if now.hour < 16 else df.loc[df.index <= today]


def fetch_kospi_night_futures() -> dict:
    urls = [
        "https://m.stock.naver.com/api/index/FUT/basic",
        "https://finance.naver.com/sise/night.naver",
    ]
    try:
        r = http_get(urls[0], timeout=(3, 5))
        if r.ok:
            data = r.json()
            price_s = str(data.get("closePrice") or data.get("nowVal") or "").replace(",", "")
            rate_s = str(data.get("fluctuationsRatio") or data.get("changeRate") or "").replace(",", "").replace("%", "")
            if price_s:
                return {
                    "섹터": "매크로",
                    "티커": "KOSPI200F",
                    "명칭": "코스피200 선물/야간",
                    "현재가": round(float(price_s), 2),
                    "등락률_%": round(float(rate_s), 2) if rate_s else 0.0,
                    "상태": "OK",
                }
    except Exception:
        pass

    try:
        r = http_get(urls[1], timeout=(3, 5))
        if r.ok:
            html = r.content.decode("euc-kr", errors="ignore")
            m_price = re.search(r'id="now_value"[^>]*>([\d,\.]+)<', html)
            m_rate = re.search(r'([+-]?\d+\.\d+)%', html)
            if m_price:
                return {
                    "섹터": "매크로",
                    "티커": "KOSPI200F",
                    "명칭": "코스피200 야간선물",
                    "현재가": round(float(m_price.group(1).replace(",", "")), 2),
                    "등락률_%": round(float(m_rate.group(1)), 2) if m_rate else 0.0,
                    "상태": "OK",
                }
    except Exception:
        pass

    return {"섹터": "매크로", "티커": "KOSPI200F", "명칭": "코스피200 야간선물", "현재가": None, "등락률_%": None, "상태": "EWY대체"}


def _parse_yahoo_quote_from_result(item: tuple, result: dict) -> dict:
    sec, sym, nm = item
    meta = result["meta"]
    price = float(meta.get("regularMarketPrice", 0))
    prev = float(meta.get("previousClose") or meta.get("chartPreviousClose") or 0)
    if not np.isfinite(prev) or prev <= 0:
        # range=5y 응답에서 chartPreviousClose가 5년 전 종가일 수 있으므로 직전 확정 종가 사용
        closes = [c for c in (result.get("indicators", {}).get("quote", [{}])[0].get("close") or []) if c is not None and np.isfinite(c) and c > 0]
        if len(closes) >= 2:
            prev = float(closes[-2])
    else:
        # range=5y에서는 meta.chartPreviousClose가 5년 전 가격이고 meta.previousClose가 없을 수 있음
        if meta.get("previousClose") in (None, 0):
            closes = [c for c in (result.get("indicators", {}).get("quote", [{}])[0].get("close") or []) if c is not None and np.isfinite(c) and c > 0]
            if len(closes) >= 2:
                prev = float(closes[-2])
    if not np.isfinite(price) or not np.isfinite(prev) or price <= 0 or prev <= 0:
        raise ValueError("quote incomplete")
    stamp = pd.to_datetime(meta.get("regularMarketTime"), unit="s", utc=True)
    if pd.isna(stamp) or not -pd.Timedelta(minutes=5) <= pd.Timestamp.now(tz="UTC") - stamp <= pd.Timedelta(days=4):
        raise ValueError("quote stale or undated")
    if meta.get('instrumentType') in ('EQUITY','ETF'):
        try:
            day=stamp.tz_convert('America/New_York').normalize().tz_localize(None)
            cal=xc.get_calendar('XNYS')
            prior=cal.previous_session(day)
            raw=(result.get('indicators',{}).get('quote') or [{}])[0].get('close') or []
            for ts,value in zip(result.get('timestamp') or [],raw):
                bar_day=pd.to_datetime(ts,unit='s',utc=True).tz_convert('America/New_York').normalize().tz_localize(None)
                if bar_day==prior and value is not None and np.isfinite(value) and value>0:
                    prev=float(value); break
        except (ValueError,TypeError,KeyError): pass
    chg = (price - prev) / prev * 100.0
    return {
        "섹터": sec, "티커": sym, "명칭": nm,
        "현재가": round(price, 2), "등락률_%": round(chg, 2),
        "상태": "OK", "시세시각": str(stamp.tz_convert(KST)),
    }


def _parse_us_history_from_result(result: dict) -> pd.Series:
    dates = pd.to_datetime(result["timestamp"], unit="s", utc=True).tz_convert("America/New_York").tz_localize(None).normalize()
    quote = result["indicators"]["quote"][0]
    adj = result["indicators"].get("adjclose", [{}])[0].get("adjclose")
    values = adj if adj is not None and len(adj)==len(dates) else quote["close"]
    closes = pd.Series(values, index=dates, dtype=float).sort_index()
    closes = closes[~closes.index.duplicated(keep="last")].where(lambda x: x > 0)
    if closes.empty:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    # Missing scheduled days must not turn a multi-day change into a one-day return.
    cal = xc.get_calendar("XNYS")
    schedule = cal.schedule.loc[closes.index.min():closes.index.max()]
    session_days = pd.DatetimeIndex(schedule.index).tz_localize(None)
    returns = closes.reindex(session_days).pct_change(fill_method=None)
    out = pd.Series(returns.to_numpy()*100.0,index=pd.DatetimeIndex(schedule["close"])).dropna()
    return out.loc[out.index <= pd.Timestamp.now(tz="UTC")]


def fetch_yahoo_quote(item: tuple) -> dict:
    sec, sym, nm = item
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=5d"
    try:
        r = http_get(url, timeout=(3, 6))
        r.raise_for_status()
        result = r.json()["chart"]["result"][0]
        return _parse_yahoo_quote_from_result(item, result)
    except Exception as e:
        return {"섹터": sec, "티커": sym, "명칭": nm, "현재가": None, "등락률_%": None, "상태": f"ERR({type(e).__name__})"}


def fetch_us_history(symbol: str) -> pd.Series:
    """US-listed daily returns timestamped at the actual regular-session close."""
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?interval=1d&range=5y"
        response = http_get(url, timeout=(3, 7))
        response.raise_for_status()
        result = response.json()["chart"]["result"][0]
        return _parse_us_history_from_result(result)
    except Exception:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))


def fetch_us_chart_bundle(item: tuple) -> tuple[dict, pd.Series]:
    """Long history + explicit session retry; distinguish raw/adjusted/quote data."""
    from freshness import expected_us_close, latest_valid
    from us_close_repair import daily_observation, recover_latest, corroborate_minute_close
    sec, sym, nm = item
    now = pd.Timestamp.now(tz='UTC')
    expected = expected_us_close(now) if sym != 'NQ=F' else None
    history = pd.Series(dtype=float, index=pd.DatetimeIndex([], tz='UTC'))
    quote = {"섹터": sec, "티커": sym, "명칭": nm, "현재가": None, "등락률_%": None, "상태": "ERR(조회실패)"}
    notes=[]; observations=[]; volume_obs={}
    def get(host, span):
        nonlocal volume_obs
        url=f"https://{host}.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&"
        if span in ('explicit','prior'):
            # Do not rely on a relative range/cache boundary at the end of the US day.
            p1=int((expected-pd.Timedelta(days=10)).timestamp()); p2=int(now.timestamp())+1
            if span=='prior':
                # Exclude the latest NY session so the previous bar is the endpoint.
                p2=int(expected.tz_convert('America/New_York').normalize().timestamp())
            url+=f'period1={p1}&period2={p2}'
        else: url+=f'range={span}'
        url+='&includePrePost=false&events=div%2Csplits%2CcapitalGains&includeAdjustedClose=true'
        headers={k:v for k,v in HEADERS.items() if k.lower()!='referer'}
        response=http_get(url,timeout=(3,7),headers={**headers,'Referer':'https://finance.yahoo.com/','Cache-Control':'no-cache','Pragma':'no-cache'})
        response.raise_for_status()
        result=response.json()['chart']['result'][0]
        if span=='prior':
            return result
        if expected is not None:
            if sym in {cfg['etf'][0] for cfg in US_SECTOR_CONFIG.values()}:
                from etf_strategy import daily_volume_observation
                candidate=daily_volume_observation(result,now)
                if candidate.get('ETF거래량') is not None and (not volume_obs or candidate.get('ETF거래량20일배수') is not None): volume_obs=candidate
            observations.append(daily_observation(result,expected,events_requested=True))
        return result
    try:
        result=get('query1','5y')
        history=_parse_us_history_from_result(result)
        try: quote=_parse_yahoo_quote_from_result(item,result)
        except Exception as exc: notes.append('시세:'+type(exc).__name__)
    except Exception as exc: notes.append('5년:'+type(exc).__name__+':'+str(exc)[:160])
    if expected is not None:
        if latest_valid(history,now)!=expected:
            for host,span in [('query2','explicit'),('query1','explicit')]:
                try:
                    result=get(host,span); short=_parse_us_history_from_result(result)
                    if not short.empty: history=history.combine_first(short).sort_index()
                    try:
                        q=_parse_yahoo_quote_from_result(item,result)
                        if pd.Timestamp(q['시세시각']) >= pd.Timestamp(quote.get('시세시각') or '1970-01-01T00:00Z'): quote=q
                    except Exception: pass
                    notes.append(host+': '+('최신 확보' if latest_valid(history,now)==expected else '최신 누락'))
                    if latest_valid(history,now)==expected: break
                except Exception as exc: notes.append(host+':'+type(exc).__name__+':'+str(exc)[:160])
            quote['이력재수집상태']='재수집 성공' if latest_valid(history,now)==expected else '재수집 후 최신 누락'
        else: quote['이력재수집상태']='최초 요청 최신 확보'
        quote['일봉수익률출처']='정규 일봉 수익률' if latest_valid(history,now)==expected else '미확보'
        if latest_valid(history,now)!=expected:
            repair,reference,reason,obs=recover_latest(observations,expected,now)
            quote['최신누락상세']=reason
            quote['마감시세참고수익률_%']=reference
            if repair is None and reference is not None:
                # The quote alone cannot replace a daily bar. Recover only if the
                # last regular-session minute independently matches it within Yahoo.
                try:
                    p1=int((expected-pd.Timedelta(minutes=15)).timestamp()); p2=int(expected.timestamp())
                    url=f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1m&period1={p1}&period2={p2}&includePrePost=false"
                    r=http_get(url,timeout=(3,7),headers={**{k:v for k,v in HEADERS.items() if k.lower()!='referer'},'Referer':'https://finance.yahoo.com/','Cache-Control':'no-cache'})
                    r.raise_for_status(); minute=r.json()['chart']['result'][0]
                    ok,minute_reason=corroborate_minute_close(minute,expected,obs)
                    quote['분봉교차확인']=minute_reason
                    mq=(minute.get('indicators',{}).get('quote') or [{}])[0].get('close') or []
                    for i,stamp in enumerate(minute.get('timestamp') or []):
                        if stamp==int((expected-pd.Timedelta(minutes=1)).timestamp()) and i<len(mq):
                            quote['정규장마지막분봉종가']=mq[i]
                    if quote.get('정규장마지막분봉종가') is not None:
                        quote['분봉마감가격차']=round(float(obs['마감시세원본'])-float(quote['정규장마지막분봉종가']),6)
                    if ok:
                        repair=reference
                        quote['최신누락상세']='정규 일봉 누락 · 정규장 마지막 1분봉과 마감 시세 대조 복구'
                except Exception as exc: quote['분봉교차확인']='분봉 요청 실패: '+type(exc).__name__+': '+str(exc)[:120]
            if repair is not None:
                history.loc[expected]=repair; history=history.sort_index()
                quote['이력재수집상태']='일반 종가 보완 성공'
                quote['일봉수익률출처']=('정규장 마지막 1분봉 보완 · 마감 시세 일치(공식 일봉 미수신)' if reference is not None else '일반 일봉 종가 보완 (기업행사 확인·정규장 마감 시세 일치)')
                if reference is not None: quote['이력재수집상태']='분봉 마감가 보완 성공'
                # Long-range chartPreviousClose is not yesterday's close.
                # Match the regular close and use the verified raw return.
                if quote.get('현재가') is not None and obs.get('마감시세원본') is not None and abs(float(quote['현재가'])-float(obs['마감시세원본'])) <= .01:
                    quote['등락률_%']=round(repair,2)
            elif reference is not None:
                quote['일봉수익률출처']='정규장 마감 시세만 확보 · 참고 전용'
        else:
            obs=observations[-1] if observations else {}
            quote['최신누락상세']='해당 없음'
        quote.update({k:v for k,v in obs.items() if not k.startswith('_')})
        # An archive repair must not bypass a conflicting earlier response.
        quote['보관복구검증']=len(observations)>=2 and all(
            o.get('기업행사조회요청') and not o.get('기업행사주의')
            and o.get('_instrument') in ('ETF','EQUITY') and o.get('마감시세확인')
            and o.get('마감시세원본') == obs.get('마감시세원본')
            and o.get('원본최신일봉종가') == obs.get('원본최신일봉종가') and o.get('원본최신수정종가') == obs.get('원본최신수정종가')
            and o.get('원본직전일봉종가') is None and o.get('원본직전수정종가') is None
            for o in observations)
        if quote['보관복구검증'] and latest_valid(history,now)!=expected:
            try:
                from us_archive_repair import retry_previous
                if retry_previous(sym,history,quote,obs,get('query2','prior'),expected):
                    notes.append('직전 거래일 단독 재수집 성공')
            except Exception as exc:
                notes.append('직전일 재시도: '+type(exc).__name__)
        quote['원본응답수']=len(observations)
        quote['수집확인시각']=str(pd.Timestamp.now(tz='UTC').tz_convert(KST))
        quote['원본응답별상태']=' | '.join(f"봉={o['원본마지막봉일']}·일반={o['원본최신일봉종가']}·수정={o['원본최신수정종가']}" for o in observations)
    else: quote['이력재수집상태']='선물 별도 참고'
    quote['이력수집상세']=' | '.join(notes) or '정상'
    quote.update(volume_obs)
    return quote,history


def fetch_naver_ohlcv(ticker: str, count: int = 800) -> pd.DataFrame | None:
    """기본 800거래일 요청; 실제 응답 길이는 별도 진단."""
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={ticker}&timeframe=day&count={count}&requestType=0"
    try:
        resp = http_get(url, timeout=(3, 6))
        resp.raise_for_status()
        text = resp.content.decode("euc-kr", errors="ignore")
        items = re.findall(r'data="([^"]+)"', text)
        rows = []
        for raw in items:
            parts = raw.split("|")
            if len(parts) >= 6:
                open_v, high_v, low_v, close_v, vol_v = (
                    float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4]), float(parts[5])
                )
                if close_v > 0:
                    if min(open_v, high_v, low_v) <= 0:
                        continue
                    rows.append((parts[0], open_v, high_v, low_v, close_v, vol_v))
        if len(rows) < 60:
            return None
        df = pd.DataFrame(rows, columns=["날짜", "시가", "고가", "저가", "종가", "거래량"])
        df["날짜"] = pd.to_datetime(df["날짜"], format="%Y%m%d")
        df = df.set_index("날짜").sort_index()
        return df[~df.index.duplicated(keep="last")]
    except Exception:
        return None


def fetch_yahoo_ohlcv_backup(ticker: str, suffix: str) -> pd.DataFrame | None:
    alt = ".KQ" if suffix == ".KS" else ".KS"
    for sfx in (suffix, alt):
        sym = f"{ticker}{sfx}"
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=5y"
        try:
            res = http_get(url, timeout=(3, 7)).json()["chart"]["result"][0]
            ts = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert(KST).tz_localize(None)
            q = res["indicators"]["quote"][0]
            df = pd.DataFrame(
                {"시가": q["open"], "고가": q["high"], "저가": q["low"], "종가": q["close"], "거래량": q["volume"]},
                index=ts,
            ).dropna()
            df.index = df.index.normalize()
            df = df[~df.index.duplicated(keep="last")]
            if len(df) >= 60:
                return df
        except Exception:
            continue
    return None


def missing_investor(reason="수급조회대기", source="-", **diagnostics):
    base = {
        "수급상태": reason, "수급점수": None, "수급방향": None,
        "외인3일": None, "기관3일": None, "순매수일수": None,
        "외인1일": None, "기관1일": None, "외인5일": None, "기관5일": None, "외인10일": None, "기관10일": None,
        "외인순매수일수": None, "기관순매수일수": None,
        "수급기준일": None, "수급일자목록": None,
        "수급지연거래일": None, "수급출처": source,
        "수급응답최신일": diagnostics.get("수급응답최신일"),
        "수급응답행수": diagnostics.get("수급응답행수", 0),
        "수급완전행수": diagnostics.get("수급완전행수", 0),
        "수급조회경로": diagnostics.get("수급조회경로", "-"),
        "수급오류요약": diagnostics.get("수급오류요약", ""),
        "수급가격일자샘플": diagnostics.get("수급가격일자샘플"),
        "수급응답일자샘플": diagnostics.get("수급응답일자샘플"),
        "시총_억": diagnostics.get("시총_억"),
    }
    return base


_INV_DATE_KEYS = ("bizdate", "bizDate", "localTradedAt", "localDate", "date",
                   "tradeDate", "tradingDate", "businessDate", "baseDate", "trdDd",
                   "tradeDt", "tradedAt", "tradingDateTime")
_INV_FOREIGN_KEYS = ("foreignerPureBuyQuant", "foreignPureBuyQuant",
                     "foreignerNetBuyQuant", "foreignNetBuyQuant",
                     "foreignerNetBuyQuantity", "foreignNetBuyQuantity",
                     "foreignerNetBuyQty", "foreignNetBuyQty", "frgnNetBuyQuant")
_INV_ORG_KEYS = ("organPureBuyQuant", "organizationPureBuyQuant",
                 "institutionPureBuyQuant", "organNetBuyQuant",
                 "organizationNetBuyQuant", "institutionNetBuyQuant",
                 "organizationNetBuyQuantity", "institutionNetBuyQuantity",
                 "organNetBuyQuantity", "organNetBuyQty", "institutionNetBuyQty")


def _investor_date_key(value):
    if value is None:
        return None
    raw = str(value).strip()
    digits = re.sub(r"\D", "", raw)
    # Date-only numeric values are YYYYMMDD. Do not misread 10/13-digit epochs as dates.
    if len(digits) == 8:
        try:
            return pd.Timestamp(digits).strftime("%Y%m%d")
        except Exception:
            return None
    if len(digits) in (10, 13) and raw.replace(".", "", 1).isdigit():
        try:
            unit = "s" if len(digits) == 10 else "ms"
            return pd.to_datetime(int(digits), unit=unit, utc=True).tz_convert(KST).strftime("%Y%m%d")
        except Exception:
            return None
    if len(digits) > 8:
        try:
            return pd.Timestamp(digits[:8]).strftime("%Y%m%d")
        except Exception:
            pass
    try:
        return pd.Timestamp(raw).strftime("%Y%m%d")
    except Exception:
        return None


def _investor_number(value):
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return None
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return int(value) if np.isfinite(value) else None
    raw = str(value).strip().replace(",", "").replace("−", "-").replace("＋", "+")
    if raw in ("", "-", "—", "N/A", "null", "None"):
        return None
    negative = raw.startswith("(") and raw.endswith(")")
    match = re.search(r"[+-]?\d+(?:\.\d+)?", raw)
    if not match:
        return None
    try:
        number = int(float(match.group(0)))
        return -abs(number) if negative else number
    except Exception:
        return None


def _extract_investor_rows(payload):
    """Extract partial or complete dated foreign/institution net-buy quantities."""
    found = {}

    def visit(node):
        if isinstance(node, dict):
            date_value = next((node.get(k) for k in _INV_DATE_KEYS if node.get(k) not in (None, "")), None)
            f_raw = next((node.get(k) for k in _INV_FOREIGN_KEYS if node.get(k) is not None), None)
            o_raw = next((node.get(k) for k in _INV_ORG_KEYS if node.get(k) is not None), None)
            date_key = _investor_date_key(date_value)
            f_value, o_value = _investor_number(f_raw), _investor_number(o_raw)
            if date_key and (f_value is not None or o_value is not None):
                row = found.setdefault(date_key, {"외인": None, "기관": None})
                if row["외인"] is None and f_value is not None:
                    row["외인"] = f_value
                if row["기관"] is None and o_value is not None:
                    row["기관"] = o_value
            for value in node.values():
                if isinstance(value, (dict, list)):
                    visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(payload)
    return found



def _parse_kr_eok(raw_val) -> float | None:
    """네이버 시가총액 문자열('345조 1,234억', '8,520억') 또는 숫자를 억 원 단위 float로 변환."""
    if raw_val is None:
        return None
    if isinstance(raw_val, (int, float, np.integer, np.floating)):
        v = float(raw_val)
        if not np.isfinite(v) or v <= 0:
            return None
        if v >= 1e10:
            return round(v / 1e8, 1)
        return round(v, 1)
    s = str(raw_val).strip().replace(",", "").replace("원", "").strip()
    if not s:
        return None
    if "조" in s or "억" in s:
        jo = 0.0
        eok = 0.0
        m_jo = re.search(r"(\d+(?:\.\d+)?)\s*조", s)
        m_eok = re.search(r"(\d+(?:\.\d+)?)\s*억", s)
        if m_jo:
            jo = float(m_jo.group(1))
        if m_eok:
            eok = float(m_eok.group(1))
        total = jo * 10000.0 + eok
        return round(total, 1) if total > 0 else None
    m_num = re.search(r"(\d+(?:\.\d+)?)", s)
    if m_num:
        v = float(m_num.group(1))
        if not np.isfinite(v) or v <= 0:
            return None
        if v >= 1e10:
            return round(v / 1e8, 1)
        return round(v, 1)
    return None


def _extract_market_cap_eok(payload) -> float | None:
    """이미 수신한 네이버 integration/basic JSON에서 시가총액(억 원)을 추가 호출 없이 추출."""
    found = [None]

    def visit(node):
        if found[0] is not None:
            return
        if isinstance(node, dict):
            code_k = str(node.get("code") or "").strip().lower()
            key_k = str(node.get("key") or "").strip()
            if code_k in ("marketvalue", "marketcap", "mktcap") or key_k in ("시총", "시가총액"):
                val = _parse_kr_eok(node.get("value") or node.get("val"))
                if val is not None:
                    found[0] = val
                    return
            for direct_k in ("marketValueHangeul", "marketValue", "marketCap", "mktCap"):
                if direct_k in node and node.get(direct_k) not in (None, ""):
                    val = _parse_kr_eok(node.get(direct_k))
                    if val is not None:
                        found[0] = val
                        return
            for v in node.values():
                if isinstance(v, (dict, list)):
                    visit(v)
        elif isinstance(node, list):
            for v in node:
                visit(v)

    visit(payload)
    return found[0]


def fetch_naver_market_cap_eok(ticker: str) -> float | None:
    """integration 응답에 시총이 누락된 경우에만 사용하는 경량 백업 조회."""
    for url in (
        f"https://m.stock.naver.com/api/stock/{ticker}/basic",
        f"https://m.stock.naver.com/api/stock/{ticker}/integration",
    ):
        try:
            r = http_get(url, timeout=(2.5, 4))
            if r.ok:
                val = _extract_market_cap_eok(r.json())
                if val is not None:
                    return val
        except Exception:
            continue
    return None


def _complete_investor_row(row):
    return (row.get("외인") is not None and row.get("기관") is not None)


def fetch_naver_investor_3d(ticker: str, dates) -> dict:
    """Collect investor flows from current Naver public endpoints.

    The freshest response is selected rather than stopping at the first non-empty
    endpoint. A one-trading-session publication lag is accepted and displayed as
    stale; the flow window is aligned to the actual investor-data date, never
    relabelled as the latest price date.
    """
    price_keys = []
    try:
        for d in dates:
            key = pd.Timestamp(d).strftime("%Y%m%d")
            if key not in price_keys:
                price_keys.append(key)
        price_keys = sorted(price_keys)
        if len(price_keys) < 3:
            return missing_investor("수급 비교용 가격일 3개 미만",
                                    수급가격일자샘플=price_keys[-8:])

        latest_price = price_keys[-1]
        # Current Naver API catalog documents the front-api trend/integration
        # endpoints and the domestic detail trend endpoint. Older public paths
        # remain fallbacks, not the only source.
        urls = [
            ("Naver front-api integration",
             f"https://m.stock.naver.com/front-api/stock/domestic/integration?code={ticker}&endType=stock"),
            ("Naver front-api trend",
             f"https://m.stock.naver.com/front-api/stock/domestic/trend?code={ticker}"),
            ("Naver stock integration",
             f"https://m.stock.naver.com/api/stock/{ticker}/integration"),
            ("Naver domestic detail trend",
             f"https://m.stock.naver.com/api/domestic/detail/{ticker}/trend?tradeType=KRX&startIdx=0&pageSize=20"),
            ("Naver investor-trend v2",
             f"https://m.stock.naver.com/api/stockSecurity/investor-trend/v2/domestic/{ticker}?exchangeType=all&size=20"),
        ]
        merged = {}
        used_labels = []
        attempts = []
        stop_reason = None
        market_cap_eok = None

        for label, url in urls:
            try:
                resp = http_get(url, timeout=(3, 5))
                if resp.status_code in (403, 429):
                    attempts.append(f"{label}: HTTP {resp.status_code}")
                    stop_reason = f"HTTP {resp.status_code} 접근 제한 — 추가 요청 중단"
                    break
                resp.raise_for_status()
                payload_json = resp.json()
                if market_cap_eok is None:
                    market_cap_eok = _extract_market_cap_eok(payload_json)
                candidate = _extract_investor_rows(payload_json)
                if not candidate:
                    attempts.append(f"{label}: 수급 행 없음")
                    continue
                used_labels.append(label)
                attempts.append(f"{label}: {max(candidate)} / {len(candidate)}행")
                # Keep the first non-null value per field/date, but merge missing
                # fields from later endpoints. This prevents one partial endpoint
                # from erasing the other investor's value.
                for day, values in candidate.items():
                    row = merged.setdefault(day, {"외인": None, "기관": None, "출처": []})
                    for field in ("외인", "기관"):
                        if row[field] is None and values.get(field) is not None:
                            row[field] = values[field]
                    if label not in row["출처"]:
                        row["출처"].append(label)

                # Stop early only when the latest price date has a complete row
                # and the three most recent price sessions are complete.
                if latest_price in merged and _complete_investor_row(merged[latest_price]):
                    idx = price_keys.index(latest_price)
                    recent3 = price_keys[max(0, idx-2):idx+1]
                    if len(recent3) == 3 and all(k in merged and _complete_investor_row(merged[k]) for k in recent3):
                        break
            except Exception as exc:
                attempts.append(f"{label}: {type(exc).__name__}")
                continue

        if market_cap_eok is None and not stop_reason:
            market_cap_eok = fetch_naver_market_cap_eok(ticker)
        response_dates = sorted(merged)
        complete_dates = [k for k in response_dates if _complete_investor_row(merged[k])]
        source_used = " + ".join(used_labels) if used_labels else "-"
        diagnostics = {
            "수급응답최신일": response_dates[-1] if response_dates else None,
            "수급응답행수": len(response_dates),
            "수급완전행수": len(complete_dates),
            "수급조회경로": " | ".join(attempts),
            "수급오류요약": stop_reason or " / ".join(attempts[-3:]),
            "수급가격일자샘플": price_keys[-8:],
            "수급응답일자샘플": response_dates[-8:],
            "시총_억": market_cap_eok,
        }

        matched_indices = [i for i, key in enumerate(price_keys)
                           if key in merged and _complete_investor_row(merged[key])]
        if not matched_indices:
            partial = sum(1 for k in response_dates if merged[k].get("외인") is not None or merged[k].get("기관") is not None)
            if stop_reason:
                reason = stop_reason
            elif complete_dates:
                reason = (f"수급 기준일 불일치 (가격 최신 {latest_price}, "
                          f"응답 최신 {response_dates[-1]}; 가격일자와 공통 날짜 없음)")
            else:
                reason = (f"외인·기관 동시 데이터 없음 (가격 최신 {latest_price}, "
                          f"응답 최신 {response_dates[-1] if response_dates else '없음'}, 부분행 {partial})")
            return missing_investor(reason, source_used, **diagnostics)

        last_idx = matched_indices[-1]
        lag = len(price_keys) - 1 - last_idx
        if lag > 1:
            return missing_investor(
                f"수급 데이터 지연 ({lag}거래일; 가격 최신 {latest_price}, 응답 최신 {response_dates[-1]})",
                source_used, **diagnostics)
        if last_idx < 2:
            return missing_investor("수급 연속 3거래일 부족", source_used, **diagnostics)

        keys3 = price_keys[last_idx-2:last_idx+1]
        if not all(k in merged and _complete_investor_row(merged[k]) for k in keys3):
            return missing_investor(
                f"수급 최근 3거래일 연속 행 부족 (수급 최신 {price_keys[last_idx]})",
                source_used, **diagnostics)

        f3_rows = [merged[k]["외인"] for k in keys3]
        o3_rows = [merged[k]["기관"] for k in keys3]
        fs, os = sum(f3_rows), sum(o3_rows)
        total = fs + os
        positive_days = sum(a+b > 0 for a,b in zip(f3_rows,o3_rows))
        if fs > 0 and os > 0:
            base, label = 6, "🤝 외인·기관 동반매수"
        elif fs > 0 and os < 0:
            base, label = (3 if total > 0 else 1), "🌍 외국인 매수·기관 매도"
        elif os > 0 and fs < 0:
            base, label = (3 if total > 0 else 1), "🏛️ 기관 매수·외국인 매도"
        elif fs > 0:
            base, label = 3, "🌍 외국인 순매수 우위"
        elif os > 0:
            base, label = 3, "🏛️ 기관 순매수 우위"
        elif fs < 0 and os < 0:
            base, label = 0, "🔻 외인·기관 동반매도"
        elif total < 0:
            base, label = 0, "🔻 합산 순매도"
        else:
            base, label = 0, "⚖️ 수급 중립"
        direction = 10 if fs > 0 and os > 0 else (5 if total > 0 else (-5 if total < 0 else 0))

        keys5 = price_keys[last_idx-4:last_idx+1] if last_idx >= 4 else []
        if len(keys5) == 5 and all(k in merged and _complete_investor_row(merged[k]) for k in keys5):
            f5 = sum(merged[k]["외인"] for k in keys5)
            o5 = sum(merged[k]["기관"] for k in keys5)
        else:
            f5 = o5 = None
        keys10 = price_keys[last_idx-9:last_idx+1] if last_idx >= 9 else []
        f10 = sum(merged[k]["외인"] for k in keys10) if len(keys10)==10 and all(k in merged and _complete_investor_row(merged[k]) for k in keys10) else None
        o10 = sum(merged[k]["기관"] for k in keys10) if f10 is not None else None
        used_dates = keys3
        used_sources = sorted({src for k in used_dates for src in merged[k].get("출처", [])})
        source_used = " + ".join(used_sources) if used_sources else source_used
        delay_text = f" (확정 수급 {lag}거래일 지연)" if lag else ""
        return {
            "수급상태": label + delay_text,
            "수급점수": base + (4 if positive_days >= 2 and total > 0 else 0),
            "수급방향": direction,
            "외인3일": fs, "기관3일": os, "순매수일수": positive_days,
            "외인1일": f3_rows[-1], "기관1일": o3_rows[-1],
            "외인5일": f5, "기관5일": o5, "외인10일": f10, "기관10일": o10,
            "외인순매수일수": sum(x > 0 for x in f3_rows),
            "기관순매수일수": sum(x > 0 for x in o3_rows),
            "수급기준일": pd.Timestamp(keys3[-1]).strftime("%Y-%m-%d"),
            "수급일자목록": [pd.Timestamp(k).strftime("%Y-%m-%d") for k in keys3],
            "수급지연거래일": lag, "수급출처": source_used,
            **diagnostics,
        }
    except Exception as exc:
        return missing_investor(f"수급 처리 실패 ({type(exc).__name__})")


def calc_nq_kospi_correlation(days: int = 20, pre_nq_returns: pd.Series | None = None) -> dict:
    try:
        def get_daily_ret(sym):
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=3mo"
            res = http_get(url, timeout=(3, 6)).json()["chart"]["result"][0]
            ts = pd.to_datetime(res["timestamp"], unit="s").normalize()
            closes = pd.Series(res["indicators"]["quote"][0]["close"], index=ts).dropna()
            return closes[~closes.index.duplicated(keep="last")].pct_change().dropna()

        if pre_nq_returns is not None and len(pre_nq_returns) >= days:
            idx = pd.DatetimeIndex(pd.to_datetime(pre_nq_returns.index, utc=True)).tz_convert("America/New_York").tz_localize(None).normalize()
            r_nq = pd.Series(pre_nq_returns.to_numpy(dtype=float) / 100.0, index=idx)
            r_nq = r_nq[~r_nq.index.duplicated(keep="last")]
        else:
            r_nq = get_daily_ret("NQ=F")
        r_ks = get_daily_ret("^KS11")
        merged = pd.concat([r_nq.rename("NQ"), r_ks.rename("KS")], axis=1).dropna()
        corr_20 = float(merged.tail(days)["NQ"].corr(merged.tail(days)["KS"]))
        if not np.isfinite(corr_20) or len(merged) < days:
            return {"상관계수_20일": None, "동조화판정": "표본 부족/상관 미확인"}
        status = (
            "동일 날짜 양의 상관(선행 미검증)" if corr_20 >= 0.35
            else ("동일 날짜 약한 양의 상관" if corr_20 >= 0.20 else "동일 날짜 낮은/음의 상관")
        )
        return {"상관계수_20일": round(corr_20, 3), "동조화판정": status}
    except Exception:
        return {"상관계수_20일": None, "동조화판정": "조회실패"}
