"""Independent completed-session refresh; never writes ledger or historical backtests."""
import json, os, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import exchange_calendars as xc
from data_fetcher import fetch_naver_ohlcv, http_get
from backtest_research import valid_bars
from rotation_research import rotation
from rotation_watch import watch
ROOT=Path(__file__).parent/'rotation_data'

def session(now):
    cal=xc.get_calendar('XKRX'); day=now.tz_convert('Asia/Seoul').strftime('%Y-%m-%d')
    d=cal.date_to_session(day,direction='previous')
    # Use the actual session close, including exceptional late closes.
    cutoff = pd.Timestamp(str(d.date()) + ' 17:00', tz='Asia/Seoul')
    if now < max(cutoff, cal.session_close(d) + pd.Timedelta(minutes=30)):
        d = cal.previous_session(d)
    return d.strftime('%Y-%m-%d'),cal

def stock(item):
    sector,code,suffix,name=item
    f=fetch_naver_ohlcv(code,800)
    if f is None:raise ValueError('stock unavailable '+code)
    f.columns=['open','high','low','close','volume']; f.index=f.index.strftime('%Y-%m-%d')
    return code,f

def index(symbol):
    url='https://query1.finance.yahoo.com/v8/finance/chart/'+symbol+'?interval=1d&range=5y'
    response=http_get(url,timeout=(5,20)); response.raise_for_status(); r=response.json()['chart']['result'][0]
    dates=pd.to_datetime(r['timestamp'],unit='s',utc=True).tz_convert('Asia/Seoul').strftime('%Y-%m-%d')
    return pd.Series(r['indicators']['quote'][0]['close'],index=dates,dtype=float).sort_index()

def build(universe,bars,idx,day,cal):
    codes={u[1] for u in universe}; 
    if set(bars)!=codes:raise ValueError('universe mismatch')
    dates=cal.sessions_in_range(max(str(idx.index.min()),str(min(f.index.min() for f in bars.values()))),day).strftime('%Y-%m-%d')
    from rq100 import CLOSED, annotate
    dates=dates[~dates.isin(CLOSED)]
    idx=idx.reindex(dates)
    if day not in idx.index or not idx.loc[day].gt(0).all():raise ValueError("latest index missing")
    # Calendar may include exceptional holidays absent from both index feeds.
    # Preserve other missing sessions so price gaps cannot be bridged.
    if len(dates)<145 or not idx.tail(145).gt(0).all().all():raise ValueError('index coverage insufficient')
    clean={k:f.reindex(dates) for k,f in bars.items()}; clean={k:f.where(valid_bars(f)) for k,f in clean.items()}
    missing=[k for k,f in clean.items() if not f.close.tail(145).notna().all()]
    if any(not f.close.tail(1).notna().all() for f in clean.values()):raise ValueError("latest stock bar missing")
    if missing:print("Watch history insufficient:", ",".join(missing))
    rot=rotation(clean,{u[1]:u[0] for u in universe},idx)
    w=watch(clean,{u[1]:(u[3],u[0]) for u in universe},day)
    if w.empty:w=pd.DataFrame(columns=['종목코드','종목명','섹터','신호일','ATR'])
    result=annotate(w,clean,{u[1]:u[0] for u in universe})
    from rq228 import stock_history
    history=stock_history({k:v.tail(145) for k,v in clean.items()},
                          {u[1]:(u[3],u[0]) for u in universe},rot)
    result.attrs['observations']=json.loads(history[history.date==day].to_json(orient='records'))
    return rot,result

def publish(root,day,rot,w):
    # Single atomic JSON snapshot, historical backtest files untouched.
    target=root/'live'; target.mkdir(exist_ok=True)
    payload={'date':day,'count':len(w),'rotation':json.loads(rot.groupby('sector',sort=False).tail(60).to_json(orient='records')),'watch':json.loads(w.to_json(orient='records'))}
    payload['observations']=w.attrs.get('observations',[])
    dest=target/(day+'.json')
    if dest.exists():print('Already published',day);return
    fd,tmp=tempfile.mkstemp(dir=target); os.close(fd)
    try:
        Path(tmp).write_text(json.dumps(payload,ensure_ascii=False,allow_nan=False),encoding='utf-8'); os.replace(tmp,dest)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    day,cal=session(pd.Timestamp.now(tz='UTC')); u=json.loads((ROOT/'universe.json').read_text(encoding='utf-8'))
    if (ROOT/'live'/ (day+'.json')).exists():print('Already published',day);return
    with ThreadPoolExecutor(max_workers=4) as pool:bars=dict(pool.map(stock,u))
    idx=pd.concat([index('%5EKS11').rename('KOSPI'),index('%5EKQ11').rename('KOSDAQ')],axis=1)
    rot,w=build(u,bars,idx,day,cal); publish(ROOT,day,rot,w); print('ROTATION_OK',day,len(u),len(w))
if __name__=='__main__':main()
