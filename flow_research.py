"""V8.6.11 exploratory sector trend and delayed cumulative outcomes.
Not connected to production scoring; previously inspected history is exploratory.
All signals are pre-open, outcomes use completed KR close-to-close bars.
"""
import numpy as np
import pandas as pd

FIELDS = ('흐름미국추세점수','흐름추세상태','흐름미국5일상대_%p','흐름한국5일상대_%p',
          '흐름격차잔차_%p','흐름격차Z','흐름격차회귀계수','흐름미반영점수','흐름미반영점수상태','흐름미반영점수사유','흐름누적선택기간','흐름누적검증통과',
          '흐름지연선택기간','흐름지연검증통과','흐름누적통과구간','흐름지연통과구간','흐름누적선택사유','흐름누적검증사유','흐름지연선택사유','흐름지연검증사유','흐름배점반영')


def trend_series(rel, absolute, b1, b3, b5):
    # Fixed research weights, not probability. Positive relative performance is rewarded.
    w = {1:(10,1.5),3:(15,2.5),5:(20,3),10:(20,5),20:(20,8)}
    score = sum((rel[h]/scale).clip(0,1)*weight for h,(weight,scale) in w.items()) + (b1+b3+b5).clip(0,300)/300*15
    good = (rel[5]>0)&(rel[10]>0)&(rel[20]>0)&(absolute[10]>0)
    weak = (rel[3]<0)&(rel[5]<0)&(rel[10]<0)&(rel[20]<0)
    pause = good & ((rel[1]<0)|(rel[3]<0))
    reacc = good & (rel[1]>0)&(rel[3]>rel[3].shift(1)) & pause.shift(1,fill_value=False)
    state = pd.Series(np.select([weak,reacc,pause,good],['추세 붕괴','강세 재가속','일시적 조정','지속 강세'],default='혼조'),index=score.index).where(score.notna())
    return score, state



def classify_gap_score(us_relative, beta, z_score):
    """Return a measured gap score plus a reason; zero is distinct from missing."""
    if not np.isfinite(us_relative):
        return None, "미산정 · 미국 입력 부족", "미국 5일 SPY 대비 상대강도 입력이 없어 미반영 점수를 계산하지 못함"
    if not np.isfinite(beta) or not np.isfinite(z_score):
        return None, "미산정 · 회귀 입력 부족", "과거 회귀계수 또는 표준화 격차를 계산하지 못해 미반영 점수를 산출하지 못함"
    if us_relative <= 0:
        return 0.0, "0점 · 미국 산업 상대강도 비양수", "미국 5일 SPY 대비 상대강도가 0 이하이므로 국내 미반영 상승 후보 점수를 부여하지 않음"
    if beta <= 0:
        return 0.0, "0점 · 과거 양의 선행관계 미확인", f"과거 미국·한국 회귀계수가 {beta:.4f}로 0 이하라 미국 강세와 국내 후행성과의 양의 관계가 확인되지 않음"
    if z_score <= 0:
        return 0.0, "0점 · 국내 미반영 격차 없음", f"표준화 격차 Z={z_score:.3f}로 0 이하라 국내 산업의 과거 관계 대비 미반영 격차가 확인되지 않음"
    return round(float(np.clip(z_score / 2, 0, 1) * 100), 1), "연구점수 산출 · 투자배점 미반영", f"미국 상대강도 양수·과거 회귀계수 양수·표준화 격차 Z={z_score:.3f}로 연구점수를 산출했으나 독립 예측력 검증 전이므로 종목 배점에는 반영하지 않음"

