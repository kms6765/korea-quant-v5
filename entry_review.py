"""Independent entry diagnostics and home summary. No change to ranking or trade plan.
All values are as-of the existing scan; no forecast of fill prices or profit.
"""
import math
import pandas as pd


def number(value):
    try:
        v=float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def truth(value):
    return str(value).strip().lower() in {'true','1','1.0','yes'}


def review_entry(row, market_risk=False, market_known=True):
    p,s,t,a,c=(number(row.get(k)) for k in ('기준진입가','손절가','목표가','ATR14','예상왕복비용_%'))
    out={'진입검토상태':'미산정','진입검토사유':'가격·손절·목표·ATR·비용 입력 부족 또는 가격 순서 오류',
         '비용차감손익비':None,'진입위험_ATR':None,'구조저항기준가격상한':None,
         '가격상한사유':'현재가보다 높은 20/60일 저항 또는 위험 입력 미확인', '홈진입후보':False,
         '순1.5R필요가격':None,'실제저항순손익비':None,'구조손익비상태':'미산정 · 가격 입력 부족'}
    if any(v is None for v in (p,s,t,a,c)) or not (0<s<p<t and a>0 and 0<=c<100):
        return out
    risk=p-s; cost=p*c/100
    rr=(t-p-cost)/(risk+cost)
    out.update({'비용차감손익비':round(rr,3),'진입위험_ATR':round(risk/a,3)})
    # A conditional ceiling only when a real prior resistance is identified.
    # For fixed stop s and target resistance h, (h-p-p*c)/(p-s+p*c)>=1.5.
    # Also require <=8% gross risk and <=3 ATR. Never change the existing stop.
    h=number(row.get('근접저항'))
    out['순1.5R필요가격']=math.ceil(p+1.5*risk+2.5*cost)
    out['구조손익비상태']='미산정 · 실제 과거 저항 없음'
    if h is not None and h>p:
        net=(h-p-cost)/(risk+cost)
        out['실제저항순손익비']=round(net,3)
        out['구조손익비상태']='순1.5R 산술 충족 · 실제 저항 도달 미검증' if net>=1.5 else '실제 저항 기준 순1.5R 미달'
    if rr<1.5:
        out['기존목표순손익비사유']='기존 1차 목표는 총손익비 최대 1.5R · 비용 차감 후 1.5R 미달 가능'
    else:
        out['기존목표순손익비사유']='기존 1차 목표 순1.5R 충족' 
    if h is not None and h>p:
        ceiling=min(s/.92,s+3*a,(h+1.5*s)/(2.5*(1+c/100)))
        if math.floor(ceiling)>s:
            out['구조저항기준가격상한']=math.floor(ceiling)
            out['가격상한사유']='고정 손절·실제 과거 저항·현재 ATR/비용 가정의 참고 상한; 가격 변경 시 전부 재산정'
        else:
            out['가격상한사유']='고정 손절 위에서 세 가지 조건을 동시에 만족하는 가격 없음'
    elif h is None:
        out['가격상한사유']='근접저항 미확인: 1.5R 산술 목표를 실제 저항으로 간주하지 않음'
    reasons=[]
    if risk/p*100>8 or risk/a>3 or truth(row.get('손절폭경고')): reasons.append('손절폭 과다')
    # Existing target1 is capped at 1.5R; demanding net 1.5R would reject it by construction.
    if (t-p)/risk<1.5 or row.get('리스크상태')=='보상 여력 부족': reasons.append('기존 1차 손익비 1.5 미달')
    if truth(row.get('호가경계주의')): reasons.append('호가 비용 주의')
    if truth(row.get('비용비중경고')): reasons.append('1R 대비 비용 과다')
    if reasons:
        out.update({'진입검토상태':'위험조건 미충족','진입검토사유':' · '.join(reasons)})
    elif market_risk or not market_known:
        out.update({'진입검토상태':'시장 확인 대기','진입검토사유':'시장 위험 경보' if market_risk else '시장 지표 미확인'})
    elif not truth(row.get('가격패턴충족')) or not truth(row.get('거래량확인')):
        out.update({'진입검토상태':'패턴 확인 대기','진입검토사유':'기존 가격 패턴 또는 거래량 확인 조건 미충족'})
    elif not truth(row.get('수급비교가능')) or (number(row.get('수급합산강도_%')) or 0)<=0:
        out.update({'진입검토상태':'수급 확인 대기','진입검토사유':'비교 가능한 양의 순매수 강도 미확인'})
    elif not any(x in str(row.get('최종우선순위','')) for x in ('최우선','발사 대기','밴드 워킹')):
        out.update({'진입검토상태':'기존 타깃 대기','진입검토사유':'기존 최종 타깃 조건 미충족'})
    else:
        out.update({'진입검토상태':'조건 통과','진입검토사유':'현재 스캔 기준 위험·시장·패턴·수급·기존 타깃 조건 충족; 실제 체결 전 재확인','홈진입후보':True})
    return out


def sector_overview(rows, links):
    """One row per sector, using actual stock-applied domestic score only if consistent."""
    frame=pd.DataFrame(rows)
    output=[]
    for link in links:
        sector=link.get('섹터'); us=number(link.get('미국흐름배점12'))
        group=frame[frame['섹터'].eq(sector)] if '섹터' in frame else pd.DataFrame()
        domestic=pd.to_numeric(group.get('국내섹터배점8',pd.Series(dtype=float)),errors='coerce').dropna().unique()
        kr=float(domestic[0]) if len(domestic)==1 else None
        cumulative=truth(link.get('흐름누적검증통과'))
        selected=number(link.get('흐름누적선택기간'))
        output.append({'섹터':sector,'미국 /12':us,'국내 /8':kr,'합계 /20':round(us+kr,2) if us is not None and kr is not None else None,
            '미국 배점 품질':link.get('미국배점품질') or '미확인','미국 추세':link.get('흐름추세상태','미확인'),'누적 연구':f'{int(selected)}일 · 검증 통과' if cumulative and selected is not None else '미통과/미선정',
            '시차 상태':link.get('시차신호상태','미확인'),'국내 배점 상태':'확인' if kr is not None else '미산정/종목 간 불일치'})
    return pd.DataFrame(output,columns=['섹터','미국 /12','국내 /8','합계 /20','미국 배점 품질','미국 추세','누적 연구','시차 상태','국내 배점 상태'])
