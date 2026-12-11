"""V8.6.10 human-readable explanations for unavailable/withheld values.

This module is presentation/diagnostic only. It never changes score calculations.
"""
from __future__ import annotations

import math
import pandas as pd

# These fields are retained only for backward-compatible comparison/export.
# V8.6.10 live target scoring uses US 12 + domestic sector 8, not legacy 60/40.
LEGACY_FIELDS = {
    "미국연계점수", "미국선행연계점수60", "국내섹터점수40", "섹터연계점수",
    "섹터연계순위", "수급연계점수", "수급연계순위", "수급연계구분",
    "섹터연계점수구분", "미국선행연계점수", "미국연계상태", "국내수급점수",
}


def is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in {"", "none", "nan", "nat", "<na>"}
    try:
        flag = pd.isna(value)
        return bool(flag) if not hasattr(flag, "__len__") else False
    except Exception:
        return False


def _get(row, key, default=None):
    try:
        value = row.get(key, default)
        return default if is_missing(value) else value
    except Exception:
        return default


def lag_missing_reason(row) -> str:
    explicit = _get(row, "시차선행점수사유")
    if explicit:
        return str(explicit)
    status = str(_get(row, "시차신호상태", "")).strip()
    selected = _get(row, "시차유효일")
    if status == "미국 데이터 미확인":
        return "미국 확정 종가 또는 SPY·대표기업의 필수 일봉이 없어 신호를 계산하지 못함"
    if status == "초기 이력 경계":
        return "수집 이력 시작 전에 발생한 신호인지 확인할 수 없어 시차를 임의로 부여하지 않음"
    if status == "미국 중간 데이터 누락":
        return "미국 신호 발생 이후 중간 거래일 가격이 누락되어 연속 추세를 확인할 수 없음"
    if status == "국내 중간 데이터 누락":
        return "신호 발생 이후 국내 중간 거래일의 종가·벤치마크가 누락됨"
    if status == "미국 추세 약화":
        return "미국 추세 약화: 신호 발생 후 3일 절대수익률과 시장 대비 상대강도가 함께 약화되어 기존 신호를 중단함"
    if status == "국내 반영 확인":
        return "국내 섹터에서 이미 후속 강세가 확인되어 선행 기회로 보지 않음"
    if status == "관찰 만료":
        return "미국 신호 발생 후 선택 관찰창(최대 5개 국내 거래일)이 지나 현재 시차 점수를 종료함"
    if status == "국내 확정 일봉 지연":
        return "직전 국내 확정 일봉 또는 국내 시장 기준선이 없어 현재 종목 기준일과 정렬할 수 없음"
    if status == "미검증 관찰":
        if selected is None:
            return "학습 구간에서 1~5일 중 최소 표본·개선폭 기준을 만족하는 시차를 선택하지 못함"
        wf_ok = bool(_get(row, "시차워크포워드통과", False))
        base_ok = bool(_get(row, "시차기본검증통과", False))
        if not base_ok:
            return f"선택 시차 {int(float(selected))}일이 독립 검증 구간의 표본·강세율·초과수익 기준을 통과하지 못함"
        if not wf_ok:
            ok_n = _get(row, "시차워크포워드통과구간", 0)
            valid_n = _get(row, "시차워크포워드유효구간", 0)
            return f"워크포워드 검증이 부족함: 통과 {ok_n}/{valid_n}개 유효 구간(최소 2개 통과 필요)"
        return "국내 섹터 구성종목 커버리지 또는 확정 데이터 조건을 충족하지 못함"
    if status == "유효 시차 경과":
        return "검증된 시차 관찰 기간이 지나 현재 신호를 신규 점수에 반영하지 않음"
    if status == "후속 시차 대기":
        return f"검증된 시차 {int(float(selected))}일에 아직 도달하지 않아 관찰 중"
    if status == "유효 시차 도달":
        return "현재 유효 시차에 도달했으나 국내 확정 일봉 정합성 또는 점수 활성 조건을 다시 확인해야 함"
    if status == "신호 없음":
        return "현재 미국 섹터가 사전에 정의한 강세 신호 조건을 충족하지 않음"
    if selected is None:
        return "학습 구간에서 1~5일 최적 시차를 선정하지 못함(최소 표본·개선·초과수익 기준 확인 필요)"
    return status or "시차 신호 상태 정보가 없어 미산정 사유를 특정할 수 없음"


