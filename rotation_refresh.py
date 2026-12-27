"""Independent completed-session refresh; never writes ledger or historical backtests."""
import json, os, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import numpy as np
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

def checked_indices(idx, dates, day, *, paper=False):
    # 60 published sessions + 20 daily returns + 5-session momentum lag.
    raw=idx
    idx=idx.reindex(dates).copy()
    idx=idx.where(np.isfinite(idx) & idx.gt(0))
    for name in idx:
        recent=idx[name] if paper else idx[name].tail(85)
        gaps=recent.index[recent.isna()]
        if gaps.empty:
            continue
        print("INDEX_GAPS",name,",".join(gaps))
        if name not in ("KOSPI","KOSDAQ"):
            continue
        frame=fetch_naver_ohlcv(name,max(300,len(recent)+20))
        if frame is None or "종가" not in frame:
            continue
        alt=frame["종가"].copy()
        alt.index=alt.index.strftime("%Y-%m-%d")
        # Paper may span just one or two sessions. Use earlier matched closes
        # for scale checks only, never as substitutes for a missing session.
        reference=recent
        if paper:
            prior=raw[name].loc[raw.index<dates[0]].sort_index().tail(40)
            reference=pd.concat([prior.where(np.isfinite(prior) & prior.gt(0)),recent])
        alt=alt.reindex(reference.index)
        alt=alt.where(np.isfinite(alt) & alt.gt(0))
        # Accept points or hundredths only after checking shared closing prices.
        ratio=(alt/reference).dropna()
        if len(ratio)<10:
            continue
        scale=next((v for v in (1,100) if ((ratio/v-1).abs()<=0.0005).all()),None)
        if scale is None:
            print("INDEX_SOURCE_MISMATCH",name)
            continue
        fill=alt.loc[gaps].dropna()/scale
        if not fill.empty:
            idx.loc[fill.index,name]=fill
            print("INDEX_RECOVERED",name,"NAVER",",".join(fill.index))
    if paper:
        missing=[f"{k} {d}" for k in idx for d in idx.index[idx[k].isna()]]
        if missing:
            raise ValueError("Missing paper benchmark, no dates shifted: "+", ".join(missing))
        return idx
    # Never infer returns across a gap. Require full data for today's phase.
    bad=[f"{name} {d}" for name in idx for d in idx.tail(26).index[idx[name].tail(26).isna()]]
    if day not in idx.index or bad:
        raise ValueError("index coverage insufficient for "+day+": "+", ".join(bad))
    for name in idx:
        missing=idx[name].tail(85).dropna().index
        gaps=idx.tail(85).index.difference(missing)
        if len(gaps):
            print("::warning::Historical phase may be unavailable:",name,",".join(gaps))
    return idx

def build(universe,bars,idx,day,cal):
    codes={u[1] for u in universe}; 
    if set(bars)!=codes:raise ValueError('universe mismatch')
    dates=cal.sessions_in_range(str(min(f.index.min() for f in bars.values())),day).strftime('%Y-%m-%d')
    from rq100 import CLOSED, annotate
    dates=dates[~dates.isin(CLOSED)]
    if len(dates)<145:
        raise ValueError(f"stock history too short: {len(dates)} sessions, need 145")
    idx=checked_indices(idx,dates,day)
    clean={k:f.reindex(dates) for k,f in bars.items()}; clean={k:f.where(valid_bars(f)) for k,f in clean.items()}
    missing=[k for k,f in clean.items() if not f.close.tail(145).notna().all()]
    invalid=[k for k in missing if pd.isna(clean[k].close.iloc[-1])]
    if invalid:raise ValueError("latest stock bar missing "+day+": "+",".join(invalid))
    if missing:print("Watch history insufficient:", ",".join(missing))
    rot=rotation(clean,{u[1]:u[0] for u in universe},idx)
    w=watch(clean,{u[1]:(u[3],u[0]) for u in universe},day)
    if w.empty:w=pd.DataFrame(columns=['종목코드','종목명','섹터','신호일','ATR'])
    result=annotate(w,clean,{u[1]:u[0] for u in universe})
    from rq228 import stock_history
    history=stock_history({k:v.tail(145) for k,v in clean.items()},
                          {u[1]:(u[3],u[0]) for u in universe},rot)
    from rq328 import features,capture
    recent={k:v.tail(145) for k,v in clean.items()}
    extra=features(recent,universe,idx,rot.groupby('sector').tail(145))
    today=history[history.date==day].merge(extra,on=['date','code'],how='left',validate='1:1')
    result.attrs['observations']=json.loads(today.to_json(orient='records'))
    result.attrs['forward']=capture(day,today,recent,cal,pd.Timestamp.now(tz='UTC'))
    return rot,result

def publish(root,day,rot,w):
    # Single atomic JSON snapshot, historical backtest files untouched.
    target=root/'live'; target.mkdir(exist_ok=True)
    payload={'date':day,'count':len(w),'rotation':json.loads(rot.groupby('sector',sort=False).tail(60).to_json(orient='records')),'watch':json.loads(w.to_json(orient='records'))}
    payload['observations']=w.attrs.get('observations',[])
    if 'forward' in w.attrs:payload['forward']=w.attrs['forward']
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
