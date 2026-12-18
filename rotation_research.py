"""Read-only sector rotation research; no ledger or scoring changes."""
import numpy as np
import pandas as pd
from backtest_research import valid_bars

def rotation(bars, sectors, index):
    c=pd.DataFrame({k:v.close for k,v in bars.items()}); r=c.pct_change(fill_method=None)*100
    index=index.reindex(c.index); market=index.pct_change(fill_method=None).mean(axis=1,skipna=False)*100
    rows=[]
    for s in sorted(set(sectors.values())):
        codes=[k for k in c if sectors[k]==s]; x=r[codes]; coverage=x.count(axis=1)/len(codes)
        daily=x.mean(axis=1).where((coverage>=.7)&(x.count(axis=1)>=2)); excess=daily-market
        rs=excess.rolling(20).sum(); mom=rs-rs.shift(5)
        phase=pd.Series(np.select([(rs>0)&(mom>0),(rs<=0)&(mom>0),(rs>0)&(mom<=0),(rs<=0)&(mom<=0)],['주도','회복','둔화','소외'],default='미확인'),index=c.index)
        rows.append(pd.DataFrame({'date':c.index,'sector':s,'daily':daily.values,'rs20':rs.values,'momentum':mom.values,'phase':phase.values,'coverage':coverage.values,'breadth':(x.gt(0).sum(axis=1)/x.count(axis=1)).values,'return5':((1+daily/100).rolling(5).apply(np.prod,raw=True)-1).values*100}))
    out=pd.concat(rows,ignore_index=True); out['rank']=out.groupby('date').daily.rank(ascending=False,method='min'); return out

def compare(days,bars,candidates,rot):
    from backtest_research import simulate,MODES
    phase=rot.set_index(['date','sector']).phase.to_dict(); base=[x for x in candidates if x['전략']=='눌림목형']; summaries=[]; trades=[]; curves=[]
    for name,ph,mode in [('A 기존 눌림목',None,MODES[0]),('C 주도+눌림목','주도',MODES[0]),('D 회복+눌림목','회복',MODES[0]),('E 주도+눌림목+미국','주도',MODES[1])]:
        selected=[x for x in base if ph is None or phase.get((x['신호일'],x['섹터']))==ph]
        split=int(len(days)*.7)
        for part,start,end in [('학습',0,split-1),('검증',split,len(days)-1)]:
            a,b,c,_=simulate(days,bars,selected,'눌림목형',mode,part,start,end); summaries.append(dict(a,variant=name)); trades.extend(dict(x,variant=name) for x in b); curves.extend(dict(x,variant=name) for x in c)
    return pd.DataFrame(summaries),pd.DataFrame(trades),pd.DataFrame(curves)
