"""Independent prospective research. No orders or existing ledger writes."""
import math,json
from pathlib import Path
import pandas as pd

def flow_rows(code,sector,bars,day):
    from data_fetcher import http_get,_extract_investor_rows
    url=f'https://m.stock.naver.com/api/domestic/detail/{code}/trend?tradeType=KRX&startIdx=0&pageSize=20'
    try:
        res=http_get(url,timeout=(3,7)); res.raise_for_status(); raw=_extract_investor_rows(res.json())
    except Exception:return []
    out=[]
    for d,v in raw.items():
        d=pd.Timestamp(d).strftime('%Y-%m-%d')
        if d>day or d not in bars.index or any(v.get(k) is None for k in ('외인','기관')):continue
        p=float(bars.loc[d,'close']); vol=float(bars.loc[d,'volume'])
        if not math.isfinite(p*vol) or p<=0 or vol<=0:continue
        out.append(dict(date=d,code=code,sector=sector,foreign=v['외인']*p,institution=v['기관']*p,turnover=p*vol))
    return out

def aggregate(rows,universe,dates,day):
    out=[]
    for sector in sorted({u[0] for u in universe}):
        codes={u[1] for u in universe if u[0]==sector}
        for n in (1,5,20):
            window=list(dates)[-n:]; r=[x for x in rows if x['sector']==sector and x['date'] in window]
            complete={c for c in codes if len({x['date'] for x in r if x['code']==c})==n and len(window)==n}
            r=[x for x in r if x['code'] in complete]; coverage=len(complete)/len(codes); total=sum(x['turnover'] for x in r)
            ok=coverage>=.7 and len(complete)>=2 and total>0
            out.append(dict(date=day,sector=sector,period=n,coverage=coverage,foreign_pct=100*sum(x['foreign'] for x in r)/total if ok else None,institution_pct=100*sum(x['institution'] for x in r)/total if ok else None))
    return out

def size(price,stop,cost=.0033):
    if not all(isinstance(x,(int,float)) and math.isfinite(x) for x in (price,stop)) or not 0<stop<price:return None
    return min(.10,.005/((price-stop)/price+cost))

def candidates(w,rot,flows,us):
    phase={x['sector']:x['phase'] for x in rot}; f={x['sector']:x for x in flows if x['period']==5}; out=[]
    for x in w:
        s=x['섹터']; p=x.get('전략기준가'); stop=x.get('전략손절가'); weight=size(p,stop); risk=x.get('전략위험상태')=='위험 산술 충족' and weight is not None
        a=f.get(s,{}); fp=a.get('foreign_pct'); ip=a.get('institution_pct'); flow=None if fp is None or ip is None else fp>0 and ip>0
        lead=phase.get(s)=='주도'; u=us.get(s); strong=None if u is None else u>0
        out.append(dict(**x,phase=phase.get(s),flow=flow,us=strong,weight=weight,strategies=[k for k,v in {'A':risk,'C':risk and lead,'D':risk and lead and flow is True,'E':risk and lead and strong is True,'F':risk and lead and flow is True and strong is True}.items() if v]))
    return out

def render(st,root,day):
    st.subheader('RQ052~054 수급 및 독립 관찰 연구')
    p=root/'plus'/(day+'.json')
    if not p.exists():st.info('해당 거래일 통합 관찰 자료 미수집');return
    try:
        x=json.loads(p.read_text(encoding='utf-8'))
        if x['date']!=day:raise ValueError('날짜 불일치')
        f=pd.DataFrame(x['flows']); n=st.selectbox('수급 기간',[1,5,20],key='plus_period'); st.dataframe(f[f.period==n].round(3),hide_index=True)
        st.caption('순매수 주수 × 종가 추정액 / 거래량 × 종가. 실제 순매수 거래대금 아님. 70% 이상 및 최소 2종목 완전 자료만 표시.')
        st.dataframe(pd.DataFrame(x['candidates']),hide_index=True); st.caption('비중: 계좌 위험 0.5%, 종목 최대 10%, 비용 0.33% 가정. 체결 아님.')
        st.dataframe(pd.DataFrame(x['outcomes']),hide_index=True); st.caption('독립 신호별 다음 시가→5/10/20일 종가 결과. 계좌 수익률 또는 실제 체결 아님.')
    except (ValueError,KeyError,OSError,TypeError) as e:st.warning('통합 연구 파일 오류: '+str(e))
