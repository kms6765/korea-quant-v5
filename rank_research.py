"""V9.5.0 partial rank research. NOT a full historical 100-point replay.
Only observable price trend20, individual RS5, and explicitly labelled sector/US
proxies. Pre-open US input validated against Korean session boundaries using supplied US close timestamps.
No historical supply, market cap, full technical60, news or 12-point US reconstruction.
"""
import numpy as np
import pandas as pd
import exchange_calendars as xc
from freshness import utc

COMPONENTS={'추세20':20,'개별RS5':5,'국내가격대용8':8,'미국동시신호대용8':8}
MODES={'추세 단독':['추세20'],'추세+RS':['추세20','개별RS5'],
       '추세+RS+국내가격':['추세20','개별RS5','국내가격대용8'],
       '부분 통합':['추세20','개별RS5','국내가격대용8','미국동시신호대용8'],
       '통합-RS':['추세20','국내가격대용8','미국동시신호대용8'],
       '통합-국내가격':['추세20','개별RS5','미국동시신호대용8'],
       '통합-미국신호':['추세20','개별RS5','국내가격대용8']}
COST=.33
HOLD=5
TOPS=(5,10,20)
LIMIT='부분 연구 · 과거 시총·전체 기술60·수급15·국내 실수급8·미국 실제12·뉴스 미복원 · 배점 미변경'

def current_audit(snapshot):
    f=pd.DataFrame(snapshot)
    cols=['기술점수60','개별RS점수5','수급점수15','국내섹터배점8','미국섹터배점12']
    if f.empty:return []
    def num(k):return pd.to_numeric(f.get(k,pd.Series(np.nan,index=f.index)),errors='coerce')
    vals=pd.DataFrame({k:num(k) for k in cols})
    raw=vals.sum(axis=1,min_count=1)
    out=f.reindex(columns=['종목코드','종목명','섹터','기준일','수급기준일','점수커버리지_점','고정원점수100']).copy()
    for k in cols:out[k]=vals[k]
    out['구성합계']=raw
    out['원점수차']=raw-num('고정원점수100')
    out['원점수검사']=np.where(out['원점수차'].isna(),'미산정',np.where(out['원점수차'].abs()<=.101,'일치(반올림)','불일치'))
    p=pd.to_datetime(out['기준일'],errors='coerce');s=pd.to_datetime(out['수급기준일'],errors='coerce')
    out['수급최신성']=np.select([s.isna()|p.isna(),s.eq(p),s.lt(p)],['미확인','동일 기준일','이전 수급'],'미래 날짜 오류')
    out['현재수급배점유무']=vals['수급점수15'].notna()
    out['연구용당일수급확인']=s.eq(p)&vals['수급점수15'].notna()
    return out.to_dict('records')

def trend_points(c):
    m=c.rolling(20).mean();m60=c.rolling(60).mean();above=c>m
    return (5*(above.astype(int)+above.rolling(3).sum().eq(3).astype(int)+(m>m.shift(5)).astype(int)+((c>m60)|(m>m60)).astype(int))).where(above,0)

def us_inputs(pairs,sched):
    f=pd.DataFrame(pairs)
    if f.empty:return pd.DataFrame()
    req={'KR일','US종가','섹터','ETF수익률_%','바스켓수익률_%','SPY수익률_%'}
    if not req<=set(f):return pd.DataFrame()
    if f.duplicated(['KR일','섹터']).any():raise ValueError('US 중복 섹터/일')
    idx=sched.index.strftime('%Y-%m-%d')
    op=pd.Series(pd.to_datetime(sched.open,utc=True).array,index=idx)
    prev=pd.Series(pd.to_datetime(sched.close,utc=True).array,index=idx).shift(1)
    f['KR일']=f['KR일'].astype(str);ts=pd.to_datetime(f['US종가'],utc=True,errors='coerce')
    a,b,m=[pd.to_numeric(f[k],errors='coerce') for k in ['ETF수익률_%','바스켓수익률_%','SPY수익률_%']]
    ok=ts.lt(f['KR일'].map(op))&ts.gt(f['KR일'].map(prev))&np.isfinite(a)&np.isfinite(b)&np.isfinite(m)
    f['미국동시신호대용8']=np.where(ok,8*((a>0)&(b>0)&(a>m)&(b>m)),np.nan)
    return f.pivot(index='KR일',columns='섹터',values='미국동시신호대용8')