def missing_reason(field: str, row) -> str:
    status = str(_get(row, "시차신호상태", "")).strip()
    if field in LEGACY_FIELDS:
        return (
            "구형 비교용 필드입니다. V8.6.10 현행 종목 점수에는 사용하지 않습니다. "
            "현재 기준은 미국 산업 12점 + 국내 섹터 8점이며, 구형 60/40·100점 연계표는 참고용으로만 확인하세요."
        )
    if field == "국내섹터배점8":
        if _get(row, "국내섹터수급점수") is None and _get(row, "섹터순환점수") is None:
            return "국내 섹터 수급 표본 또는 가격 순환 지표가 부족해 8점 배점을 계산하지 못함"
        return "국내 섹터 점수의 원천 수급·가격 기준일 또는 최소 표본 조건을 충족하지 못함"
    if field == "수급점수15":
        detail = _get(row, "수급오류요약") or _get(row, "수급상태상세") or _get(row, "수급상태")
        return str(detail) if detail else "외국인·기관 3거래일 수급과 가격 기준일 정합성 또는 최소 표본이 부족함"
    if field == "흐름미반영점수":
        return str(_get(row, "흐름미반영점수사유", "미국·한국 상대강도 페어 또는 과거 회귀 표본이 부족함"))
    if field == "흐름미반영점수상태":
        return "미국·한국 상대강도 회귀 결과가 없거나 점수 상태를 판정할 입력이 부족함"
    if field == "흐름미반영점수사유":
        return "미국·한국 상대강도 격차의 계산·0점 판정 사유가 생성되지 않음"
    if field in {"시차선행점수", "시차잠정점수", "시차유효일", "시차검증개선_pp"}:
        explicit_key = {"시차잠정점수":"시차잠정점수사유", "시차유효일":"시차유효일사유"}.get(field, "시차선행점수사유")
        explicit = _get(row, explicit_key)
        reason = str(explicit) if explicit else lag_missing_reason(row)
        if field == "시차잠정점수" and not explicit:
            return "현재 잠정 시차점수가 활성화되지 않음: " + reason
        if field == "시차검증개선_pp" and _get(row, "시차유효일") is None:
            return "학습 구간에서 비교할 최적 시차가 선정되지 않아 독립 검증 개선폭을 계산하지 못함"
        return reason
    if field == "시차관찰점수":
        explicit = _get(row, "시차관찰점수사유")
        return str(explicit) if explicit else "현재 미국 강세 이벤트가 유효한 미반영 관찰 상태가 아니어서 관찰 강도 점수를 산출하지 않음: " + lag_missing_reason(row)
    if field == "시차국내누적초과_%p":
        return "미국 신호 이후 직전 국내 확정 종가·시장 기준선이 모두 확보된 누적 구간이 아직 없음"
    if field == "시차미국강도":
        return "미국 1·3·5·10일 상대강도 또는 상승 확산 입력이 부족해 강도를 계산하지 못함"
    if field == "흐름누적선택기간":
        return str(_get(row, "흐름누적선택사유", "학습 구간에서 누적 1~5일 후보가 최소 표본·수익률·초과수익 기준을 동시에 충족하지 못함"))
    if field == "흐름지연선택기간":
        return str(_get(row, "흐름지연선택사유", "첫날 미반영 조건을 만족하는 학습 표본이 부족하거나 2~5일 후보가 성과 기준을 충족하지 못함"))
    if field == "흐름미반영점수":
        return str(_get(row, "흐름미반영점수사유", "미국 5일 상대강도와 직전 국내 5일 초과수익의 날짜 정합성 또는 과거 회귀 표본(최소 60개)이 부족함"))
    if field == "흐름격차Z":
        return "미국·한국 상대강도 페어가 부족하거나 과거 잔차 변동성이 0에 가까워 표준화할 수 없음"
    if field == "흐름격차잔차_%p":
        return "미국·한국 상대강도 회귀에 필요한 과거 유효 관측치가 부족함"
    if field in {"흐름누적통과구간", "흐름지연통과구간"}:
        key = "흐름누적검증사유" if field == "흐름누적통과구간" else "흐름지연검증사유"
        return str(_get(row, key, "워크포워드 구간이 구성되지 않았거나 통과 구간이 최소 2개 미만임"))
    if field in {"ETF가중1일_%", "ETF가중5일_%", "ETF미국비중_%", "ETF가격비중커버리지_%", "ETF구성기준일", "ETF가중최근일", "ETF가격20일_%"}:
        return str(_get(row, "ETF가중분석사유", _get(row, "ETF구성상태", "ETF 구성종목·비중의 공개 시점 이력이 없어 비중가중 수익률을 산출하지 못함")))
    if field == "ETF가중표본수":
        return str(_get(row, "ETF가중분석사유", _get(row, "ETF구성상태", "ETF 구성 이력 미제공으로 가중 표본 0개")))
    if field == "기존미국배점12":
        return str(_get(row, "기존미국배점미반영사유", "기존 전략의 검증된 미국→한국 시차 신호가 현재 활성화되지 않아 기존 미국 배점이 미반영됨"))
    if field in {"미국섹터배점12", "미국흐름배점12"}:
        return str(_get(row, "미국배점미반영사유", _get(row, "미국흐름상태", "미국 확정 종가·필수 지표 또는 국내 종목 기준일 정합성이 부족함")))
    if field == "미국확정종가시각":
        return "최근 미국 거래일의 확정 종가 시각을 확인하지 못함(SPY·대표기업 가격 이력과 거래소 달력 확인 필요)"
    if field == "미국추세배점5":
        return "1·3·5·10·20일 SPY 대비 상대강도 중 필수 기간의 확정 수익률이 부족함"
    if field == "미국확산배점3":
        return "미국 대표기업의 1·3·5일 상승 비율 중 하나 이상을 계산할 가격 이력이 부족함"
    if field == "미국시차배점2":
        return lag_missing_reason(row)
    if field == "미국미반영예약2":
        return "독립적인 지연 반응 검증 전까지 배정만 해 둔 예약 점수로, 의도적으로 0점 처리함"
    if field in {"시작행", "종료행", "검증시작일", "검증종료일"}:
        if _get(row, "표본충분") is False or str(_get(row, "표본충분", "")).lower() == "false":
            return "해당 워크포워드 구간에서 최소 신호·비신호 표본을 확보하지 못해 검증 구간을 만들지 않음"
        return "해당 행은 워크포워드 구간이 아니거나 기간 경계가 정의되지 않음"
    if field == "시차":
        return "해당 워크포워드 구간의 학습 데이터에서 최적 시차를 선정하지 못함"
    if field in {"평균수익률_%", "평균초과수익률_%p", "개선_pp", "초과수익개선_pp", "후속강세율_%", "기본강세율_%", "비용차감평균_%"}:
        n = _get(row, "신호표본", 0)
        b = _get(row, "비신호표본", 0)
        if float(n or 0) == 0:
            return "해당 기간·구간에 조건을 만족하는 미국 신호 표본이 없음"
        if float(b or 0) == 0:
            return "비신호 비교 표본이 없어 신호와 기준 성과를 비교할 수 없음"
        return "유효 수익률 쌍이 부족해 해당 통계를 계산하지 못함"
    if field in {"비용가정_%p", "비용차감평균_%"}:
        return "해당 행은 거래비용 적용 대상 연구 구간이 아니거나 유효 평균수익률이 없어 산출하지 않음"
    if field == "기존통합점수":
        return "동일 스캔에서 기존 전략 점수 계산에 필요한 입력이 부족함"
    if field == "통합점수":
        return "신규 전략 점수의 필수 입력 또는 기준일 정합성이 부족함"
    if field in {"연계순위", "연계강도점수", "미국선행점수"}:
        return "해당 연계 방식의 검증·데이터 조건을 충족하지 않아 순위 또는 점수를 산출하지 않음"
    if field.startswith("수급") or field.startswith("외인") or field.startswith("기관"):
        return "가격 기준일과 투자자별 수급 응답일의 정합성 또는 최소 표본이 부족함"
    if field in {"확인거래량배수", "확인봉거래량배수", "거래량확인경과일"}:
        if str(_get(row, "거래량확인", "")).lower() in {"false", "0", "0.0"}:
            return "거래량 확인봉 미발생: " + str(_get(row, "거래량대기이유", "확인봉 조건 미충족"))
        return "확인봉의 가격·거래량 입력 또는 경과일 정보 미확인"
    if field == "최초상단거래량배수":
        return "상단 진입봉 미확인 또는 해당 봉의 상대거래량 이력 부족"
    if field == "돌파경과일":
        return "조회 이력 내 20일선 상향 돌파 시점 미확인 또는 가격 이력 부족"
    if field in {"근접저항", "저항까지손익비"}:
        if _get(row, "저항20일") is not None or _get(row, "저항60일") is not None:
            return "현재가 위의 20/60일 과거 저항이 확인되지 않음"
        return "20/60일 저항 또는 기준 가격 이력 부족"
    if field == "구조저항기준가격상한":
        return str(_get(row, "가격상한사유", "고정 손절·실제 저항 기준 가격 상한 미산정"))
    if field in {"비용차감손익비", "진입위험_ATR"}:
        return str(_get(row, "진입검토사유", "기준가격·손절·목표·ATR·비용 입력 부족"))
    if field == "기간" and _get(row, "유형") in {"요약", "정확시차"}:
        return "해당 행은 누적/지연 기간 연구 대상 아님"
    if field.startswith("손절") or field.startswith("목표") or field.startswith("손익비"):
        return "기준 진입가·ATR·지지/저항 등 위험관리 입력이 부족해 산출하지 않음"
    if field.startswith("미국"):
        return "미국 가격·대표기업 커버리지 또는 거래일 기준이 충족되지 않아 산출하지 않음"
    return "원천 데이터 또는 계산 조건이 충족되지 않아 미산정(상세 진단 확인)"


