"""Recover a single missing prior US daily bar from a verified earlier scan."""
import json
import math
import pandas as pd
import exchange_calendars as xc
from freshness import expected_us_close, fmt, latest_valid, utc
from us_close_repair import _number, _matches


def load_prior(remote, universe, end):
    from archive_view import latest, read_entry
    # Ignore all scans at or after this close, including failed reruns.
    _, m = latest(remote, universe, now=end-pd.Timedelta(seconds=1), days=7)
    def field(key):
        return json.loads(read_entry(remote, m['files']['scan/'+key+'.json']))
    return field('us_freshness'), field('research_us_return_history')


def daily_pair(q, old, day, prior):
    if not old or old.get('수집미국확정종가') != fmt(prior):
        return None
    if any(q.get(k) is not None for k in ('원본직전일봉종가','원본직전수정종가')):
        return None
    if q.get('기업행사조회요청') is not True or q.get('기업행사주의') is not False:
        return None
    if not q.get('마감시세확인') or not day <= utc(q['마감시세시각']) <= day+pd.Timedelta(minutes=15):
        return None
    closes=[]
    for row,date in ((old,prior),(q,day)):
        if row.get('원본마지막봉일') != str(date.tz_convert('America/New_York').date()):
            return None
        price=_number(row.get('원본최신일봉종가'))
        adj=_number(row.get('원본최신수정종가'))
        if not price or not adj or not _matches(price,adj):
            return None
        closes.append(price)
    if not _matches(closes[1],_number(q.get('마감시세원본'))):
        return None
    replies=q.get('원본응답별상태','').split(' | ')
    if q.get('보관복구검증') is False or len(replies)<2 or len(replies)!=q.get('원본응답수') or len(set(replies))!=1:
        return None
    return closes


def restore(histories, quotes, asof, load):
    end=expected_us_close(asof)
    if end is None:
        return 0
    cal=xc.get_calendar('XNYS')
    date=pd.Timestamp(end.tz_convert('America/New_York').date())
    p=cal.previous_session(date)
    prior=cal.session_close(p)
    anchor=cal.session_close(cal.previous_session(p))
    needed=[q for q in quotes if q.get('티커') in histories and q['티커']!='NQ=F'
            and q.get('원본최신봉존재') and q.get('원본직전일봉종가') is None
            and latest_valid(histories[q['티커']],asof)==anchor]
    if not needed:
        return 0
    fresh, returns=load(end)
    saved={r['티커']:r for r in fresh}
    count=0
    for q in needed:
        sym=q['티커']
        try:
            pair=daily_pair(q,saved.get(sym),end,prior)
            if not pair:
                continue
            h=histories[sym]
            if prior in h.index or end in h.index or not h.index.is_unique:
                continue
            prev,cur=pair
            records=returns[sym][-2:]
            if [utc(r['index']) for r in records] != [anchor,prior]:
                continue
            check,ret=[float(r['value']) for r in records]
            if not math.isclose(check,float(h.loc[anchor]),abs_tol=0.0001) or not math.isfinite(ret) or ret<=-100:
                continue
            value=(cur/prev-1)*100
            repaired=h.copy()
            repaired.loc[prior]=ret
            repaired.loc[end]=value
            histories[sym]=repaired.sort_index()
            q.update({'등락률_%':round(value,2),'이력재수집상태':'저장 일봉 보완 성공',
                      '일봉수익률출처':'직전 거래일 보관 종가 + 당일 일봉·마감시세 대조',
                      '최신누락상세':f'{fmt(prior)} 보관 종가 {prev:g} 및 직전 수익률 복구'})
            count+=1
        except (KeyError,TypeError,ValueError,IndexError,OverflowError):
            continue
    return count


def market_cache():
    from pathlib import Path
    return json.loads(Path(__file__).with_name('us_daily_cache.json').read_text(encoding='utf-8'))


def cached_prior(end):
    data=market_cache()
    if end!=utc(data['end']):
        return [],{}
    prior=utc(data['prior'])
    rows=[]
    returns={}
    for sym,(price,adj) in data['prices'].items():
        rows.append({'티커':sym,'수집미국확정종가':fmt(prior),
            '원본마지막봉일':str(prior.tz_convert('America/New_York').date()),
            '원본최신일봉종가':price,'원본최신수정종가':adj})
        returns[sym]=[{'index':t,'value':v} for t,v in data['series'][sym] if utc(t)<=prior]
    return rows,returns


def reference_scores(expected):
    # Display only. Never feed this reference into ranking, orders, or research.
    from linkage_engine import _build_us_sector_basket_series
    from universe import US_SECTOR_CONFIG
    from freshness import sector_reference
    data=market_cache()
    end=utc(data['end'])
    if fmt(end)!=expected:
        return {}
    hist={k:pd.Series([v for t,v in seq],index=pd.to_datetime([t for t,v in seq],utc=True))
          for k,seq in data['series'].items()}
    scores={}
    for sector in US_SECTOR_CONFIG:
        panel,_=_build_us_sector_basket_series(sector,hist)
        info=sector_reference(panel,end)
        if info['미국참고종가시각']==expected and info['미국참고기초배점8'] is not None:
            scores[sector]=info['미국참고기초배점8']
    return scores


