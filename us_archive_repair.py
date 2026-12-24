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


def recover_scan(histories, quotes, asof, universe, cfg):
    if not cfg or not cfg.get('QUANT_SUPABASE_URL') or not cfg.get('QUANT_SUPABASE_KEY'):
        return 0
    def load(end):
        from research_archive import Remote
        remote=Remote(cfg['QUANT_SUPABASE_URL'],cfg['QUANT_SUPABASE_KEY'])
        try:
            return load_prior(remote, universe, end)
        finally:
            remote.session.close()
    try:
        n=restore(histories,quotes,asof,load)
        print('US_ARCHIVE_RECOVERED',n)
        return n
    except Exception as exc:
        print('US_ARCHIVE_UNAVAILABLE',type(exc).__name__)
        return 0
