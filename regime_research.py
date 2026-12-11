"""Research-only regimes based on the prior completed Korean session. No rank input."""
import numpy as np
import pandas as pd
import exchange_calendars as xc
from freshness import utc
REGIMES=('상승','하락','횡보','반등')
RULE='추적 유니버스 20일 +2% 이상=상승; -2% 이하=하락; 20일 -2% 이하 및 5일 +2% 이상=반등; 그 외 횡보. 직전 확정 거래일 기준.'

def build_regime_calendar(benchmark, asof):
    if benchmark is None or len(benchmark)==0: return pd.DataFrame(columns=['KR일','판정기준일','시장국면','시장5일_%','시장20일_%'])
    cal=xc.get_calendar('XKRX'); now=utc(asof)
    r=pd.Series(benchmark,dtype=float); r.index=pd.DatetimeIndex(r.index).tz_localize(None).normalize(); r=r[~r.index.duplicated(keep='last')].sort_index()
    local=now.tz_convert('Asia/Seoul').date(); sched=cal.schedule.loc[r.index.min().date():local]
    idx=pd.DatetimeIndex(sched.index).tz_localize(None); r=r.reindex(idx).where(np.isfinite(r)&(r>-100)); r=r.where(pd.DatetimeIndex(sched['close'])<=now)
    def compound(n): return ((1+r/100).rolling(n,min_periods=n).apply(np.prod,raw=True)-1)*100
    a,b=compound(5),compound(20); result=[]
    # classify for each session, including today's open, only using prior session's close.
    for i,day in enumerate(idx):
        if i==0: continue
        x,y=a.iloc[i-1],b.iloc[i-1]; label='미산정'
        if np.isfinite(x) and np.isfinite(y):
            label='반등' if y<=-2 and x>=2 else ('상승' if y>=2 else ('하락' if y<=-2 else '횡보'))
        result.append({'KR일':str(day.date()),'판정기준일':str(idx[i-1].date()),'시장국면':label,'시장5일_%':float(x) if np.isfinite(x) else None,'시장20일_%':float(y) if np.isfinite(y) else None})
    return pd.DataFrame(result)

def _stats(sub,col):
    sig=(sub[col]>0)&(sub[col]>sub['SPY수익률_%']); a=sub.loc[sig,'KR초과_%p']; b=sub.loc[~sig,'KR초과_%p']; ok=len(a)>=20 and len(b)>=20
    return {'표본수':len(sub),'신호수':len(a),'비신호수':len(b),'신호평균초과_%p':float(a.mean()) if len(a) else None,'비신호평균초과_%p':float(b.mean()) if len(b) else None,'평균개선_pp':float(a.mean()-b.mean()) if ok else None,'강세율개선_pp':float((a.gt(0).mean()-b.gt(0).mean())*100) if ok else None,'상태':'탐색적 비교 · 미검증' if ok else '신호/비신호 각각 20개 미만'}

def evaluate_regimes(pairs, calendar):
    f=pd.DataFrame(pairs); c=pd.DataFrame(calendar)
    if f.empty or c.empty: return [],[]
    f=f.merge(c,on='KR일',how='left',validate='many_to_one'); f['시장국면']=f['시장국면'].fillna('미산정')
    out=[]
    for (sector,etf),g in f.groupby(['섹터','ETF']):
        g=g.sort_values('KR일')
        for part in ('학습','검증'):
            for regime in REGIMES:
                sub=g[(g['구간']==part)&(g['시장국면']==regime)]
                for typ,col in [('ETF','ETF수익률_%'),('대표기업','바스켓수익률_%')]:
                    out.append({'섹터':sector,'ETF':etf,'구간':part,'시장국면':regime,'방식':typ,**_stats(sub,col)})
    return out,f.to_dict('records')

def build_regime_research(charts,pairs,asof):
    from linkage_engine import _build_kr_universe_benchmark
    b,_,meta=_build_kr_universe_benchmark(charts); c=build_regime_calendar(b,asof); stats,joined=evaluate_regimes(pairs,c)
    current=c.iloc[-1].to_dict() if not c.empty else {'시장국면':'미산정','판정기준일':None}
    current.update({'판정규칙':RULE,'기준선':'현재 추적 유니버스 동일가중 · 공식 지수 아님','연구배점반영':False,'기준선종목수':meta.get('사용종목수',0)})
    return current,stats,joined,c.to_dict('records')

def append_regime_quality(quality,current,stats,pairs):
    f=pd.DataFrame(stats); p=pd.DataFrame(pairs)
    n=int(f['평균개선_pp'].notna().sum()) if not f.empty else 0
    total=len(f); covered=int(p['시장국면'].isin(REGIMES).sum()) if not p.empty else 0
    checks=[]
    for name,value,ok,detail in [('현재 세션 국면',current.get('시장국면','미산정'),current.get('시장국면') in REGIMES,'직전 확정 세션의 5/20일 연속 추적 기준선 필요'),('국면 공통표본',f'{covered}/{len(p)}',len(p)>0 and covered==len(p),'초기 20일 또는 결측은 미산정'),('국면별 비교 표본',f'{n}/{total}',total>0 and n==total,'신호·비신호 각각 20개 이상 · 연구 전용')]:
        checks.append({'영역':'시장 국면 연구','검사항목':name,'현재값':value,'기준':'연구 데이터 확보','판정':'PASS' if ok else 'WARN','상세':detail,'미산정 사유':'해당 없음' if ok else detail,'권장조치':'국면 검증 CSV 확인'})
    quality.setdefault('검사결과',[]).extend(checks); quality.setdefault('문제목록',[]).extend(x.copy() for x in checks if x['판정']=='WARN')
    summary=quality.setdefault('요약',{}); npass=sum(x['판정']=='PASS' for x in checks); nwarn=len(checks)-npass
    summary['PASS']=summary.get('PASS',0)+npass; summary['WARN']=summary.get('WARN',0)+nwarn; summary.setdefault('FAIL',0)
    quality.setdefault('영역별요약',[]).append({'영역':'시장 국면 연구','판정':'WARN' if nwarn else 'PASS','통과':npass,'주의':nwarn,'오류':0,'검사항목':len(checks)})
    quality['전체판정']='FAIL' if summary['FAIL'] else ('WARN' if summary['WARN'] else 'PASS')
    return quality
