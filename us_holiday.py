"""US-only observations. No ledger writes or integrated score updates."""
from concurrent.futures import ThreadPoolExecutor
import json
import math
import pandas as pd
import exchange_calendars as xc
from freshness import expected_us_close, fmt, latest_valid, sector_reference
from research_archive import Remote, ArchiveError, canonical, jsonable, BUCKET
from universe import US_WATCHLIST, US_SECTOR_CONFIG, KR_UNIVERSE

def route(mode,now,cron):
    if mode=='us':
        return True
    if mode!='scan':
        return False
    if cron=='30 22 * * 5':
        return True
    day=now.tz_convert('Asia/Seoul').strftime('%Y-%m-%d')
    return not xc.get_calendar('XKRX').is_session(day)

def session(end):
    return str(end.tz_convert('America/New_York').date())

def key(end):
    return 'us-only/v1/'+session(end)+'.json'

def validate(data,end):
    if data['close']!=fmt(end) or data['session']!=session(end):
        raise ValueError('Wrong US date')
    rows=data['rows']
    if len(rows)!=len(US_SECTOR_CONFIG) or {r['섹터'] for r in rows}!=set(US_SECTOR_CONFIG):
        raise ValueError('Invalid sector set')
    for r in rows:
        if not 0<=r['추세·확산 /8']<=8 or not math.isfinite(r['당일 %']):
            raise ValueError('Invalid sector score')
    if not math.isfinite(data['returns']['SPY']):
        raise ValueError('Missing SPY')
    return data

def read(remote,end):
    resp=remote.req('GET','/object/authenticated/'+BUCKET+'/'+key(end))
    if resp.status_code in (400,404):
        return None
    if resp.status_code!=200:
        raise ArchiveError('US read HTTP '+str(resp.status_code))
    return validate(json.loads(resp.content),end)

def calculate(histories,now):
    from linkage_engine import _build_us_sector_basket_series
    end=expected_us_close(now)
    returns={k:float(h.loc[end]) for k,h in histories.items() if latest_valid(h,now)==end}
    if 'SPY' not in returns:
        raise ValueError('SPY missing for '+session(end))
    rows=[]
    for sector in US_SECTOR_CONFIG:
        panel,_=_build_us_sector_basket_series(sector,histories)
        if panel.empty or end not in panel.index:
            continue
        info=sector_reference(panel,now)
        score=info['미국참고기초배점8']
        if info['미국참고종가시각']!=fmt(end) or score is None:
            continue
        row=panel.loc[end]
        rows.append({'섹터':sector,'추세·확산 /8':score,'당일 %':round(float(row.US),3),
                     'SPY 대비 %p':round(float(row.US)-returns['SPY'],3),'기업 수':int(row['US구성수'])})
    if len(rows)!=len(US_SECTOR_CONFIG):
        missing=set(US_SECTOR_CONFIG)-{r['섹터'] for r in rows}
        raise ValueError('Incomplete US sectors '+','.join(sorted(missing)))
    return validate(dict(session=session(end),close=fmt(end),asof=now.isoformat(),
                         rows=rows,returns=returns),end)

def collect(now,cfg):
    started=pd.Timestamp.now(tz='UTC')
    from data_fetcher import fetch_us_chart_bundle
    from us_archive_repair import recover_scan
    items={t[1]:t for t in US_WATCHLIST if t[0]!='매크로' or t[1]=='SPY'}
    items.setdefault('SPY',('매크로','SPY','S&P 500'))
    items.pop('NQ=F',None)
    histories={}
    quotes=[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for sym,(quote,hist) in zip(items,pool.map(fetch_us_chart_bundle,items.values())):
            histories[sym]=hist.loc[hist.index<=expected_us_close(now)].copy()
            quotes.append(quote)
    recover_scan(histories,quotes,now,KR_UNIVERSE,cfg)
    print('US_COVERAGE',sum(latest_valid(h,now)==expected_us_close(now) for h in histories.values()),len(items))
    result=calculate(histories,now)
    result['scan_clock']={'start':started.isoformat(),'finish':pd.Timestamp.now(tz='UTC').isoformat()}
    return result

def publish(remote,now,cfg,fetch=collect):
    end=expected_us_close(now)
    remote.check()
    existing=read(remote,end)
    if existing:
        print('US_ONLY_EXISTS',session(end),fmt(end))
        return existing
    data=validate(fetch(now,cfg),end)
    raw=canonical(jsonable(data))
    saved,created=remote.put(key(end),raw,'application/json')
    if created and saved!=raw:
        raise ArchiveError('US snapshot verification failed')
    result=validate(json.loads(saved),end)
    print('US_ONLY_OK',session(end),fmt(end),len(result['rows']),'sectors')
    return result

def main(now):
    import os
    cfg={k:os.environ[k] for k in ('QUANT_SUPABASE_URL','QUANT_SUPABASE_KEY')}
    remote=Remote(cfg['QUANT_SUPABASE_URL'],cfg['QUANT_SUPABASE_KEY'])
    try:
        print('US_ONLY_START',fmt(expected_us_close(now)),'no ledger update')
        publish(remote,now,cfg)
    except ValueError as exc:
        if str(exc).startswith(('SPY missing','Incomplete US sectors')):
            print('::error::'+str(exc))
        raise
    finally:
        remote.session.close()

def display(st,cfg,base,scored=True):
    now=pd.Timestamp.now(tz='UTC')
    end=expected_us_close(now)
    if base==fmt(end) and scored:
        return
    remote=None
    try:
        remote=Remote(cfg['QUANT_SUPABASE_URL'],cfg['QUANT_SUPABASE_KEY'])
        remote.check()
        data=read(remote,end)
    except Exception as exc:
        st.warning('미국 전용 자료 조회 실패 · '+type(exc).__name__+' · 기존 통합 자료는 유지됩니다.')
        return
    finally:
        if remote is not None:
            remote.session.close()
    if not data:
        st.caption('미국 '+session(end)+' 종가 대기 · 상단 전체 시세·연구 재스캔으로 다시 확인하세요')
        return
    st.markdown('#### 미국 산업 최신 흐름 · '+data['session']+' 미국 거래일')
    st.caption(data['close']+' 마감 · 대표기업 수익률 중앙값 · 추세 5점과 확산 3점 · 시차와 종목 점수 미반영')
    frame=pd.DataFrame(data['rows']).sort_values('추세·확산 /8',ascending=False)
    frame=frame[['섹터','추세·확산 /8','당일 %','SPY 대비 %p','기업 수']]
    st.dataframe(frame.head(3),hide_index=True)
    with st.expander('미국 전체 섹터 보기'):
        st.dataframe(frame,hide_index=True)
    st.caption('아래 통합 분석의 미국 기준은 '+str(base or '미확인')+'입니다.')
