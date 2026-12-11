import os
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pandas as pd

from flow_research import classify_gap_score, gap_history
from missing_reasons import display_dataframe, missing_reason
from score_policy import apply_flow_policy
from export_bundle import build_zip


def test_gap_score_zero_reasons_are_distinct():
    score, state, reason = classify_gap_score(-0.2, 0.8, 1.2)
    assert score == 0.0
    assert "미국 산업 상대강도 비양수" in state
    assert "상대강도" in reason

    score, state, reason = classify_gap_score(0.8, -0.1, 1.2)
    assert score == 0.0
    assert "양의 선행관계 미확인" in state
    assert "회귀계수" in reason

    score, state, reason = classify_gap_score(0.8, 0.7, -0.2)
    assert score == 0.0
    assert "국내 미반영 격차 없음" in state
    assert "Z=" in reason


def test_gap_score_positive_is_research_only():
    score, state, reason = classify_gap_score(0.8, 0.7, 1.0)
    assert score == 50.0
    assert "투자배점 미반영" in state
    assert "독립 예측력 검증 전" in reason


def test_gap_history_missing_inputs_has_explicit_reason():
    out = gap_history(pd.Series([np.nan] * 8), pd.Series([0.1] * 8), pd.Series([0.0] * 8))
    assert len(out) == 8
    assert all(x["흐름미반영점수"] is None for x in out)
    assert all("미국 5일" in x["흐름미반영점수사유"] for x in out)


def test_legacy_fields_are_not_mislabeled_as_current_missing():
    frame = pd.DataFrame([{
        "미국선행연계점수60": None,
        "섹터연계점수": None,
        "미국섹터배점12": None,
        "미국배점미반영사유": "미국 확정 종가 입력 부족",
    }])
    shown = display_dataframe(frame)
    assert shown.loc[0, "미국선행연계점수60"] == "구형·현행 미사용"
    assert shown.loc[0, "섹터연계점수"] == "구형·현행 미사용"
    assert shown.loc[0, "미국섹터배점12"] == "미산정"
    assert "구형 비교용" in missing_reason("미국선행연계점수60", {})


def test_current_domestic_sector_score_reason_is_written():
    row = {
        "섹터": "반도체",
        "기준일": "2025-12-01",
        "기술점수60": 40.0,
        "개별RS점수5": 3.0,
        "수급점수15": 10.0,
        "국내섹터배점8": None,
        "국내섹터수급점수": None,
        "섹터순환점수": None,
        "미국섹터배점12": None,
        "타깃종합점수": 60.0,
        "점수커버리지_점": 88,
        "과열감점": 0,
        "점수상세": [],
    }
    link = {
        "섹터": "반도체",
        "미국흐름배점12": 5.0,
        "미국추세배점5": 3.0,
        "미국확산배점3": 2.0,
        "미국시차배점2": 0.0,
        "미국미반영예약2": 0.0,
        "미국확정종가시각": "2025-12-01T06:00:00+09:00",
        "미국흐름기준일": "2025-12-01",
        "미국종가잠정": True,
        "미국흐름상태": "최근 확정 종가",
        "시차신호상태": "미국 추세 약화",
    }
    apply_flow_policy([row], [link])
    assert row["국내섹터배점8"] is None
    assert "국내 섹터 수급 표본" in row["국내섹터배점8사유"]
    assert row["미국섹터배점12"] == 5.0
    assert "예약 2점" in row["미국배점미반영사유"]


def test_v8610_export_names_and_manifest():
    payload = build_zip({
        "kr_all": [{
            "종목명": "테스트",
            "미국선행연계점수60": None,
            "미국섹터배점12": 4.0,
            "흐름미반영점수": 0.0,
            "흐름미반영점수상태": "0점 · 미국 산업 상대강도 비양수",
            "흐름미반영점수사유": "미국 상대강도 0 이하",
        }],
        "us_links": [{
            "섹터": "반도체",
            "흐름미반영점수": 0.0,
            "흐름미반영점수상태": "0점 · 미국 산업 상대강도 비양수",
            "흐름미반영점수사유": "미국 상대강도 0 이하",
        }],
        "data_quality": {},
        "updated_at": "2026-12-10 21:00 KST",
    })
    z = ZipFile(BytesIO(payload))
    assert z.testzip() is None
    assert "lead_lag_all_v8610.csv" in z.namelist()
    assert "korea_quant_v8610_issues.csv" in z.namelist()
    snap = pd.read_csv(z.open("quant_snapshot.csv"))
    assert "미산정 사유" in snap.columns
    assert "구형 비교용" in snap.loc[0, "미산정 사유"]
    manifest = z.read("manifest.txt").decode("utf-8")
    assert "US sector 12 + domestic sector 8" in manifest
    assert "Gap score 0 is a measured zero" in manifest


def test_app_no_longer_uses_legacy_100_point_as_primary_sector_view():
    app_path = os.path.join(os.path.dirname(__file__), "app.py")
    source = open(app_path, encoding="utf-8").read()
    assert "현행 종목 점수 미사용 · 비교용" in source
    assert "현재 타깃 점수는 개별 수급 15점" in source
    assert '"미국 산업 배점", "국내 섹터 배점", "현재 섹터 기여점수"' in source
