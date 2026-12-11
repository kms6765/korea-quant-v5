"""V8.6.11 experimental live ranking; original V8.6.4 scoring is retained separately.
A known weak US market is not missing. Fixed 12-point allocation: 5 trend,
3 breadth, 2 legacy validated active lag, 2 reserved (zero until independent validation).
No claim of calibrated probability or profitable strategy.
"""
import math
import numpy as np
from missing_reasons import lag_missing_reason

FIELDS = ('미국배점품질','미국배점기준시각','미국보완티커수','미국최신커버리지','미국보완사유','미국확정종가시각','미국추세배점5','미국확산배점3','미국시차배점2','미국미반영예약2','미국흐름배점12','미국흐름상태','미국종가잠정','미국흐름기준일', *(f'미국흐름{h}일상대_%p' for h in (1,3,5,10,20)), *(f'미국흐름{h}일확산_%' for h in (1,3,5)))

def finite(v):
    try: return math.isfinite(float(v))
    except (TypeError, ValueError): return False

def components(rel, breadth):
    weights = {1:(10,1.5),3:(15,2.5),5:(20,3),10:(20,5),20:(20,8)}
    if not all(finite(rel.get(h)) for h in weights) or not all(finite(v) for v in breadth):
        return None,None
    # The old trend included breadth; remove that component before adding separate breadth.
    trend=sum(w*min(1,max(0,float(rel[h])/scale)) for h,(w,scale) in weights.items())/85*5
    broad=sum(min(100,max(0,float(v))) for v in breadth)/300*3
    return round(trend,3),round(broad,3)

def policy_state(state, active_score=None, provisional=False):
    out={k:state.get(k) for k in FIELDS}
    a,b=out['미국추세배점5'],out['미국확산배점3']
    out['미국종가잠정']=bool(provisional)
    if not (finite(a) and finite(b) and out['미국확정종가시각']):
        out.update({'미국흐름배점12':None,'미국시차배점2':None,'미국미반영예약2':None,'미국흐름상태':'미확인 (확정 미국 일봉 부족)'})
    else:
        bonus=round(min(100,max(0,float(active_score)))/100*2,3) if finite(active_score) else 0.
        out.update({'미국시차배점2':bonus,'미국미반영예약2':0.,'미국흐름배점12':round(float(a)+float(b)+bonus,3),
                    '미국흐름상태':'최근 확정 종가 · 다음 미국장 갱신 예정' if provisional else '최근 확정 종가 적용'})
    return out