def display_dataframe(frame: pd.DataFrame, fields=None, reason_col="미산정 사유", max_reasons=5) -> pd.DataFrame:
    """Display-only copy: replace nulls with '미산정' and explain them in a reason column.

    Sort the source frame before calling this function. Numeric values in the source
    frame are not modified, and the returned frame is for UI display only.
    """
    if frame is None:
        return pd.DataFrame()
    out = frame.copy().astype(object)
    selected = [c for c in (fields or list(out.columns)) if c in out.columns and c != reason_col]
    reason_rows = []
    for idx, row in out.iterrows():
        reasons = []
        for col in selected:
            value = row.get(col)
            if is_missing(value):
                reason = missing_reason(col, row)
                reasons.append(f"{col}: {reason}")
                out.at[idx, col] = "구형·현행 미사용" if col in LEGACY_FIELDS else "미산정"
            elif isinstance(value, str) and value.strip().lower() == "none":
                reason = missing_reason(col, row)
                reasons.append(f"{col}: {reason}")
                out.at[idx, col] = "구형·현행 미사용" if col in LEGACY_FIELDS else "미산정"
        reason_rows.append((" | ".join(reasons[:max_reasons])[:240] + " … (상세 CSV)" if len(" | ".join(reasons[:max_reasons]))>240 or len(reasons)>max_reasons else " | ".join(reasons[:max_reasons])) if reasons else "해당 없음")
    if any(value != "해당 없음" for value in reason_rows):
        if reason_col in out.columns:
            existing = out[reason_col].fillna("").astype(str).tolist()
            out[reason_col] = [(merged[:240] + " … (상세 CSV)" if len(merged)>240 else merged)
                               for old, new in zip(existing, reason_rows)
                               for merged in [" | ".join(dict.fromkeys(x for x in (old,new) if x and x != "해당 없음")) or "해당 없음"]]
        else:
            out[reason_col] = reason_rows
    return out


def append_reason_column(frame: pd.DataFrame, fields=None, reason_col="미산정 사유") -> pd.DataFrame:
    """Export-safe copy: keep original numeric/null values and add explanations."""
    if frame is None:
        return pd.DataFrame()
    out = frame.copy()
    selected = [c for c in (fields or list(out.columns)) if c in out.columns and c != reason_col]
    reasons = []
    for _, row in out.iterrows():
        entries = [f"{col}: {missing_reason(col, row)}" for col in selected if is_missing(row.get(col))]
        reasons.append(" | ".join(entries) if entries else "해당 없음")
    out[reason_col] = reasons
    return out