def recover_scan(histories, quotes, asof, universe, cfg):
    def load(end):
        from research_archive import Remote
        remote=Remote(cfg['QUANT_SUPABASE_URL'],cfg['QUANT_SUPABASE_KEY'])
        try:
            return load_prior(remote, universe, end)
        finally:
            remote.session.close()
    count=0
    for label,source in [('CACHE',cached_prior),('ARCHIVE',load)]:
        if label=='ARCHIVE' and not (cfg and cfg.get('QUANT_SUPABASE_URL') and cfg.get('QUANT_SUPABASE_KEY')):
            continue
        try:
            n=restore(histories,quotes,asof,source)
            count+=n
            print('US_RECOVERY',label,n)
        except Exception as exc:
            print('US_RECOVERY_UNAVAILABLE',label,type(exc).__name__)
    try:
        count+=fill_verified_sessions(histories,quotes,asof)
    except (ValueError,KeyError,TypeError,OSError,IndexError) as exc:
        print('US_DAILY_CHECK_FAILED',type(exc).__name__)
    return count


def retry_previous(sym,history,quote,obs,result,end):
    from data_fetcher import _parse_us_history_from_result
    from us_close_repair import daily_observation
    if (result.get('meta') or {}).get('symbol')!=sym:
        return False
    cal=xc.get_calendar('XNYS')
    prior=cal.session_close(cal.previous_session(pd.Timestamp(end.tz_convert('America/New_York').date())))
    anchor=cal.session_close(cal.previous_session(pd.Timestamp(prior.tz_convert('America/New_York').date())))
    if anchor not in history or prior in history or end in history:
        return False
    old=daily_observation(result,prior,events_requested=True)
    if old.get('원본마지막봉일')!=str(prior.tz_convert('America/New_York').date()):
        return False
    prices=[_number(r.get('원본최신일봉종가')) for r in (old,obs)]
    if any(v is None for v in prices) or not all(_matches(p,_number(r.get('원본최신수정종가'))) for p,r in zip(prices,(old,obs))):
        return False
    if not _matches(prices[1],obs.get('마감시세원본')) or not obs.get('마감시세확인'):
        return False
    if obs.get('_meta_previous') is not None and not _matches(prices[0],obs['_meta_previous']):
        return False
    r=_parse_us_history_from_result(result)
    if anchor not in r or prior not in r or not math.isclose(r.loc[anchor],history.loc[anchor],abs_tol=0.0001):
        return False
    if not math.isfinite(r.loc[prior]) or r.loc[prior]<=-100:
        return False
    value=(prices[1]/prices[0]-1)*100
    history.loc[prior]=r.loc[prior]
    history.loc[end]=value
    history.sort_index(inplace=True)
    quote.update({'등락률_%':round(value,2),'이력재수집상태':'직전 거래일 단독 보완 성공',
                  '일봉수익률출처':'직전일 별도 조회 + 당일 일봉·마감시세 대조',
                  '최신누락상세':fmt(prior)+' 직전 거래일 단독 조회 성공'})
    return True


def fill_verified_sessions(histories, quotes, asof):
    """Use the dated daily series only for a matching close with overlapping prices."""
    data=market_cache()
    end=expected_us_close(asof)
    if end!=utc(data['end']):
        return 0
    prior=utc(data['prior'])
    n=0
    for q in quotes:
        sym=q.get('티커')
        if sym not in data['prices'] or sym not in histories:
            continue
        h=histories[sym]
        if h.empty or not h.index.is_unique or end in h.index or q.get('기업행사주의') is not False:
            continue
        if not q.get('기업행사조회요청') or not q.get('마감시세확인') or q.get('보관복구검증') is False:
            continue
        if not q.get('마감시세시각') or not end<=utc(q['마감시세시각'])<=end+pd.Timedelta(minutes=15):
            continue
        if q.get('원본마지막봉일')!=str(end.tz_convert('America/New_York').date()):
            continue
        saved={utc(t):float(v) for t,v in data['series'][sym]}
        if end not in saved or prior not in saved:
            continue
        prev=float(data['prices'][sym][0])
        close=prev*(1+saved[end]/100)
        if not all(_matches(_number(q.get(k)),close) for k in ('원본최신일봉종가','원본최신수정종가','마감시세원본')):
            continue
        if any(q.get(k) is not None and not _matches(_number(q[k]),prev) for k in ('원본직전일봉종가','원본직전수정종가')):
            continue
        overlap=sorted(t for t in saved if t in h.index and t<=prior)
        if len(overlap)<5 or not all(math.isclose(h.loc[t],saved[t],abs_tol=.0001) for t in overlap[-5:]):
            continue
        anchor=sorted(saved)[-3]
        if anchor not in overlap or latest_valid(h,asof) not in (anchor,prior):
            continue
        updated=h.copy()
        if prior not in updated.index:
            updated.loc[prior]=saved[prior]
        updated.loc[end]=saved[end]
        histories[sym]=updated.sort_index()
        q.update({'등락률_%':round(saved[end],2),'이력재수집상태':'일봉 대조 보완 성공',
                  '일봉수익률출처':'보관 일봉과 최근 5개 수익률 및 당일 종가 일치',
                  '최신누락상세':fmt(end)+' 일봉 검증 복구'})
        n+=1
    return n
