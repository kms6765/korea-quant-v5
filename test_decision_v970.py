from decision_overview import build_decision_overview
from export_bundle import build_verified_review
from release_contract import RELEASE,verify_disk,verify_review
from io import BytesIO
from zipfile import ZipFile

def fixtures():
    stock={'종목코드':'000001','종목명':'가상','섹터':'S','기준일':'2026-12-11','수급기준일':'2026-12-11','홈진입후보':True,'진입검토상태':'조건 통과','미국배점품질':'일봉/분봉 기반','미국섹터배점12':0,'통합점수':61}
    patterns=[{'종목코드':'1','가격기준일':'2026-12-11','전략':n,'패턴상태':'패턴 충족' if i==0 else '조건 미충족','전략검토상태':'연구조건 충족' if i==0 else '조건 미충족'} for i,n in enumerate(['돌파형','눌림목형','추세전환형','상대강세형'])]
    sector={'섹터':'S','ETF강세':False,'대표기업강세':False}
    flow={'종목코드':'1','가격기준일':'2026-12-11','수급기준일':'2026-12-11','합산3일_거래량대비_%':1}
    return stock,patterns,sector,flow

def calc(stock,patterns,sector,flow, risk=False,known=True,quality='PASS'):
    return build_decision_overview([stock],patterns,[sector],[flow],{},risk,known,quality)['decision_rows'][0]

def test_full_conditions_and_zero_is_known():
    s,p,e,f=fixtures();out=calc(s,p,e,f);assert out['통합검토상태']=='양쪽 연구조건 확인' and out['미국신호']=='둘 다 미충족'; assert out['기존종합점수']==61 and out['자동매매'] is False and out['실제배점반영'] is False

def test_stale_supply_never_counts_as_current():
    s,p,e,f=fixtures();f['수급기준일']='2026-12-10';o=calc(s,p,e,f);assert o['통합검토상태']=='패턴 관찰' and o['당일수급확인'] is False and o['당일3일수급강도_%'] is None and '이전 수급' in o['통합보류사유']

def test_market_and_missing_patterns():
    s,p,e,f=fixtures();o=calc(s,p,e,f,risk=True);assert o['시장상태']=='위험 경보' and o['통합검토상태']=='패턴 관찰';o=calc(s,p[:1],e,f,known=False);assert '패턴 평가 4종 미확인' in o['통합보류사유'] and o['시장상태']=='미확인'

def test_missing_signal_and_quality():
    s,p,e,f=fixtures();e['ETF강세']=None;s['미국배점품질']='마감시세 보완 · 일봉 확인 대기';o=calc(s,p,e,f,quality='FAIL');assert o['미국신호']=='일부/전체 미산정' and o['통합검토상태']=='패턴 관찰' and '데이터 진단 오류' in o['통합보류사유']

def test_decision_export_and_release():
    s,p,e,f=fixtures();d=build_decision_overview([s],p,[e],[f],{},False,True,'PASS');raw=build_verified_review({**d,'release_id':RELEASE,'version':RELEASE+' Cloud','updated_at':'now','persistence_status':[{'상태':'저장소 인증 필요'}]});assert verify_review(raw);assert 'decision_overview.py' in verify_disk()['files']
    with ZipFile(BytesIO(raw)) as z:
        assert 'decision_rows_v1000.csv' in z.namelist() and 'decision_summary_v1000.csv' in z.namelist() and 'forward_ledger_v1000.json' not in z.namelist()
