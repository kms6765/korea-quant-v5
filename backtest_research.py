"""V9.1.0 research only: fixed pattern rules, next-open fills, cash-constrained daily portfolio.
Historical supply, macro and full 100-point ranks are NOT reconstructed.
"""
import math
import numpy as np
import pandas as pd
import exchange_calendars as xc
from pattern_strategy import RULES,HOLD,structural_plan
from scoring_engine import krx_tick_size,_wilder_atr
from freshness import utc

CAPITAL=100_000_000
SLOTS=10
EXPLICIT_COST=.23
MODES=("패턴 단독","미국 동시강세")
FIELDS=["open","high","low","close","volume"]

def valid_bars(f):
    return (np.isfinite(f[FIELDS]).all(axis=1)&(f[FIELDS]>0).all(axis=1)&
            (f.high>=f[["open","close","low"]].max(axis=1))&
            (f.low<=f[["open","close"]].min(axis=1)))

def _flags(f,mean5,mean20,reg):
    c,h,v=f.close,f.high,f.volume
    m=c.rolling(20).mean(); m60=c.rolling(60).mean()
    r1=(c.pct_change(fill_method=None)*100).round(2)
    r5=(c.pct_change(5,fill_method=None)*100).round(2)
    r20=(c.pct_change(20,fill_method=None)*100).round(2)
    gap=((c/m-1)*100).round(2)
    above=c>m; align=(c>m60)|(m>m60)
    rv=(v/v.shift(1).rolling(20).mean()).round(2)
    prev=h.shift(1).rolling(20).max().apply(np.ceil)
    cross=above&(c.shift(1)<=m.shift(1))
    recent=cross.rolling(4,min_periods=4).max().eq(1)
    weak=reg["시장국면"].isin(["하락","횡보"])|reg["시장5일_%"].lt(0)
    known=reg["시장국면"].isin(["상승","하락","횡보","반등"])&reg["시장5일_%"].notna()
    return {
        "돌파형":above&(c>prev)&r1.gt(0)&rv.ge(1.5)&gap.between(0,8),
        "눌림목형":above&align&r20.gt(0)&r5.between(-10,0)&r1.gt(0)&gap.between(0,5),
        "추세전환형":above&r20.lt(0)&r5.gt(0)&r1.gt(0)&recent&gap.between(0,4),
        "상대강세형":known&weak&above&r5.gt(0)&(r20-mean20).round(2).ge(5)&(r5-mean5).round(2).ge(2)&gap.between(0,8)}

def _us_map(pairs, schedule):
    """Only input returns and timestamp, never target Korean return. Fresh US close after previous KR close."""
    p=pd.DataFrame(pairs)
    if p.empty:return {}
    required={"KR일","US종가","섹터","ETF수익률_%","바스켓수익률_%","SPY수익률_%"}
    if not required<=set(p):return {}
    if p.duplicated(["KR일","섹터"]).any():raise ValueError("duplicate US sector/day")
    opens=pd.Series(pd.to_datetime(schedule.open,utc=True).array,index=schedule.index.strftime("%Y-%m-%d"))
    prev=pd.Series(pd.to_datetime(schedule.close,utc=True).array,index=opens.index).shift()
    p["KR일"]=p["KR일"].astype(str)
    us=pd.to_datetime(p["US종가"],utc=True,errors="coerce")
    for c in ("ETF수익률_%","바스켓수익률_%","SPY수익률_%"):p[c]=pd.to_numeric(p[c],errors="coerce")
    valid=us.lt(p["KR일"].map(opens))&us.gt(p["KR일"].map(prev))&np.isfinite(p[["ETF수익률_%","바스켓수익률_%","SPY수익률_%"]]).all(axis=1)
    yes=(p["ETF수익률_%"]>0)&(p["바스켓수익률_%"]>0)&(p["ETF수익률_%"]>p["SPY수익률_%"])&(p["바스켓수익률_%"]>p["SPY수익률_%"])
    return {(d,s):bool(v) for d,s,v in zip(p.loc[valid,"KR일"],p.loc[valid,"섹터"],yes[valid])}

