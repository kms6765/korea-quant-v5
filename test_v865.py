from io import BytesIO
from zipfile import ZipFile
import numpy as np
import pandas as pd
import pytest
from test_v862 import fixture, decision
from delay_engine import build_delayed_linkage
from score_policy import components, policy_state, apply_flow_policy, compare_flow_trades
from linkage_engine import attach_supply_to_targets, apply_integrated_ranking
from export_bundle import build_zip


def test_components_no_double_count_and_zero():
    assert components({h:100 for h in (1,3,5,10,20)},[100]*3)==(5,3)
    assert components({h:-10 for h in (1,3,5,10,20)},[0]*3)==(0,0)
    assert components({1:1},[100]*3)==(None,None)


def test_evening_new_policy_uses_known_close_while_old_gate_preserved():
    f=fixture(); u,kr,b,m,ks,e=f; i=e[-2][1]
    out=build_delayed_linkage(u,kr,b,m,ks.close.iloc[i]+pd.Timedelta(hours=1))
    assert out['시차선행점수'] is None and not out['시차점수반영']
    assert out['미국종가잠정'] and out['미국흐름배점12']>0
    assert pd.Timestamp(out['미국확정종가시각'])<ks.close.iloc[i]
    assert out['미국미반영예약2']==0


def test_missing_latest_close_is_not_zero():
    u,kr,b,m,ks,e=fixture(); j,i=e[-2]; u=u.drop(u.index[j]); out=decision((u,kr,b,m,ks,e),i)
    assert out['미국흐름배점12'] is None and out['미국확정종가시각'] is None


def row_and_supply():
    row={'섹터':'반도체','종목코드':'000001','기준일':'2025-12-01','기술점수60':42.,'개별RS점수5':3.,'과열감점':0,'점수상세':[{'항목':'⑦ 섹터'}]}
    supply={'종목코드':'000001','수급비교가능':True,'종목수급점수':32.,'국내섹터수급점수':35.,'시차점수반영':False}
    return row,supply


def test_known_weak_actual_zero_vs_missing():
    for raw,expected,coverage in [(0.,65.,100),(8.,73.,100),(None,round(65/88*100,1),88)]:
        row,supply=row_and_supply(); attach_supply_to_targets([row],[supply]); old=row['타깃종합점수']
        link={'섹터':'반도체','미국흐름배점12':raw,'미국흐름기준일':'2025-12-01','미국흐름상태':'확정 종가'}
        apply_flow_policy([row],[link]); assert row['점수커버리지_점']==coverage
        assert row['미국섹터배점12']==raw and row['타깃종합점수']==expected
        assert row['기존타깃점수']==old
        assert row['점수상세'][0]['확인배점']==(20 if raw is not None else 8)


def test_domestic_date_mismatch_and_no_research_bonus():
    row,supply=row_and_supply(); attach_supply_to_targets([row],[supply]);
    st=policy_state({'미국확정종가시각':'2025-12-01T06:00+09:00','미국추세배점5':5.,'미국확산배점3':3.,'흐름미반영점수':100,'흐름누적검증통과':True},90,True)
    assert st['미국흐름배점12']==9.8 and st['미국미반영예약2']==0
    apply_flow_policy([row],[{'섹터':'반도체',**st,'미국흐름기준일':'2025-12-02'}]); assert row['미국섹터배점12'] is None
    assert row['점수커버리지_점']==88


def test_new_points_do_not_bypass_risk_gate():
    row,supply=row_and_supply(); row.update({'상태분류':'🔥 발사 대기(선취매 명당)','손절폭경고':True,'거래량확인':True,'섹터순환점수':90,'가격패턴충족':True})
    attach_supply_to_targets([row],[supply]); apply_flow_policy([row],[{'섹터':'반도체','미국흐름배점12':10,'미국흐름기준일':'2025-12-01'}]); apply_integrated_ranking([row],[],{})
    assert '진입 보류' in row['최종우선순위']


def test_comparison_same_preopen_date_and_export():
    u=[('반도체','000001','.KS','A')]; trade={'종목코드':'000001','진입일':'2025-12-02','1일순수익_%':1.5}
    h={'반도체':{'시차이력':[{'시차관찰기준일':'2025-12-02','미국추세배점5':3.,'미국확산배점3':2.},{'시차관찰기준일':'2025-12-03','미국추세배점5':5.,'미국확산배점3':3.}]}}
    base,strong,weak=compare_flow_trades([trade],u,h); assert len(base)==len(strong)==1 and not weak and strong[0]['1일순수익_%']==1.5
    z=ZipFile(BytesIO(build_zip({'kr_all':[trade],'us_links':[{'섹터':'반도체','미국흐름배점12':5}], 'data_quality':{},'updated_at':'2025-12-02'})))
    assert z.testzip() is None and len(z.namelist())==6
    assert pd.read_csv(z.open('lead_lag_all_v8610.csv'))['미국흐름배점12'].iloc[0]==5
    assert '판정' in pd.read_csv(z.open('korea_quant_v8610_issues.csv')).columns
