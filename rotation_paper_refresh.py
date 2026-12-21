import json,os,tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd
from rotation_refresh import ROOT,stock,session,index
from rotation_paper import simulate

def main():
    day,cal=session(pd.Timestamp.now(tz='UTC')); paths=sorted((ROOT/'plus').glob('*.json')); start='2026-12-21'
    snapshots={}
    for p in paths:
        if not start<=p.stem<=day:continue
        x=json.loads(p.read_text()); rows=[]
        for c in x['candidates']:
            if c['strategies']:
                rows.append(dict(code=c['종목코드'],stop=c['전략손절가'],target=c['전략저항목표'],strategies=c['strategies']))
        rows.extend(dict(code=c,strategies=['B']) for c in x.get('sector_only',[])); snapshots[p.stem]=rows
    if not snapshots:print('PAPER_WAIT no prospective signals');return
    u=json.loads((ROOT/'universe.json').read_text()); needed={r['code'] for rows in snapshots.values() for r in rows}
    with ThreadPoolExecutor(max_workers=4) as pool:bars=dict(pool.map(stock,[a for a in u if a[1] in needed]))
    idx=pd.concat([index('%5EKS11'),index('%5EKQ11')],axis=1); dates=cal.sessions_in_range(min(snapshots),day).strftime('%Y-%m-%d'); dates=[d for d in dates if d in idx.index and idx.loc[d].notna().all()]
    if not dates or dates[-1]!=day:raise ValueError('latest index missing')
    result=simulate(snapshots,bars,dates); result.update(date=day,start=start,missing_signal_dates=[d for d in dates if d not in snapshots]); dest=ROOT/'paper';dest.mkdir(exist_ok=True)
    p=dest/(day+'.json'); fd,tmp=tempfile.mkstemp(dir=dest);os.close(fd)
    try:Path(tmp).write_text(json.dumps(result,ensure_ascii=False,allow_nan=False));os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    print('PAPER_OK',day,len(result['accounts']),len(result['trades']))
if __name__=='__main__':main()
