"""Fixed research hypotheses; no live score changes or orders. Final 30% already viewed."""
import math
import numpy as np
import pandas as pd
import exchange_calendars as xc
from backtest_research import simulate, entry_terms
from pattern_strategy import RULES,HOLD
from scoring_engine import krx_tick_size

POLICIES=("기존 구조/저항","구조손절/2R","ATR1.5/2R","ATR1.5/2R·기간변경")
MODES=("단독","ETF","대표기업","동시강세","혼합강세")

def us_flags(pairs,days):
    p=pd.DataFrame(pairs).copy()
    req={"KR일","US종가","섹터","ETF수익률_%","바스켓수익률_%","SPY수익률_%"}
    if p.empty or not req<=set(p):return {}
    p["KR일"]=p["KR일"].astype(str)
    if p.duplicated(["KR일","섹터"]).any():raise ValueError("duplicate US sector/date")
    sched=xc.get_calendar("XKRX").schedule.loc[days[0]:days[-1]]
    opens=pd.Series(pd.to_datetime(sched.open,utc=True).array,index=sched.index.strftime("%Y-%m-%d"))
    prev=pd.Series(pd.to_datetime(sched.close,utc=True).array,index=opens.index).shift()
    ts=pd.to_datetime(p.US종가,utc=True,errors="coerce")
    a,b,c=(pd.to_numeric(p[k],errors="coerce") for k in ("ETF수익률_%","바스켓수익률_%","SPY수익률_%"))
    ok=ts.lt(p.KR일.map(opens))&ts.gt(p.KR일.map(prev))&np.isfinite(a)&np.isfinite(b)&np.isfinite(c)
    return {(d,s):(bool(e),bool(f)) for d,s,e,f in zip(p.KR일[ok],p.섹터[ok],((a>0)&(a>c))[ok],((b>0)&(b>c))[ok])}

def passes_mode(flags,mode):
    if mode=="단독":return True
    if flags is None:return False
    a,b=flags
    return {"ETF":a,"대표기업":b,"동시강세":a and b,"혼합강세":a or b}[mode]

def variant(x,policy):
    if policy==POLICIES[0]:return dict(x) if x.get("전략위험상태")=="위험 산술 충족" else None
    p=float(x.get("전략기준가") or 0); a=float(x.get("ATR") or 0)
    if not (np.isfinite(p) and np.isfinite(a) and p>0 and a>0):return None
    if policy==POLICIES[1]:
        stop=x.get("전략손절가")
        if stop is None or not np.isfinite(stop):return None
    else:
        raw=p-1.5*a
        if raw<=0:return None
        tick=krx_tick_size(raw);stop=math.floor(raw/tick)*tick
    if not 0<stop<p:return None
    raw=p+2*(p-stop);tick=krx_tick_size(raw);target=math.ceil(raw/tick)*tick
    tick=krx_tick_size(target);target=math.ceil(target/tick)*tick
    if entry_terms(p,stop,target,a) is None:return None
    return {**x,"전략손절가":stop,"전략저항목표":target,"연구목표유형":"고정 총2R 가설 (실제 저항 아님)"}

def select_from_folds(rows):
    if len(rows)!=3 or any(r.get("구간")!=f"개발{i+1}" for i,r in enumerate(rows)):return False,None,"개발 3구간 미확보"
    n=[r["청산수"] for r in rows]; ret=[r["포트폴리오수익률_%"] for r in rows]; score=float(sum(ret))
    if any(r["미청산수"] for r in rows):return False,score,"미청산 존재"
    if sum(n)<20 or min(n)<5:return False,score,"표본 부족 (총20·각5 미만)"
    if sum(v>0 for v in ret)<2 or score<=0:return False,score,"개발 2/3 양수 및 합계 양수 미충족"
    return True,score,"개발 기준 충족 · 실전 미검증"