def gap_history(us5, kr, bm):
    """Estimate whether KR has under-reacted versus its prior US/KR relation.

    A zero score is a valid measured outcome, not missing data. The reason fields
    distinguish non-positive US strength, non-positive historical beta, and
    non-positive standardized gap from unavailable regression inputs.
    """
    x = pd.Series(us5, dtype=float)
    r = pd.Series(kr, dtype=float)
    b = pd.Series(bm, dtype=float)
    y = (((1 + r / 100).rolling(5).apply(np.prod, raw=True)
          - (1 + b / 100).rolling(5).apply(np.prod, raw=True)) * 100).shift(1)
    results = []

    for i in range(len(x)):
        row = {
            "흐름미국5일상대_%p": None,
            "흐름한국5일상대_%p": None,
            "흐름격차잔차_%p": None,
            "흐름격차Z": None,
            "흐름격차회귀계수": None,
            "흐름미반영점수": None,
            "흐름미반영점수상태": "미산정 · 입력 부족",
            "흐름미반영점수사유": "미국 5일 상대강도와 직전 국내 5일 초과수익의 유효한 기준일 페어가 부족함",
        }
        xv = x.iloc[i]
        yv = y.iloc[i]
        if np.isfinite(xv):
            row["흐름미국5일상대_%p"] = round(float(xv), 3)
        if np.isfinite(yv):
            row["흐름한국5일상대_%p"] = round(float(yv), 3)

        if not (np.isfinite(xv) and np.isfinite(yv)):
            if not np.isfinite(xv):
                row["흐름미반영점수사유"] = "미국 5일 SPY 대비 상대강도 입력이 없어 미반영 점수를 계산하지 못함"
            else:
                row["흐름미반영점수사유"] = "직전 국내 5일 초과수익 또는 국내 시장 기준선이 없어 미반영 점수를 계산하지 못함"
            results.append(row)
            continue

        left = max(0, i - 120)
        xx = x.iloc[left:i].to_numpy(dtype=float)
        yy = y.iloc[left:i].to_numpy(dtype=float)
        valid = np.isfinite(xx) & np.isfinite(yy)
        xx, yy = xx[valid], yy[valid]

        if len(xx) < 60:
            row["흐름미반영점수사유"] = f"과거 120개 관측 구간의 유효 미국·한국 페어가 {len(xx)}/60개로 최소 회귀 표본 부족"
            results.append(row)
            continue
        if np.std(xx) <= 1e-8:
            row["흐름미반영점수사유"] = "과거 미국 5일 상대강도 변동이 거의 없어 회귀 민감도를 추정할 수 없음"
            results.append(row)
            continue

        beta, intercept = np.linalg.lstsq(
            np.column_stack([xx, np.ones(len(xx))]), yy, rcond=None
        )[0]
        sigma = np.std(yy - (intercept + beta * xx), ddof=2)
        row["흐름격차회귀계수"] = round(float(beta), 5) if np.isfinite(beta) else None

        if not np.isfinite(sigma) or sigma <= 1e-8:
            row["흐름미반영점수사유"] = "과거 회귀 잔차 변동성이 거의 없어 격차를 표준화할 수 없음"
            results.append(row)
            continue

        gap = float(intercept + beta * xv - yv)
        z = gap / sigma
        score = float(np.clip(z / 2, 0, 1) * 100)
        row.update({
            "흐름격차잔차_%p": round(gap, 3),
            "흐름격차Z": round(float(z), 3),
        })

        score, gap_state, gap_reason = classify_gap_score(xv, beta, z)
        row["흐름미반영점수상태"] = gap_state
        row["흐름미반영점수사유"] = gap_reason
        row["흐름미반영점수"] = round(score, 1)
        results.append(row)
    return results


def _spaced(mask, span):
    out=np.zeros(len(mask),bool); last=-span
    for i in np.flatnonzero(mask):
        if i>=last+span: out[i]=True; last=i
    return out