def build_inputs(ohlcv,regime_calendar,etf_pairs,asof):
    f=pd.DataFrame(ohlcv)
    if f.empty:raise ValueError("OHLCV missing")
    f["종목코드"]=f["종목코드"].astype(str).str.zfill(6)
    f["date"]=pd.to_datetime(f.date,errors="raise").dt.strftime("%Y-%m-%d")
    if f.duplicated(["종목코드","date"]).any():raise ValueError("duplicate OHLCV")
    for k in FIELDS:f[k]=pd.to_numeric(f[k],errors="coerce")
    now=utc(asof); cal=xc.get_calendar("XKRX")
    sched=cal.schedule.loc[f.date.min():f.date.max()]
    from rq100 import CLOSED
    sched=sched[~sched.index.strftime("%Y-%m-%d").isin(CLOSED)]
    sched=sched[pd.to_datetime(sched.close,utc=True)<=now]
    days=list(sched.index.strftime("%Y-%m-%d"))
    if len(days)<150:raise ValueError("completed sessions fewer than 150")
    f=f[f.date.isin(days)].copy()
    raw_count=len(f); invalid=int((~valid_bars(f)).sum())
    prices={}; meta={}; bars={}
    for code,g in f.groupby("종목코드"):
        meta[code]=(str(g["종목명"].iloc[-1]),str(g["섹터"].iloc[-1]))
        a=g.set_index("date")[FIELDS].reindex(days)
        ok=valid_bars(a)
        a=a.where(ok); bars[code]=a
        prices[code]=a.close
    panel=pd.DataFrame(prices)
    eligible=(panel.notna().rolling(144,min_periods=144).sum()>=144)
    # Match live cross-sectional RS among historically eligible observations, not current returns.
    r5=(panel.pct_change(5,fill_method=None)*100).round(2).where(eligible)
    r20=(panel.pct_change(20,fill_method=None)*100).round(2).where(eligible)
    mean5=r5.mean(axis=1).where(r5.count(axis=1)>=5)
    mean20=r20.mean(axis=1).where(r20.count(axis=1)>=5)
    reg=pd.DataFrame(regime_calendar)
    if not reg.empty and {"KR일","판정기준일","시장국면","시장5일_%"}<=set(reg):
        if reg.duplicated("KR일").any():raise ValueError("duplicate regime day")
        reg=reg.set_index("KR일")
        # Signal at close t uses regime for t+1 (based on close t), never later.
        reg=reg.reindex(days).shift(-1)
        reg=reg.where(reg["판정기준일"].eq(pd.Series(days,index=days)))
    else:reg=pd.DataFrame(index=days,columns=["시장국면","시장5일_%"])
    reg["시장5일_%"]=pd.to_numeric(reg["시장5일_%"],errors="coerce")
    us=_us_map(etf_pairs,sched)
    plans=[]; candidates=[]
    for code,a in bars.items():
        name,sector=meta[code]; flags=_flags(a,mean5,mean20,reg)
        # Wilder ATR restart after gaps; no forward fill.
        ok=a.close.notna()
        block=ok.ne(ok.shift(fill_value=False)).cumsum()
        atr=pd.Series(np.nan,index=a.index)
        for _,q in a[ok].groupby(block[ok]):atr.loc[q.index]=_wilder_atr(q.high,q.low,q.close,14)
        for typ,flag in flags.items():
            for j in np.flatnonzero((flag&eligible[code]).to_numpy()):
                if j+1>=len(days):continue
                price=float(a.close.iloc[j]); tickpct=krx_tick_size(price)/price*100
                row={"ATR14":round(float(atr.iloc[j]),2),"예상왕복비용_%":round(EXPLICIT_COST+tickpct,3),"호가경계주의":tickpct>=.20}
                plan=structural_plan(row,typ,a.iloc[j-60:j+1])
                signal={"종목코드":code,"종목명":name,"섹터":sector,"전략":typ,"신호일":days[j],"진입예정일":days[j+1],"시장국면":reg["시장국면"].iloc[j],"미국동시강세":us.get((days[j+1],sector)), "ATR":row["ATR14"], **plan}
                plans.append(signal)
                if plan["전략위험상태"]=="위험 산술 충족":candidates.append(signal)
    return days,bars,plans,candidates,{"OHLCV행":raw_count,"유효종목":len(bars),"달력세션":len(days),"전체가격누락세션":int(panel.notna().sum(axis=1).eq(0).sum()),"비정상봉":invalid,"144연속봉충족종목일":int(eligible.sum().sum()),"원본시작":days[0],"원본종료":days[-1]}

def entry_terms(open_price,stop,target,atr):
    p=float(open_price)
    if not (0<stop<p<target and atr>0):return None
    risk=p-stop; tick=krx_tick_size(p)/p*100; pct=EXPLICIT_COST+tick
    cost=p*pct/100
    rr=(target-p-cost)/(risk+cost)
    if risk/p>.08 or risk/atr>3 or cost/risk>.2 or tick>=.2 or rr<1.5:return None
    return pct/200,rr

def exit_price(bar,stop,target,timed=False,overdue=False):
    """Open gaps first, then conservative stop before target; expiry close."""
    if not np.isfinite(bar).all():return None,None
    o,h,l,c,v=map(float,bar)
    if o<=stop:return o,"갭손절"
    if o>=target:return target,"갭목표(보수적)"
    if overdue:return o,"만료후거래재개"
    if l<=stop:return stop,("동일봉양측·손절우선" if h>=target else "손절")
    if h>=target:return target,"목표"
    if timed:return c,"기간만료"
    return None,None

