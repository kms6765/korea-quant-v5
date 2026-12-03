# -*- coding: utf-8 -*-
"""
Korea Quant V8.5.0 Cloud — 12개 대분류 · ETF 구성종목 기반 미국 섹터 분석
"""
import html
from urllib.parse import urlparse

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from v5_cloud_scanner import (run_cloud_scan, KR_UNIVERSE, parse_universe_csv, run_backtest, MACRO_SECTOR_GROUPS, LEGACY_TO_MACRO)

st.set_page_config(
    page_title="Korea Quant V8.5.0",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container { max-width: 1500px; padding-top: 1.0rem; padding-bottom: 2.5rem; padding-left: 1.2rem; padding-right: 1.2rem; }
    @media (max-width: 760px) { .block-container { padding-left: 0.65rem; padding-right: 0.65rem; } }
    .signal-box { padding: 10px 13px; border-radius: 10px; font-weight: 600; font-size: 0.89rem; margin-bottom: 8px; line-height: 1.45; }
    .sig-green { background-color: #e6f4ea; color: #137333; border-left: 5px solid #137333; }
    .sig-red { background-color: #fce8e6; color: #c5221f; border-left: 5px solid #c5221f; }
    .sig-yellow { background-color: #fef7e0; color: #b06000; border-left: 5px solid #f9ab00; }
    .kpi-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-bottom: 8px; }
    .kpi-box {
        background: #ffffff; border: 1px solid #e2e6ea; border-radius: 9px;
        padding: 8px 9px; text-align: left;
    }
    .kpi-label { font-size: 0.72rem; color: #5f6368; font-weight: 600; margin-bottom: 2px; }
    .kpi-val { font-size: 0.92rem; color: #111827; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .kpi-sub { font-size: 0.71rem; color: #4b5563; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .headline-strip {
        background: #f1f5f9; border-left: 4px solid #1a73e8; border-radius: 8px;
        padding: 7px 10px; font-size: 0.81rem; color: #1e293b; margin-bottom: 8px;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .stock-card {
        background: var(--secondary-background-color); border: 1px solid rgba(128,128,128,.22);
        border-radius: 14px; padding: 14px 16px; margin: 8px 0 4px 0;
        box-shadow: 0 1px 2px rgba(0,0,0,0.03);
    }
    @media (max-width: 760px) { .stock-card { padding: 10px; } }
    .card-hot { border-left: 4px solid #d93025; }
    .card-wait { border-left: 4px solid #1a73e8; }
    .card-warn { border-left: 4px solid #f29900; }
    .card-gray { border-left: 4px solid #9aa0a6; }
    .card-top { display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: 0.96rem; gap: 6px; }
    .card-main { font-size: 0.85rem; color: #111827; margin-top: 5px; line-height: 1.45; }
    .card-meta { font-size: 0.78rem; color: #374151; margin-top: 3px; line-height: 1.45; }
    .card-plan {
        margin-top: 8px; padding: 7px 10px; background: rgba(128,128,128,.08);
        border-radius: 7px; font-size: 0.80rem; color: var(--text-color);
    }
    .section-kicker { font-size: .78rem; color: #777; letter-spacing: .02em; }
    div[data-testid="stMetric"] { background: rgba(128,128,128,.07); padding: 9px 11px; border-radius: 10px; }
    .news-card {
        background: #ffffff; border: 1px solid #e5e7eb; border-radius: 9px;
        padding: 9px 11px; margin-bottom: 7px;
    }
    .news-meta { font-size: 0.73rem; color: #6b7280; margin-bottom: 3px; }
    .news-title { font-size: 0.90rem; font-weight: 700; line-height: 1.4; }
    .news-sub { font-size: 0.75rem; color: #4b5563; margin-top: 3px; }
    .badge-hot { background: #d93025; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.72rem; white-space: nowrap; }
    .badge-wait { background: #1a73e8; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.72rem; white-space: nowrap; }
    .badge-warn { background: #f29900; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.72rem; white-space: nowrap; }
    .badge-gray { background: #5f6368; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.72rem; white-space: nowrap; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=600, show_spinner=False)
def get_cached_scan_v850(universe) -> dict:
    return run_cloud_scan(universe)


# Compatibility aliases for older bookmarks/tests; both point to the V8.5 cache.
get_cached_scan_v84 = get_cached_scan_v850
get_cached_scan_v846 = get_cached_scan_v850


@st.cache_data(ttl=3600, show_spinner=False, max_entries=6)
def cached_backtest(items, cost, threshold, gap):
    return run_backtest(items, cost, threshold, gap)


def _flow_text(value):
    return f"{int(value):+,}주" if pd.notna(value) else "미확인"


def _fmt_part(val, max_p):
    return f"{float(val):.1f}/{max_p}" if (val is not None and pd.notna(val)) else f"-/{max_p}"


def _safe_int(value, default=None):
    try:
        return int(float(value)) if value is not None and pd.notna(value) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_float(value, default=None):
    try:
        number = float(value)
        return number if pd.notna(number) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_url(value):
    raw = str(value or '').strip()
    try:
        parsed = urlparse(raw)
        if parsed.scheme in ('http', 'https') and parsed.netloc:
            return html.escape(raw, quote=True)
    except Exception:
        pass
    return '#'


def _esc(value, default='-'):
    if value is None or (not isinstance(value, (list, dict)) and pd.isna(value)):
        value = default
    return html.escape(str(value), quote=True)


def render_score_detail(row: pd.Series) -> None:
    details = row.get("점수상세", [])
    if isinstance(details, list) and details:
        ddf = pd.DataFrame(details)
        show_cols = [col for col in ("항목", "현재 수치", "획득", "배점", "확인배점", "배점 기준") if col in ddf.columns]
        st.dataframe(ddf[show_cols], use_container_width=True, hide_index=True)

        total = row.get("통합점수")
        if total is None or pd.isna(total):
            total = row.get("타깃종합점수")
        total_text = f"{float(total):.1f}/100점" if total is not None and pd.notna(total) else "미산정"
        st.caption(
            f"최종 점수 **{total_text}** · 기술 {_fmt_part(row.get('기술점수75'), 75)} · "
            f"개별수급 {_fmt_part(row.get('수급점수15'), 15)} · 섹터·미국 {_fmt_part(row.get('섹터점수10'), 10)} "
            f"(확인 {row.get('섹터점수확인배점', 0)}/10) · 과열 감점 {_safe_int(row.get('과열감점'), 0)}점"
        )
        st.caption(
            f"점수 확인 범위: {row.get('점수확인범위', row.get('점수기준범위', '미확인'))} · "
            f"뉴스·정책 조정 {_safe_float(row.get('뉴스정책가감점'), 0.0):+.0f}점 · "
            f"가격 기준일 {row.get('기준일', '-')} · 수급 기준일 {row.get('수급기준일', '-')}")

        flow_rows = [
            {"구분": "외국인", "1일": _flow_text(row.get("외인1일")), "3일": _flow_text(row.get("외인3일")),
             "5일": _flow_text(row.get("외인5일")), "3일 강도(%)": row.get("외인강도_%"),
             "획득": _fmt_part(row.get("외인점수"), 15)},
            {"구분": "기관", "1일": _flow_text(row.get("기관1일")), "3일": _flow_text(row.get("기관3일")),
             "5일": _flow_text(row.get("기관5일")), "3일 강도(%)": row.get("기관강도_%"),
             "획득": _fmt_part(row.get("기관점수"), 15)},
        ]
        st.dataframe(pd.DataFrame(flow_rows), hide_index=True, use_container_width=True)
        st.caption(
            f"수급 비교: {row.get('수급상태상세', '미확인')} · "
            f"수급 데이터 기준일 {row.get('수급기준일', '-')} · "
            f"미국 연계: {row.get('미국연계상태', '미확인')}"
        )
    else:
        st.caption("점수 세부 내역이 없습니다. 상단 [지금 다시 스캔]을 눌러주세요.")


def sync_chart_tab_selection() -> None:
    selected = st.session_state.get("chart_stock_selector")
    if selected:
        st.session_state["target_chart_code"] = str(selected)


def render_stock_chart(code: str, row: pd.Series, charts_map: dict, key_prefix: str = "stock_chart") -> None:
    chart_data = charts_map.get(str(code), [])
    if not chart_data:
        st.warning(f"{row.get('종목명', code)} 차트 데이터가 없습니다.")
        return

    cdf = pd.DataFrame(chart_data).copy()
    if not {"date", "close"}.issubset(cdf.columns):
        st.warning("차트 데이터에 날짜 또는 종가가 없습니다.")
        return

    for col in ("open", "high", "low", "close", "volume", "ma20", "bb_up", "bb_lo"):
        if col in cdf.columns:
            cdf[col] = pd.to_numeric(cdf[col], errors="coerce")

    cdf = cdf.dropna(subset=["date", "close"]).sort_values("date")
    if cdf.empty:
        st.warning("표시 가능한 차트 데이터가 없습니다.")
        return

    latest = cdf.iloc[-1]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("기준일", str(latest["date"])[5:])
    k2.metric("종가", f"{int(latest['close']):,}원")
    ma20_value = latest.get("ma20")
    k3.metric("20일선", f"{int(ma20_value):,}원" if pd.notna(ma20_value) else "-")
    pct_b = row.get("볼린저_%B")
    k4.metric("볼린저 %B", f"{float(pct_b):.1f}%" if pd.notna(pct_b) else "-")

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        vertical_spacing=0.035, row_heights=[0.73, 0.27],
    )

    if {"open", "high", "low", "close"}.issubset(cdf.columns):
        fig.add_trace(go.Candlestick(
            x=cdf["date"], open=cdf["open"], high=cdf["high"],
            low=cdf["low"], close=cdf["close"], name="일봉 캔들",
            increasing_line_color="#d94b4b", increasing_fillcolor="#d94b4b",
            decreasing_line_color="#3979c6", decreasing_fillcolor="#3979c6",
        ), row=1, col=1)
    else:
        fig.add_trace(go.Scatter(
            x=cdf["date"], y=cdf["close"], mode="lines", name="종가",
            line=dict(color="#263238", width=2),
        ), row=1, col=1)

    if "ma20" in cdf.columns:
        fig.add_trace(go.Scatter(
            x=cdf["date"], y=cdf["ma20"], mode="lines", name="20일선",
            line=dict(color="#e0a800", width=2.2),
        ), row=1, col=1)
    if "bb_up" in cdf.columns:
        fig.add_trace(go.Scatter(
            x=cdf["date"], y=cdf["bb_up"], mode="lines", name="볼린저 상단",
            line=dict(color="#8b929a", width=1.2, dash="dot"),
        ), row=1, col=1)
    if "bb_lo" in cdf.columns:
        fig.add_trace(go.Scatter(
            x=cdf["date"], y=cdf["bb_lo"], mode="lines", name="볼린저 하단",
            line=dict(color="#8b929a", width=1.2, dash="dot"),
        ), row=1, col=1)

    for field, label, color, dash in (
        ("손절가", "참고 손절", "#c62828", "dash"),
        ("목표가", "목표 1 · 저항/1.5R", "#2e7d32", "dash"),
        ("목표2가", "목표 2 · 2R", "#66a36f", "dot"),
    ):
        value = row.get(field)
        if value is not None and pd.notna(value) and float(value) > 0:
            fig.add_hline(
                y=float(value), line_dash=dash, line_color=color, line_width=1.2,
                annotation_text=f"{label} {int(value):,}", annotation_position="right",
                row=1, col=1,
            )

    if "volume" in cdf.columns:
        if {"open", "close"}.issubset(cdf.columns):
            vol_colors = ["#d94b4b" if c >= o else "#3979c6" for o, c in zip(cdf["open"], cdf["close"])]
        else:
            vol_colors = ["#90a4ae"] * len(cdf)
        fig.add_trace(go.Bar(
            x=cdf["date"], y=cdf["volume"], name="거래량",
            marker_color=vol_colors, showlegend=False,
            hovertemplate="거래량: %{y:,.0f}<extra></extra>",
        ), row=2, col=1)

    fig.update_layout(
        height=500,
        margin=dict(l=6, r=6, t=34, b=6),
        title=dict(text=f"{row.get('종목명', code)} ({code})", x=0.01, xanchor="left", font=dict(size=15)),
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        hovermode="x unified",
        plot_bgcolor="white", paper_bgcolor="white",
        uirevision=f"{key_prefix}_{code}",
    )
    fig.update_xaxes(type="category", nticks=9, showgrid=False, row=1, col=1)
    fig.update_xaxes(type="category", nticks=9, showgrid=False, row=2, col=1)
    fig.update_yaxes(tickformat=",", showgrid=True, gridcolor="#eeeeee", row=1, col=1)
    fig.update_yaxes(tickformat="~s", showgrid=True, gridcolor="#f2f2f2", row=2, col=1)
    st.plotly_chart(fig, use_container_width=True, key=f"{key_prefix}_{code}")


st.markdown("### 📡 Korea Quant V8.5.0 Cloud")
st.caption("단일 100점 체계 · 확인된 데이터만 반영 · 부분 데이터는 확인 범위와 함께 표시")

universe = tuple(KR_UNIVERSE)
with st.sidebar:
    st.header("관심종목 확장")
    st.caption(f"기본 {len(KR_UNIVERSE)}종목 + 추가 최대 45종목 CSV 업로드")
    st.download_button("추가 종목 CSV 양식", data="섹터,종목코드,시장,종목명\n".encode("utf-8-sig"), file_name="universe_template.csv", mime="text/csv")
    extra = st.file_uploader("관심종목 CSV (UTF-8)", type=["csv"])
    if extra is not None:
        try:
            universe = parse_universe_csv(extra.getvalue())
            st.success(f"총 {len(universe)}종목 적용")
        except Exception as exc:
            st.error(f"추가 목록 미적용: {exc}")

if st.session_state.get("custom_universe") is not None:
    universe = st.session_state["custom_universe"]

col_btn, col_info = st.columns([1.15, 1.85])
with col_btn:
    if st.button("🔄 지금 다시 스캔", use_container_width=True, type="primary"):
        get_cached_scan_v850.clear()
        st.rerun()

with st.spinner(f"{len(universe)}종목 단일 100점 정밀 채점·수급·메인뉴스 스캔 중..."):
    data = get_cached_scan_v850(universe)

with col_info:
    st.caption(f"업데이트: {data.get('updated_at', '-')}\n\n☁️ V8.5.0 · 12개 대분류 · ETF 구성종목 기반 미국 섹터 분석 · 단일 100점 만점")

sig = data.get("index_signal", "")
sig_cls = "sig-green" if "🟢" in sig else ("sig-red" if "🔴" in sig else "sig-yellow")
corr = data.get("correlation", {})
st.markdown(
    f'<div class="signal-box {sig_cls}">{_esc(sig)}<br>'
    f'<span style="font-size:0.79rem;font-weight:500;">🔗 20일 NQ=F vs KOSPI 참고 상관: {_esc(corr.get("상관계수_20일", "-"))} ({_esc(corr.get("동조화판정", ""))})</span></div>',
    unsafe_allow_html=True,
)

us_session = data.get("us_market_status", {})
if us_session:
    st.caption(
        f"🇺🇸 미국 시장 현재 상태: {us_session.get('상태', '미확인')} · "
        f"미국 현지 시각 {us_session.get('미국현재시각', '-')} · "
        f"최근 확정 종가 {us_session.get('최신미국확정종가', '-')}. "
        "위 상관계수는 과거 동조화 참고값이며, 현재 신규 세션 점수 반영 여부와 별개입니다."
    )

df_rank = pd.DataFrame(data.get("sector_ranking", []))
df_all = pd.DataFrame(data.get("kr_all", []))
if not df_all.empty and "패턴점수" in df_all.columns:
    df_kr = df_all[df_all["패턴점수"].notna()].copy()
    failed = df_all[df_all["패턴점수"].isna()]
else:
    df_kr = pd.DataFrame(columns=["섹터", "최종우선순위"])
    failed = pd.DataFrame()

df_us = pd.DataFrame(data.get("us_quotes", []))
df_kr_main = pd.DataFrame(data.get("kr_main_news", []))
df_kr_policy = pd.DataFrame(data.get("kr_policy_news", []))
df_us_news = pd.DataFrame(data.get("us_news", []))
charts_map = data.get("charts_30d", {})
sc_df = pd.DataFrame(data.get("supply_sectors", []))

top_cnt = int(df_kr["최종우선순위"].str.contains("최우선", na=False).sum()) if not df_kr.empty else 0
fire_cnt = int(df_kr["최종우선순위"].str.contains("발사 대기", na=False).sum()) if not df_kr.empty else 0
walk_cnt = int(df_kr["최종우선순위"].str.contains("밴드 워킹", na=False).sum()) if not df_kr.empty else 0

top_sec_name, top_sec_sub, top_sec_label = "-", "확인 가능한 섹터 데이터 없음", "섹터 순환"
if not sc_df.empty and "국내섹터수급점수" in sc_df.columns:
    valid_sc = sc_df[sc_df["국내섹터수급점수"].notna()].sort_values("국내섹터수급점수", ascending=False)
    if not valid_sc.empty:
        r0 = valid_sc.iloc[0]
        top_sec_name = str(r0["섹터"])
        top_sec_sub = f"국내 수급 {r0['국내섹터수급점수']:.1f}/35 · {r0.get('순환단계','-')}"
        top_sec_label = "국내 수급 1위"
if top_sec_name == "-" and not df_rank.empty:
    valid_rotation = df_rank[df_rank.get("가격순환점수", df_rank.get("순환점수")).notna()].sort_values("가격순환점수" if "가격순환점수" in df_rank.columns else "순환점수", ascending=False)
    if not valid_rotation.empty:
        top_sec_name = str(valid_rotation.iloc[0]["섹터"])
        top_sec_sub = f"가격 순환 지표 · {valid_rotation.iloc[0].get('순환단계','-')}"
        top_sec_label = "가격 순환 1위"

main_news_cnt = len(df_kr_main)
top_headline = df_kr_main.iloc[0]["제목"] if not df_kr_main.empty else "수집된 메인 기사 없음"
top_headline_src = df_kr_main.iloc[0].get("언론사", "네이버증권") if not df_kr_main.empty else "-"

st.markdown(
    f"""
    <div class="kpi-grid">
        <div class="kpi-box">
            <div class="kpi-label">🎯 타깃 후보</div>
            <div class="kpi-val">최우선 {top_cnt} · 발사 {fire_cnt}</div>
            <div class="kpi-sub">밴드워킹 {walk_cnt}종목</div>
        </div>
        <div class="kpi-box">
            <div class="kpi-label">🔥 {_esc(top_sec_label)}</div>
            <div class="kpi-val">{_esc(top_sec_name)}</div>
            <div class="kpi-sub">{_esc(top_sec_sub)}</div>
        </div>
        <div class="kpi-box">
            <div class="kpi-label">📰 증시 메인뉴스</div>
            <div class="kpi-val">{main_news_cnt}건 수집</div>
            <div class="kpi-sub">{_esc(top_headline_src)} 외 주요지</div>
        </div>
    </div>
    <div class="headline-strip">📰 <b>오늘의 메인:</b> {_esc(top_headline)}</div>
    """,
    unsafe_allow_html=True,
)

if data.get("market_risk"):
    st.warning("🚨 시장 위험 경보: 신규 진입 후보를 위험 확인 대기로 분류했습니다.")
elif not data.get("market_known"):
    st.warning("⚠️ 주요 시장 지표 미확인: 최우선 타깃 승격을 보류합니다.")

coverage = data.get("coverage", {})
with st.expander(f"ℹ️ 분석 상태 ({coverage.get('valid',len(df_kr))}/{coverage.get('total',len(df_all))}종목 · 수급 {coverage.get('investor',0)}종목)"):
    st.caption("단일 100점 체계: 기술 75 + 개별수급 15 + 국내 섹터 순환 6 + 검증된 신규 미국 세션 4. 확인된 항목의 배점 합계를 분모로 100점 환산하며, 과열 감점은 별도 반영합니다. 미확인 항목은 0점으로 채우지 않습니다.")
    if not failed.empty:
        st.dataframe(failed[["섹터", "종목명", "데이터상태"]], hide_index=True, use_container_width=True)

dq_summary = data.get("data_quality", {})
dq_state = dq_summary.get("전체판정", "미확인")
dq_counts = dq_summary.get("요약", {})
dq_message = (
    f"🩺 통합 데이터 진단: {dq_state} · 통과 {dq_counts.get('PASS', 0)} · "
    f"주의 {dq_counts.get('WARN', 0)} · 오류 {dq_counts.get('FAIL', 0)}"
)
if dq_state == "FAIL":
    st.error(dq_message + " · 검증·설정 탭에서 오류 상세를 확인하세요.")
elif dq_state == "WARN":
    st.warning(dq_message + " · 검증·설정 탭에서 누락·지연 데이터를 확인하세요.")
elif dq_state == "PASS":
    st.success(dq_message + " · 검증·설정 탭에서 전체 결과를 확인할 수 있습니다.")

if df_kr.empty:
    st.warning("분석 가능한 확정 일봉이 없습니다. [지금 다시 스캔]을 눌러주세요.")

tab_target, tab_chart, tab_news, tab_supply, tab_lab = st.tabs(
    ["🔥 타깃", "📈 차트", "📰 메인뉴스", "💰 수급·미장", "🧪 검증·설정"]
)

with tab_target:
    c1, c2 = st.columns(2)
    with c1:
        macro_options = list(MACRO_SECTOR_GROUPS.keys())
        if "대분류" in df_kr.columns and (df_kr["대분류"] == "기타").any():
            macro_options.append("기타")
        sectors = ["전체"] + macro_options
        sel_sec = st.selectbox("대분류 필터", sectors)
    with c2:
        status_opts = ["전체 (우선순위순)", "👑 최우선 & 🔥 발사대기", "📈 밴드 워킹", "📌 눌림목 감시(과열)", "👀 관심 관찰", "⚠️ 확인 대기"]
        sel_stat = st.selectbox("상태 필터", status_opts)

    view = df_kr.copy()
    if sel_sec != "전체":
        view = view[view["대분류"].fillna(view["섹터"].map(LEGACY_TO_MACRO)) == sel_sec]
    if sel_stat == "👑 최우선 & 🔥 발사대기":
        view = view[view["최종우선순위"].str.contains("최우선|발사 대기", na=False)]
    elif sel_stat == "📈 밴드 워킹":
        view = view[view["최종우선순위"].str.contains("밴드 워킹", na=False)]
    elif sel_stat == "📌 눌림목 감시(과열)":
        view = view[view["최종우선순위"].str.contains("눌림목", na=False)]
    elif sel_stat == "👀 관심 관찰":
        view = view[view["최종우선순위"].str.contains("관심 관찰", na=False)]
    elif sel_stat == "⚠️ 확인 대기":
        view = view[view["최종우선순위"].str.contains("확인 대기", na=False)]

    st.caption(f"조회 결과: {len(view)}종목 (단일 100점 만점 기준)")
    selected_target_code = str(st.session_state.get("target_chart_code", ""))

    for _, r in view.iterrows():
        code_str = str(r.get("종목코드", ""))
        name = str(r.get("종목명", code_str))
        sector = str(r.get("섹터", "-"))
        macro_sector = str(r.get("대분류", LEGACY_TO_MACRO.get(sector, sector)))
        priority = str(r.get("최종우선순위", ""))
        if "최우선" in priority:
            badge_html = f'<span class="badge-hot">{_esc(priority)}</span>'
            card_cls = "card-hot"
        elif "발사 대기" in priority or "밴드 워킹" in priority:
            badge_html = f'<span class="badge-wait">{_esc(priority)}</span>'
            card_cls = "card-wait"
        elif "눌림목" in priority or "보상 여력 부족" in priority or "손절폭 과다" in priority:
            badge_html = f'<span class="badge-warn">{_esc(priority)}</span>'
            card_cls = "card-warn"
        else:
            badge_html = f'<span class="badge-gray">{_esc(priority)}</span>'
            card_cls = "card-gray"

        price = _safe_int(r.get("현재가"))
        d1 = _safe_float(r.get("1일등락_%"), 0.0)
        d5 = _safe_float(r.get("5일등락_%"), 0.0)
        d1_color = "#d93025" if d1 > 0 else ("#1a73e8" if d1 < 0 else "#111827")
        turnover = _safe_int(r.get("거래대금_억"), 0)
        ma20_gap = _safe_float(r.get("20일선이격_%"))
        total_score = _safe_float(r.get("통합점수"))
        if total_score is None:
            total_score = _safe_float(r.get("타깃종합점수"))
        total_text = f"{total_score:.1f}/100점" if total_score is not None else "미산정"
        penalty = _safe_int(r.get("과열감점"), 0)
        breakdown = (
            f"기술 {_fmt_part(r.get('기술점수75'), 75)} · 개별수급 {_fmt_part(r.get('수급점수15'), 15)} · "
            f"섹터·미국 {_fmt_part(r.get('섹터점수10'), 10)} (확인 {r.get('섹터점수확인배점', 0)}/10) · 과열 {penalty}"
        )
        pct_b = _safe_float(r.get("볼린저_%B"))
        vol_ratio = _safe_float(r.get("거래량배수"))
        stop_price = _safe_int(r.get("손절가"))
        target1 = _safe_int(r.get("목표가"))
        target2 = _safe_int(r.get("목표2가"))
        rr1 = _safe_float(r.get("손익비"))
        coverage_text = str(r.get("점수기준범위", "확인 범위 미확인"))
        price_text = f"{price:,}원" if price is not None else "가격 미확인"
        ma_text = f"{ma20_gap:+.2f}%" if ma20_gap is not None else "-"
        pct_text = f"{pct_b:.1f}%" if pct_b is not None else "-"
        vol_text = f"{vol_ratio:.2f}배" if vol_ratio is not None else "-"
        stop_text = f"{stop_price:,}원" if stop_price is not None else "미산정"
        target_text = f"{target1:,}원" if target1 is not None else "미산정"
        target2_text = f"{target2:,}원" if target2 is not None else "미산정"
        rr_text = f"1 : {rr1:.2f}" if rr1 is not None else "미산정"

        st.markdown(
            f"""
            <div class="stock-card {card_cls}">
                <div class="card-top">
                    <span>[{_esc(macro_sector)} · {_esc(sector)}] {_esc(name)} <span style="font-size:0.75rem;color:#6b7280;">{_esc(code_str)}</span></span>
                    {badge_html}
                </div>
                <div class="card-main">
                    <b>{price_text}</b> (<span style="color:{d1_color};font-weight:700;">{d1:+.2f}%</span> · 5일 {d5:+.1f}%) &nbsp;|&nbsp;
                    <b>총점 {total_text}</b>
                </div>
                <div class="card-meta">
                    배점: {breakdown}<br>
                    점수 범위: {_esc(coverage_text)}<br>
                    20일선 <b>{_esc(r.get('20일선위'))}</b>({ma_text}) · 60일선 정배열 <b>{_esc(r.get('60일선정배열'))}</b> ·
                    %B <b>{pct_text}</b> · 거래량 <b>{vol_text}</b> · 거래대금 {turnover:,}억<br>
                    수급: <b>{_esc(r.get('수급상태상세', '수급 미확인'))}</b> · 미국: <b>{_esc(r.get('미국연계상태', '미확인'))}</b>
                </div>
                <div class="card-plan">
                    🛡️ 위험관리 참고: 손절 {stop_text} · 목표 1 {target_text} · 목표 2 {target2_text} · 손익비 {rr_text}
                    <span style="color:#64748b;">(상세 기준은 아래 펼치기)</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        b1, b2 = st.columns([1.0, 2.0])
        with b1:
            is_open = selected_target_code == code_str
            btn_label = "🔼 차트 닫기" if is_open else "📈 차트 보기"
            if st.button(btn_label, key=f"target_chart_btn_{code_str}", use_container_width=True):
                if is_open:
                    st.session_state.pop("target_chart_code", None)
                else:
                    st.session_state["target_chart_code"] = code_str
                    st.session_state["chart_stock_selector"] = code_str
                st.rerun()
        with b2:
            with st.expander("🛡️ 손절·목표가 및 위험 시나리오"):
                p1, p2, p3, p4 = st.columns(4)
                p1.metric("참고 손절", stop_text, f"{_safe_float(r.get('손절_%')):.2f}%" if _safe_float(r.get('손절_%')) is not None else None)
                p2.metric("목표 1 · 저항/1.5R", target_text, f"+{_safe_float(r.get('목표_%')):.2f}%" if _safe_float(r.get('목표_%')) is not None else None)
                p3.metric("목표 2 · 2R", target2_text, f"+{_safe_float(r.get('목표2_%')):.2f}%" if _safe_float(r.get('목표2_%')) is not None else None)
                p4.metric("목표 1 손익비", rr_text, str(r.get("리스크상태", "-")))
                entry_price = _safe_int(r.get('기준진입가'))
                atr_value = _safe_float(r.get('ATR14'))
                st.caption(f"기준 진입가격: 최근 확정 종가 {f'{entry_price:,}원' if entry_price is not None else '미산정'} · ATR14 {atr_value if atr_value is not None else '-'}")
                st.write(f"**손절 기준:** {r.get('손절기준', '-')} · 기준 지지선 {_safe_int(r.get('기준지지선'), 0):,}원" if _safe_int(r.get('기준지지선')) is not None else f"**손절 기준:** {r.get('손절기준', '-')}")
                resistance_parts = []
                for field, label in (("저항20일", "20일 고점"), ("저항60일", "60일 고점"), ("근접저항", "가까운 저항")):
                    value = _safe_int(r.get(field))
                    if value is not None:
                        resistance_parts.append(f"{label} {value:,}원")
                st.caption("참고 저항: " + (" · ".join(resistance_parts) if resistance_parts else "과거 저항 미확인"))
                st.info(str(r.get("리스크설명", "손절·목표 시나리오 미산정")))
                if "거래량 확인 대기" in priority:
                    st.warning(str(r.get("거래량대기이유", "확인봉 조건 미충족")))
                st.caption("손절·목표는 최근 확정 종가 기준의 규칙 기반 참고 시나리오이며, 실제 체결가·갭·슬리피지·비용에 따라 결과가 달라집니다.")

        with st.expander(f"🔍 {name} 점수·수급 세부 내역"):
            render_score_detail(r)

        if selected_target_code == code_str:
            with st.container(border=True):
                render_stock_chart(code_str, r, charts_map, key_prefix="target_chart")

with tab_chart:
    if not df_kr.empty:
        stock_codes = df_kr["종목코드"].astype(str).tolist()
        code_to_label = {
            str(r["종목코드"]): f"[{r['섹터']}] {r['종목명']} ({r['종목코드']}) - {r['패턴점수']}점"
            for _, r in df_kr.iterrows()
        }
        preferred_code = str(st.session_state.get("target_chart_code", stock_codes[0]))
        if preferred_code not in stock_codes:
            preferred_code = stock_codes[0]
        default_index = stock_codes.index(preferred_code)
        selected_code = st.selectbox(
            "종목 선택 (타깃 탭 선택과 자동 연동)",
            stock_codes,
            index=default_index,
            format_func=lambda code: code_to_label.get(str(code), str(code)),
            key="chart_stock_selector",
            on_change=sync_chart_tab_selection,
        )
        row = df_kr[df_kr["종목코드"].astype(str) == str(selected_code)].iloc[0]
        code = str(row["종목코드"])

        m1, m2, m3 = st.columns(3)
        m1.metric("현재가", f"{int(row['현재가']):,}원", f"{row['1일등락_%']:+.2f}%")
        score_value = _safe_float(row.get("통합점수"))
        m2.metric("최종 총점", f"{score_value:.1f} / 100점" if score_value is not None else "미산정", f"확인 {row.get('점수커버리지_점', 0)}/100점")
        m3.metric("손익비", f"1 : {row.get('손익비', '-')}", f"목표 1 {row.get('목표_%', 0):+.1f}%")

        stop_value = _safe_int(row.get('손절가'))
        stop_pct_value = _safe_float(row.get('손절_%'))
        target1_value = _safe_int(row.get('목표가'))
        target1_pct_value = _safe_float(row.get('목표_%'))
        target2_value = _safe_int(row.get('목표2가'))
        target2_pct_value = _safe_float(row.get('목표2_%'))
        risk_line = (
            f"**{stop_value:,}원 ({stop_pct_value:+.1f}%)**" if stop_value is not None and stop_pct_value is not None else "미산정"
        )
        target1_line = (
            f"**{target1_value:,}원 (+{target1_pct_value:.1f}%)**" if target1_value is not None and target1_pct_value is not None else "미산정"
        )
        target2_line = (
            f"**{target2_value:,}원 (+{target2_pct_value:.1f}%)**" if target2_value is not None and target2_pct_value is not None else "미산정"
        )
        st.info(
            f"**{row.get('수급상태상세', '-')}** | 🛡️ 손절: {risk_line} | "
            f"🎯 목표 1: {target1_line} | 목표 2: {target2_line}"
        )
        render_stock_chart(code, row, charts_map, key_prefix="chart_tab")
        st.markdown(f"##### 📋 {row['종목명']} 100점 세부 내역")
        render_score_detail(row)

with tab_news:
    news_mode = st.radio(
        "뉴스 채널 선택",
        ["📌 국내 증시 메인", "🏛️ 정부·정책 핵심", "🇺🇸 미국 증시·섹터"],
        horizontal=True,
        label_visibility="collapsed",
    )

    if news_mode == "📌 국내 증시 메인":
        st.caption("네이버증권 주요뉴스 + 메이저 경제지 증시 메인 헤드라인 (중복·공시·광고 제거)")
        if not df_kr_main.empty:
            mc1, mc2 = st.columns([1.4, 1.0])
            with mc1:
                m_secs = ["전체"] + df_kr_main["섹터"].dropna().unique().tolist()
                sel_msec = st.selectbox("관련 섹터", m_secs, key="main_news_sec")
            with mc2:
                only_lead = st.toggle("🔥 시황·주도주만", value=False, key="main_news_hot")

            mview = df_kr_main.copy()
            if sel_msec != "전체":
                mview = mview[mview["섹터"] == sel_msec]
            if only_lead:
                mview = mview[mview["중요도"].str.contains("메인시황|주도섹터", na=False)]

            for _, r in mview.iterrows():
                st.markdown(
                    f"""
                    <div class="news-card">
                        <div class="news-meta"><b>[{_esc(r.get('중요도'))}]</b> {_esc(r.get('섹터'))} · {_esc(r.get('언론사'))} · {_esc(r.get('발행시각'))}</div>
                        <div class="news-title"><a href="{_safe_url(r.get('링크'))}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;color:#111827;">{_esc(r.get('제목'))}</a></div>
                        <div class="news-sub">핵심어: {_esc(r.get('키워드', '-'))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.info("수집된 국내 증시 메인 뉴스가 없습니다. [지금 다시 스캔]을 눌러주세요.")

    elif news_mode == "🏛️ 정부·정책 핵심":
        st.caption("정부 부처·한국은행·금융위 정책 실행 뉴스 (메이저 경제언론 우선 선별)")
        if not df_kr_policy.empty:
            pc1, pc2 = st.columns([1.4, 1.0])
            with pc1:
                themes = ["전체"] + df_kr_policy["테마"].dropna().unique().tolist()
                sel_theme = st.selectbox("정책 분야", themes, key="policy_news_sec")
            with pc2:
                only_core = st.toggle("🏛️ 핵심정책만", value=False, key="policy_news_core")

            pview = df_kr_policy.copy()
            if sel_theme != "전체":
                pview = pview[pview["테마"] == sel_theme]
            if only_core:
                pview = pview[pview["중요도"] == "🏛️ 핵심정책"]

            for _, r in pview.iterrows():
                st.markdown(
                    f"""
                    <div class="news-card">
                        <div class="news-meta"><b>[{_esc(r.get('테마'))} · {_esc(r.get('중요도'))}]</b> {_esc(r.get('언론사', '-'))} · {_esc(r.get('발행시각'))}</div>
                        <div class="news-title"><a href="{_safe_url(r.get('링크'))}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;color:#111827;">{_esc(r.get('제목'))}</a></div>
                        <div class="news-sub">핵심어: {_esc(r.get('키워드', '-'))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.info("수집된 정책 뉴스가 없습니다. [지금 다시 스캔]을 눌러주세요.")

    else:
        st.caption("CNBC · Reuters · Bloomberg 등 메이저 외신 메인 및 섹터 속보 (한글 자동 번역)")
        if not df_us_news.empty:
            nc1, nc2 = st.columns([1.4, 1.0])
            with nc1:
                n_secs = ["전체"] + df_us_news["섹터"].dropna().unique().tolist()
                sel_nsec = st.selectbox("미국 뉴스 분야", n_secs, key="us_news_sec")
            with nc2:
                only_hot = st.toggle("📌 메인·HOT만", value=False, key="us_news_hot")

            nview = df_us_news.copy()
            if sel_nsec != "전체":
                nview = nview[nview["섹터"] == sel_nsec]
            if only_hot:
                nview = nview[nview["긴급도"].str.contains("메인|HOT", na=False)]

            for _, r in nview.iterrows():
                ko_title = r.get("한글제목") or r.get("헤드라인", "")
                st.markdown(
                    f"""
                    <div class="news-card">
                        <div class="news-meta"><b>[{_esc(r.get('섹터'))} · {_esc(r.get('긴급도'))}]</b> {_esc(r.get('언론사', '-'))} · {_esc(r.get('발행시각'))}</div>
                        <div class="news-title"><a href="{_safe_url(r.get('링크'))}" target="_blank" rel="noopener noreferrer" style="text-decoration:none;color:#111827;">{_esc(ko_title)}</a></div>
                        <div class="news-sub">원문: {_esc(r.get('헤드라인', ''))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.info("수집된 미국 뉴스가 없습니다.")

with tab_supply:
    sup_mode = st.radio(
        "수급·미장 보기",
        ["🏆 섹터 수급·순환매", "📊 종목별 수급·거래량", "🇺🇸 미국 섹터 선행", "🌙 야간선물·VIX·미장"],
        horizontal=True,
        label_visibility="collapsed",
    )
    ss = pd.DataFrame(data.get("supply_stocks", []))
    sc = pd.DataFrame(data.get("supply_sectors", []))

    if sup_mode == "🏆 섹터 수급·순환매":
        if not sc.empty:
            m1, m2, m3 = st.columns(3)
            m1.metric("수급 비교 가능", f"{int(ss['수급비교가능'].sum())}/{len(ss)}" if not ss.empty else "-")
            m2.metric("국내 세부 섹터 수급 확인", f"{sc['국내섹터수급점수'].notna().sum()}/{len(sc)}")
            fresh_count = int(sc.get('미국신규세션점수반영', pd.Series(False, index=sc.index)).fillna(False).sum())
            m3.metric("미국 신규 세션 점수 반영", f"{fresh_count}/{len(sc)}")

            sc_display = sc.copy()
            sc_display["대분류"] = sc_display["섹터"].map(LEGACY_TO_MACRO).fillna("기타")
            numeric_fields = [
                "섹터연계점수", "국내섹터수급점수", "섹터외인강도_%",
                "섹터기관강도_%", "거래대금점유율변화배수", "순환점수",
                "미국바스켓최근수익률_%", "미국바스켓상대강도_%p",
            ]
            for field in numeric_fields:
                if field not in sc_display.columns:
                    sc_display[field] = float("nan")
                sc_display[field] = pd.to_numeric(sc_display[field], errors="coerce")
            sc_display["미국연계검증_수치"] = sc_display["미국연계검증"].fillna(False).astype(int) if "미국연계검증" in sc_display.columns else 0
            sc_display["미국신규세션_수치"] = sc_display["미국신규세션점수반영"].fillna(False).astype(int) if "미국신규세션점수반영" in sc_display.columns else 0

            macro_sc = (
                sc_display.groupby("대분류", as_index=False)
                .agg(
                    세부섹터수=("섹터", "nunique"),
                    섹터연계점수=("섹터연계점수", "mean"),
                    국내섹터수급점수=("국내섹터수급점수", "mean"),
                    섹터외인강도_pct=("섹터외인강도_%", "mean"),
                    섹터기관강도_pct=("섹터기관강도_%", "mean"),
                    거래대금점유율변화배수=("거래대금점유율변화배수", "mean"),
                    순환점수=("순환점수", "mean"),
                    미국ETF수익률_pct=("미국바스켓최근수익률_%", "median"),
                    미국상대강도_pct=("미국바스켓상대강도_%p", "median"),
                    미국검증통과세부수=("미국연계검증_수치", "sum"),
                    미국신규세션반영세부수=("미국신규세션_수치", "sum"),
                )
            )
            sector_order = st.selectbox(
                "대분류 정렬",
                ["국내+미국 연계", "국내 수급", "외인 수급", "기관 수급", "거래대금 비중", "기존 순환매"],
                key="supply_sector_sort",
            )
            sortcols = {
                "국내+미국 연계": "섹터연계점수",
                "국내 수급": "국내섹터수급점수",
                "외인 수급": "섹터외인강도_pct",
                "기관 수급": "섹터기관강도_pct",
                "거래대금 비중": "거래대금점유율변화배수",
                "기존 순환매": "순환점수",
            }
            macro_view = macro_sc.sort_values(sortcols[sector_order], ascending=False, na_position="last")
            macro_cols = [
                "대분류", "세부섹터수", "섹터연계점수", "국내섹터수급점수",
                "섹터외인강도_pct", "섹터기관강도_pct", "거래대금점유율변화배수", "순환점수",
                "미국ETF수익률_pct", "미국상대강도_pct",
                "미국검증통과세부수", "미국신규세션반영세부수",
            ]
            st.dataframe(
                macro_view[[c for c in macro_cols if c in macro_view.columns]],
                hide_index=True, use_container_width=True,
            )
            st.caption(
                "대분류 수급·연계 수치는 하위 세부 섹터의 요약값입니다. "
                "실제 종목 타깃 점수와 미국 선행 검증은 기존 세부 섹터 단위로 유지합니다."
            )

            with st.expander("🔍 대분류별 세부 섹터 및 점수 내역"):
                chosen_macro = st.selectbox(
                    "대분류 선택", macro_view["대분류"].tolist(), key="supply_macro_detail"
                )
                child_view = sc_display[sc_display["대분류"] == chosen_macro].sort_values(
                    sortcols[sector_order], ascending=False, na_position="last"
                )
                child_cols = [
                    "섹터", "섹터연계점수", "국내섹터수급점수",
                    "섹터외인강도_%", "섹터기관강도_%",
                    "미국바스켓최근수익률_%", "미국바스켓상대강도_%p",
                    "미국연계검증", "미국검증강세개선_pp",
                    "미국신규세션점수반영", "순환점수", "순환단계", "수급확인",
                ]
                st.dataframe(
                    child_view[[c for c in child_cols if c in child_view.columns]],
                    hide_index=True, use_container_width=True,
                )
                chosen_child = st.selectbox(
                    "세부 섹터 선택", child_view["섹터"].tolist(), key="supply_sector_detail"
                )
                rr = child_view.loc[child_view["섹터"] == chosen_child].iloc[0]
                st.dataframe(pd.DataFrame([
                    {"항목": k, "획득": rr.get(f), "배점": mx}
                    for k, f, mx in [
                        ("외인 강도", "섹터외인점수", 10),
                        ("기관 강도", "섹터기관점수", 10),
                        ("거래대금 점유율 변화", "섹터거래대금점수", 10),
                        ("순매수 종목 확산", "섹터매수확산점수", 5),
                        ("미국 관련 가격 강도", "미국연계점수", 25),
                    ]
                ]), hide_index=True, use_container_width=True)
                st.caption(
                    f"미국 기준시각: {rr.get('미국기준시각') or '-'} / {rr.get('미국연계상태')} "
                    f"· 최근 한국 후속 반응: {rr.get('최근한국후속반응') or '-'}"
                )
                st.caption(
                    f"미국 강세 후 한국 후속 강세율: {rr.get('미국검증후속강세율_%')}% "
                    f"· 비신호 후속 강세율: {rr.get('미국검증비신호후속강세율_%')}% "
                    f"· 개선폭: {rr.get('미국검증강세개선_pp')}%p"
                )
        if not df_rank.empty:
            with st.expander("📈 관심 섹터 순환매 100점 표 (세부 섹터)"):
                rank_view = df_rank.copy()
                rank_view["대분류"] = rank_view["섹터"].map(LEGACY_TO_MACRO).fillna("기타")
                st.dataframe(
                    rank_view[["순위", "대분류", "섹터", "순환단계", "순환점수", "RS3_%p", "점유율변화배수", "상승비율_%"]],
                    hide_index=True, use_container_width=True,
                )

    elif sup_mode == "📊 종목별 수급·거래량":
        if not ss.empty:
            x, y = st.columns(2)
            with x:
                sf = st.selectbox("수급 대분류", ["전체"] + list(MACRO_SECTOR_GROUPS.keys()), key="supply_stock_sector")
            with y:
                mode = st.selectbox("정렬 기준", ["수급연계 100점", "국내 수급 75점", "외인 3일 강도", "기관 3일 강도", "당일 거래량 배수", "3일 거래량 배수", "거래대금"], key="supply_stock_sort")
            fields = {"수급연계 100점": "수급연계점수", "국내 수급 75점": "국내수급점수", "외인 3일 강도": "외인강도_%", "기관 3일 강도": "기관강도_%", "당일 거래량 배수": "당일거래량배수", "3일 거래량 배수": "거래량배수", "거래대금": "거래대금_억"}
            view_supply = ss.copy()
            view_supply["대분류"] = view_supply["섹터"].map(LEGACY_TO_MACRO).fillna("기타")
            if sf != "전체":
                view_supply = view_supply[view_supply["대분류"] == sf].copy()
            if mode == "수급연계 100점":
                view_supply = view_supply.assign(_group=view_supply["수급연계구분"].map({"시차 기준 충족": 0, "잠정": 1, "미산정": 2})).sort_values(["_group", "수급연계점수"], ascending=[True, False], na_position="last").drop(columns="_group")
            else:
                view_supply = view_supply.sort_values(fields[mode], ascending=False, na_position="last")

            st.dataframe(
                view_supply[["종목명", "대분류", "섹터", "수급연계순위", "수급연계점수", "외인3일", "기관3일", "외인강도_%", "기관강도_%", "당일거래량배수", "수급상태상세"]],
                hide_index=True, use_container_width=True,
            )
            with st.expander("⚠️ 수급 미확인·기준일 진단"):
                diag_cols = ["섹터", "종목명", "가격기준일", "수급기준일", "수급응답최신일", "수급지연거래일", "수급출처", "수급상태"]
                st.dataframe(ss.loc[~ss["수급비교가능"], [c for c in diag_cols if c in ss.columns]], hide_index=True, use_container_width=True)

    elif sup_mode == "🇺🇸 미국 섹터 선행":
        macro = pd.DataFrame(data.get("us_macro_sector_leaders", []))
        leaders = pd.DataFrame(data.get("us_sector_leaders", []))
        holdings_map = data.get("etf_holdings", {}) or {}
        st.markdown("##### 🇺🇸 미국 ETF 선행 · 12개 대분류")
        st.caption(
            "화면은 12개 대분류로 단순화하고, 내부 계산은 기존 19개 세부 섹터를 유지합니다. "
            "ETF 구성종목은 최신 보유내역과 비중을 가져와 현재 상승 확산을 확인합니다. "
            "과거 선행성 검증은 최신 구성종목을 과거에 소급하지 않고 ETF 자체 과거 수익률로 계산합니다."
        )
        holdings_ok = sum(1 for item in holdings_map.values() if item.get("상태") == "OK")
        holdings_score_ok = sum(1 for item in holdings_map.values() if item.get("점수사용가능"))
        validated_children = int(leaders["한국시차검증"].fillna(False).sum()) if not leaders.empty else 0
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("대분류", f"{len(macro)}/12")
        c2.metric("ETF 구성정보", f"{holdings_ok}/{len(holdings_map)}")
        c3.metric("구성정보 점수 사용", f"{holdings_score_ok}/{len(holdings_map)}")
        c4.metric("한국 후속 검증 통과", f"{validated_children}/{len(leaders)}")

        if macro.empty:
            st.warning("미국 대분류 요약을 만들지 못했습니다. ETF 가격·구성종목 수집 상태를 확인하세요.")
        else:
            order = st.selectbox(
                "대분류 정렬",
                ["미국 대분류 참고점수", "ETF 1일", "ETF 3일", "ETF 5일", "한국 후속 검증"],
                key="us_macro_sector_sort",
            )
            sort_map = {
                "미국 대분류 참고점수": "미국선행점수_참고",
                "ETF 1일": "미국ETF1일_중앙값_%",
                "ETF 3일": "미국ETF3일_중앙값_%",
                "ETF 5일": "미국ETF5일_중앙값_%",
                "한국 후속 검증": "한국시차검증통과세부수",
            }
            view = macro.sort_values(sort_map[order], ascending=False, na_position="last")
            macro_cols = [
                "대분류", "세부섹터수", "데이터확인세부수",
                "미국선행점수_참고", "미국ETF1일_중앙값_%",
                "미국ETF3일_중앙값_%", "미국ETF5일_중앙값_%",
                "한국시차검증통과세부수",
            ]
            st.dataframe(
                view[[c for c in macro_cols if c in view.columns]],
                hide_index=True, use_container_width=True,
            )
            st.caption(
                "대분류 참고점수는 하위 섹터 점수의 단순 평균이며, 개별 종목 타깃 점수에 직접 사용하지 않습니다. "
                "실제 미국 연계 점수는 기존 19개 세부 섹터별 검증 결과를 따릅니다."
            )

            for macro_row in data.get("us_macro_sector_leaders", []):
                selected_macro = macro_row.get("대분류", "")
                child_rows = macro_row.get("하위섹터상세", []) or []
                child_df = pd.DataFrame(child_rows)
                summary_score = macro_row.get("미국선행점수_참고")
                summary_text = f" · 참고점수 {summary_score:.1f}" if summary_score is not None else ""
                with st.expander(f"📂 {selected_macro} · 세부 {len(child_rows)}개{summary_text}"):
                    st.markdown(f"**{selected_macro} · 세부 ETF 및 국내 후속 검증**")
                    child_cols = [
                        "섹터", "미국대표ETF", "미국ETF1일_%", "미국ETF3일_%", "미국ETF5일_%",
                        "미국선행점수", "미국선행상태", "한국시차검증",
                        "한국시차검증표본", "미국검증강세개선_pp",
                        "ETF구성기준일", "ETF구성자료출처", "ETF구성자료경과일",
                    ]
                    if not child_df.empty:
                        st.dataframe(
                            child_df[[c for c in child_cols if c in child_df.columns]],
                            hide_index=True, use_container_width=True,
                        )
                        selected_child = st.selectbox(
                            "세부 섹터 선택",
                            child_df["섹터"].tolist(),
                            key=f"us_macro_child_detail_{selected_macro}",
                        )
                        child = child_df[child_df["섹터"] == selected_child].iloc[0].to_dict()
                        h1, h2, h3, h4 = st.columns(4)
                        h1.metric("미국 ETF 1일", f"{child.get('미국ETF1일_%'):+.2f}%" if pd.notna(child.get("미국ETF1일_%")) else "-")
                        h2.metric("미국 ETF 3일", f"{child.get('미국ETF3일_%'):+.2f}%" if pd.notna(child.get("미국ETF3일_%")) else "-")
                        h3.metric("미국 ETF 5일", f"{child.get('미국ETF5일_%'):+.2f}%" if pd.notna(child.get("미국ETF5일_%")) else "-")
                        h4.metric("현재 선행점수", f"{child.get('미국선행점수'):.1f}/100" if pd.notna(child.get("미국선행점수")) else "미산정")

                        st.caption(
                            f"ETF 구성 기준일: {child.get('ETF구성기준일') or '미확인'} · "
                            f"자료 유형: {child.get('ETF구성자료출처') or '미확인'} · "
                            f"기준일 경과: {child.get('ETF구성자료경과일') if child.get('ETF구성자료경과일') is not None else '-'}일 · "
                            f"한국 등 해외 상장 보유 비중: {child.get('ETF한국등해외보유비중_%') if child.get('ETF한국등해외보유비중_%') is not None else '-'}%"
                        )
                        holdings_detail = pd.DataFrame(child.get("ETF구성종목상세", []) or [])
                        st.markdown("**ETF 실제 보유종목 상위 15개 · 비중 및 가격 데이터**")
                        if not holdings_detail.empty:
                            st.dataframe(holdings_detail, hide_index=True, use_container_width=True)
                        else:
                            st.info("ETF 구성종목 자료가 아직 확보되지 않았습니다.")

                        st.caption(
                            f"한국 후속 검증: {child.get('한국시차검증상태') or '미확인'} · "
                            f"검증 표본: {child.get('한국시차검증표본') or 0} · "
                            f"검증 개선폭: {child.get('미국검증강세개선_pp') if child.get('미국검증강세개선_pp') is not None else '-'}%p"
                        )
                        if child.get("미국선행점수산정사유"):
                            st.caption(f"점수 산정 상태: {child.get('미국선행점수산정사유')}")
                        source_url = holdings_map.get(selected_child, {}).get("출처URL")
                        if source_url:
                            st.markdown(f"[{selected_child} ETF 구성종목 원본 출처](<{source_url}>) · [TickerInside 데이터 안내](https://tickerinside.com/api/) · CC BY 4.0")
                        source_citation = holdings_map.get(selected_child, {}).get("출처인용")
                        if source_citation:
                            st.caption(source_citation)
                    else:
                        st.info("선택한 대분류의 세부 섹터 자료가 없습니다.")

        st.info(
            "현재 ETF 구성종목은 미국 상장 종목/ADR의 최신 가격과 상승 확산을 확인하는 데 사용합니다. "
            "한국 등 해외 거래소 상장 종목은 미국 선행 가격 계산에서 제외하고 별도 표시합니다. "
            "과거 검증은 당시 ETF 가격을 사용하므로 현재 보유종목을 과거에 소급하는 편향을 피합니다. "
            "미국 ETF 강세는 한국 관련 종목의 상승을 보장하지 않으며, 국내 수급·거래대금·정책 신호와 함께 판단해야 합니다."
        )


    else:
        if not df_us.empty:
            st.markdown("##### 🌙 야간선물 · EWY · 공포지수(VIX) · 반도체(SOX)")
            macro = df_us[df_us["섹터"] == "매크로"]
            cols = st.columns(2)
            for i, (_, r) in enumerate(macro.iterrows()):
                val, chg = r["현재가"], r["등락률_%"]
                delta_color = "inverse" if r["티커"] in ("^VIX", "KRW=X", "^TNX") else "normal"
                cols[i % 2].metric(
                    label=f"{r['명칭']} ({r['티커']})",
                    value=f"{val:,.2f}" if pd.notna(val) else "-",
                    delta=f"{chg:+.2f}%" if pd.notna(chg) else None,
                    delta_color=delta_color,
                )
            st.divider()
            st.markdown("##### 📊 12개 대분류 미국 ETF 강도")
            macro_df = pd.DataFrame(data.get("us_macro_sector_leaders", []))
            if not macro_df.empty:
                macro_cols = [
                    "대분류", "세부섹터수", "미국선행점수_참고",
                    "미국ETF1일_중앙값_%", "미국ETF3일_중앙값_%",
                    "미국ETF5일_중앙값_%", "한국시차검증통과세부수",
                ]
                st.dataframe(
                    macro_df[[c for c in macro_cols if c in macro_df.columns]],
                    use_container_width=True, hide_index=True,
                )

with tab_lab:
    lab_mode = st.radio(
        "도구 선택",
        ["🩺 통합 데이터 진단", "🔗 시차·이벤트 분석", "💾 CSV 저장·종목확장", "🧪 단기 백테스트 (후순위)"],
        horizontal=True,
        label_visibility="collapsed",
    )

    if lab_mode == "🩺 통합 데이터 진단":
        dq = data.get("data_quality", {})
        status = dq.get("전체판정", "미확인")
        summary = dq.get("요약", {})
        st.markdown("##### 🩺 전체 데이터 통합 진단")
        st.caption(
            f"스캔 {data.get('updated_at', '-')} · 진단 {dq.get('생성시각', '-')} · "
            "검증 화면은 현재 스캔 결과를 읽기만 하며 점수·순위·타깃 계산을 변경하지 않습니다."
        )
        if status == "PASS":
            st.success("전체 진단: 정상 — 검사한 데이터·점수·위험관리 항목에서 구조적 오류가 발견되지 않았습니다.")
        elif status == "FAIL":
            st.error("전체 진단: 오류 발견 — 점수 또는 데이터 구조의 정합성 오류를 우선 수정해야 합니다.")
        elif status == "WARN":
            st.warning("전체 진단: 일부 확인 필요 — 외부 데이터 지연·결측 또는 시차 검증 미통과 항목이 있습니다.")
        else:
            st.info("통합 진단 결과가 없습니다. 다시 스캔해 주세요.")

        q1, q2, q3, q4 = st.columns(4)
        q1.metric("전체 검사", sum(summary.values()) if summary else 0)
        q2.metric("통과", summary.get("PASS", 0))
        q3.metric("주의", summary.get("WARN", 0))
        q4.metric("오류", summary.get("FAIL", 0))

        st.markdown("##### 영역별 진단")
        categories = pd.DataFrame(dq.get("영역별요약", []))
        if not categories.empty:
            st.dataframe(categories, hide_index=True, use_container_width=True)
        else:
            st.info("영역별 진단 자료가 없습니다.")

        st.markdown("##### 수정이 필요한 항목")
        issues = pd.DataFrame(dq.get("문제목록", []))
        if issues.empty:
            st.success("현재 검사 기준에서 경고·오류 항목이 없습니다.")
        else:
            issue_filter = st.selectbox(
                "문제 유형", ["전체", "FAIL만", "WARN만"], key="v84_issue_filter"
            )
            issue_view = issues.copy()
            if issue_filter == "FAIL만":
                issue_view = issue_view[issue_view["판정"] == "FAIL"]
            elif issue_filter == "WARN만":
                issue_view = issue_view[issue_view["판정"] == "WARN"]
            st.dataframe(issue_view, hide_index=True, use_container_width=True)

        with st.expander("전체 검사 항목 보기"):
            checks = pd.DataFrame(dq.get("검사결과", []))
            if not checks.empty:
                st.dataframe(checks, hide_index=True, use_container_width=True)
            else:
                st.info("검사 결과가 없습니다.")

        if not issues.empty:
            st.download_button(
                "진단 문제 목록 CSV",
                issues.to_csv(index=False).encode("utf-8-sig"),
                "korea_quant_v84_issues.csv",
                "text/csv",
                use_container_width=True,
            )
        if not categories.empty:
            st.download_button(
                "영역별 진단 CSV",
                categories.to_csv(index=False).encode("utf-8-sig"),
                "korea_quant_v84_data_health.csv",
                "text/csv",
                use_container_width=True,
            )
        st.info(
            "주의: PASS는 현재 스캔에서 정의된 구조·정합성 검사를 통과했다는 뜻입니다. "
            "미국→한국 선행성이 통과하지 않은 섹터는 오류로 취급하지 않고 WARN/미검증으로 남기며, "
            "실시간 외부 API의 장기 안정성이나 투자 성과를 보증하지 않습니다."
        )

    elif lab_mode == "🧪 단기 백테스트 (후순위)":
        st.caption("신호일 확정 종가 평가 → 다음 거래일 시가 진입 → 1·3·5·10거래일 청산. 과거 투자자 수급·뉴스 스냅샷은 저장되어 있지 않으므로 기술 가격·거래량 점수만 검증합니다.")
        options = {r[1]: r for r in universe}
        with st.form("backtest_v82"):
            codes = st.multiselect("검증 종목 (최대 10개)", list(options), format_func=lambda k: f"{options[k][3]} ({k})", default=list(options)[:2], max_selections=10)
            threshold = st.slider("기술 패턴 환산 최소 점수 (100점 만점)", 0, 100, 70)
            cost = st.number_input("왕복 비용 가정 (%)", min_value=0.0, max_value=5.0, value=0.3, step=0.05)
            gap = st.number_input("다음날 최대 허용 갭 상승 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5)
            submit = st.form_submit_button("백테스트 실행", use_container_width=True)
        if submit and codes:
            with st.spinner("과거 일봉 수집 및 단기 신호 검증 중..."):
                st.session_state["bt_v82"] = cached_backtest(tuple(options[c] for c in codes), float(cost), int(threshold), float(gap))
                st.session_state["bt_params_v82"] = f"{', '.join(codes)} / 최소 {threshold}점 / 비용 {cost}% / 갭 {gap}%"
        bt = st.session_state.get("bt_v82")
        if bt is not None:
            st.caption(st.session_state.get("bt_params_v82", ""))
            st.dataframe(pd.DataFrame(bt["summary"]), hide_index=True, use_container_width=True)
            st.dataframe(pd.DataFrame(bt["coverage"]), hide_index=True, use_container_width=True)
            if bt["trades"]:
                trades = pd.DataFrame(bt["trades"])
                st.dataframe(trades, hide_index=True, use_container_width=True)
                st.download_button("백테스트 거래 CSV", trades.to_csv(index=False).encode("utf-8-sig"), "backtest_trades.csv", "text/csv")

    elif lab_mode == "🔗 시차·이벤트 분석":
        st.markdown("##### 🇺🇸 → 🇰🇷 미국 섹터 강세와 한국 다음 거래일 후속 반응")
        st.caption(
            "핵심 검증은 개별 미국 종목과 한국 섹터의 상관관계가 아니라, "
            "미국 동일 산업 대표기업 바스켓의 강세일에 다음 한국 거래일의 같은 섹터가 강세였는지입니다. "
            "미국 강세: 바스켓 +0.5% 이상·SPY 대비 +0.3%p 이상·상승 비율 60% 이상. "
            "한국 후속 강세: 섹터 수익률 양수·상승 종목 비율 50% 이상·추적 국내 유니버스 평균 대비 +0.2%p 이상. "
            "예측 개선폭은 미국 강세일과 비신호일을 비교하며, 3·5일 결과는 보조 진단입니다."
        )
        links = data.get("us_links", [])
        if links:
            summary_cols = [
                "섹터", "미국연계검증", "미국선행검증사유", "미국바스켓표본",
                "미국강세신호표본", "미국검증강세신호표본",
                "미국검증후속강세율_%", "미국검증기본강세율_%",
                "미국검증비신호후속강세율_%", "미국검증강세개선_pp",
                "미국검증평균한국수익률개선_pp", "미국검증평균한국초과수익개선_pp",
                "미국연계관찰등급", "미국검증신호일평균한국수익률_%",
                "최근매칭한국유니버스대비_%p", "국내유니버스벤치마크사용종목수",
                "미국바스켓최근수익률_%", "미국바스켓상대강도_%p",
                "미국바스켓상승비율_%", "국내섹터최신성지연거래일",
                "국내섹터최신성확인", "최근한국후속반응",
                "미국신규세션점수반영", "미국연계상태"
            ]
            links_df = pd.DataFrame(links)
            st.dataframe(links_df[[c for c in summary_cols if c in links_df.columns]], hide_index=True, use_container_width=True)
            with st.expander("섹터별 미국 강세 → 한국 후속 반응 상세", expanded=True):
                for link_row in links:
                    st.markdown(f"**{_esc(link_row.get('섹터', '-'))}**")
                    detail_summary = link_row.get("섹터선행검증상세", {}) or {}
                    st.json(detail_summary)
                    st.caption(
                        f"미국 바스켓: {link_row.get('미국바스켓사용티커수', 0)}/"
                        f"{link_row.get('미국바스켓필요티커수', 0)}개 티커 · "
                        f"국내 섹터 구성: {link_row.get('국내섹터사용종목수', 0)}/"
                        f"{link_row.get('국내섹터구성종목수', 0)}개 종목"
                    )
                    details = pd.DataFrame(link_row.get("연계상세", []))
                    if not details.empty:
                        st.caption("개별 미국 티커 상관은 보조 진단이며, 섹터 연계 통과의 직접 기준은 아닙니다.")
                        detail_cols = ["미국티커", "표본", "학습상관", "검증상관", "개별티커참고검증", "검증실패사유"]
                        visible_cols = [col for col in detail_cols if col in details.columns]
                        st.dataframe(details[visible_cols], hide_index=True, use_container_width=True)
        st.divider()
        st.markdown("##### 📰 뉴스·정책 이벤트 방향 후보")
        events = pd.DataFrame(data.get("events", []))
        if events.empty:
            st.info("시각 조건을 통과한 방향성 이벤트가 없습니다.")
        else:
            st.dataframe(events[["구분", "제목", "관련섹터", "방향", "가감점", "경과시간", "근거키워드", "링크"]], hide_index=True, use_container_width=True)
        with st.expander("뉴스·정책 공급원별 수집 진단"):
            news_diag = pd.DataFrame(data.get("news_diagnostics", []))
            if news_diag.empty:
                st.info("뉴스 공급원 진단 데이터가 없습니다.")
            else:
                st.dataframe(news_diag, hide_index=True, use_container_width=True)

    else:
        st.markdown("##### 📂 관심종목 CSV 확장")
        st.caption(f"CSV 업로드는 왼쪽 사이드바의 '관심종목 확장'에서 한 번만 관리합니다. 기본 {len(KR_UNIVERSE)}종목 외에 최대 45종목을 추가할 수 있습니다.")
        st.download_button("추가 종목 CSV 양식 받기", data="섹터,종목코드,시장,종목명\n".encode("utf-8-sig"), file_name="universe_template.csv", mime="text/csv")
        st.caption(f"현재 분석 대상: {len(universe)}종목")
        st.divider()
        st.markdown("##### 💾 스캔 결과 CSV 백업")
        if not df_all.empty:
            export = df_all.drop(columns=["점수상세"], errors="ignore").copy()
            export.insert(0, "스캔시각", data.get("updated_at"))
            st.download_button("종목 통합 스냅샷 CSV", export.to_csv(index=False).encode("utf-8-sig"), "quant_snapshot.csv", "text/csv")