def apply_flow_policy(rows, links):
    """Run after legacy attach_supply_to_targets on a fresh copy, before news/risk ranking."""
    lookup={r['섹터']:r for r in links}
    for row in rows:
        link=lookup.get(row['섹터'],{})
        row.update({k:link.get(k) for k in FIELDS})
        legacy=row.get('미국섹터배점12')
        row['기존미국배점12']=legacy
        row['기존미국배점미반영사유']=("기존 전략의 유효한 미국→한국 시차 신호가 현재 활성화되지 않아 기존 미국 배점이 없음: "+lag_missing_reason({**row, **link})) if not finite(legacy) else "기존 전략의 미국 배점 반영"
        row['기존타깃점수']=row.get('타깃종합점수')
        row['기존점수커버리지']=row.get('점수커버리지_점')
        row['점수체계버전']='V8.6.11_FLOW_100_EXPERIMENTAL'
        # US close is valid for live ranking even if KR close is stale, but never
        # combine with stale stock technical inputs. Prior KR date = latest completed session.
        aligned=(row.get('기준일') is not None and str(row['기준일'])==str(link.get('미국흐름기준일')))
        new=link.get('미국흐름배점12') if aligned else None
        if not aligned:
            row['미국흐름상태']='국내 종목 기준일 불일치 · 미반영'
            row['미국배점품질']='미산정 · 국내 기준일 불일치'
        provisional=bool(link.get('미국종가잠정'))
        row['미국종가적용상태']=("최근 확정 미국 종가 사용 · 다음 한국장 전 미국장 추가 종가 가능(잠정 적용)" if provisional else "최근 확정 미국 종가 사용 · 다음 갱신 대기")
        if not aligned:
            row['미국배점미반영사유']=f"국내 종목 기준일 {row.get('기준일')}과 미국 흐름 기준일 {link.get('미국흐름기준일')}이 일치하지 않아 종목 점수에 연결하지 않음"
        elif not finite(new):
            row['미국배점미반영사유']="미국 확정 종가·SPY·대표기업 상대강도/상승확산 중 필수 입력이 부족해 미국 12점 계산 불가"
        else:
            lag_part=float(link.get('미국시차배점2') or 0.0)
            lag_why=lag_missing_reason({**row, **link}) if lag_part <= 0 else "검증된 시차 신호가 현재 활성화되어 일부 반영"
            row['미국배점미반영사유']=(f"추세 {float(link.get('미국추세배점5') or 0):.2f}/5 + 확산 {float(link.get('미국확산배점3') or 0):.2f}/3 + 시차 {lag_part:.2f}/2 반영. 예약 2점은 독립 검증 전 0점. 시차 설명: {lag_why}")
        row['미국미반영예약2사유']="지연 반응의 독립 검증이 완료되지 않아 예약 2점은 현재 0점으로 유지"
        row['미국시차배점2사유']=lag_missing_reason({**row, **link}) if not finite(link.get('미국시차배점2')) or float(link.get('미국시차배점2') or 0) == 0 else "검증된 활성 시차 신호에 따라 일부 배점 반영"
        if finite(new) and link.get('미국배점품질')=='마감시세 보완 · 일봉 확인 대기':
            row['미국종가적용상태']=link['미국배점품질']
            row['미국배점미반영사유']=str(link.get('미국보완사유'))+' · '+row['미국배점미반영사유']
            row['미국시차배점2사유']='일봉 확인 전 시차 배점 제외'
        tech=row.get('기술점수60')
        if not finite(tech):
            row['미국섹터배점12']=None
            row['미국배점품질']='미산정 · 기술점수 부족'
            row['미국배점미반영사유']="국내 기술점수 60점이 산출되지 않아 미국 산업 점수도 종목 종합점수에 연결하지 않음"
            row['국내섹터배점8사유']="국내 기술점수 60점이 미산정되어 섹터 점수도 종목 종합점수에 연결하지 않음"
            row['미국배점구성요약']="기술점수 미산정으로 종목 종합점수 연결 보류"
            continue
        domestic=row.get('국내섹터배점8'); rs=row.get('개별RS점수5'); supply=row.get('수급점수15')
        if finite(domestic):
            row['국내섹터배점8사유'] = '국내 섹터 수급 또는 가격 순환 지표를 8점 기준으로 환산해 반영'
        else:
            raw_domestic = row.get('국내섹터수급점수')
            rotation = row.get('섹터순환점수')
            if finite(raw_domestic) or finite(rotation):
                row['국내섹터배점8사유'] = '국내 섹터 원천 점수는 있으나 종목 기준일·환산 조건을 충족하지 못해 미반영'
            else:
                row['국내섹터배점8사유'] = '국내 섹터 수급 표본 또는 가격 순환 지표가 부족해 8점 배점을 계산하지 못함'
        row['미국배점구성요약'] = (
            f"추세 {float(link.get('미국추세배점5') or 0):.2f}/5 · "
            f"확산 {float(link.get('미국확산배점3') or 0):.2f}/3 · "
            f"시차 {float(link.get('미국시차배점2') or 0):.2f}/2 · 예약 0/2"
            if finite(new) else "미국 12점 미산정"
        )
        parts=[float(v) for v in (domestic,new) if finite(v)]
        sector=round(sum(parts),1) if parts else None
        available=(8 if finite(domestic) else 0)+(12 if finite(new) else 0)
        coverage=60+(5 if finite(rs) else 0)+(15 if finite(supply) else 0)+available
        penalty=int(row.get('과열감점') or 0)
        raw=float(tech)+sum(float(v) for v in (rs,supply,sector) if finite(v))
        score=round(float(np.clip(raw/coverage*100+penalty,0,100)),1)
        us_text=f'{float(new):.2f}/12 (추세5·확산3·시차2·예약2)' if finite(new) else '미확인 · 12점 제외'
        # Use existing detailed domestic/supply calculations; only replace US component.
        row.update({'국내섹터배점8':round(float(domestic),1) if finite(domestic) else None,
                    '미국섹터배점12':round(float(new),1) if finite(new) else None,'섹터점수20':sector,'섹터점수10':sector,
                    '섹터점수확인배점':available,'점수커버리지_점':coverage,'점수커버리지_%':float(coverage),
                    '점수기준범위':f'{coverage}/100점 적용 범위 (미국 예약 2점은 0점)','타깃수급반영범위':f'{coverage}/100점 적용 범위',
                    '점수확인범위':f'기술60 · RS {5 if finite(rs) else 0} · 개별수급 {15 if finite(supply) else 0} · 국내섹터 {8 if finite(domestic) else 0} · 미국 {12 if finite(new) else 0}',
                    '타깃종합점수':score,'패턴점수':score,'타깃점수상태':'신규 흐름 후보 전략 · '+str(row['미국흐름상태']),
                    '미국신규세션점수상태':row['미국흐름상태'],
                    '점수산출식':f'({float(tech):.1f}+{float(rs) if finite(rs) else 0:.1f}+{float(supply) if finite(supply) else 0:.1f}+{float(sector) if finite(sector) else 0:.1f})/{coverage}×100{penalty:+d}'})
        for detail in row.get('점수상세') or []:
            if str(detail.get('항목','')).startswith('⑦'):
                detail.update({'현재 수치':f'미국 {us_text} + 국내 {domestic}/8','배점 기준':'미국 5+3+2+예약2, 국내8 · 미검증 예약 0','획득':f'+{sector:.1f}' if sector is not None else '미확인','확인배점':available,'미반영 사유':row.get('미국배점미반영사유','해당 없음')})
    return rows

