"""V9.0.0: explicit, independent entry hypotheses. No ranking or trade execution.
Snapshot features are completed-close observations; structural plans need actual bars.
"""
import math
import pandas as pd
import exchange_calendars as xc
from entry_review import number, truth
from freshness import utc
from scoring_engine import krx_tick_size

RULES=("돌파형","눌림목형","추세전환형","상대강세형")
RULE_VERSION="V900_PATTERN_1"
HOLD={"돌파형":5,"눌림목형":5,"추세전환형":10,"상대강세형":5}

def _flag(v):
    if v is None or pd.isna(v): return None
    if str(v).strip().lower() in ("o","true","1","1.0"): return True
    if str(v).strip().lower() in ("x","false","0","0.0"): return False
    return None

def _cmp(v,fn):
    v=number(v)
    return None if v is None else bool(fn(v))

def evaluate_patterns(row, regime):
    """Snapshot-only rules, deliberately unoptimized. Missing input != failed condition."""
    n=lambda k: row.get(k)
    above=_flag(n("20일선위")); aligned=_flag(n("60일선정배열"))
    price,hi=number(n("현재가")),number(n("저항20일"))
    gap=n("20일선이격_%"); r1=n("1일등락_%"); r5=n("5일등락_%"); r20=n("20일등락_%")
    market=regime.get("시장국면"); m5=number(regime.get("시장5일_%"))
    weak=True if market in ("하락","횡보") or (m5 is not None and m5<0) else (False if market in ("상승","반등") and m5 is not None else None)
    rules={
        "돌파형":[("20일선 위",above),("직전 20일 고점 상향 돌파",None if price is None or hi is None else price>hi),("당일 +수익",_cmp(r1,lambda x:x>0)),("당일 거래량 1.5배 이상",_cmp(n("당일거래량배수"),lambda x:x>=1.5)),("20일선 이격 0~8%",_cmp(gap,lambda x:0<=x<=8))],
        "눌림목형":[("20일선 위",above),("60일선 정배열",aligned),("20일 수익 양수",_cmp(r20,lambda x:x>0)),("5일 조정(-10~0%)",_cmp(r5,lambda x:-10<=x<=0)),("당일 회복",_cmp(r1,lambda x:x>0)),("20일선 이격 0~5%",_cmp(gap,lambda x:0<=x<=5))],
        "추세전환형":[("20일선 위",above),("20일 수익 음수",_cmp(r20,lambda x:x<0)),("5일 회복",_cmp(r5,lambda x:x>0)),("당일 회복",_cmp(r1,lambda x:x>0)),("최근 3일 내 20일선 돌파",_cmp(n("돌파경과일"),lambda x:0<=x<=3)),("20일선 이격 0~4%",_cmp(gap,lambda x:0<=x<=4))],
        "상대강세형":[("시장 약세/횡보 또는 5일 조정",weak),("20일선 위",above),("5일 절대수익 양수",_cmp(r5,lambda x:x>0)),("20일 RS +5%p 이상",_cmp(n("종목RS20_%p"),lambda x:x>=5)),("5일 RS +2%p 이상",_cmp(n("종목RS5_%p"),lambda x:x>=2)),("20일선 이격 0~8%",_cmp(gap,lambda x:0<=x<=8))]
    }
    out=[]
    for name,checks in rules.items():
        failed=[label for label,ok in checks if ok is False]
        missing=[label for label,ok in checks if ok is None]
        status="패턴 충족" if not failed and not missing else ("조건 미충족" if failed else "미산정")
        out.append({"전략":name,"패턴상태":status,"충족조건수":sum(ok is True for _,ok in checks),"전체조건수":len(checks),"미충족조건":" · ".join(failed) or "없음","미확인조건":" · ".join(missing) or "없음","관찰기간_거래일":HOLD[name],"전략규칙":RULE_VERSION})
    return out

def _calendar(asof):
    t=utc(asof)
    sched=xc.get_calendar("XKRX").schedule.loc[(t-pd.Timedelta(days=150)).date():(t+pd.Timedelta(days=15)).date()]
    closes=pd.to_datetime(sched["close"],utc=True); opens=pd.to_datetime(sched["open"],utc=True)
    done=sched.index[closes+pd.Timedelta(minutes=30)<=t]; future=sched.index[opens>t]
    nxt=None
    if len(future) and len(done):
        loc=sched.index.get_loc(future[0])
        if loc>0 and sched.index[loc-1]==done[-1]:nxt=future[0].strftime("%Y-%m-%d")
    return done.strftime("%Y-%m-%d").tolist(), nxt