def rank_research(ohlcv,pairs,asof):
    f=pd.DataFrame(ohlcv)
    if f.empty:raise ValueError('OHLCV 미제공')
    f['종목코드']=f['종목코드'].astype(str).str.zfill(6)
    f['date']=pd.to_datetime(f.date,errors='raise').dt.strftime('%Y-%m-%d')
    if f.duplicated(['종목코드','date']).any():raise ValueError('OHLCV 중복')
    cal=xc.get_calendar('XKRX');sched=cal.schedule.loc[f.date.min():f.date.max()]
    sched=sched[pd.to_datetime(sched.close,utc=True)<=utc(asof)]
    days=list(sched.index.strftime('%Y-%m-%d'));n=len(days)
    if n<150:raise ValueError('거래일 부족')
    for k in ['open','high','low','close','volume']:f[k]=pd.to_numeric(f[k],errors='coerce')
    valid=np.isfinite(f[['open','high','low','close','volume']]).all(axis=1)&(f[['open','high','low','close','volume']]>0).all(axis=1)&(f.high>=f[['open','close','low']].max(axis=1))&(f.low<=f[['open','close']].min(axis=1))
    meta=f.drop_duplicates('종목코드',keep='last').set_index('종목코드')
    f=f[valid];c=f.pivot(index='date',columns='종목코드',values='close').reindex(days);o=f.pivot(index='date',columns='종목코드',values='open').reindex(index=days,columns=c.columns)
    eligible=c.notna().rolling(144,min_periods=144).sum().eq(144)
    r20=(c.pct_change(20,fill_method=None)*100).round(2).where(eligible)
    mean=r20.mean(axis=1).where(r20.count(axis=1)>=5)
    rs=r20.sub(mean,axis=0).round(2)
    rp=pd.DataFrame(np.select([rs>=5,rs>=2,rs>0,rs>=-2],[5,4,2.5,1],default=0),index=c.index,columns=c.columns).where(rs.notna())
    trend=trend_points(c).where(eligible)
    # Sector proxy: equal-weight 20-day relative performance, 0..8. No supply.
    sect=meta['섹터'].reindex(c.columns)
    sector20=pd.DataFrame({g:r20.loc[:,sect.eq(g)].mean(axis=1).where(r20.loc[:,sect.eq(g)].count(axis=1)>=3) for g in sect.unique()})
    sp=sector20.sub(mean,axis=0);sp=(sp.clip(0,8))
    us=us_inputs(pairs,sched)
    split=int(n*.7)
    observations=[]; daily=[]; scheduled=0; skipped=0
    # Fixed 5-session non-overlap per split, with signal day in same split.
    for part,start,end in [('학습',0,split),('재현',split,n)]:
        for j in range(start+144 if start==0 else start+1,end-HOLD+1,HOLD):
            scheduled+=1
            prev=days[j-1];day=days[j];last=days[j+HOLD-1]
            frame=pd.DataFrame({'추세20':trend.loc[prev],'개별RS5':rp.loc[prev],'섹터':sect})
            frame['국내가격대용8']=frame['섹터'].map(sp.loc[prev])
            frame['미국동시신호대용8']=frame['섹터'].map(us.loc[day]) if day in us.index else np.nan
            frame=frame.dropna(subset=list(COMPONENTS))
            # select using features only; missing later outcome never changes membership or rank.
            if len(frame)<20:
                skipped+=1;continue
            ret=(c.loc[last]/o.loc[day]-1)*100
            ret=ret.where(c.iloc[j:j+HOLD].notna().all(axis=0)&o.loc[day].notna())
            frame['순수익률_%']=ret.reindex(frame.index)-COST
            complete=frame['순수익률_%'].notna().all()
            bench=frame['순수익률_%'].mean() if complete else np.nan
            for code,row in frame.iterrows():
                observations.append({'구간':part,'신호일':prev,'진입일':day,'종료일':last,'종목코드':code,**row.to_dict()})
            for mode,features in MODES.items():
                rank=frame.assign(score=frame[features].sum(axis=1)).sort_values(['score'],ascending=False,kind='stable')
                for k in TOPS:
                    top=rank.head(k)
                    net=top['순수익률_%'].mean() if complete else np.nan
                    daily.append({'구간':part,'방식':mode,'상위N':k,'신호일':prev,'진입일':day,'종료일':last,'공통후보수':len(frame),'결과누락수':int(frame['순수익률_%'].isna().sum()),'평균순수익_%':net,'동일후보평균_%':bench,'개선_%p':net-bench,'선정종목':','.join(top.index)})
    df=pd.DataFrame(daily);summary=[]
    if not df.empty:
        for (p,m,k),g in df.groupby(['구간','방식','상위N'],sort=False):
            a=g['평균순수익_%'].dropna();x=g['개선_%p'].dropna()
            summary.append({'구간':p,'방식':m,'상위N':int(k),'전체평가일':len(g),'유효평가일':len(a),'결과미확인일':len(g)-len(a),'평균순수익_%':a.mean() if len(a) else None,'동일후보평균_%':g['동일후보평균_%'].mean() if len(a) else None,'평균개선_%p':x.mean() if len(x) else None,'양수개선일비율_%':100*x.gt(0).mean() if len(x) else None,'실제배점반영':False})
    return {'rank_research_summary':summary,'rank_research_daily':daily,'rank_research_observations':observations,'rank_research_status':LIMIT,'rank_research_meta':[{'거래일':n,'분할일':days[split],'관측수':len(observations),'전체예정기간':scheduled,'공통후보부족기간':skipped,'왕복비용가정_%':COST,'보유거래일':HOLD,'표본제약':'현 유니버스·5일 비중첩·미래 누락 결과 전체 해당일 비교 제외(선정은 유지)·기존 기간 재사용'}]}

def build_rank_research(ohlcv,pairs,snapshot,asof):
    result={'rank_current_audit':current_audit(snapshot)}
    try:result.update(rank_research(ohlcv,pairs,asof))
    except Exception as exc:result['rank_research_status']=f'연구 처리 실패: {type(exc).__name__}: {str(exc)[:160]}'
    return result