def compare_flow_trades(trades, universe, delay_map):
    """Predeclared strong base >= 5/8 vs same known-score technical trades.
    No future US closes, identical next-open execution/cost. Exploratory only.
    """
    sectors={str(i[1]):i[0] for i in universe}
    histories={k:{r['시차관찰기준일']:r for r in v.get('시차이력',[])} for k,v in delay_map.items()}
    base=[]; strong=[]; weak=[]
    for t in trades:
        s=histories.get(sectors.get(str(t.get('종목코드'))),{}).get(str(t.get('진입일')),{})
        a,b=s.get('미국추세배점5'),s.get('미국확산배점3')
        if not (finite(a) and finite(b)): continue
        enriched={**t,'미국기초배점8':round(a+b,3)}
        base.append(enriched); (strong if a+b>=5 else weak).append(enriched)
    return base,strong,weak


def apply_fixed_rank_basis(rows, links):
    """V8.6.11 fixed-denominator candidate ranking; retain prior normalized score.
    A missing component stays missing, not weak; ranking cannot gain points from its absence.
    """
    lookup={r['섹터']:r for r in links}
    for r in rows:
        lk=lookup.get(r.get('섹터'),{})
        for k in ('미국예상확정종가시각','미국참고종가시각','미국참고기초배점8','미국최신성사유'):
            r[k]=lk.get(k)
        if not finite(r.get('미국섹터배점12')) and lk.get('미국참고종가시각')!=lk.get('미국예상확정종가시각') and lk.get('미국최신성사유'):
            r['미국배점미반영사유']=lk['미국최신성사유']+' · 이전 8점은 참고용이며 현재 배점 제외'
            r['미국흐름상태']='최신 미국 종가 누락 · 참고용 분리'
            r['미국종가적용상태']='최신 확정 종가 미확보 · 참고 종가 별도 표시'
        elif not finite(r.get('미국섹터배점12')):
            r['미국종가적용상태']='미반영 · 필수 입력 또는 국내 기준일 확인'
        r['고정100점적용']=True
        r['확인범위환산점수']=r.get('타깃종합점수')
        r['고정원점수100']=None
        if not finite(r.get('기술점수60')): continue
        raw=sum(float(r[k]) for k in ('기술점수60','개별RS점수5','수급점수15','섹터점수20') if finite(r.get(k)))
        penalty=float(r.get('과열감점') or 0)
        fixed=round(float(np.clip(raw+penalty,0,100)),1)
        r.update({'고정원점수100':round(raw,3),'타깃종합점수':fixed,'패턴점수':fixed,
                  '점수산출식':f'{raw:.3f}{penalty:+.0f} (고정 100점 기준, 미확인 항목은 별도 표시)',
                  '점수기준범위':f"고정 100점 · 확인 {r.get('점수커버리지_점')}/100 · 예약 2점 비활성"})
    return rows