def validate_bars(row,bars,days):
    """Require 61 contiguous actual OHLC bars and latest completed-session alignment."""
    if not days or str(row.get("기준일"))!=days[-1]: return None,"최신 국내 확정 거래일 불일치"
    if len(bars)<61: return None,"실제 OHLC 61거래일 미확보"
    f=pd.DataFrame(bars[-61:])
    if not {"date","open","high","low","close","volume"}<=set(f): return None,"OHLCV 필드 부족"
    if f["date"].astype(str).tolist()!=days[-61:]: return None,"거래일 결측·중복·순서 불일치"
    f=f[["open","high","low","close","volume"]].apply(pd.to_numeric,errors="coerce")
    if f.isna().any().any() or not f.map(math.isfinite).all().all(): return None,"OHLCV 결측"
    if not ((f[["open","high","low","close"]]>0).all().all() and (f.volume>0).all() and (f.high>=f[["open","close","low"]].max(axis=1)).all() and (f.low<=f[["open","close"]].min(axis=1)).all()): return None,"OHLCV 가격 순서 또는 거래량 오류"
    price=number(row.get("현재가"))
    if price is None or abs(price-f.close.iloc[-1])>0.5: return None,"스냅샷 종가와 OHLC 불일치"
    return f,"확정 OHLCV 일치"

def _floor_tick(x):
    tick=krx_tick_size(x)
    return int(math.floor(x/tick)*tick)

def structural_plan(row, name, f):
    out={"전략기준가":None,"전략지지선":None,"전략손절가":None,"전략저항목표":None,"전략손절폭_%":None,"전략위험_ATR":None,"전략순손익비":None,"전략왕복비용_%":None,"전략위험상태":"미산정","전략위험사유":"실제 OHLC 미확보"}
    if f is None: return out
    p=float(f.close.iloc[-1]); a=number(row.get("ATR14")); c=number(row.get("예상왕복비용_%"))
    if a is None or a<=0 or c is None or not 0<=c<100:
        out["전략위험사유"]="ATR 또는 거래비용 미확인"; return out
    prev20=float(f.high.iloc[-21:-1].max()); prev60=float(f.high.iloc[-61:-1].max())
    if name=="돌파형": support=min(prev20,float(f.low.iloc[-1])); basis="돌파 기준 고점과 확인봉 저가 중 낮은 값"
    elif name=="추세전환형": support=float(f.low.tail(10).min()); basis="최근 10거래일 저점"
    else: support=float(f.low.tail(5).min()); basis="최근 5거래일 저점"
    stop_raw=support-max(.5*a,.005*p)
    stop=_floor_tick(stop_raw) if stop_raw>0 else 0
    out.update({"전략기준가":p,"전략지지선":support,"전략손절가":stop if 0<stop<p else None,"전략왕복비용_%":c,"전략지지기준":basis})
    if not 0<stop<p:
        out["전략위험사유"]="실제 구조 지지선으로 유효 손절가 산정 불가"; return out
    risk=p-stop; cost=p*c/100
    h=[_floor_tick(x) for x in (prev20,prev60) if x>p]
    h=[x for x in h if x>p]
    target=min(h) if h else None
    rr=(target-p-cost)/(risk+cost) if target is not None else None
    out.update({"전략저항목표":target,"전략손절폭_%":risk/p*100,"전략위험_ATR":risk/a,"전략순손익비":rr})
    fail=[]
    if risk/p>.08 or risk/a>3: fail.append("손절폭 8% 또는 3ATR 초과")
    if cost/risk>.2: fail.append("1R 대비 비용 20% 초과")
    if truth(row.get("호가경계주의")): fail.append("호가 비용 주의")
    if rr is not None and rr<1.5: fail.append("실제 저항 순손익비 1.5 미달")
    if fail:
        out.update({"전략위험상태":"위험조건 미충족","전략위험사유":" · ".join(fail)+(" · 상방 과거 저항 없음" if target is None else "")})
    elif target is None:
        out["전략위험사유"]="상방 과거 20/60일 저항 없음 · 목표가 임의 생성 안 함"
    else:
        out.update({"전략위험상태":"위험 산술 충족","전략위험사유":"과거 저항 도달 및 체결 미검증"})
    return out