def benchmark_curve(days,bars,start,end):
    """Gross equal initial weights, buy at first interval open, hold. No future membership screen."""
    first=days[start]
    cohort={code:float(a.loc[first,"open"]) for code,a in bars.items() if np.isfinite(a.loc[first,"open"])}
    if not cohort:return {},0,0
    weights={code:CAPITAL/len(cohort)/p for code,p in cohort.items()}
    last=dict(cohort); curve={}; missing=0
    for day in days[start:end+1]:
        for code in cohort:
            v=bars[code].loc[day,"close"]
            if np.isfinite(v):last[code]=float(v)
            else:missing+=1
        curve[day]=sum(weights[c]*last[c] for c in cohort)
    return curve,len(cohort),missing

def simulate(days,bars,candidates,strategy,mode,part,start,end,hold_days=None,with_benchmark=True):
    hold=HOLD[strategy] if hold_days is None else int(hold_days)
    if hold<1:raise ValueError("hold_days must be positive")
    ix={d:i for i,d in enumerate(days)}; dates=days[start:end+1]
    cash=float(CAPITAL); positions={}; trades=[]; curve=[]; decisions=[]
    bench,bn,bmiss=benchmark_curve(days,bars,start,end) if with_benchmark else ({},0,0)
    selected=[x for x in candidates if x["전략"]==strategy and start<=ix[x["신호일"]] and ix[x["진입예정일"]]<=end]
    byday={}
    for x in selected:byday.setdefault(x["진입예정일"],[]).append(x)
    for i in range(start,end+1):
        day=days[i]
        # Do not reuse proceeds of today's exits; avoid assumed intraday sequencing.
        for x in sorted(byday.get(day,[]),key=lambda q:q["종목코드"]):
            code=x["종목코드"]; reason=None
            if i+hold-1>end:reason="구간종료 근접"
            elif mode==MODES[1] and x["미국동시강세"] is not True:reason="미국 신호 미확인/미충족"
            elif code in positions:reason="중복보유"
            elif len(positions)>=SLOTS:reason="보유한도"
            bar=bars[code].loc[day,FIELDS].to_numpy(float)
            if reason is None and not np.isfinite(bar[0]):reason="시가 미확보"
            terms=None
            if reason is None:
                terms=entry_terms(bar[0],x["전략손절가"],x["전략저항목표"],x["ATR"])
                if terms is None:reason="시가 위험조건 재검토 탈락"
            if reason is None:
                fee,rr=terms; price=float(bar[0]); qty=int(min(CAPITAL/SLOTS,cash)//(price*(1+fee)))
                if qty<1:reason="현금 부족"
            if reason is not None:
                decisions.append({"전략":strategy,"방식":mode,"구간":part,"종목코드":code,"신호일":x["신호일"],"진입예정일":day,"판정":reason});continue
            debit=qty*price*(1+fee);cash-=debit
            positions[code]={**x,"entry":price,"qty":qty,"fee":fee,"debit":debit,"day":day,"expiry":i+hold-1,"last":price,"rr":rr}
            decisions.append({"전략":strategy,"방식":mode,"구간":part,"종목코드":code,"신호일":x["신호일"],"진입예정일":day,"판정":"가상체결"})
        for code,p in list(positions.items()):
            bar=bars[code].loc[day,FIELDS].to_numpy(float)
            if not np.isfinite(bar).all():continue
            px,why=exit_price(bar,p["전략손절가"],p["전략저항목표"],i==p["expiry"],i>p["expiry"])
            if px is None and i==end:px=float(bar[3]);why="구간말 청산"
            if px is None:p["last"]=float(bar[3]);continue
            credit=p["qty"]*px*(1-p["fee"]);cash+=credit
            profit=credit-p["debit"]
            trades.append({"전략":strategy,"방식":mode,"구간":part,"종목코드":code,"종목명":p["종목명"],"섹터":p["섹터"],"시장국면":p["시장국면"],"신호일":p["신호일"],"진입일":p["day"],"청산일":day,"진입가":p["entry"],"청산가":px,"손절가":p["전략손절가"],"목표가":p["전략저항목표"],"수량":p["qty"],"진입금액":p["debit"],"순손익":profit,"순수익률_%":profit/p["debit"]*100,"청산사유":why,"왕복비용가정_%":p["fee"]*200,"진입순손익비":p["rr"],"보유거래일":i-ix[p["day"]]+1})
            del positions[code]
        equity=cash+sum(p["qty"]*p["last"]*(1-p["fee"]) for p in positions.values())
        curve.append({"전략":strategy,"방식":mode,"구간":part,"date":day,"평가자산":equity,"현금":cash,"보유비중_%":(equity-cash)/equity*100 if equity>0 else None,"비용전동일가중보유":bench.get(day),"보유수":len(positions),"가격미확인보유수":sum(not np.isfinite(bars[c].loc[day,"close"]) for c in positions)})
    net=np.array([x["순수익률_%"] for x in trades]); pnl=np.array([x["순손익"] for x in trades])
    eq=np.array([CAPITAL]+[x["평가자산"] for x in curve]); dd=eq/np.maximum.accumulate(eq)-1
    summary={"전략":strategy,"방식":mode,"구간":part,"시작일":dates[0],"종료일":dates[-1],"위험통과신호":len(selected),"체결수":sum(x["판정"]=="가상체결" for x in decisions),"청산수":len(trades),"미청산수":len(positions),"승률_%":float((net>0).mean()*100) if len(net) else None,"평균순수익률_%":float(net.mean()) if len(net) else None,"평균이익_%":float(net[net>0].mean()) if (net>0).any() else None,"평균손실_%":float(net[net<0].mean()) if (net<0).any() else None,"PF":float(pnl[pnl>0].sum()/-pnl[pnl<0].sum()) if (pnl<0).any() else None,"포트폴리오수익률_%":float((eq[-1]/CAPITAL-1)*100),"MDD_%":float(dd.min()*100),"평균종가보유비중_%":float(np.mean([x["보유비중_%"] for x in curve])),"기준선종목수":bn,"기준선누락종목일":bmiss,"비용전기준선수익률_%":(bench[dates[-1]]/CAPITAL-1)*100 if bench else None,"표본상태":"탐색적 비교" if len(net)>=30 and not positions else ("미청산 있음" if positions else "청산 30건 미만")}
    return summary,trades,curve,decisions

def build_backtest(ohlcv,regime_calendar,etf_pairs,asof,optimization=False):
    days,bars,plans,candidates,diag=build_inputs(ohlcv,regime_calendar,etf_pairs,asof)
    split=int(len(days)*.7)
    summaries=[];trades=[];curves=[];decisions=[]
    for typ in RULES:
        for mode in MODES:
            for part,start,end in (("학습",0,split-1),("검증",split,len(days)-1)):
                a,b,c,d=simulate(days,bars,candidates,typ,mode,part,start,end)
                summaries.append(a);trades.extend(b);curves.extend(c);decisions.extend(d)
    diag.update({"분할기준일":days[split],"패턴신호":len(plans),"위험통과":len(candidates),"비용가정":"0.23%+진입가 1틱, 절반씩 양방향","자금가정":"1억원, 최초자본 10%/종목, 최대10종목, 전략별 독립","범위":"가격 패턴+구조 위험+선택적 미국 동시강세; 과거 수급/매크로/뉴스/종합점수 미검증","편향":"현재 유니버스·기존 연구기간, 생존편향 및 공급원 수정 가능성","기준선":"구간 첫날 유효 시가 종목 동일비중 매수·보유, 비용 전, 누락 종가 직전 평가 유지; 노출 차이 주의","진입가정":"다음날 시가 조건부 체결 가정; 유효 OHLCV 봉만, 시가 체결 보장 없음","연속봉":"144개 연속 유효 OHLCV 요구 (현행 스캔보다 보수적); 달력 누락봉 대체 안 함"})
    extra={}
    if optimization:
        try:
            from optimization_research import optimize
            extra=optimize(days,bars,plans,etf_pairs)
        except Exception as exc:
            extra={"optimization_status":f"연구 처리 실패: {type(exc).__name__}: {str(exc)[:160]}"}
    return {**extra,"backtest_summary":summaries,"backtest_trades":trades,"backtest_equity":curves,"backtest_decisions":decisions,"backtest_signals":plans,"backtest_diagnostics":[diag],"backtest_status":"탐색적 가격 기반 백테스트 · 실전 수익 검증 아님"}

def append_backtest_quality(q,data):
    n=len(data.get("backtest_summary",[]))
    ok=n==16
    check={"영역":"백테스트 연구","검사항목":"독립 전략/구간 비교 생성","현재값":f"{n}/16","기준":"16개 연구 조합","판정":"PASS" if ok else "WARN","상세":data.get("backtest_status","미실행"),"미산정 사유":"해당 없음" if ok else "OHLCV/분석 실패","권장조치":"백테스트 CSV 확인"}
    q.setdefault("검사결과",[]).append(check)
    if not ok:q.setdefault("문제목록",[]).append(check.copy())
    sm=q.setdefault("요약",{});key=check["판정"];sm[key]=sm.get(key,0)+1
    q.setdefault("영역별요약",[]).append({"영역":"백테스트 연구","판정":key,"통과":int(ok),"주의":int(not ok),"오류":0,"검사항목":1})
    q["전체판정"]="FAIL" if sm.get("FAIL") else ("WARN" if sm.get("WARN") else "PASS")
