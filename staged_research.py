"""V9.6.0 exploratory stage ranking, matched observations; no live rank or orders."""
import numpy as np
import pandas as pd

MODES=('추세 단독','부분 합산','국내 강세→추세','미국 동시강세→추세','국내 또는 미국→추세','국내 및 미국→추세')
TIES=('코드 오름차순','코드 내림차순','동점 균등 기대')
TOPS=(5,10,20)
FEATURES=['추세20','개별RS5','국내가격대용8','미국동시신호대용8']
LIMIT='연구 전용 · 이전 관찰 기간 재사용 · 공통후보 · 5일 순수익 · 미투자 슬롯 현금 0% · 동점 균등은 기대값(실체결 아님) · 실제 100점/수급/진입위험 미검증'

def weights(frame, mode, k, tie):
    # Selection uses features only; outcomes are never inspected.
    if k<=0 or tie not in TIES or mode not in MODES:raise ValueError('invalid policy')
    domestic=frame['국내가격대용8'].gt(0); us=frame['미국동시신호대용8'].eq(8)
    mask={'국내 강세→추세':domestic,'미국 동시강세→추세':us,'국내 또는 미국→추세':domestic|us,'국내 및 미국→추세':domestic&us}.get(mode,pd.Series(True,index=frame.index))
    x=frame.loc[mask].copy()
    x['_score']=x[FEATURES].sum(axis=1) if mode=='부분 합산' else x['추세20']
    x=x.sort_values(['_score','종목코드'],ascending=[False,tie!='코드 내림차순'],kind='stable')
    w=pd.Series(0.,index=frame.index)
    if tie!='동점 균등 기대':w.loc[x.head(k).index]=1/k
    else:
        slots=k
        for _,g in x.groupby('_score',sort=False):
            if slots<=0:break
            used=min(slots,len(g));w.loc[g.index]=used/(k*len(g));slots-=used
    return w,int(mask.sum())

def staged_research(observations,regime_calendar):
    f=pd.DataFrame(observations).copy()
    if f.empty:raise ValueError('공통후보 관측 미제공')
    req=set(FEATURES+['구간','신호일','진입일','종료일','종목코드','순수익률_%'])
    if not req<=set(f):raise ValueError('공통후보 필드 누락')
    f['종목코드']=f['종목코드'].astype(str).str.zfill(6)
    if f.duplicated(['구간','진입일','종목코드']).any():raise ValueError('공통후보 중복')
    for col in FEATURES+['순수익률_%']:f[col]=pd.to_numeric(f[col],errors='coerce')
    if not np.isfinite(f[FEATURES]).all().all():raise ValueError('선정 입력 결측')
    r=pd.DataFrame(regime_calendar)
    if not r.empty:
        if r.duplicated('KR일').any():raise ValueError('국면 날짜 중복')
        r=r.set_index('KR일')
    daily=[]
    for (part,day),g in f.groupby(['구간','진입일'],sort=True):
        if len(g)<20:raise ValueError('공통후보 20 미만')
        if g['신호일'].nunique()!=1 or g['종료일'].nunique()!=1:raise ValueError('평가일 혼용')
        prev=g['신호일'].iloc[0];end=g['종료일'].iloc[0]
        if not prev<day<=end:raise ValueError('날짜 순서 오류')
        regime='미산정'
        if not r.empty and day in r.index and str(r.loc[day,'판정기준일'])==str(prev):regime=str(r.loc[day,'시장국면'])
        complete=bool(np.isfinite(g['순수익률_%']).all())
        bench=float(g['순수익률_%'].mean()) if complete else np.nan
        for k in TOPS:
            for mode in MODES:
                for tie in TIES:
                    w,eligible=weights(g,mode,k,tie)
                    net=float((w*g['순수익률_%']).sum()) if complete else np.nan
                    daily.append({'구간':part,'시장국면':regime,'신호일':prev,'진입일':day,'종료일':end,'방식':mode,'동점정책':tie,'상위N':k,'공통후보수':len(g),'필터후보수':eligible,'투자비중_%':float(w.sum()*100),'결과누락수':int((~np.isfinite(g['순수익률_%'])).sum()),'평균순수익_%':net,'동일후보평균_%':bench,'개선_%p':net-bench,'선정가중치':','.join(f'{g.loc[i,"종목코드"]}:{v:.10g}' for i,v in w.items() if v>0)})
    df=pd.DataFrame(daily)
    summary=[]
    for scope,frame in [('전체',df),('국면별',df)]:
        keys=['구간','방식','동점정책','상위N']+(['시장국면'] if scope=='국면별' else [])
        for key,g in frame.groupby(keys,sort=False):
            a=g['평균순수익_%'].dropna(); b=g.loc[a.index,'개선_%p']; regime=key[4] if scope=='국면별' else '전체'
            summary.append({'범위':scope,'구간':key[0],'방식':key[1],'동점정책':key[2],'상위N':key[3],'시장국면':regime,'전체평가일':len(g),'유효평가일':len(a),'평균순수익_%':float(a.mean()) if len(a) else None,'평균개선_%p':float(b.mean()) if len(a) else None,'평균투자비중_%':float(g.loc[a.index,'투자비중_%'].mean()) if len(a) else None,'무투자일':int(g['투자비중_%'].lt(1e-9).sum()),'표본상태':'관측 5회 미만' if len(a)<5 else '탐색적 비교','실제배점반영':False})
    return {'stage_summary':summary,'stage_daily':daily,'stage_status':LIMIT}

def build_stage_research(observations,regime_calendar):
    try:return staged_research(observations,regime_calendar)
    except Exception as exc:return {'stage_status':f'연구 처리 실패: {type(exc).__name__}: {str(exc)[:160]}','stage_summary':[],'stage_daily':[]}
