import pandas as pd
import exchange_calendars as xc
from pattern_strategy import evaluate_patterns, build_pattern_research, structural_plan, validate_bars, _calendar, append_pattern_quality
from export_bundle import build_zip
from io import BytesIO
from zipfile import ZipFile

ASOF="2026-12-10 07:15Z"
def fixture():
    days,_=_calendar(ASOF)
    bars=[dict(date=d,open=10000,high=12000 if i<40 else 10400,low=9900,close=10000,volume=1000) for i,d in enumerate(days[-61:])]
    r={"종목코드":"000001","섹터":"반도체","종목명":"가상","기준일":days[-1],"현재가":10000,"저항20일":10400,"20일선위":"O","60일선정배열":"O","20일선이격_%":2,"1일등락_%":1,"5일등락_%":-2,"20일등락_%":10,"당일거래량배수":1,"돌파경과일":1,"ATR14":200,"예상왕복비용_%":.33,"미국배점품질":"일봉/분봉 기반","미국섹터배점12":0,"통합점수":50,"종목RS20_%p":6,"종목RS5_%p":3}
    # nearest actual resistance = 10400; risk net below 1.5
    return r,bars,days
def test_four_patterns_and_missing():
    r,b,d=fixture()
    a=evaluate_patterns(r,{"시장국면":"상승","시장5일_%":-1})
    assert len(a)==4 and a[1]["패턴상태"]=="패턴 충족"
    a=evaluate_patterns({**r,"20일등락_%":None},{"시장국면":"상승","시장5일_%":-1})
    assert a[1]["패턴상태"]=="미산정" and "20일 수익" in a[1]["미확인조건"]
    assert evaluate_patterns({**r,"현재가":10500,"당일거래량배수":2},{"시장국면":"상승","시장5일_%":1})[0]["패턴상태"]=="패턴 충족"
    assert evaluate_patterns({**r,"20일등락_%":-3,"5일등락_%":3},{"시장국면":"하락"})[2]["패턴상태"]=="패턴 충족"
    assert evaluate_patterns({**r,"5일등락_%":3},{"시장국면":"하락"})[3]["패턴상태"]=="패턴 충족"
def test_calendar_and_no_future():
    r,b,d=fixture()
    assert d[-1]=="2026-12-10" and _calendar(ASOF)[1]=="2026-12-11"
    assert validate_bars(r,b,d)[0] is not None
    assert validate_bars(r,b[:-2]+b[-1:],d)[0] is None
    assert validate_bars(r,b[:-1]+[{**b[-1],"date":"2026-12-11"}],d)[0] is None
    assert validate_bars({**r,"현재가":10001},b,d)[0] is None
def test_structure_no_fabricated_target_and_cost():
    r,b,d=fixture(); f,_=validate_bars(r,b,d)
    p=structural_plan(r,"눌림목형",f)
    assert p["전략손절가"]==9800 and p["전략저항목표"]==10400
    assert abs(p["전략순손익비"]-(400-33)/(200+33))<1e-9
    assert p["전략위험상태"]=="위험 산술 충족"
    f.loc[:,"high"]=10000
    p=structural_plan(r,"눌림목형",f)
    assert p["전략저항목표"] is None and p["전략위험상태"]=="미산정"
def test_risk_gate_and_no_rank_mutation():
    r,b,d=fixture()
    flow={"종목코드":"000001","가격기준일":d[-1],"수급기준일":d[-1],"합산3일_거래량대비_%":1}
    args=([r],{"000001":b},[flow],[],{"시장국면":"상승","시장5일_%":-1},ASOF)
    a,s=build_pattern_research(*args,False,True)
    assert len(a)==4 and len(s)==4 and a[1]["전략검토상태"]=="연구조건 충족"
    assert r["통합점수"]==50 and not a[1]["실제배점반영"]
    a,s=build_pattern_research(*args,True,True)
    assert a[1]["전략검토상태"]=="패턴 관찰" and "시장 위험 경보" in a[1]["전략검토사유"]
    r["미국배점품질"]="마감시세 보완 · 일봉 확인 대기"
    a,s=build_pattern_research(*args,False,True)
    assert a[1]["전략검토상태"]=="패턴 관찰" and "미국 최신 데이터" in a[1]["전략검토사유"]
def test_stale_supply_and_missing_history():
    r,b,d=fixture(); flow={"종목코드":"000001","가격기준일":d[-1],"수급기준일":d[-2],"합산3일_거래량대비_%":1}
    a,s=build_pattern_research([r],{},[flow],[],{},ASOF,False,True)
    assert a[1]["3일수급강도_%"] is None and a[1]["전략저항목표"] is None
    assert a[1]["전략검토상태"]=="패턴 관찰"
def test_export_and_diagnostics():
    r,b,d=fixture(); a,s=build_pattern_research([r],{"000001":b},[],[],{},ASOF,False,True)
    q=append_pattern_quality({},[r],a,"연구 전용")
    assert q["요약"]["PASS"]==2
    z=ZipFile(BytesIO(build_zip({"pattern_rows":a,"pattern_summary":s,"pattern_status":"연구 전용"})))
    assert z.testzip() is None and "pattern_rows_v1000.csv" in z.namelist() and "pattern_status_v1000.csv" in z.namelist()
    assert "version=V10.0.0" in z.read("manifest.txt").decode()

def test_historical_export_unfilled():
    from pattern_strategy import historical_ohlcv
    r,b,d=fixture()
    old={"date":d[-62],"close":9500,"volume":100}
    records=historical_ohlcv([r],{"000001":[old]+b})
    assert len(records)==62 and records[0]["open"] is None and records[-1]["close"]==10000
    z=ZipFile(BytesIO(build_zip({"pattern_ohlcv":records})))
    assert "pattern_ohlcv_v1000.csv" in z.namelist()
