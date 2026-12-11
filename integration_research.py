"""Exploratory US/KR signal combinations, forward-response windows and current supply.
No rank input. Historical supply is deliberately not backfilled from current observations.
"""
import math
import pandas as pd
import numpy as np
import exchange_calendars as xc
from freshness import utc

RULES=('ETF','대표기업','동시강세','둘중하나')

def _number(x):
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (TypeError,ValueError): return None

def _signal(a,b):
    a,b=_number(a),_number(b)
    return None if a is None or b is None else bool(a>0 and a>b)

def response_research(pairs,calendar):
    """D1 is the first KR close following the US signal. Delayed analysis is decided
    after D1 close, uses only D2..D5, and never crosses the existing split. Daily
    excess returns are summed (not compounded P&L). Overlapping windows remain descriptive.
    """
    f=pd.DataFrame(pairs); c=pd.DataFrame(calendar)
    if f.empty or c.empty: return [],[]
    dates=sorted(c['KR일'].astype(str).unique()); pos={d:i for i,d in enumerate(dates)}
    records=[]; stats=[]
    for (sector,etf),g in f.groupby(['섹터','ETF']):
        g=g.sort_values('KR일'); lookup={str(r['KR일']):r for r in g.to_dict('records')}
        for day,r in lookup.items():
            a=_signal(r['ETF수익률_%'],r['SPY수익률_%']); b=_signal(r['바스켓수익률_%'],r['SPY수익률_%']); d1=_number(r['KR초과_%p'])
            if a is None or b is None or d1 is None: continue
            base={'섹터':sector,'ETF':etf,'KR일':day,'US종가':r.get('US종가'),'구간':r['구간'],'시장국면':r.get('시장국면','미산정'),'ETF신호':a,'대표기업신호':b,'동시강세신호':a and b,'둘중하나신호':a or b,'D1초과_%p':d1,'D1미반영':d1<=0}
            for h in (1,3,5):
                if h>1 and day not in pos: continue
                future=[day] if h==1 else dates[pos[day]:pos[day]+h]; rows=[lookup.get(d) for d in future]
                ok=len(rows)==h and all(z is not None and z['구간']==r['구간'] and _number(z['KR초과_%p']) is not None for z in rows)
                if not ok: continue
                ys=[float(z['KR초과_%p']) for z in rows]
                records.append({**base,'유형':'누적','기간':h,'결과종료일':future[-1],'결과초과합_%p':sum(ys)})
                if h>1 and d1<=0: records.append({**base,'유형':'D1미반영후','기간':h,'결과종료일':future[-1],'결과초과합_%p':sum(ys[1:])})
    if not records: return [],[]
    d=pd.DataFrame(records)
    for keys,g in d.groupby(['섹터','ETF','구간','유형','기간']):
        for regime in ('전체','상승','하락','횡보','반등'):
            sub=g if regime=='전체' else g[g['시장국면']==regime]
            for rule,col in zip(RULES,('ETF신호','대표기업신호','동시강세신호','둘중하나신호')):
                a=sub.loc[sub[col],'결과초과합_%p']; b=sub.loc[~sub[col],'결과초과합_%p']; ok=len(a)>=20 and len(b)>=20
                stats.append(dict(zip(('섹터','ETF','구간','유형','기간'),keys),시장국면=regime,방식=rule,표본수=len(sub),신호수=len(a),비신호수=len(b),신호평균초과합_pp=float(a.mean()) if len(a) else None,비신호평균초과합_pp=float(b.mean()) if len(b) else None,평균개선_pp=float(a.mean()-b.mean()) if ok else None,강세율개선_pp=float((a.gt(0).mean()-b.gt(0).mean())*100) if ok else None,상태='탐색적 · 중첩 표본 · 배점 미반영' if ok else '신호/비신호 각각 20개 미만'))
    return stats,records

def supply_observation(row,bars,observed_at):
    """Current observed share-flow / volume; not value-weighted flow. Strict same-date alignment."""
    d={'섹터':row.get('섹터'),'종목코드':str(row.get('종목코드','')),'종목명':row.get('종목명'),'가격기준일':row.get('기준일'),'수급기준일':row.get('수급기준일'),'관측시각':str(utc(observed_at)),'수급연구배점반영':False}
    aligned=bool(row.get('기준일') and row.get('기준일')==row.get('수급기준일') and bars and str(bars[-1]['date'])==row['기준일'] and row.get('수급비교가능') is True)
    expected=[]
    if aligned:
        try:
            sched=xc.get_calendar("XKRX").schedule.loc[:row["기준일"]]
            expected=pd.DatetimeIndex(sched.index[-10:]).strftime("%Y-%m-%d").tolist()
            aligned=bool(expected and expected[-1]==row["기준일"] and utc(sched["close"].iloc[-1])<=utc(observed_at))
        except Exception: aligned=False
    for n in (1,3,5,10):
        a,b=_number(row.get(f'외인{n}일')),_number(row.get(f'기관{n}일')); v=[_number(x.get('volume')) for x in bars[-n:]]
        ok=aligned and len(v)==n and len(expected)>=n and [str(x["date"]) for x in bars[-n:]]==expected[-n:] and all(x is not None and x>0 for x in v) and a is not None and b is not None
        d[f'외인{n}일_거래량대비_%']=a/sum(v)*100 if ok else None; d[f'기관{n}일_거래량대비_%']=b/sum(v)*100 if ok else None; d[f'합산{n}일_거래량대비_%']=(a+b)/sum(v)*100 if ok else None
        d[f'{n}일수급사유']='동일 기준일 · 순매수 주수/거래량' if ok else ('가격·수급 기준일 불일치' if not aligned else '연속 수급 또는 거래량 표본 부족')
    f,i=d['외인3일_거래량대비_%'],d['기관3일_거래량대비_%']; p=_number(row.get('5일등락_%')); s=d['합산5일_거래량대비_%']
    d['3일동반순매수']=None if f is None or i is None else f>0 and i>0
    d['5일가격수급괴리']='미산정 · 5일 가격/수급 부족' if p is None or s is None else ('가격 하락·합산 순매수' if p<0 and s>0 else '가격 상승·합산 순매도' if p>0 and s<0 else '가격·수급 괴리 조건 없음')
    return d

