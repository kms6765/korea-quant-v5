"""Independent prospective research. No orders or existing ledger writes."""
import math,json
from pathlib import Path
import pandas as pd

def flow_rows(code,sector,bars,day,diagnostics=None):
    from data_fetcher import http_get,_extract_investor_rows
    urls=[('integration',f'https://m.stock.naver.com/front-api/stock/domestic/integration?code={code}&endType=stock'),('trend',f'https://m.stock.naver.com/front-api/stock/domestic/trend?code={code}'),('stock integration',f'https://m.stock.naver.com/api/stock/{code}/integration'),('detail',f'https://m.stock.naver.com/api/domestic/detail/{code}/trend?tradeType=KRX&startIdx=0&pageSize=20'),('v2',f'https://m.stock.naver.com/api/stockSecurity/investor-trend/v2/domestic/{code}?exchangeType=all&size=20')]
    raw={}; attempts=[]
    for label,url in urls:
        try:
            res=http_get(url,timeout=(3,5))
            if res.status_code in (403,429):
                attempts.append(f'{label}: HTTP {res.status_code}');break
            res.raise_for_status()
            parsed=_extract_investor_rows(res.json()); attempts.append(f'{label}: {len(parsed)} rows')
            for d,v in parsed.items():
                row=raw.setdefault(d,{})
                for k in ('외인','기관'):
                    if row.get(k) is None:row[k]=v.get(k)
            recent=sorted(d for d in bars.index if d<=day)[-20:]
            if len(recent)==20 and all(all(raw.get(d.replace('-',''),{}).get(k) is not None for k in ('외인','기관')) for d in recent):break
        except Exception as e:attempts.append(f'{label}: {type(e).__name__}')
    out=[]
    for d,v in raw.items():
        d=pd.Timestamp(d).strftime('%Y-%m-%d')
        if d>day or d not in bars.index or any(v.get(k) is None for k in ('외인','기관')):continue
        p=float(bars.loc[d,'close']); vol=float(bars.loc[d,'volume'])
        if not math.isfinite(p*vol) or p<=0 or vol<=0:continue
        out.append(dict(date=d,code=code,sector=sector,foreign=v['외인']*p,institution=v['기관']*p,turnover=p*vol))
    if diagnostics is not None:diagnostics.append(dict(code=code,attempts=attempts,matched=len(out),latest=max((x['date'] for x in out),default=None)))
    return out

def aggregate(rows,universe,dates,day):
    out=[]
    for sector in sorted({u[0] for u in universe}):
        codes={u[1] for u in universe if u[0]==sector}
        for n in (1,5,20):
            window=[d for d in dates if d<=day][-n:]; r=[x for x in rows if x['sector']==sector and x['date'] in window]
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
        st.dataframe(pd.DataFrame(x['candidates']).rename(columns={'phase':'섹터 단계','flow':'수급 충족','us':'미국 강세','weight':'진입 비중(비율)','strategies':'충족 전략'}),hide_index=True); st.caption('비중: 계좌 위험 0.5%, 종목 최대 10%, 비용 0.33% 가정. 체결 아님.')
        st.dataframe(pd.DataFrame(x['outcomes']),hide_index=True); st.caption('독립 신호별 다음 시가→5/10/20일 종가 결과. 계좌 수익률 또는 실제 체결 아님.')
    except (ValueError,KeyError,OSError,TypeError) as e:st.warning('통합 연구 파일 오류: '+str(e))

def render_paper(st,root,day):
    import plotly.express as px
    st.subheader('수급 히트맵 · 실제 확보된 날짜만')
    rows=[]
    for p in sorted((root/'plus').glob('*.json')):
        if p.stem<=day:rows.extend(json.loads(p.read_text())['flows'])
    if rows:
        f=pd.DataFrame(rows); n=st.selectbox('수급 누적 기간',[1,5,20],key='rq56_n'); k=st.selectbox('투자자',['foreign_pct','institution_pct'],format_func=lambda k:'외국인' if k=='foreign_pct' else '기관'); f=f[f.period==n]; h=f.pivot(index='sector',columns='date',values=k).astype(float)
        if h.notna().any().any():st.plotly_chart(px.imshow(h,aspect='auto',color_continuous_scale=['#2863ad','#eeeeee','#c63d3d'],color_continuous_midpoint=0),use_container_width=True)
        else:st.info('수급 확보 자료 없음 — 0으로 대체하지 않음')
    st.subheader('독립 모의투자 6계좌')
    paths=[p for p in sorted((root/'paper').glob('*.json')) if p.stem<=day]
    if not paths:st.info('2026-12-21 이후 신규 관찰 신호부터 추적 대기');return
    x=json.loads(paths[-1].read_text());names=dict(zip('ABCDEF',['A 눌림목','B 순환매','C 주도+눌림목','D C+수급','E C+미국','F 전체 결합'])); a=pd.DataFrame(x['accounts']); a['strategy']=a.strategy.map(names); st.dataframe(a.rename(columns={'strategy':'전략','equity':'평가금액','return_pct':'수익률(%)','mdd_pct':'MDD(%)','closed':'청산수','win_pct':'승률(%)','positions':'보유수','excess_pct':'시장 초과(%p)'}),hide_index=True); e=pd.DataFrame(x['equity']);
    if not e.empty and e.date.nunique()>1:st.plotly_chart(px.line(e,x='date',y='equity',color='strategy'),use_container_width=True)
    if e.empty or e.date.nunique()<2:st.info('연구 시작 — 다음 거래일 체결 대기')
    if x['trades']:st.dataframe(pd.DataFrame(x['trades']),hide_index=True)
    st.caption('연구용: 다음 시가 진입, 최대 10종목, 20거래일 청산, 왕복 0.33% 비용. B는 주도 섹터 종목코드순 최대 10개, 구조 손절 없음. 누락 신호일: '+str(x['missing_signal_dates']))