def validate_windows(age, eligible, neutral, hit, ret, bm, end, coverage_ok, metrics, passes):
    """Independent cumulative D1..Dh and conditional delayed D2..Dh.
    Delayed cohort conditions on completed D1 non-hit (both groups), no later filtering.
    Purge labels at each boundary. Nonoverlapping windows within each group.
    """
    ix=np.arange(len(age)); rows=[]; summary={}; cost=.2 # hypothetical round-trip percentage points
    for mode, horizons, offset in [('누적',range(1,6),0),('첫날미반영후',range(2,6),1)]:
        series={}
        for h in horizons:
            rr=np.full(len(age),np.nan); ex=rr.copy()
            for i in range(max(0,end-h+1)):
                a=ret[i+offset:i+h]; b=bm[i+offset:i+h]
                if offset and (not np.isfinite(ret[i]) or not np.isfinite(bm[i]) or hit[i]): continue
                if np.isfinite(a).all() and np.isfinite(b).all():
                    rr[i]=(np.prod(1+a/100)-1)*100; ex[i]=rr[i]-(np.prod(1+b/100)-1)*100
            series[h]=(rr,ex)
        def evaluate(h,left,right):
            rr,ex=series[h]; valid=np.isfinite(rr)&np.isfinite(ex)&(ix>=left)&(ix+h<=right)
            sig=_spaced(valid&eligible&(age==1),h); ref=_spaced(valid&neutral,h)
            m=metrics(sig,ref,(rr>0)&(ex>=.2),rr,ex)
            m['비용가정_%p']=cost; m['비용차감평균_%']=None if m['평균수익률_%'] is None else m['평균수익률_%']-cost
            return m
        def reasons(m,n,lift):
            if not m: return '학습 기간 미선정'
            out=[]
            if m['신호표본']<n: out.append('신호표본 부족')
            if m['비신호표본']<10: out.append('비신호표본 부족')
            for k, threshold, strict in [('개선_pp',lift,False),('평균수익률_%',0,True),('평균초과수익률_%p',0,True),('초과수익개선_pp',0,True),('비용차감평균_%',0,True)]:
                val=m[k]
                if val is None: out.append(k+' 미산정')
                elif val<threshold or (strict and val==threshold): out.append(k+' 기준 미달')
            return ' · '.join(out) or '기준 충족'
        def ok(m,n,lift):
            return passes(m,n,lift) and m['비용차감평균_%']>0
        def select_with_reason(right):
            evaluated=[(h,evaluate(h,0,right)) for h in horizons]
            candidates=[(h,m) for h,m in evaluated if ok(m,10,.000001)]
            if candidates:
                chosen=max(candidates,key=lambda p:(p[1]['개선_pp'],p[1]['초과수익개선_pp'],-p[0]))[0]
                return chosen, f"학습 구간에서 {chosen}일 관찰기간 선정: 최소 표본·강세율 개선·평균 초과수익·비용 차감 기준 충족"
            best=max(evaluated,key=lambda p:(p[1].get('신호표본',0),p[1].get('개선_pp') if p[1].get('개선_pp') is not None else -999,-p[0]))
            why="학습 가능한 과거 구간이 60행 미만" if right < 60 else reasons(best[1],10,.000001)
            return None, f"학습 구간에서 1~{max(horizons)}일 후보가 기준을 충족하지 못함. 최선 후보 {best[0]}일: {why}"

        split=int(end*.7)
        selected, selection_reason=select_with_reason(split-5)
        for h in horizons:
            for part,left,right in [('학습',0,split-5),('검증',split,end)]:
                m=evaluate(h,left,right)
                rows.append({'방식':mode,'구간':part,'기간':h,'선택':h==selected,'통과':bool(ok(m,10 if part=='학습' else 5,.000001 if part=='학습' else 5)),'판정사유':reasons(m,10 if part=='학습' else 5,.000001 if part=='학습' else 5),**m})
        successes=0
        evaluable_folds=0
        for a,b in zip((.5,.65,.8),(.65,.80,1.)):
            left,right=int(end*a),int(end*b)
            h,fold_selection_reason=select_with_reason(left-5)
            m=evaluate(h,left,right) if h else {}
            fold_pass=bool(h and ok(m,5,5))
            if h and m and m.get('신호표본',0)>=5 and m.get('비신호표본',0)>=10:
                evaluable_folds += 1
            successes+=int(fold_pass and h==selected)
            rows.append({'방식':mode,'구간':'워크포워드','기간':h,'시작행':left,'종료행':right,'선택':h is not None and h==selected,'통과':fold_pass,'판정사유':reasons(m,5,5) if m else fold_selection_reason,**m})
        key='누적' if offset==0 else '지연'
        validation_pass=bool(coverage_ok and end>=300 and selected and ok(evaluate(selected,split,end),5,5) and successes>=2)
        validation_reasons=[]
        if selected is None:
            validation_reasons.append(selection_reason)
        else:
            hold_metrics=evaluate(selected,split,end)
            if not ok(hold_metrics,5,5):
                validation_reasons.append("독립 검증 구간 미통과: "+reasons(hold_metrics,5,5))
            if end < 300:
                validation_reasons.append(f"장기 표본 {end}/300행 미달")
            if not coverage_ok:
                validation_reasons.append("국내 섹터 구성종목 커버리지 기준 미충족")
            if successes < 2:
                validation_reasons.append(f"워크포워드 동일 기간 통과 {successes}/3개(최소 2개 필요; 유효 구간 {evaluable_folds}개)")
        validation_reason=("독립 검증 및 워크포워드 기준 충족" if validation_pass
                           else " · ".join(validation_reasons) or f"검증 기준 미충족: 통과 {successes}/3개 워크포워드")
        summary.update({f'흐름{key}선택기간':selected,f'흐름{key}통과구간':successes,
                        f'흐름{key}검증통과':validation_pass,
                        f'흐름{key}선택사유':selection_reason,
                        f'흐름{key}검증사유':validation_reason})
    return summary, rows
