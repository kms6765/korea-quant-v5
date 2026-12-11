import pandas as pd
from entry_review import review_entry, sector_overview
from missing_reasons import display_dataframe, missing_reason
from score_policy import apply_flow_policy
from export_bundle import build_zip
from io import BytesIO
from zipfile import ZipFile


def row():
    return {'종목명':'가상','섹터':'테스트','기준진입가':10000,'손절가':9500,'목표가':10750,'ATR14':300,'예상왕복비용_%':.33,'근접저항':11000,'가격패턴충족':True,'거래량확인':True,'수급비교가능':True,'수급합산강도_%':1,'최종우선순위':'최우선','국내섹터배점8':4,'통합점수':80}


def test_entry_diagnostics_preserve_score_and_risk_prices():
    r=row(); before=r.copy(); v=review_entry(r)
    assert r==before and v['홈진입후보'] and v['비용차감손익비']<1.5
    p=v['구조저항기준가격상한']; assert p>r['손절가']
    c=p*.0033; assert (11000-p-c)/(p-9500+c)>=1.5


def test_risk_and_market_and_pattern_gates():
    assert not review_entry({**row(),'손절가':8000})['홈진입후보']
    assert review_entry(row(),market_risk=True)['진입검토상태']=='시장 확인 대기'
    assert review_entry({**row(),'가격패턴충족':False})['진입검토상태']=='패턴 확인 대기'
    assert review_entry({**row(),'수급합산강도_%':-1})['진입검토상태']=='수급 확인 대기'
    assert review_entry({**row(),'ATR14':None})['진입검토상태']=='미산정'


def test_no_fake_resistance_or_fabricated_ceiling():
    v=review_entry({**row(),'근접저항':None})
    assert v['구조저항기준가격상한'] is None and '미확인' in v['가격상한사유']


def test_sector_overview_missing_and_inconsistent():
    links=[{'섹터':'테스트','미국흐름배점12':4,'흐름누적검증통과':True,'흐름누적선택기간':3}]
    f=sector_overview([row()],links); assert f.iloc[0]['합계 /20']==8 and '3일' in f.iloc[0]['누적 연구']
    assert pd.isna(sector_overview([row(),{**row(),'국내섹터배점8':2}],links).iloc[0]['국내 /8'])
    assert sector_overview([],[]).empty


def test_reasons_and_numeric_preservation():
    r={'거래량확인':False,'거래량대기이유':'거래량 부족','확인거래량배수':None,'근접저항':None,'저항20일':95,'기준진입가':100}
    assert '확인봉 미발생' in missing_reason('확인거래량배수',r)
    assert '현재가 위' in missing_reason('근접저항',r)
    f=pd.DataFrame([{'시차선행점수':None,'시차신호상태':'관찰 만료','미산정 사유':'이전 설명'}]); shown=display_dataframe(f)
    assert '이전 설명' in shown.iloc[0]['미산정 사유'] and f['시차선행점수'].isna().all()


def test_export_new_fields():
    r=row();r.update(review_entry(r)); z=ZipFile(BytesIO(build_zip({'kr_all':[r]})))
    assert z.testzip() is None
    f=pd.read_csv(z.open('quant_snapshot.csv')); assert '비용차감손익비' in f and '홈진입후보' in f
    assert 'score_comparison_v1000.csv' in z.namelist()
