from pathlib import Path
import json,os,tempfile
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from rotation_refresh import ROOT,session,stock,index
from rotation_plus import flow_rows,aggregate,candidates
from universe import SECTOR_TO_US_ETF

def main():
    day,cal=session(pd.Timestamp.now(tz='UTC')); source=ROOT/'live'/(day+'.json'); dest=ROOT/'plus'/(day+'.json')
    old=json.loads(dest.read_text()) if dest.exists() else None
    if old and old.get('raw_flows') and any(r.get('foreign_pct') is not None for r in old['flows'] if r['period']==5):print('PLUS already published',day);return
    if old and pd.Timestamp.now(tz='UTC')>=cal.session_open(cal.next_session(pd.Timestamp(day))):raise ValueError('Frozen signal: next session already opened; no retrospective repair')
    snap=json.loads(source.read_text(encoding='utf-8')); u=json.loads((ROOT/'universe.json').read_text(encoding='utf-8'))
    with ThreadPoolExecutor(max_workers=4) as pool:bars=dict(pool.map(stock,u))
    dates=cal.sessions_in_range(pd.Timestamp(day)-pd.Timedelta(days=45),day).strftime('%Y-%m-%d'); dates=list(dates); dates=[d for d in dates if d<=day]
    diagnostics=[]
    with ThreadPoolExecutor(max_workers=3) as pool: rows=sum(pool.map(lambda a:flow_rows(a[1],a[0],bars[a[1]],day,diagnostics),u),[])
    if old and len(rows)<len(old.get('raw_flows',[])):raise ValueError('Retry would reduce existing coverage')
    from collections import Counter
    print('FLOW_ATTEMPTS',dict(Counter(t for x in diagnostics for t in x['attempts'])))
    print('FLOW_COVERAGE',day,len({r['code'] for r in rows if r['date']==day}),len(u),'matched rows',len(rows))
    f=aggregate(rows,u,dates,day); us={}
    # Strictly prior US calendar date; no same-date US close leakage.
    for s,t in SECTOR_TO_US_ETF.items():
        try:
            # index() uses Seoul dates, so use NY timestamps directly instead.
            from data_fetcher import http_get
            r=http_get('https://query1.finance.yahoo.com/v8/finance/chart/'+t+'?interval=1d&range=1mo',timeout=(5,10));r.raise_for_status(); z=r.json()['chart']['result'][0]; q=pd.Series(z['indicators']['quote'][0]['close'],index=pd.to_datetime(z['timestamp'],unit='s',utc=True).tz_convert('America/New_York').strftime('%Y-%m-%d')).dropna(); q=q[q.index<day]; us[s]=float(q.iloc[-1]/q.iloc[-2]-1) if len(q)>=2 else None
        except Exception:us[s]=None
    c=candidates(snap['watch'],[x for x in snap['rotation'] if x['date']==day],f,us); outcomes=[]
    for path in sorted(dest.parent.glob('*.json')):
        if path.stem>=day:continue
        prior=json.loads(path.read_text(encoding='utf-8'))
        for x in prior['candidates']:
            b=bars.get(x['종목코드']); ds=[d for d in dates if prior['date']<d<=day]
            if b is None:continue
            for n in (5,10,20):
                if len(ds)<n or ds[0] not in b.index or ds[n-1] not in b.index:continue
                entry=float(b.loc[ds[0],'open']); exit=float(b.loc[ds[n-1],'close'])
                if entry>0 and exit>0:outcomes.append(dict(signal=prior['date'],code=x['종목코드'],strategies=x['strategies'],days=n,net_pct=(exit/entry-1-.0033)*100))
    lead={r['sector'] for r in snap['rotation'] if r['date']==day and r['phase']=='주도'}
    sector_only=[a[1] for a in sorted(u,key=lambda a:a[1]) if a[0] in lead][:10]
    payload=dict(diagnostics=sorted(diagnostics,key=lambda x:x['code']),date=day,sector_only=sector_only,flows=f,raw_flows=rows,us=us,candidates=c,outcomes=outcomes); dest.parent.mkdir(exist_ok=True); fd,tmp=tempfile.mkstemp(dir=dest.parent);os.close(fd)
    try:Path(tmp).write_text(json.dumps(payload,ensure_ascii=False,allow_nan=False),encoding='utf-8');os.replace(tmp,dest)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    print('PLUS_OK' if any(r['foreign_pct'] is not None for r in f if r['period']==5) else 'PLUS_PARTIAL_FLOW',day,len(rows),len(c),len(outcomes))
if __name__=='__main__':main()
