"""Sector observation panel. No account, order or scanner dependencies."""
from pathlib import Path
import json
import numpy as np
import pandas as pd

CAP = 5 * np.sqrt(5)
RULES = {
    ('파랑↘','진한 파랑↘'): '과매도',
    ('파랑↗','파랑↗'): '초기 반등',
    ('빨강→','빨강↗'): '상승 재개',
    ('흰색↗','빨강↗'): '상승 가속',
}

def state(r, move):
    if pd.isna(r) or pd.isna(move):
        return ''
    color = ('진한 파랑' if r <= -CAP else '파랑' if r <= -5 else
             '연한 파랑' if r < -1 else '흰색' if r <= 1 else
             '연한 빨강' if r < 5 else '빨강' if r < CAP else '진한 빨강')
    return color + ('↗' if move > 1 else '↘' if move < -1 else '→')

def stock_history(bars, meta, rotation):
    def panel(field):
        return pd.DataFrame({k: v[field] for k,v in bars.items()}).sort_index()
    c, o, v = map(panel, ['close','open','volume'])
    sector = pd.Series({k:meta[k][1] for k in c})
    def rank(frame):
        return frame.T.groupby(sector).rank(ascending=False, method='min').T
    r5 = c.pct_change(5,fill_method=None)*100
    ret = rotation.pivot(index='date',columns='sector',values='return5').reindex(c.index)
    market = ret[sector.tolist()].set_axis(c.columns,axis=1)
    leader = (rank(r5)==1) & (market>0)
    # 24 disjoint five-session blocks ending at t-5, t-10, ..., t-120.
    samples = [leader.shift(i*5,fill_value=False).astype(int) for i in range(1,25)]
    valid = sum((r5.notna() & market.notna()).shift(i*5,fill_value=False).astype(int) for i in range(1,25))
    count = sum(samples).where(valid==24)
    weighted = sum(p * 2**(-i*5/120) for i,p in enumerate(samples)).where(valid==24)
    amt = c*v
    ratio = amt/amt.rolling(20).mean().shift()
    def age(cond,known):
        ix = np.arange(len(c))
        last = pd.DataFrame(np.where(cond,ix[:,None],np.nan), index=c.index,columns=c.columns)
        prev = last.rolling(120,min_periods=1).max().shift(5)
        elapsed = prev.rsub(pd.Series(ix,index=c.index),axis=0).fillna(-1)
        return elapsed.where(known.rolling(120).sum().shift(5)==120)
    fields = dict(r=r5, m=c.pct_change(2,fill_method=None)*100,
                  prior=rank(c.pct_change(20,fill_method=None).shift(5)),
                  wins=count, valid=valid, weight=weighted,
                  amount=age(ratio>=5,ratio.notna()),
                  candle=age(c/o>=1.05,c.notna() & o.notna()),
                  bull=age((ratio>=3)&(c>o)&(c>c.shift()),ratio.notna()))
    table = pd.concat({k:f.stack() for k,f in fields.items()},axis=1).reset_index()
    table.columns = ['date','code',*fields]
    table['name']=table.code.map({k:v[0] for k,v in meta.items()})
    table['sector']=table.code.map(sector)
    return table.sort_values(['date','code'],ignore_index=True).round(6)

def archive(root):
    opts=dict(dtype={'code':str},keep_default_na=False,na_values=[''])
    x=pd.read_csv(Path(root)/'rq228.csv.gz',**opts)
    extra=Path(root)/'rq328.csv.gz'
    if extra.exists():
        x=x.merge(pd.read_csv(extra,**opts),on=['date','code'],how='left',validate='1:1')
    return x

def html(hist, stocks, n=60):
    daily=hist.pivot(index='date',columns='sector',values='daily').sort_index()
    def ret(k):
        return ((1+daily/100).rolling(k).apply(np.prod,raw=True)-1)*100
    r5,r2=ret(5),ret(2)
    dates=daily.index[-n:].tolist()
    for dt in dates:
        pd.Timestamp(dt)
        if pd.Timestamp(dt).strftime('%Y-%m-%d') != dt:
            raise ValueError('날짜 형식 오류')
    cells={}
    for s in daily.columns:
        prev=''
        rows=[]
        for dt,r,m,d in zip(daily.index[-n-1:],r5[s].tail(n+1),r2[s].tail(n+1),daily[s].tail(n+1)):
            cur=state(r,m)
            if dt in dates:
                rows.append([r,m,cur,RULES.get((prev,cur),''),d])
            prev=cur
        cells[s]=rows
    from rq479 import sequence
    seq=sequence(r5,r2)
    data=dict(flow=[seq[d] for d in dates],dates=dates,cells=cells,stocks=stocks[stocks.date.isin(dates)].to_dict('records'))
    raw=json.dumps(data,ensure_ascii=False,default=float).replace('NaN','null').replace('<',r'\u003c')
    return Path(__file__).with_name('rq228.html').read_text(encoding='utf-8').replace('/*DATA*/null',raw)

def render(st,root,hist,n,live):

    st.subheader('5일 히트맵 · 방향과 주도 이력')
    st.caption('색은 5일 누적 수익률, 화살표는 2일 수익률입니다. 칸을 누르면 해당 날짜의 섹터 차트와 종목이 열립니다.')
    path=root/'rq228.csv.gz'
    @st.cache_data(max_entries=2,show_spinner=False)
    def load(folder, stamp):
        return archive(folder)
    frames=[]
    if path.exists():
        extra=root/'rq328.csv.gz'
        frames.append(load(str(root),(path.stat().st_mtime_ns,extra.stat().st_mtime_ns if extra.exists() else 0)))
    for dt in sorted(hist.date.unique())[-n:]:
        if dt in live and live[dt]:
            frames.append(pd.DataFrame(live[dt]))
    stocks=pd.concat(frames,ignore_index=True) if frames else pd.DataFrame(columns=['date','code'])
    stocks=stocks.drop_duplicates(['date','code'],keep='first')
    panel=html(hist,stocks,n)
    if hasattr(st,'iframe'):
        st.iframe(panel,height='content')
    else:
        import streamlit.components.v1 as components
        components.html(panel,height=1050,scrolling=True)
