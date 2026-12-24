"""Read-only rescoring of unscored archive snapshots using verified session history."""
from copy import deepcopy
import json
import math
import pandas as pd
from freshness import expected_us_close,fmt,session_diagnostic,latest_valid
from score_policy import apply_flow_policy, apply_fixed_rank_basis, finite
from linkage_engine import build_us_links, apply_integrated_ranking, build_us_sector_leaders
from live_close import apply_live_overlay, PROVISIONAL
from entry_review import review_entry
from us_archive_repair import recover_scan

INPUTS=('research_kr_chart_history','research_us_return_history','us_quotes','event_scores','us_expected_close')

def archive_inputs(factory, manifest):
    from archive_view import read_entry,entry_for
    remote=factory()
    try:
        return {k:json.loads(read_entry(remote,entry_for(manifest,k))) for k in INPUTS}
    finally:
        remote.session.close()

def rerank(original, links, events, risk, known):
    rows=deepcopy(original)
    legacy={r['종목코드']:{k:v for k,v in r.items() if k.startswith('기존')} for r in rows}
    apply_flow_policy(rows,links)
    apply_fixed_rank_basis(rows,links)
    apply_integrated_ranking(rows,links,events,risk,known)
    for r in rows:
        r.update(legacy[r['종목코드']])
        r.update(review_entry(r,risk,known))
        if r.get('홈진입후보') and (not finite(r.get('미국섹터배점12')) or r.get('미국배점품질')==PROVISIONAL):
            r.update({'홈진입후보':False,'진입검토상태':'미국 데이터 확인 대기','진입검토사유':'확정 일봉 배점 미확보'})
        r['미국종가수집출처']='저장 원자료 재계산 · 직전 일봉 대조'
        score,previous=r.get('통합점수'),r.get('기존통합점수')
        r['신규기존점수차']=round(score-previous,1) if finite(score) and finite(previous) else None
        scaled=r.get('확인범위환산점수')
        r['확인범위환산통합점수']=round(max(0,min(100,scaled+(r.get('뉴스정책가감점') or 0))),1) if finite(scaled) else None
    keys=['_rank','통합점수','기술환산점수','종목RS20_%p','수급평가점수','거래량배수']
    order=pd.DataFrame(rows).sort_values(keys,ascending=[True]+[False]*5,na_position='last').index
    for r in rows:r.pop('_rank',None)
    return [rows[i] for i in order]

def replay(data,inputs,universe,cfg):
    asof=pd.Timestamp(data['updated_at'].replace(' KST','+09:00'))
    end=expected_us_close(asof)
    if not end or inputs['us_expected_close']!=fmt(end):
        raise ValueError('저장 시각과 미국 종가 기준일 불일치')
    histories={k:pd.Series([r['value'] for r in v],index=pd.to_datetime([r['index'] for r in v],utc=True),dtype=float)
               for k,v in inputs['research_us_return_history'].items()}
    quotes=deepcopy(inputs['us_quotes'])
    n=recover_scan(histories,quotes,asof,universe,cfg)
    if latest_valid(histories.get('SPY'),asof)!=end:
        raise ValueError('SPY 직전 종가 또는 기준일 검증 실패')
    rows=deepcopy(data['kr_all'])
    links=build_us_links(rows,inputs['research_kr_chart_history'],histories,asof=asof)
    accepted,quality=apply_live_overlay(links,histories,quotes,asof)
    if not any(finite(l.get('미국흐름배점12')) for l in links):
        raise ValueError('섹터별 추세·확산 또는 기준일 검증 실패')
    for l in links:
        l['미국종가수집출처']='저장 원자료 재계산 · 직전 일봉 대조'
    result=rerank(rows,links,inputs['event_scores'],data['market_risk'],data['market_known'])
    lookup={r['티커']:r for r in quotes}
    fresh=[session_diagnostic(k,histories[k],asof,lookup.get(k)) for k in sorted(histories) if k!='NQ=F']
    for x in fresh:
        x['현재분석수익률출처']=quality.get(x['티커'],'미산정')
        x['현재분석보완수익률_%']=accepted.get(x['티커'])
    return dict(kr_all=result,us_links=links,us_quotes=quotes,us_freshness=fresh,
                us_sector_leaders=build_us_sector_leaders(histories,links),repaired_count=n)

def missing_scores(data):
    rows=data.get('kr_all') or []
    return bool(rows) and not any(finite(r.get('미국섹터배점12')) for r in rows) and not any(
        finite(l.get('미국흐름배점12')) for l in data.get('us_links',[]))

def archive_view_scores(data,archive,factory,universe,cfg):
    if not missing_scores(data):
        return data
    if 'us_replay' not in archive:
        inputs=archive_inputs(factory,archive['manifest'])
        archive['us_replay']=replay(data,inputs,universe,cfg)
    overlay=archive['us_replay']
    return {**data,**overlay}