def current_integration(rows,charts,links,etfs,regime,asof):
    supply=[supply_observation(r,charts.get(str(r['종목코드']),[]),asof) for r in rows]; etf={r['섹터']:r for r in etfs}; out=[]
    for l in links:
        sec=l['섹터']; e=etf.get(sec,{}); group=[r for r in supply if r['섹터']==sec]; known=[r for r in group if r['합산3일_거래량대비_%'] is not None]; a=_number(e.get('ETF1일_%')); ar=_number(e.get('ETF1일상대_%p')); br=_number(l.get('미국흐름1일상대_%p'))
        # ETF absolute return and its relative return reveal SPY for same-session basket comparison.
        spy=a-ar if a is not None and ar is not None else None
        dates_match=bool(e.get('ETF기준시각') and e.get('ETF기준시각')==l.get('미국배점기준시각',l.get('미국확정종가시각')))
        # Timestamp strings may differ in format; compare in UTC if parseable.
        if not dates_match:
            try: dates_match=utc(str(e['ETF기준시각']).replace(' KST','+09:00'))==utc(str(l.get('미국배점기준시각') or l.get('미국확정종가시각')).replace(' KST','+09:00'))
            except Exception: dates_match=False
        es=None if a is None or ar is None else a>0 and ar>0
        bs=None if br is None or spy is None or not dates_match else br>0 and br+spy>0
        coverage=len(known)/len(group) if group else 0; breadth=100*sum(r['합산3일_거래량대비_%']>0 for r in known)/len(known) if known and coverage>=.75 and len({r['수급기준일'] for r in known})==1 else None
        gap=_number(l.get('흐름미반영점수'))
        out.append({'섹터':sec,'ETF':e.get('ETF'),'시장국면':regime.get('시장국면'),'US기준시각':e.get('ETF기준시각'),'ETF강세':es,'대표기업강세':bs,'동시강세':None if es is None or bs is None else es and bs,'미국신호사유':'동일 세션 비교' if dates_match and es is not None and bs is not None else '미국 기준시각 또는 필수수익률 부족','ETF품질':e.get('ETF현재품질'),'대표기업품질':l.get('미국배점품질'),'국내수급기준일':next(iter({r['수급기준일'] for r in known}),None) if len({r['수급기준일'] for r in known})==1 else None,'관측시각':str(utc(asof)),'미반영연구점수':gap,'미반영사유':l.get('흐름미반영점수사유'),'누적검증통과':l.get('흐름누적검증통과'),'지연검증통과':l.get('흐름지연검증통과'),'국내수급확인':f'{len(known)}/{len(group)}','국내3일순매수확산_%':breadth,'국내수급사유':'75% 이상 동일보정 기준일 확보' if breadth is not None else '동일 기준일 수급 75% 미만 또는 구성 기준일 혼재','연구배점반영':False})
    return out,supply


def append_integration_quality(quality,current,supply,stats,status):
    n=sum(r.get('동시강세') is not None for r in current); m=sum(r.get('합산3일_거래량대비_%') is not None for r in supply)
    total=len(stats); valid=sum(r.get('평균개선_pp') is not None for r in stats)
    items=[('통합 현재 미국신호',n,len(current),'동일 세션 ETF/대표기업 신호'),('현재 3일 수급 관측',m,len(supply),'동일 확정 가격/수급일'),('통합 후속 연구 표본',valid,total,'각 신호·비신호 최소 20개 · 중첩 표본')]
    checks=[]
    for name,x,y,detail in items:
        ok=y>0 and x==y and not status.startswith('연구 처리 실패')
        checks.append({'영역':'통합 전략 연구','검사항목':name,'현재값':f'{x}/{y}','기준':'연구 자료 확보','판정':'PASS' if ok else 'WARN','상세':detail+' · '+status,'미산정 사유':'해당 없음' if ok else detail,'권장조치':'통합 연구 CSV 확인'})
    quality.setdefault('검사결과',[]).extend(checks); quality.setdefault('문제목록',[]).extend(x.copy() for x in checks if x['판정']=='WARN')
    summary=quality.setdefault('요약',{}); n=sum(x['판정']=='PASS' for x in checks); w=len(checks)-n
    summary['PASS']=summary.get('PASS',0)+n; summary['WARN']=summary.get('WARN',0)+w; summary.setdefault('FAIL',0)
    quality.setdefault('영역별요약',[]).append({'영역':'통합 전략 연구','판정':'WARN' if w else 'PASS','통과':n,'주의':w,'오류':0,'검사항목':len(checks)})
    quality['전체판정']='FAIL' if summary['FAIL'] else ('WARN' if summary['WARN'] else 'PASS')
    return quality
