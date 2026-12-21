"""Read-only observation dashboard; no strategy changes."""
import json
import math
import pandas as pd

def number(v):
    try:
        v=float(v)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError):return None

def build(today,payload):
    f={r['sector']:r for r in payload.get('flows',[]) if r['period']==5}
    sectors=[]
    for r in today.to_dict('records'):
        a=f.get(r['sector'],{}); x=number(a.get('foreign_pct')); y=number(a.get('institution_pct'))
        sectors.append({'섹터':r['sector'],'단계':r['phase'],'일간(%)':r['daily'],'5일(%)':r['return5'],'RS 변화':r['momentum'],'외인 5일(%)':x,'기관 5일(%)':y,'수급 확보율(%)':None if number(a.get('coverage')) is None else 100*float(a['coverage']),'수급':'미확보' if x is None or y is None else '동반 순매수' if x>0 and y>0 else '동반 순매수 아님','단기 급등 관찰': '해당' if number(r['daily']) is not None and r['daily']>=5 else '미해당'})
    candidates=[]
    for r in payload.get('candidates',[]):
        p=number(r.get('전략기준가')); stop=number(r.get('전략손절가')); target=number(r.get('전략저항목표')); w=number(r.get('weight')); valid=p is not None and stop is not None and 0<stop<p
        risk=(p-stop)/p if valid else None
        rr=(target/p-1-.0033)/(risk+.0033) if valid and target is not None and target>p else None
        status=lambda v:'미확보' if v is None else '충족' if v is True else '미충족'
        candidates.append({'종목':r.get('종목명'),'코드':r.get('종목코드'),'섹터':r.get('섹터'),'단계':r.get('phase'),'기준가':p,'손절가':stop,'목표가':target,'손절폭(%)':None if risk is None else risk*100,'비용반영 손익비':rr,'연구 비중(%)':None if w is None else w*100,'수급':status(r.get('flow')),'미국':status(r.get('us')),'충족 전략':', '.join(r.get('strategies',[])) or '없음','구조 위험':r.get('전략위험상태','미확인')})
    return pd.DataFrame(sectors),pd.DataFrame(candidates)

def render(st,root,day,today):
    st.subheader('종합 매매 관찰')
    p=root/'plus'/(day+'.json')
    try:
        payload=json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
        if payload and payload.get('date')!=day:raise ValueError('날짜 불일치')
        s,c=build(today,payload)
        st.caption('저장된 관찰 자료 기준 · 실시간 가격/체결 아님 · 기존 전략 변경 없음')
        if not payload:st.info('당일 통합 자료 미확보 — 섹터 정보만 표시')
        if not s.empty:
            phases=st.multiselect('관찰 섹터 단계',sorted(s['단계'].dropna().unique()),default=[x for x in ['주도','회복'] if x in set(s['단계'])],key='rq58_phase')
            st.dataframe(s[s['단계'].isin(phases)].round(2),hide_index=True,use_container_width=True)
        st.caption('단기 급등 관찰: 섹터 일간 +5% 이상(탐색용 표시, 매매 필터 아님). 수급은 종가 추정 순매수액/추정 거래대금.')
        if c.empty:st.info('저장된 통합 후보 없음 또는 미산정')
        else:st.dataframe(c.round(2),hide_index=True,use_container_width=True)
        st.caption('손익비는 기준가와 목표·손절가에 왕복 0.33% 비용을 반영한 근사치. 실제 시가 및 갭 위험 미반영.')
    except (ValueError,KeyError,OSError,TypeError) as e:st.warning('종합 관찰 자료 오류: '+str(e))