def optimize(days,bars,plans,pairs):
    split=int(len(days)*.7); edges=[0,split//3,2*split//3,split]
    if min(np.diff(edges))<20 or len(days)-split<20:raise ValueError("구간 부족")
    flags=us_flags(pairs,days)
    folds=[]; comparison=[]; selections=[]; trades=[]; curves=[]; decisions=[]; replay=[]; walk=[]
    for typ in RULES:
        source=[x for x in plans if x["전략"]==typ];configs={}
        for policy in POLICIES:
            hold=(5 if HOLD[typ]==10 else 10) if policy==POLICIES[3] else HOLD[typ]
            cand=[q for x in source if (q:=variant(x,policy)) is not None]
            for mode in MODES:
                filt=[x for x in cand if passes_mode(flags.get((x["진입예정일"],x["섹터"])),mode)]
                configs[(policy,mode)]=(hold,filt);rr=[]
                for i,(start,end) in enumerate(zip(edges[:-1],edges[1:])):
                    a,_,_,_=simulate(days,bars,filt,typ,"패턴 단독",f"개발{i+1}",start,end-1,hold_days=hold,with_benchmark=False)
                    a.update({"방식":mode,"정책":policy,"보유기간":hold});rr.append(a);folds.append(a)
                ok,score,reason=select_from_folds(rr)
                comparison.append({"전략":typ,"정책":policy,"방식":mode,"보유기간":hold,"개발청산수":sum(x["청산수"] for x in rr),"개발양수구간":sum(x["포트폴리오수익률_%"]>0 for x in rr),"개발수익률합_%p":score,"개발최악MDD_%":min(x["MDD_%"] for x in rr),"선정가능":ok,"사유":reason})
        # Expanding selection using only earlier development windows; later window metrics are evaluation only.
        for k in (1,2):
            prior=[]
            for policy,mode in configs:
                rr=[r for r in folds if r["전략"]==typ and r["정책"]==policy and r["방식"]==mode]
                prev=rr[:k]; n=[r["청산수"] for r in prev]; ret=[r["포트폴리오수익률_%"] for r in prev]
                if sum(n)>=10*k and min(n)>=5 and sum(ret)>0 and not any(r["미청산수"] for r in prev):
                    prior.append((sum(ret),policy,mode,rr[k]))
            if prior:
                score,policy,mode,result=max(prior,key=lambda x:x[0])
                walk.append({**result,"이전구간수":k,"이전수익률합_%p":score,"선정상태":"이전구간 기준 후보","실제배점반영":False})
            else:
                walk.append({"전략":typ,"구간":f"개발{k+1}","이전구간수":k,"선정상태":"이전구간 기준 미충족","실제배점반영":False})
        eligible=[x for x in comparison if x["전략"]==typ and x["선정가능"]]
        chosen=max(eligible,key=lambda x:x["개발수익률합_%p"]) if eligible else None
        selections.append({"전략":typ,"정책":chosen["정책"] if chosen else None,"방식":chosen["방식"] if chosen else None,"상태":"개발 후보 선정 · 과거 재현만" if chosen else "선정 보류 · 개발 기준 미충족","실제배점반영":False,"자동매매":False})
        keys=[(POLICIES[0],"단독","기존 기준선")]
        if chosen:keys.append((chosen["정책"],chosen["방식"],"개발 선정 후보"))
        for policy,mode,label in keys:
            hold,filt=configs[(policy,mode)]
            a,b,c,d=simulate(days,bars,filt,typ,"패턴 단독","기존 검증 재현",split,len(days)-1,hold_days=hold,with_benchmark=False)
            meta={"정책":policy,"방식":mode,"비교구분":label,"보유기간":hold,"목표유형":"실제 과거 저항" if policy==POLICIES[0] else "총2R 가설 · 저항 아님"}
            for row in [a,*b,*c,*d]:row.update(meta)
            trades.extend(b);curves.extend(c);decisions.extend(d);replay.append(a)
            selections[-1].update({f"{label}수익률_%":a["포트폴리오수익률_%"],f"{label}청산수":a["청산수"],f"{label}MDD_%":a["MDD_%"]})
    return {"optimization_walkforward":walk,"optimization_folds":folds,"optimization_comparison":comparison,"optimization_selection":selections,"optimization_replay":replay,"optimization_trades":trades,"optimization_equity":curves,"optimization_decisions":decisions,"optimization_status":"개발 3개 시간순 구간 고정 가설 비교 및 이전 구간 기반 순차 선정 · 마지막 30%는 이미 본 재현 구간 · 실전 미승인"}

def append_optimization_quality(q,data):
    expected={'optimization_comparison':80,'optimization_folds':240,'optimization_walkforward':8,'optimization_selection':4}
    checks=[]
    for field,n in expected.items():
        actual=len(data.get(field,[]));ok=actual==n
        checks.append({'영역':'전략 개선 연구','검사항목':field,'현재값':f'{actual}/{n}','기준':'연구 결과 구조','판정':'PASS' if ok else 'WARN','상세':data.get('optimization_status','미실행'),'미산정 사유':'해당 없음' if ok else '연구 처리 실패 또는 미실행','권장조치':'전략 개선 CSV 확인'})
    q.setdefault('검사결과',[]).extend(checks);q.setdefault('문제목록',[]).extend(x.copy() for x in checks if x['판정']=='WARN')
    sm=q.setdefault('요약',{}); n=sum(x['판정']=='PASS' for x in checks); w=len(checks)-n
    sm['PASS']=sm.get('PASS',0)+n;sm['WARN']=sm.get('WARN',0)+w;sm.setdefault('FAIL',0)
    q.setdefault('영역별요약',[]).append({'영역':'전략 개선 연구','판정':'WARN' if w else 'PASS','통과':n,'주의':w,'오류':0,'검사항목':len(checks)})
    q['전체판정']='FAIL' if sm['FAIL'] else ('WARN' if sm['WARN'] else 'PASS')
