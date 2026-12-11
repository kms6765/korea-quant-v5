import pandas as pd
from missing_reasons import display_dataframe, lag_missing_reason, missing_reason
from flow_research import validate_windows
from delay_engine import _metrics, _pass
from score_policy import apply_flow_policy
from export_bundle import build_zip
from io import BytesIO
from zipfile import ZipFile


def test_lag_none_has_state_specific_explanation():
    assert "추세" in lag_missing_reason({"시차신호상태":"미국 추세 약화"})
    assert "관찰창" in lag_missing_reason({"시차신호상태":"관찰 만료"})
    assert "이미 후속 강세" in lag_missing_reason({"시차신호상태":"국내 반영 확인"})
    assert "학습 구간" in lag_missing_reason({"시차신호상태":"미검증 관찰", "시차유효일":None})


def test_display_dataframe_replaces_none_and_adds_reason():
    frame=pd.DataFrame([{"시차신호상태":"미국 추세 약화","시차선행점수":None,"시차유효일":2}])
    shown=display_dataframe(frame)
    assert shown.loc[0,"시차선행점수"] == "미산정"
    assert "추세 약화" in shown.loc[0,"미산정 사유"]
    # Source frame remains untouched and numeric/null-safe.
    assert pd.isna(frame.loc[0,"시차선행점수"])


def test_selection_reason_fields_are_emitted():
    n=360
    age=pd.Series([0]*n,dtype=int).to_numpy()
    eligible=pd.Series([False]*n).to_numpy()
    neutral=pd.Series([True]*n).to_numpy()
    hit=pd.Series([False]*n).to_numpy()
    ret=pd.Series([0.0]*n).to_numpy()
    bm=pd.Series([0.0]*n).to_numpy()
    excess=ret-bm
    # No signal events: no candidate horizon should be selected.
    from flow_research import validate_windows
    summary, detail=validate_windows(age,eligible,neutral,hit,ret,bm,n,True,_metrics,_pass)
    assert summary['흐름누적선택기간'] is None
    assert "기준을 충족하지 못함" in summary['흐름누적선택사유']
    assert "기준을 충족하지 못함" in summary['흐름지연선택사유']
    assert summary['흐름누적검증사유']
    assert summary['흐름지연검증사유']


def test_score_policy_explains_legacy_and_reserved_points():
    row={"섹터":"반도체","종목코드":"000001","기준일":"2025-12-01","기술점수60":42.,
         "개별RS점수5":3.,"수급점수15":10.,"국내섹터배점8":5.,"미국섹터배점12":None,
         "타깃종합점수":60.,"점수커버리지_점":88,"과열감점":0,"점수상세":[]}
    link={"섹터":"반도체","미국흐름배점12":5.5,"미국추세배점5":3.5,"미국확산배점3":2.,
          "미국시차배점2":0.,"미국미반영예약2":0.,"미국흐름기준일":"2025-12-01",
          "미국확정종가시각":"2025-12-01T06:00:00+09:00","미국종가잠정":True,
          "미국흐름상태":"최근 확정 종가 · 다음 미국장 갱신 예정","시차신호상태":"미국 추세 약화"}
    apply_flow_policy([row],[link])
    assert row['미국섹터배점12']==5.5
    assert "예약 2점" in row['미국배점미반영사유']
    assert "추세" in row['미국시차배점2사유']
    assert "다음 한국장 전" in row['미국종가적용상태']
    assert "기존 전략" in row['기존미국배점미반영사유']
    assert row['점수체계버전']=='V8.6.11_FLOW_100_EXPERIMENTAL'


def test_export_bundle_has_reason_columns_and_v8611_names():
    payload=build_zip({'kr_all':[{'종목명':'테스트','시차선행점수':None,'시차신호상태':'관찰 만료'}],
                       'us_links':[{'섹터':'반도체','시차신호상태':'미국 추세 약화','시차선행점수':None}],
                       'data_quality':{},'updated_at':'2026-12-10 19:00 KST'})
    z=ZipFile(BytesIO(payload))
    assert z.testzip() is None
    assert 'lead_lag_all_v8611.csv' in z.namelist()
    assert 'korea_quant_v8611_issues.csv' in z.namelist()
    snap=pd.read_csv(z.open('quant_snapshot.csv'))
    assert '미산정 사유' in snap.columns
    assert '시차선행점수' in snap['미산정 사유'].iloc[0]
    lead=pd.read_csv(z.open('lead_lag_all_v8611.csv'))
    assert '미산정 사유' in lead.columns


def test_display_keeps_existing_diagnostic_reason():
    frame=pd.DataFrame([{"시차신호상태":"관찰 만료","시차선행점수":None,"미산정 사유":"검증 기준 미충족"}])
    shown=display_dataframe(frame)
    assert "검증 기준 미충족" in shown.loc[0,"미산정 사유"]
    assert "관찰창" in shown.loc[0,"미산정 사유"]


def test_etf_missing_reason_is_explicit():
    from etf_engine import COLUMNS, etf_observation
    result=etf_observation("QQQ",pd.DataFrame(columns=COLUMNS),{},"ETF 구성 이력 미제공")
    assert result['ETF가중표본수']==0
    assert "구성 이력" in result['ETF가중분석사유']
