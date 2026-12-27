"""Fill old observation columns only. Never generate a past forward signal."""
from pathlib import Path
import json
import pandas as pd
from rq100 import CLOSED
from rq328 import features
from backtest_research import valid_bars
import rotation_refresh as rr

def calculate(charts,universe,rot,days,idx):
    cal=rr.xc.get_calendar('XKRX')
    dates=cal.sessions_in_range(pd.Timestamp(min(days))-pd.Timedelta(days=160),max(days)).strftime('%Y-%m-%d')
    dates=dates[~dates.isin(CLOSED)]
    bars={}
    for _,code,*_ in universe:
        raw=pd.DataFrame(charts.get(code,[]))
        if not {'date','open','high','low','close','volume'}<=set(raw):
            bars[code]=pd.DataFrame(index=dates,columns=['close','volume'],dtype=float)
            continue
        b=raw.set_index('date')
        b=b[~b.index.duplicated(keep=False)].reindex(dates)
        bars[code]=b.where(valid_bars(b))
    x=features(bars,universe,idx,rot[rot.date<=max(days)])
    x=x[x.date.isin(days)]
    return json.loads(x.to_json(orient='records'))

def indices():
    parts={}
    for name,symbol in [('KOSPI','%5EKS11'),('KOSDAQ','%5EKQ11')]:
        try:
            parts[name]=rr.index(symbol)
        except Exception:
            try:
                v=rr.fetch_naver_ohlcv(name,300)['종가'].copy()
                v.index=v.index.strftime('%Y-%m-%d')
                parts[name]=v
            except Exception:
                continue
    return pd.DataFrame(parts)

def fill(obs,rows):
    lookup={(r['date'],r['code']):r for r in rows}
    for d,group in obs.items():
        for row in group:
            for k,v in lookup.get((d,row['code']),{}).items():
                if k not in ('date','code') and v is not None and row.get(k) is None:
                    row[k]=v

def repair(st,root,rot,observations,cfg):
    days=sorted(d for d,rows in observations.items() if any('pre60' not in row for row in rows))
    if not days:return
    subset={d:observations[d] for d in days}
    state=st.session_state
    snap=state.get('quant_view_snapshot') or {}
    scan=snap.get('data') or {}
    archive=state.get('quant_archive_view') or {}
    token=(tuple(days),scan.get('updated_at'),archive.get('path'))
    cached=state.get('rq_detail_repair',{})
    if cached.get('token')!=token:
        try:
            with st.spinner('이전 형식의 히트맵 종목 지표를 일봉으로 보완 중…'):
                universe=json.loads((root/'universe.json').read_text(encoding='utf8'))
                charts=scan.get('research_kr_chart_history')
                if not charts and cfg:
                    from archive_view import latest,read_entry,entry_for
                    from rotation_manual import connect
                    remote=connect(cfg)
                    try:
                        manifest=archive.get('manifest')
                        if not manifest:
                            _,manifest=latest(remote,universe,days=30)
                        charts=json.loads(read_entry(remote,entry_for(manifest,'research_kr_chart_history')))
                    finally:
                        remote.session.close()
                if charts:
                    rows=calculate(charts,universe,rot,days,indices())
                    cached={'token':token,'rows':rows}
                    state['rq_detail_repair']=cached
        except Exception as exc:
            st.caption('상세 일봉 조회 보류 · '+type(exc).__name__+' · 저장된 지표로 표시합니다.')
    if cached.get('token')==token:
        fill(subset,cached['rows'])
    fallback=json.loads(Path(__file__).with_name('heatmap_recovery.json').read_text(encoding='utf8'))
    fill(subset,fallback)
    st.caption('구형 기록의 빈 지표는 저장 일봉과 거래대금으로 보완했습니다. 당시 시세와 차이가 있을 수 있습니다. —는 자료 부족 또는 패턴 미해당입니다.')
    if any(all(row.get('gap20') is None for row in obs) for obs in subset.values()):
        st.info('일부 날짜의 저점 이격을 계산할 종가가 없습니다. 전체 시세·연구 재스캔 후 이 화면을 다시 열면 재계산합니다.')