def build_pattern_research(rows,charts,supply,current,regime,asof,market_risk,market_known):
    days,next_open=_calendar(asof)
    sm={str(x["종목코드"]):x for x in supply}; cm={x["섹터"]:x for x in current}
    output=[]
    for row in rows:
        code=str(row.get("종목코드","")); flow=sm.get(code,{}); sector=cm.get(row.get("섹터"),{})
        f,why=validate_bars(row,charts.get(code,[]),days)
        # Only same price/supply date; no future or stale carry.
        strength=number(flow.get("합산3일_거래량대비_%")) if flow.get("가격기준일")==row.get("기준일")==flow.get("수급기준일") else None
        for pattern in evaluate_patterns(row,regime):
            name=pattern["전략"]; plan=structural_plan(row,name,f) if pattern["패턴상태"]=="패턴 충족" else structural_plan(row,name,None)
            if pattern["패턴상태"]!="패턴 충족": plan["전략위험사유"]="패턴 미충족/미확인 · 위험계산 미실시"
            elif f is None: plan["전략위험사유"]=why
            reasons=[]
            if pattern["패턴상태"]!="패턴 충족": reasons.append(pattern["패턴상태"])
            if pattern["패턴상태"]=="패턴 충족" and plan["전략위험상태"]!="위험 산술 충족": reasons.append(plan["전략위험사유"])
            if market_risk or not market_known: reasons.append("시장 위험 경보" if market_risk else "시장 지표 미확인")
            if row.get("미국배점품질")!="일봉/분봉 기반" or number(row.get("미국섹터배점12")) is None: reasons.append("미국 최신 데이터 확인 대기")
            if strength is None or strength<=0: reasons.append("양의 동일기준 3일 수급 미확인")
            if f is None: reasons.append(why)
            if not next_open: reasons.append("다음 개장 직전 확정 일봉 대기 (장중/마감 후 30분 포함)")
            status="연구조건 충족" if not reasons else ("패턴 관찰" if pattern["패턴상태"]=="패턴 충족" else pattern["패턴상태"])
            output.append({"섹터":row.get("섹터"),"종목코드":code,"종목명":row.get("종목명"),"가격기준일":row.get("기준일"),"관측시각":str(utc(asof)),"다음검토가능개장일":next_open,"시장국면":regime.get("시장국면"),"국면판정기준일":regime.get("판정기준일"),"기존종합점수":row.get("통합점수"),"기존진입검토":row.get("진입검토상태"),"3일수급강도_%":strength,"수급기준일":flow.get("수급기준일"),"미국배점품질":row.get("미국배점품질"),"미국배점기준시각":row.get("미국배점기준시각"),"ETF강세":sector.get("ETF강세"),"대표기업강세":sector.get("대표기업강세"),"미반영연구점수":sector.get("미반영연구점수"),"OHLC상태":why,**pattern,**plan,"전략검토상태":status,"전략검토사유":" · ".join(dict.fromkeys(reasons)) or "연구조건 충족 · 실제 다음 개장 체결 전 재검토","실제배점반영":False,"자동매매":False})
    summary=[]
    for name in RULES:
        g=[x for x in output if x["전략"]==name]
        summary.append({"전략":name,"대상수":len(g),"패턴충족수":sum(x["패턴상태"]=="패턴 충족" for x in g),"패턴미산정수":sum(x["패턴상태"]=="미산정" for x in g),"위험산술충족수":sum(x["전략위험상태"]=="위험 산술 충족" for x in g),"연구조건충족수":sum(x["전략검토상태"]=="연구조건 충족" for x in g)})
    return output,summary

def append_pattern_quality(quality,rows,patterns,status):
    expected=len(rows)*len(RULES)
    unique=len({(x["종목코드"],x["전략"]) for x in patterns})
    matched=sum(x["OHLC상태"]=="확정 OHLCV 일치" for x in patterns)
    checks=[]
    for label,actual,goal,detail in (("전략별 관측 생성",unique,expected,"4개 전략 독립 평가 · 실제 배점 미반영"),("확정 OHLC 정합",matched,expected,"연속 61거래일 및 확정 종가 대조")):
        ok=goal>0 and actual==goal and not status.startswith("연구 처리 실패")
        checks.append({"영역":"진입 전략 연구","검사항목":label,"현재값":f"{actual}/{goal}","기준":"연구 자료 확보","판정":"PASS" if ok else "WARN","상세":detail+" · "+status,"미산정 사유":"해당 없음" if ok else detail,"권장조치":"진입전략 CSV 확인"})
    quality.setdefault("검사결과",[]).extend(checks); quality.setdefault("문제목록",[]).extend(x.copy() for x in checks if x["판정"]=="WARN")
    summary=quality.setdefault("요약",{}); n=sum(x["판정"]=="PASS" for x in checks); w=len(checks)-n
    summary["PASS"]=summary.get("PASS",0)+n; summary["WARN"]=summary.get("WARN",0)+w; summary.setdefault("FAIL",0)
    quality.setdefault("영역별요약",[]).append({"영역":"진입 전략 연구","판정":"WARN" if w else "PASS","통과":n,"주의":w,"오류":0,"검사항목":len(checks)})
    quality["전체판정"]="FAIL" if summary["FAIL"] else ("WARN" if summary["WARN"] else "PASS")
    return quality

def historical_ohlcv(rows,charts):
    """Raw completed price bars already obtained by scanner. No imputation; old bar quality checked later."""
    records=[]
    for row in rows:
        code=str(row.get("종목코드",""))
        for b in charts.get(code,[]):
            records.append({"종목코드":code,"종목명":row.get("종목명"),"섹터":row.get("섹터"),"가격기준일":row.get("기준일"),"date":b.get("date"),**{k:b.get(k) for k in ("open","high","low","close","volume")}})
    return records
