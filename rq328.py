"""Independent sector ranks and prospective observations. Percent units."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from rq228 import RULES, state

HORIZONS=(1,3,5,10)
COST=.33

def patterns(rot):
    d=rot.pivot(index='date',columns='sector',values='daily').sort_index()
    def ret(n):
        return ((1+d/100).rolling(n).apply(np.prod,raw=True)-1)*100
    five,two=ret(5),ret(2)
    out=[]
    for s in d:
        prev=''
        for dt,r,m in zip(d.index,five[s],two[s]):
            cur=state(r,m)
            if (prev,cur) in RULES:
                out.append((dt,s,RULES[prev,cur]))
            prev=cur
    return pd.DataFrame(out,columns=['date','sector','pattern'])

def rank_rows(x):
    x=x.copy()
    keys=['date','sector']
    cols=['pre60','gap20','dropAmt']
    v=x[cols].replace([np.inf,-np.inf],np.nan).copy()
    v.gap20*=-1
    valid=v.notna().all(axis=1)&x.pattern.isin(RULES.values())
    g=v[valid].groupby([x.date,x.sector])
    n=g.transform('size')
    pts=g.rank(method='average').sub(1).div((n-1).where(n>1),axis=0)*100
    w=x.loc[valid,'pattern'].isin(['과매도','초기 반등']).map({True:.2,False:.6})
    x['relative']=(w*pts.pre60+(1-w)/2*(pts.gap20+pts.dropAmt)).round(8)
    x['peerRank']=x.groupby(keys).relative.rank(method='min',ascending=False)
    return x

def panels(clean):
    c=pd.DataFrame({k:f.close for k,f in clean.items()}).sort_index()
    return c.mask(c.pct_change(fill_method=None).abs()>.301)

def features(clean,universe,idx,rot):
    c=panels(clean)
    sectors={k:s for s,k,*_ in universe}
    markets={k:{'.KS':'KOSPI','.KQ':'KOSDAQ'}.get(m) for s,k,m,_ in universe}
    r=c.pct_change(fill_method=None)
    a=c*pd.DataFrame({k:f.volume for k,f in clean.items()})
    b=idx.reindex(c.index).where(lambda x:x>0).pct_change(fill_method=None)
    corr=pd.DataFrame({k:r[k].rolling(60).corr(b[m]) for k,m in markets.items() if m in b},index=c.index)
    mom=(c.shift(5)/c.shift(65)-1).where(c.shift(5).rolling(61).count()==61)
    fields=dict(pre60=mom*100,spikes=(r.shift(5)>=.05).rolling(60).sum().where(mom.notna()),
                gap20=(c/c.shift().rolling(20).min()-1)*100,
                gap60=(c/c.shift().rolling(60).min()-1)*100,
                dropAmt=(1-a.rolling(5).mean()/a.shift(5).rolling(20).mean())*100,
                corr60=corr.replace([np.inf,-np.inf],np.nan).clip(-1,1))
    x=pd.DataFrame({k:f.reindex_like(c).to_numpy().ravel() for k,f in fields.items()})
    x['date']=np.repeat(c.index,len(c.columns))
    x['code']=np.tile(c.columns,len(c))
    x['sector']=x.code.map(sectors)
    x['market']=x.code.map(markets)
    return rank_rows(x.merge(patterns(rot),on=['date','sector'],how='left')).drop(columns='sector').round(8)

def capture(day,rows,clean,cal,now):
    from rq100 import CLOSED
    d=pd.Timestamp(day)
    start=max(pd.Timestamp(day+' 17:00',tz='Asia/Seoul'),cal.session_close(d)+pd.Timedelta(minutes=30))
    nxt=cal.next_session(d)
    while str(nxt.date()) in CLOSED:
        nxt=cal.next_session(nxt)
    timely=start<=now<cal.session_open(nxt)
    expected=[]
    cursor=nxt
    while len(expected)<max(HORIZONS):
        if str(cursor.date()) not in CLOSED:
            expected.append(str(cursor.date()))
        cursor=cal.next_session(cursor)
    signals=[]
    if timely:
        for s,g in rows[rows.peerRank.notna()].groupby('sector'):
            signals.append(dict(sector=s,pattern=g.pattern.iloc[0],codes=sorted(g.code),
                                top=sorted(g.loc[g.peerRank==1,'code'])))
    c=panels(clean).loc[:day].tail(11)
    o=pd.DataFrame({k:f.open for k,f in clean.items()}).reindex_like(c).where(c.notna())
    quotes={dt:{k:[float(o.at[dt,k]),float(c.at[dt,k])] for k in c if pd.notna(c.at[dt,k])}
            for dt in c.index}
    return dict(recorded=now.isoformat(),timely=bool(timely),signals=signals,quotes=quotes,sessions=expected)

def track(records,asof):
    # First observation wins, including an explicitly missing quote.
    quotes={}
    days=sorted(d for d in records if d<=asof)
    for d in days:
        for dt,q in records[d]['quotes'].items():
            if dt<=d:
                quotes.setdefault(dt,q)
    out=[]
    for d in days:
        if not records[d]['timely']:
            continue
        for sig in records[d]['signals']:
            after=[t for t in records[d]['sessions'] if d<t<=asof]
            for h in HORIZONS:
                entry=after[0] if after else None
                end=after[h-1] if len(after)>=h else None
                row=dict(signal=d,sector=sig['sector'],pattern=sig['pattern'],top=', '.join(sig['top']),
                         peers=len(sig['codes']),entry=entry,end=end,h=h,status='대기',net=None,basket=None,excess=None)
                out.append(row)
                if not end:
                    continue
                row['status']='가격 누락'
                if not all(k in quotes.get(entry,{}) and k in quotes.get(end,{}) for k in sig['codes']):
                    continue
                returns={k:(quotes[end][k][1]/quotes[entry][k][0]-1)*100-COST for k in sig['codes']}
                net=np.mean([returns[k] for k in sig['top']])
                basket=np.mean(list(returns.values()))
                row.update(status='완료',net=net,basket=basket,excess=net-basket)
    return pd.DataFrame(out)

def show(st,records,day):
    with st.expander('RQ328 · 신규 신호 성과 관찰  |  '+day):
        st.caption('상단 기준 거래일 기준 · 다음 거래일 시가부터 각 기간 종가까지 · 왕복 비용 0.33%p 가정 · 공동 1위와 비교군은 각각 동일 비중')
        data=track(records,day)
        if data.empty:
            st.info('업데이트 후 다음 개장 전에 저장한 순위 신호부터 집계합니다. 과거 복원 자료는 제외합니다.')
            return
        summary=[]
        for h,g in data.groupby('h'):
            a=g[g.status=='완료']
            summary.append({'기간':str(h)+'일','완료':len(a),'대기':sum(g.status=='대기'),'누락':sum(g.status=='가격 누락'),
                            '승률 %':100*(a.net>0).mean(),'1위 평균 %':a.net.mean(),'비교군 %':a.basket.mean(),'차이 %p':a.excess.mean()})
        st.dataframe(pd.DataFrame(summary).round(2),hide_index=True)
        st.caption('섹터 신호당 1건입니다. 비교군은 1위를 포함한 순위 산정 종목 전체입니다. 보유 기간이 겹칠 수 있으며 계좌 수익률과 다릅니다.')
        detail=data.sort_values(['signal','sector','h'],ascending=[False,True,True]).round(3)
        detail.columns=['신호일','섹터','패턴','1위 코드','비교 종목 수','진입일','평가일','기간','상태','1위 %','비교군 %','차이 %p']
        st.dataframe(detail,hide_index=True)
        st.download_button('관찰 내역 CSV',detail.to_csv(index=False).encode('utf-8-sig'),'RQ328_'+day+'.csv','text/csv')

def rebuild(source):
    from zipfile import ZipFile
    from backtest_research import valid_bars
    root=Path(__file__).parent/'rotation_data'
    rot=pd.read_csv(root/'rq100_rotation.csv')
    dates=sorted(rot.date.unique())
    with ZipFile(source) as z:
        f=pd.read_csv(z.open('pattern_ohlcv_v1000.csv'),dtype={'종목코드':str})
    u=json.loads((root/'universe.json').read_text(encoding='utf8'))
    clean={}
    for _,k,*_ in u:
        g=f[f.종목코드==k].set_index('date').reindex(dates)
        clean[k]=g.where(valid_bars(g))
    idx=pd.read_csv(root.parent/'indices.csv').pivot(index='Date',columns='market',values='Close')
    x=features(clean,u,idx,rot)
    print(x.shape,x.peerRank.eq(1).sum(),x.date.max())
    x.to_csv(root/'rq328.csv.gz',index=False)

if __name__=='__main__':
    import sys
    rebuild(sys.argv[1])
