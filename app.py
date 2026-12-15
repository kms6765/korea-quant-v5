# -*- coding: utf-8 -*-
"""
Korea Quant V10.0.0 Cloud — 미국 섹터 선행·한국 후속 강세 매칭
"""
import html
import hmac
from archive_view import NAVIGATION, latest as latest_archive, load_page, archive_zip, fields_for, entry_for
from research_audit import manifest_inventory, field_coverage, snapshot_metrics, verify_archive_objects
from research_archive import Remote
from time import perf_counter
from urllib.parse import urlparse

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from release_contract import RELEASE, REVIEW_NAME, ReleaseError, verify_disk, verify_modules, validate_scan
st.set_page_config(page_title="Korea Quant",page_icon="📡",layout="wide",initial_sidebar_state="expanded")
try:
    verify_disk()
except ReleaseError as exc:
    st.error(str(exc)); st.stop()
import v5_cloud_scanner as _scanner
import export_bundle as _exporter
import ledger_store as _ledger
import operations_audit as _ops
import research_audit as _research_audit
try:
    verify_modules(_scanner,_exporter,_ledger,_ops,_research_audit)
except ReleaseError as exc:
    st.error(str(exc)); st.stop()
from v5_cloud_scanner import run_cloud_scan, fetch_all_news_bundle, KR_UNIVERSE, parse_universe_csv, run_backtest, calculate_position_size, summarize_backtest
from delay_engine import compare_technical_trades
from score_policy import compare_flow_trades, FIELDS as POLICY_FIELDS
from export_bundle import build_verified_review, lead_rows
from missing_reasons import display_dataframe
from entry_review import sector_overview, review_entry, truth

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
        background: var(--secondary-background-color); border: 1px solid rgba(128,128,128,.24); border-radius: 9px;
        padding: 8px 9px; text-align: left;
    }
    .kpi-label { font-size: 0.72rem; color: var(--text-color); opacity: 0.72; font-weight: 600; margin-bottom: 2px; }
    .kpi-val { font-size: 0.92rem; color: var(--text-color); font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .kpi-sub { font-size: 0.71rem; color: var(--text-color); opacity: 0.78; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .headline-strip {
        background: var(--secondary-background-color); border-left: 4px solid #1a73e8; border-radius: 8px;
        padding: 7px 10px; font-size: 0.81rem; color: var(--text-color); margin-bottom: 8px;
        white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .stock-card {
        background: var(--secondary-background-color); border: 1px solid rgba(128,128,128,.24);
        border-radius: 14px; padding: 14px 16px; margin: 8px 0 4px 0;
        box-shadow: 0 1px 2px rgba(0,0,0,0.03); color: var(--text-color);
    }
    @media (max-width: 760px) { .stock-card { padding: 10px; } }
    .card-hot { border-left: 4px solid #d93025; }
    .card-wait { border-left: 4px solid #1a73e8; }
    .card-warn { border-left: 4px solid #f29900; }
    .card-gray { border-left: 4px solid #9aa0a6; }
    .card-top { display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: 0.96rem; gap: 6px; color: var(--text-color); }
    .card-main { font-size: 0.85rem; color: var(--text-color); margin-top: 5px; line-height: 1.45; }
    .card-meta { font-size: 0.78rem; color: var(--text-color); opacity: 0.86; margin-top: 3px; line-height: 1.45; }
    .card-plan {
        margin-top: 8px; padding: 7px 10px; background: rgba(128,128,128,.10);
        border-radius: 7px; font-size: 0.80rem; color: var(--text-color);
    }
    .section-kicker { font-size: .78rem; color: var(--text-color); opacity: 0.7; letter-spacing: .02em; }
    div[data-testid="stMetric"] { background: rgba(128,128,128,.08); padding: 9px 11px; border-radius: 10px; }
    .news-card {
        background: var(--secondary-background-color); border: 1px solid rgba(128,128,128,.24); border-radius: 9px;
        padding: 9px 11px; margin-bottom: 7px; color: var(--text-color);
    }
    .news-meta { font-size: 0.73rem; color: var(--text-color); opacity: 0.72; margin-bottom: 3px; }
    .news-title { font-size: 0.90rem; font-weight: 700; line-height: 1.4; }
    .news-title a { text-decoration: none; color: var(--text-color) !important; }
    .news-sub { font-size: 0.75rem; color: var(--text-color); opacity: 0.78; margin-top: 3px; }
    .badge-hot { background: #d93025; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.72rem; white-space: nowrap; }
    .badge-wait { background: #1a73e8; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.72rem; white-space: nowrap; }
    .badge-warn { background: #f29900; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.72rem; white-space: nowrap; }
    .badge-gray { background: #5f6368; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.72rem; white-space: nowrap; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=900, show_spinner=False)
def get_cached_news_v1000() -> dict:
    return fetch_all_news_bundle()


@st.cache_data(ttl=600, show_spinner=False)
def get_cached_scan_v1000(universe, news_bundle: dict, release_id: str) -> dict:
    return run_cloud_scan(universe, news_bundle=news_bundle)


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
    st.caption(f"진입 검토: {row.get('진입검토상태','미확인')} · {row.get('진입검토사유','미확인')}")
    st.caption(f"고정 100점: {_esc(row.get('통합점수'))} · 확인 범위 환산: {_esc(row.get('확인범위환산통합점수'))} · 커버리지 {_esc(row.get('점수커버리지_점'))}/100")
    st.caption("위험·미산정 상세")
    st.caption(f"실제 저항 기준 순손익비: {_esc(row.get('실제저항순손익비'))} · 순1.5R 필요가격(산술): {_esc(row.get('순1.5R필요가격'))} · {row.get('구조손익비상태','미확인')}")
    st.write(f"비용차감 손익비: {_esc(row.get('비용차감손익비'), '미산정')} · 참고 가격 상한: {_esc(row.get('구조저항기준가격상한'), '미산정')}")
    st.caption(str(row.get('가격상한사유','미확인')))
    st.dataframe(display_dataframe(pd.DataFrame([row.to_dict()]).reindex(columns=['돌파경과일','확인거래량배수','확인봉거래량배수','거래량확인경과일','근접저항','저항까지손익비','거래량대기이유','거래량확인','데이터상태','리스크상태','기준진입가','저항20일','저항60일'])),hide_index=True,use_container_width=True)
    details = row.get("점수상세", [])
    if isinstance(details, list) and details:
        ddf = pd.DataFrame(details)
        show_cols = [col for col in ("항목", "현재 수치", "획득", "배점", "확인배점", "배점 기준", "미반영 사유") if col in ddf.columns]
        st.dataframe(display_dataframe(ddf[show_cols]), use_container_width=True, hide_index=True)

        total = row.get("통합점수")
        if total is None or pd.isna(total):
            total = row.get("타깃종합점수")
        total_text = f"{float(total):.1f}/100점" if total is not None and pd.notna(total) else "미산정"
        st.caption(
            f"최종 점수 **{total_text}** · 기술·자금 {_fmt_part(row.get('기술점수60'), 60)} · "
            f"개별RS {_fmt_part(row.get('개별RS점수5'), 5)} · "
            f"개별수급 {_fmt_part(row.get('수급점수15'), 15)} · 미국·국내섹터연계 {_fmt_part(row.get('섹터점수20'), 20)} "
            f"(확인 {row.get('섹터점수확인배점', 0)}/20) · 과열 감점 {_safe_int(row.get('과열감점'), 0)}점"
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
        st.dataframe(display_dataframe(pd.DataFrame(flow_rows)), hide_index=True, use_container_width=True)
        st.caption(
            f"수급 비교: {row.get('수급상태상세', '미확인')} · "
            f"수급 데이터 기준일 {row.get('수급기준일', '-')} · "
            f"미국→한국 연계: {int(row['연계순위'])}위 ({float(row['연계강도점수']):.0f}/100점 · {row.get('연계등급', '-')}) · {row.get('미국연계상태', '미확인')}" if pd.notna(row.get("연계순위")) and pd.notna(row.get("연계강도점수")) else f"미국 연계: {row.get('미국연계상태', '미확인')}"
        )
    else:
        st.caption("점수 세부 내역이 없습니다. 상단 [지금 다시 스캔]을 눌러주세요.")


def sync_chart_tab_selection() -> None:
    selected = st.session_state.get("chart_stock_selector")
    if selected:
        st.session_state["target_chart_code"] = str(selected)


def render_stock_chart(code: str, row: pd.Series, charts_map: dict, key_prefix: str = "stock_chart", delay_map=None) -> None:
    chart_data = charts_map.get(str(code), [])
    if not chart_data:
        st.warning(f"{row.get('종목명', code)} 차트 데이터가 없습니다.")
        return

    cdf = pd.DataFrame(chart_data).copy()
    if not {"date", "close"}.issubset(cdf.columns):
        st.warning("차트 데이터에 날짜 또는 종가가 없습니다.")
        return

    for col in ("open", "high", "low", "close", "volume", "ma20", "bb_up", "bb_lo", "avwap"):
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

    show_avwap = False
    if "avwap" in cdf.columns and cdf["avwap"].notna().any():
        av_lbl = row.get("AVWAP기준일") or "기준봉"
        av_p = _safe_int(row.get("AVWAP현재가"))
        av_g = _safe_float(row.get("AVWAP이격_%"))
        av_hint = f" ({av_lbl} · {av_p:,}원 / 이격 {av_g:+.1f}%)" if av_p is not None and av_g is not None else f" ({av_lbl})"
        show_avwap = st.checkbox(f"📌 AVWAP 표시{av_hint}", value=False, key=f"{key_prefix}_avwap_{code}")

    delay = (delay_map or {}).get(str(row.get("섹터", "")), {})
    st.caption("미국→한국 섹터 선행 · 국내 거래일 기준 / 장중에는 개장 전 확정값")
    d1, d2, d3 = st.columns(3)
    ds = _safe_float(delay.get("시차선행점수"))
    def chart_part(value, maximum):
        v=_safe_float(value)
        return f"{v:.1f}/{maximum}" if v is not None else "미산정"
    d1.metric("미국 실제 배점 (후보)", chart_part(row.get("미국섹터배점12"),12))
    lag, age = delay.get("시차유효일"), delay.get("시차경과일")
    d2.metric("선택 시차 / 경과", f"{lag if lag is not None else '미선정'}일 / {age if age is not None else '미산정'}일")
    d3.metric("상태", delay.get("시차신호상태") or "미확인")
    provisional_value=_safe_float(delay.get('시차잠정점수'))
    observation_value=_safe_float(delay.get('시차관찰점수'))
    provisional_text=f"{provisional_value:.1f}점" if provisional_value is not None else "미산정"
    observation_text=f"{observation_value:.1f}점" if observation_value is not None else "미산정"
    st.caption(f"잠정점수: {provisional_text} · 사유: {delay.get('시차잠정점수사유') or '잠정점수 사유 미기록'} · 미반영 관찰 강도: {observation_text} · 사유: {delay.get('시차관찰점수사유') or '관찰점수 사유 미기록'} · 워크포워드: {delay.get('시차워크포워드통과구간', 0)}/{delay.get('시차워크포워드유효구간', 0)} (잠정·관찰은 종목 배점 제외)")
    st.caption(f"미국 배점 기준: {delay.get('미국배점기준시각') or delay.get('미국확정종가시각') or '-'} · {row.get('미국종가적용상태') or row.get('미국흐름상태') or '-'} · 추세 {chart_part(row.get('미국추세배점5'),5)} · 확산 {chart_part(row.get('미국확산배점3'),3)} · 시차 {chart_part(row.get('미국시차배점2'),2)} · 예약 0/2")
    st.caption(f"관찰 기준일: {delay.get('시차관찰기준일') or '-'} · 신호: {delay.get('시차신호시각') or '-'} · 선행점수 미산정 사유: {delay.get('시차선행점수사유') or '해당 없음'} · 100점은 상승 확률이 아닙니다.")
    gap_value=_safe_float(delay.get('흐름미반영점수'))
    gap_text=f"{gap_value:.1f}점" if gap_value is not None else "미산정"
    st.caption(f"연구용 추세: {delay.get('흐름추세상태') or '-'} · 미국 추세 원점수 {chart_part(delay.get('흐름미국추세점수'),100)} · 미반영 연구점수 {gap_text} · 사유: {delay.get('흐름미반영점수사유') or '미반영 점수 사유 미기록'} (미반영 점수는 배점 제외)")
    fig = make_subplots(
        rows=4, cols=1, shared_xaxes=True,
        vertical_spacing=0.035, row_heights=[0.50, 0.15, 0.17, 0.18],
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
    if show_avwap and "avwap" in cdf.columns and cdf["avwap"].notna().any():
        fig.add_trace(go.Scatter(
            x=cdf["date"], y=cdf["avwap"], mode="lines", name="AVWAP(기준봉)",
            line=dict(color="#7e57c2", width=2.0, dash="dashdot"),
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

    # Align every historical pre-open decision to the stock's existing candle dates.
    dh = pd.DataFrame(delay.get("시차이력", []))
    if not dh.empty and "시차관찰기준일" in dh:
        dh = dh.set_index("시차관찰기준일").reindex(cdf["date"].astype(str).tolist())
        for field, label, color in (("시차미국강도", "미국 섹터 강도", "#d97706"), ("시차선행점수", "검증 시차점수", "#7c3aed"), ("시차관찰점수", "기존 관찰 강도", "#0d9488"), ("흐름미국추세점수", "미국 중기 추세(연구)", "#b45309"), ("흐름미반영점수", "격차 점수(연구)", "#0891b2")):
            if field in dh:
                fig.add_trace(go.Scatter(x=cdf["date"], y=pd.to_numeric(dh[field], errors="coerce").tolist(),
                    name=label, mode="lines+markers", connectgaps=False, line=dict(color=color, width=2), marker=dict(size=4)), row=3, col=1)
        if "미국흐름배점12" in dh:
            fig.add_trace(go.Scatter(x=cdf["date"],y=(pd.to_numeric(dh["미국흐름배점12"],errors="coerce")/12*100).tolist(),name="신규 미국 배점(100 환산)",line=dict(color="#2563eb",width=2.5),connectgaps=False),row=3,col=1)
        for field, label, color in (("흐름미국5일상대_%p", "미국 5일 상대강도", "#d97706"), ("흐름한국5일상대_%p", "한국 직전 5일 상대강도", "#3979c6")):
            if field in dh:
                fig.add_trace(go.Scatter(x=cdf["date"], y=pd.to_numeric(dh[field], errors="coerce").tolist(), name=label, mode="lines", connectgaps=False, line=dict(color=color,width=2)), row=4,col=1)
    fig.update_layout(
        height=840,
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
    fig.update_xaxes(type="category", nticks=9, showgrid=False, row=3, col=1)
    fig.update_yaxes(range=[0, 100], title_text="선행점수", gridcolor="#eeeeee", row=3, col=1)
    fig.update_xaxes(type="category", nticks=9, showgrid=False, row=4, col=1)
    fig.update_yaxes(title_text="5일 상대 %p", zeroline=True, gridcolor="#eeeeee", row=4, col=1)
    st.plotly_chart(fig, use_container_width=True, key=f"{key_prefix}_{code}")
    st.caption("하단선은 각 과거 거래일 개장 전에 산출 가능한 값만 표시합니다. 기존 시차점수는 비활성 시 공백이며 신규 미국 흐름은 확정 데이터가 있으면 유지합니다. 현재 관심종목 구성 기준의 탐색 결과입니다.")


st.title("Korea Quant")
st.caption("UI 10.2 · 분석 엔진 V10.0.0 · 연구 자료 보존 · 읽기 전용 데이터 감사")

universe = tuple(KR_UNIVERSE)
capital_man = 5000
risk_pct_cfg = 1.0
max_weight_cfg = 25
capital_krw = float(capital_man) * 10000.0
with st.sidebar.expander("종목 설정 · 위험 관리", expanded=False):
    st.subheader("ATR 포지션 사이징")
    st.caption("종목 분석에서 참고하는 포지션 위험 계산 설정입니다.")
    capital_man = st.number_input("총 투자금 (만 원)", min_value=100, max_value=500000, value=5000, step=500)
    risk_pct_cfg = st.slider("1회 허용 리스크 (%)", min_value=0.25, max_value=3.0, value=1.0, step=0.25)
    max_weight_cfg = st.slider("단일종목 최대 비중 (%)", min_value=10, max_value=50, value=25, step=5)
    capital_krw = float(capital_man) * 10000.0
    st.caption(f"1회 허용 손실: **{int(round(capital_krw * risk_pct_cfg / 100.0)):,}원** · 종목 상한 {int(round(capital_man * max_weight_cfg / 100.0)):,}만 원")
    st.divider()
    st.subheader("관심종목 확장")
    st.caption(f"기본 {len(KR_UNIVERSE)}종목 + 추가 최대 45종목 CSV 업로드")
    st.download_button("추가 종목 CSV 양식", data="섹터,종목코드,시장,종목명\n".encode("utf-8-sig"), file_name="universe_template.csv", mime="text/csv")
    extra = st.file_uploader("관심종목 CSV (UTF-8)", type=["csv"])
    if extra is not None:
        try:
            universe = parse_universe_csv(extra.getvalue())
            st.success(f"총 {len(universe)}종목 적용")
        except Exception as exc:
            st.error(f"추가 목록 미적용: {exc}")

def _ledger_secret(key):
    try: return st.secrets.get(key)
    except Exception: return None

from ledger_store import config as ledger_config, open_store, initialize, checkpoint
ledger_cfg=ledger_config(_ledger_secret)
ledger_remote=bool(ledger_cfg.get('QUANT_SUPABASE_URL') or ledger_cfg.get('QUANT_SUPABASE_KEY'))
ledger_password=ledger_cfg.get('QUANT_LEDGER_PASSWORD')
with st.sidebar.expander("개인 연구 저장소 인증", expanded=not bool(st.session_state.get("ledger_auth_v1000"))):
    st.caption("비공개 연구자료와 모의계좌 조회 권한")
    entered=st.text_input("저장소 비밀번호",type="password",key="ledger_auth_v1000") if ledger_password else ""
    ledger_authorized=bool(ledger_password and hmac.compare_digest(str(entered).encode(),str(ledger_password).encode()))
    if ledger_authorized: st.success("인증 완료")
    elif ledger_password: st.caption("저장 자료와 모의계좌를 보려면 인증하세요.")
    elif ledger_remote: st.warning("QUANT_LEDGER_PASSWORD 설정이 필요합니다.")

if not ledger_authorized:
    st.session_state.pop("quant_archive_view",None)
    if ledger_remote:
        st.session_state.pop("quant_view_snapshot",None)
        st.session_state.pop("quant_view_mode",None)
        st.session_state.pop("quant_news_display_101",None)
main_menu=st.radio("메뉴",list(NAVIGATION),horizontal=True,label_visibility="collapsed",key="quant_group_101")
submenus=NAVIGATION[main_menu]
sub_menu=st.radio("세부 메뉴",list(submenus),horizontal=True,key="quant_sub_101_"+main_menu,label_visibility="collapsed") if len(submenus)>1 else next(iter(submenus))
page=submenus[sub_menu]
# Every former tab is still reachable but only the selected page is rendered.
class _Page:
    def __init__(self,name): self.open=page==name
    def __enter__(self): return self
    def __exit__(self,*args): return False
(tab_home,tab_forward,tab_decision,tab_target,tab_chart,tab_news,tab_supply,tab_flow,tab_pattern,tab_lab,tab_etf,tab_regime,tab_integration,tab_backtest,tab_rank)=(_Page(k) for k in ('home','forward','decision','target','chart','news','supply','flow','pattern','lab','etf','regime','integration','backtest','rank'))
# Legacy tools are kept in Research, not the management default.
tab_legacy=_Page('legacy')

if page == "lab":
    col_btn1,col_btn2,col_info=st.columns([1.0,1.15,1.55])
    with col_btn1:
        if st.button("저장 결과 갱신",use_container_width=True,disabled=not (ledger_remote and ledger_authorized),help="Supabase에 보관된 최신 스냅샷을 다시 조회합니다. 새 시세 분석은 실행하지 않습니다."):
            st.session_state.pop("quant_archive_view",None)
            st.session_state.pop("quant_view_snapshot",None)
            st.session_state["quant_view_mode"]="archive"
            st.session_state.pop("quant_news_display_101",None)
            st.rerun()
    with col_btn2:
        if st.button("전체 시세·연구 재스캔",use_container_width=True,type="primary",disabled=bool(ledger_remote and not ledger_authorized),help="외부 시세·뉴스 수집과 전체 분석을 새로 실행합니다."):
            get_cached_scan_v1000.clear()
            get_cached_news_v1000.clear()
            st.session_state.pop("quant_view_snapshot",None)
            st.session_state.pop("quant_archive_view",None)
            st.session_state["quant_view_mode"]="live"
            st.session_state.pop("quant_news_display_101",None)
            st.rerun()
else:
    col_info=st.container()
    st.caption("연구 결과 조회 전용 · 저장본 갱신과 전체 재스캔은 관리 메뉴에서 실행")

view_key=(RELEASE,tuple(universe))
archive_mode=ledger_remote and ledger_authorized and st.session_state.get("quant_view_mode","archive")!="live"
archive_path=None
archive=None
if ledger_remote and not ledger_authorized:
    st.info("왼쪽 사이드바에서 기존 모의계좌 비밀번호를 입력하세요. 비공개 연구자료는 인증 후에만 읽습니다.")
    st.stop()
if archive_mode:
    # Do not run the scanner on entry or on a missing/corrupt archive.
    def remote_factory(): return Remote(ledger_cfg['QUANT_SUPABASE_URL'],ledger_cfg['QUANT_SUPABASE_KEY'])
    try:
        clock=perf_counter()
        archive=st.session_state.get("quant_archive_view")
        with st.spinner("저장된 분석 결과 조회 중..."):
            if archive is None or archive['key']!=view_key:
                remote=remote_factory()
                try: archive_path,manifest=latest_archive(remote,universe)
                finally: remote.session.close()
                archive={'key':view_key,'path':archive_path,'manifest':manifest,'cache':{}}
            archive_path=archive['path']
            chart_requested=bool(st.session_state.get('target_chart_code'))
            data=load_page(remote_factory,archive['manifest'],page,archive['cache'],target_chart=chart_requested)
            validate_scan(data)
            if data['updated_at']!=archive['manifest']['scan_source']: raise ValueError('scan timestamp mismatch')
            st.session_state['quant_archive_view']=archive
        news_elapsed=0.0; scan_elapsed=perf_counter()-clock
        view_only=True
        missing_fields=[k for k in fields_for(page,chart_requested) if entry_for(archive['manifest'],k) is None]
        if missing_fields: st.warning('이 저장본에 없는 화면 입력: '+', '.join(missing_fields)+' · 미산정 항목을 확인하세요.')
    except Exception as exc:
        st.error("저장 결과 조회 실패: "+type(exc).__name__+" · 저장 결과 갱신 또는 전체 재스캔을 선택하세요. 기존 데이터는 변경하지 않았습니다.")
        st.stop()
else:
    view_snapshot=st.session_state.get("quant_view_snapshot")
    snapshot_reused=view_snapshot is not None and view_snapshot['key']==view_key
    if not snapshot_reused:
        clock=perf_counter()
        with st.spinner("뉴스 확인 중..."): news_bundle=get_cached_news_v1000()
        news_elapsed=perf_counter()-clock; clock=perf_counter()
        with st.spinner(f"{len(universe)}종목 전체 시세·연구 스캔 중..."):
            data=get_cached_scan_v1000(universe,news_bundle,RELEASE)
        scan_elapsed=perf_counter()-clock
        view_snapshot={'key':view_key,'data':data,'news_elapsed':news_elapsed,'scan_elapsed':scan_elapsed}
        st.session_state['quant_view_snapshot']=view_snapshot
    data=dict(view_snapshot['data'])
    news_elapsed=view_snapshot['news_elapsed']; scan_elapsed=view_snapshot['scan_elapsed']
    try:
        validate_scan(data)
        stamp=pd.Timestamp(str(data['updated_at']).replace(' KST','+09:00'))
        age=(pd.Timestamp.now(tz='UTC')-stamp).total_seconds()
        view_only=not 0<=age<600
    except Exception as exc:
        st.session_state.pop('quant_view_snapshot',None)
        st.error('스캔 검증 실패: '+type(exc).__name__); st.stop()
with col_info:
    st.caption(f"스캔 {data.get('updated_at','-')} · 뉴스 {data.get('news_updated_at','-')}")
    st.caption("저장 스냅샷 · 조회 전용 (실시간 아님)" if archive_mode else "전체 스캔 결과 · 화면 이동 시 재계산 없음")
    if archive_mode:
        age_hours=(pd.Timestamp.now(tz="UTC")-pd.Timestamp(archive["manifest"]["scan_utc"])).total_seconds()/3600
        st.caption(f"저장본 경과 {max(0,age_hours):.1f}시간 · 저장 결과 갱신으로 새 보관본 확인")
    if view_only and not archive_mode: st.caption("10분 이상 경과 · 조회 전용 · 신규 기록은 재스캔 필요")

sig = data.get("index_signal", "")
sig_cls = "sig-green" if "🟢" in sig else ("sig-red" if "🔴" in sig else "sig-yellow")
corr = data.get("correlation", {})
regime = data.get("market_regime", {}) or {}
ma20_ok = regime.get("20일선상회종목수", "-")
ma20_tot = regime.get("20일선평가종목수", "-")
ma20_pct = _safe_float(regime.get("20일선상회비율_%"))
ma20_txt = f"{ma20_ok}/{ma20_tot} ({ma20_pct:.1f}% · {regime.get('시장체력판정', '-')})" if ma20_pct is not None else "미확인"
vix_move = _safe_float(regime.get("일일기대변동폭_%"))
vix_move_txt = f"VIX÷16 기대변동 ±{vix_move:.2f}%" if vix_move is not None else "VIX÷16 미확인"
univ20 = _safe_float(regime.get("유니버스20일평균_%"))
univ20_txt = f"유니버스 20일평균 {univ20:+.1f}%" if univ20 is not None else ""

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
delay_map = {r["섹터"]: r for r in data.get("us_links", [])}

dq_summary = data.get("data_quality", {})
dq_state = dq_summary.get("전체판정", "미확인")
dq_counts = dq_summary.get("요약", {})

if df_kr.empty:
    st.warning("분석 가능한 확정 일봉이 없습니다. [지금 다시 스캔]을 눌러주세요.")

sector_flow = pd.DataFrame([{"섹터":k, **{f:v.get(f) for f in (*POLICY_FIELDS,
    "흐름추세상태","흐름격차회귀계수","흐름미반영점수","흐름미반영점수상태","흐름미반영점수사유",
    "흐름누적선택기간","흐름누적검증통과","흐름누적선택사유","흐름누적검증사유",
    "흐름지연선택기간","흐름지연검증통과","흐름지연선택사유","흐름지연검증사유",
    "시차신호상태","시차선행점수사유","시차점수반영","시차유효일","시차경과일",
    "미국연계검증","미국선행검증사유","미국검증강세개선_pp",
    "미국검증평균한국초과수익개선_pp","미국바스켓표본",
    "ETF구성상태","ETF가중분석사유","미국예상확정종가시각","미국참고종가시각","미국참고기초배점8","미국최신성사유")}} for k,v in delay_map.items()])
# Home is deliberately short; detailed existing panels remain separate tabs.
actual=df_all.get("미국섹터배점12",pd.Series(dtype=float)).notna().sum()
if not df_all.empty:
    # Compatibility with previous cached scan payloads.
    if "진입검토상태" not in df_all:
        for field, vals in pd.DataFrame([review_entry(r, data.get("market_risk",False), data.get("market_known",False)) for r in df_all.to_dict("records")], index=df_all.index).items():
            df_all[field]=vals
    df_kr=df_all[df_all["패턴점수"].notna()].copy() if "패턴점수" in df_all else df_kr
home_sectors=sector_overview(df_kr.to_dict("records"),list(delay_map.values()))
ready=df_kr[df_kr.get("홈진입후보",pd.Series(False,index=df_kr.index)).map(truth)]
if dq_state == "FAIL":
    st.error("데이터 오류 발생 · 관리에서 확인")
if data.get("market_risk") or not data.get("market_known"):
    st.warning("시장 위험 또는 주요 시장 지표 미확인 · 진입 보류")
from forward_research import dump_state, summary as forward_summary
from operations_audit import persistence_record, audit as operations_audit

diagnostics_slot=st.container()
ledger_clock=perf_counter()
ledger_store=None; state=None; ledger_rev=None
ledger_read_ok=False; ledger_checkpoint_ok=False
ledger_message='저장소 인증 필요' if not ledger_authorized else '계좌 초기화 필요'
if not ledger_password:ledger_message='저장소 사용 전 Secrets에 QUANT_LEDGER_PASSWORD 설정 필요'
ledger_checked_key=(view_key,data.get('updated_at'))
should_checkpoint=ledger_authorized and not view_only and st.session_state.get('quant_checkpointed_101')!=ledger_checked_key
should_read=ledger_authorized and (page in ('forward','lab') or should_checkpoint)
if should_read:
    try:
        ledger_store=open_store(ledger_cfg)
        if not should_checkpoint:
            ledger_rev,state=ledger_store.read()
            ledger_message='기존 기록 조회 · 저장 스캔은 조회 전용' if state is not None else '미초기화 · 명시적 시작 필요'
            ledger_read_ok=True; ledger_checkpoint_ok=True
        else:
            ledger_rev,state,info=checkpoint(ledger_store,data,pd.Timestamp.now(tz="UTC"))
            ledger_message=info['status']
            ledger_read_ok=True; ledger_checkpoint_ok=not bool(info.get('blocked'))
            if ledger_checkpoint_ok and state is not None: st.session_state['quant_checkpointed_101']=ledger_checked_key
    except Exception as exc:
        # Read saved state for display if possible, but never silently replace it.
        ledger_message='저장/정산 보류: '+type(exc).__name__
        if ledger_store is not None:
            try:ledger_rev,state=ledger_store.read(); ledger_read_ok=True
            except Exception:pass
        if ledger_remote:ledger_message+=' · 외부 저장 설정/권한 확인'
status=persistence_record(configured=bool(ledger_password),authorized=ledger_authorized,
    backend=ledger_store.kind if ledger_store else None,revision=ledger_rev,state=state,
    message=ledger_message,read_ok=ledger_read_ok,checkpoint_ok=ledger_checkpoint_ok,
    attempted=should_checkpoint,checked_at=pd.Timestamp.now(tz="Asia/Seoul"))
data={**data,'persistence_status':[status]}
if ledger_authorized and ledger_read_ok and state is not None:
    data={**data,'forward_state':state,'forward_summary':forward_summary(state)}
ledger_elapsed = perf_counter() - ledger_clock
def render_review_download(label, key):
    # Capture this run's snapshot. No global caching of authenticated ledger bytes.
    if archive_mode:
        st.caption("모의계좌 포함 최신 검증 ZIP은 상단 전체 재스캔 후 다운로드할 수 있습니다. 저장된 연구 원본은 관리에서 복원 ZIP으로 받을 수 있습니다.")
        return
    snapshot = data
    st.download_button(label, data=lambda: build_verified_review(snapshot), file_name=REVIEW_NAME,
                       mime="application/zip", key=key, on_click="ignore", use_container_width=True)

diag = diagnostics_slot.expander("데이터 상태 · 검증 및 연구자료 백업",expanded=False,key="quant_diagnostics",on_change="rerun") if page=="lab" else _Page("never")
with diag:
    if diag.open and page=="lab":
        st.caption(f"진단 {dq_state} · 정상 {dq_counts.get('PASS',0)} / 주의 {dq_counts.get('WARN',0)} / 오류 {dq_counts.get('FAIL',0)} · 미국 배점 {actual}/{len(df_all)}종목")
        st.caption("실험적 고정 100점 · 미국12(예약2 포함) + 국내8 · 미확인 항목으로 분모 축소하지 않음")
        if data.get('us_freshness'):
            st.dataframe(pd.DataFrame(data['us_freshness']),hide_index=True,use_container_width=True)
        if data.get('macro_checks'):
            st.dataframe(pd.DataFrame(data['macro_checks']),hide_index=True,use_container_width=True)
        st.caption(f"배포 일치 확인: UI 10.1 · 분석 엔진/내보내기/저장소 {RELEASE}")
        st.caption(f"저장 상태: {ledger_message}")
        st.dataframe(pd.DataFrame(operations_audit(data)),hide_index=True,use_container_width=True)
        st.caption(f"현재 스냅샷 로드 소요: 뉴스 {news_elapsed:.2f}초 · 스캔/캐시 조회 {scan_elapsed:.2f}초 · 이번 저장소 조회/처리 {ledger_elapsed:.2f}초 (브라우저 렌더링 제외)")
        render_review_download("전체 검증 ZIP 다운로드", "full_review_v1000")
        if archive_mode:
            st.caption("현재 보관된 연구 원본을 그대로 복원합니다. 모의계좌 원장은 별도입니다.")
            def _download_archive():
                r=remote_factory()
                try: return archive_zip(r,archive_path)
                finally: r.session.close()
            st.download_button("저장 연구자료 복원 ZIP",data=_download_archive,file_name="Korea_Quant_Research_Restore.zip",mime="application/zip",key="archive_restore_101",on_click="ignore",use_container_width=True)
        if ledger_authorized and ledger_remote and not archive_mode:
            st.caption("예약 스캔은 연구 보관소 자동 저장. 수동 스캔은 필요 시 현재 스냅샷을 별도 보관 (모의계좌 변경 없음).")
            if st.button("현재 스캔 연구자료 보관", key="archive_manual_v1000"):
                try:
                    from research_archive import Remote, scan_files, publish
                    with st.spinner("연구자료 압축 및 외부 저장 검증 중..."):
                        result=publish(Remote(ledger_cfg['QUANT_SUPABASE_URL'],ledger_cfg['QUANT_SUPABASE_KEY']),scan_files(data),data['updated_at'],data['release_id'],'manual_scan')
                    st.success(f"연구자료 보관 완료 · {result['files']}개 파일 · 신규 {result['new_bytes']:,}바이트")
                    st.code(result['manifest'])
                except Exception as exc:
                    st.error("연구 보관 실패: "+type(exc).__name__+" · Storage 설정 및 용량 확인")
        if not failed.empty:
            st.dataframe(display_dataframe(failed.reindex(columns=["섹터","종목명","데이터상태"])),hide_index=True,use_container_width=True)

if tab_decision.open:
    with tab_decision:
        st.subheader("시장 → 산업 → 종목 → 진입")
        st.caption("기존 분석을 한 화면에서 확인합니다. 종합점수, 진입조건, 모의계좌 규칙을 변경하지 않습니다.")
        ds=pd.DataFrame(data.get("decision_rows",[]))
        if ds.empty:
            st.info("통합 검토 데이터 미확인 · 재스캔 또는 데이터 상태 확인")
        else:
            a,b,c=st.columns(3)
            a.metric("패턴 관찰 종목",int(ds["충족패턴수"].gt(0).sum()))
            b.metric("동일일 수급",int(ds["당일수급확인"].sum()))
            c.metric("양쪽 연구조건 확인",int(ds["통합검토상태"].eq("양쪽 연구조건 확인").sum()))
            st.caption("시장: "+str(ds.iloc[0]["시장상태"])+" · 국면: "+str(ds.iloc[0]["시장국면"])+" (기준 "+str(ds.iloc[0]["국면판정기준일"])+")")
            st.dataframe(display_dataframe(home_sectors.reindex(columns=["섹터","미국 /12","국내 /8","미국 배점 품질","누적 연구","시차 상태"])),hide_index=True,use_container_width=True)
            filt=st.selectbox("종목 범위",["패턴 관찰 및 조건 확인","전체 종목"],key="decision_filter_v1000")
            shown=ds if filt=="전체 종목" else ds[ds["충족패턴수"].gt(0)|ds["기존진입조건통과"].map(truth)]
            shown=shown.sort_values("기존종합점수",ascending=False,na_position="last")
            if shown.empty:st.info("해당 검토 종목 없음 · 전체 종목으로 전환해 사유 확인")
            else:st.dataframe(display_dataframe(shown.reindex(columns=["종목명","섹터","기존종합점수","미국신호","수급상태","충족패턴","통합검토상태","통합보류사유"])),hide_index=True,use_container_width=True)
            with st.expander("종목별 상세 근거"):
                st.dataframe(display_dataframe(shown),hide_index=True,use_container_width=True)
            with st.expander("단계별 선정 방식의 과거 비교 (연구)"):
                ss=pd.DataFrame(data.get("stage_summary",[]))
                if not ss.empty:
                    ss=ss[(ss["범위"]=="전체")&(ss["구간"]=="재현")&(ss["상위N"]==10)&(ss["동점정책"]=="동점 균등 기대")]
                    st.dataframe(ss.reindex(columns=["방식","유효평가일","평균순수익_%","평균투자비중_%"]),hide_index=True,use_container_width=True)
                st.caption("과거 재현 · 부분 지표 · 동점 기대값 · 실제 100점/체결 성과 아님")
if tab_home.open:
    with tab_home:
        st.caption("모의투자: 계좌·정산 상태는 모의투자 메뉴에서 확인")
        st.caption(sig or "시장 지표 미확인")
        rc=data.get('regime_current',{}) or {}
        st.caption(f"시장 국면(연구): {rc.get('시장국면','미산정')} · 전일 확정 기준 {rc.get('판정기준일') or '미확인'} · 실제 배점 미반영")
        kr_days=df_kr.get('기준일',pd.Series(dtype=str)).dropna().astype(str)
        st.caption(f"국내 확정 일봉: {kr_days.max() if len(kr_days) else '미확인'} · 장중 가격 아님")
        freshness=data.get('us_freshness',[])
        fresh_count=sum(r.get('최신성상태')=='최신 확정 종가 확보' for r in freshness)
        st.caption(f"미국 필요 종가: {data.get('us_expected_close') or '미확인'} · 일봉/분봉 기반 {fresh_count}/{len(freshness)} · 실제 배점 {actual}/{len(df_all)}")
        recovered=sum('보완 성공' in str(r.get('재수집상태','')) for r in freshness)
        if recovered:
            st.caption(f'미국 최신 수익률 중 {recovered}개 보완 수집 · 일봉/분봉 출처는 데이터 상태에서 확인 (공식 거래소 독립 검증 아님)')
        close_only=sum(r.get('현재분석수익률출처')=='마감시세 보완 · 일봉 확인 대기' for r in freshness)
        provisional_stocks=int(df_all.get('미국배점품질',pd.Series(dtype=str)).eq('마감시세 보완 · 일봉 확인 대기').mul(df_all.get('미국섹터배점12',pd.Series(index=df_all.index,dtype=float)).notna()).sum())
        if close_only:
            st.caption(f'마감시세 보완 {close_only}개 티커 · 보완 배점 {provisional_stocks}종목 · 일봉 확인 전 시차/진입 제외')
        if freshness and fresh_count<len(freshness):
            st.warning('미국 공급원 일봉/분봉 일부 미확보 · 마감시세 보완 점수는 현재 관심 분석 전용 · 상세는 데이터 상태')
        us_valid=home_sectors.dropna(subset=["미국 /12"]).sort_values("미국 /12",ascending=False)
        kr_valid=home_sectors.dropna(subset=["국내 /8"]).sort_values("국내 /8",ascending=False)
        k1,k2,k3=st.columns(3)
        k1.metric("시장 체력",f"{ma20_pct:.0f}%" if _safe_float(ma20_pct) is not None else "미확인",help="추적 종목의 20일선 상회 비율")
        k2.metric("미국 산업 1위",str(us_valid.iloc[0]["섹터"]) if not us_valid.empty else "미확인")
        k3.metric("진입 조건 통과",f"{len(ready)}/{len(df_kr)}")
        st.markdown("#### 섹터 흐름")
        left,right=st.columns(2)
        with left:
            st.caption("미국 산업 배점 상위 3")
            st.dataframe(us_valid.reindex(columns=["섹터","미국 /12","미국 배점 품질"]).head(3),hide_index=True,use_container_width=True)
        with right:
            st.caption("국내 섹터 배점 상위 3")
            st.dataframe(kr_valid.reindex(columns=["섹터","국내 /8"]).head(3),hide_index=True,use_container_width=True)
        st.markdown("#### 진입 조건 통과 종목")
        if ready.empty:
            st.info("현재 진입 조건을 모두 충족한 종목이 없습니다. 종목 분석에서 관심 종목과 보류 사유를 확인하세요.")
        else:
            st.dataframe(ready.reindex(columns=["종목명","섹터","통합점수","손절_%","비용차감손익비"]).sort_values("통합점수",ascending=False).head(5),hide_index=True,use_container_width=True)
        st.caption("조건 통과는 매수 추천이 아니며 최근 확정 가격 기준입니다. 수익성 미검증.")
        with st.expander("시장 지표 상세",expanded=False):
            st.write(ma20_txt, vix_move_txt, univ20_txt)
            st.caption(data.get("market_risk_reason") or "시장 위험 근거 미기록")
            st.caption(f"NQ/KOSPI 20일 상관 {corr.get('상관계수_20일','미확인')} · {corr.get('동조화판정','')}")
            us_session=data.get("us_market_status",{})
            st.caption(f"미국 시장 {us_session.get('상태','미확인')} · 확정 종가 {us_session.get('최신미국확정종가','미확인')}")
if tab_flow.open:
    with tab_flow:
        st.subheader("미국·한국 산업 배점 비교")
        st.caption("미국 12점과 국내 8점은 서로 다른 지표입니다. 합계는 참고용이며 선행 확률이 아닙니다.")
        st.dataframe(home_sectors.sort_values("합계 /20",ascending=False,na_position="last"),hide_index=True,use_container_width=True)
        st.markdown("##### 누적 반응 검증 통과 · 연구용")
        cumulative=home_sectors[home_sectors["누적 연구"].str.contains("검증 통과",na=False)]
        if cumulative.empty:
            st.caption("통과 섹터 없음")
        else:
            st.dataframe(cumulative.reindex(columns=["섹터","누적 연구","미국 추세","시차 상태"]),hide_index=True,use_container_width=True)
        st.subheader("미국 산업 흐름과 국내 연계")
        st.caption("추세 5 + 확산 3 + 기존 검증 시차 최대 2 + 예약 2(0점). 신규 누적/미반영 연구는 실제 배점 제외. 섹터 점수와 종목 반영은 국내 기준일에 따라 다를 수 있습니다.")
        if not sector_flow.empty:
            sf=sector_flow.sort_values("미국흐름배점12",ascending=False,na_position="last")
            sf["다음한국장적용"] = sf.get("미국종가잠정", pd.Series(False, index=sf.index)).map(lambda v: "잠정(다음 미국장 종가 갱신 가능)" if str(v).strip().lower() in {"true", "1", "yes"} else "추가 미국장 갱신 없음")
            visible=["섹터","미국흐름배점12","미국추세배점5","미국확산배점3","미국시차배점2","흐름추세상태","미국배점품질","미국배점기준시각","미국보완사유","미국확정종가시각","다음한국장적용","미국흐름상태","미국참고종가시각","미국참고기초배점8","미국최신성사유","흐름누적선택기간","흐름누적검증통과","흐름누적선택사유","흐름누적검증사유","흐름지연선택기간","흐름지연검증통과","흐름지연선택사유","흐름지연검증사유","흐름미반영점수","흐름미반영점수상태","흐름미반영점수사유","시차신호상태","시차선행점수사유","ETF구성상태","ETF가중분석사유"]
            # V10.0.0 UI hotfix: keep optional fields visible even with older cached data.
            absent = [c for c in visible if c not in sf.columns]
            if absent:
                st.warning("표시 데이터 열 미제공: " + ", ".join(absent) + " · 다시 스캔해 주세요.")
            shown = display_dataframe(sf.reindex(columns=visible).astype(object))
            # ProgressColumn requires numbers/nulls, not the display-only '미산정' text.
            shown["미국흐름배점12"] = pd.to_numeric(sf.reindex(columns=["미국흐름배점12"])["미국흐름배점12"], errors="coerce")
            st.dataframe(shown,hide_index=True,use_container_width=True,column_config={"미국흐름배점12":st.column_config.ProgressColumn("미국 배점 /12",min_value=0,max_value=12,format="%.2f")})
        comparison=st.expander("구형 점수 비교 · 연구 참고",key="legacy_score_comparison_101",on_change="rerun")
        if comparison.open:
            with comparison:
                st.subheader("동일 스캔 · 기존 vs 신규")
                compare_cols=["섹터","종목명","기존미국배점12","기존미국배점미반영사유","미국섹터배점12","미국배점미반영사유","기존통합점수","확인범위환산통합점수","통합점수","점수커버리지_점","신규기존점수차","기존최종우선순위","최종우선순위","위험주의"]
                if not df_kr.empty:
                    cmp=df_kr.reindex(columns=compare_cols).sort_values("신규기존점수차",ascending=False,na_position="last")
                    st.dataframe(display_dataframe(cmp),hide_index=True,use_container_width=True)
                st.caption("같은 스캔의 점수 비교이지 실제 수익률 비교는 아닙니다. 수급·미장 탭의 종전 연계표는 기존 시차 방식 비교용입니다.")

if tab_etf.open:
    with tab_etf:
        st.subheader("ETF 산업 연구 · 실제 배점 미반영")
        st.caption("ETF 자체 수익률과 대표기업 바스켓을 동일한 시점에서 비교합니다. 현재 ETF 구성은 과거 검증에 소급 적용하지 않습니다.")
        er=pd.DataFrame(data.get('etf_research',[]))
        if er.empty:
            st.info("ETF 연구 데이터 미제공 · 저장본 또는 스캔 상태를 확인하세요.")
        else:
            er_sorted=er.sort_values('ETF추세배점5',ascending=False,na_position='last') if 'ETF추세배점5' in er else er.copy()
            quality_col=er_sorted.get('ETF현재품질',pd.Series(index=er_sorted.index,dtype=object))
            score_col=pd.to_numeric(er_sorted.get('ETF추세배점5',pd.Series(index=er_sorted.index,dtype=float)),errors='coerce')
            k1,k2,k3=st.columns(3)
            k1.metric("연구 ETF",f"{len(er_sorted)}개")
            k2.metric("가격 품질 확인",f"{int(quality_col.eq('일봉/분봉 기반').sum())}/{len(er_sorted)}")
            k3.metric("추세 배점 산출",f"{int(score_col.notna().sum())}/{len(er_sorted)}")
            core_cols=['섹터','ETF','ETF현재품질','ETF추세배점5','ETF5일상대_%p','ETF20일상대_%p','ETF거래량20일배수','ETF연구상태']
            st.markdown("**산업별 핵심 비교**")
            st.dataframe(display_dataframe(er_sorted.reindex(columns=core_cols)),hide_index=True,use_container_width=True)
            with st.expander("전체 ETF 지표와 미산정 사유"):
                full_cols=['섹터','ETF','ETF매핑범위','ETF현재품질','ETF추세배점5','대표기업추세배점5','ETF구성확산배점3','ETF비교기초배점8','ETF5일상대_%p','ETF20일상대_%p','ETF거래량20일배수','ETF거래량사유','ETF연구상태','ETF구성확산사유']
                st.dataframe(display_dataframe(er_sorted.reindex(columns=full_cols)),hide_index=True,use_container_width=True)
            chosen=st.selectbox('상세 분석 산업',er_sorted['섹터'].dropna().astype(str).tolist(),key='etf_detail_v102')
            detail=er_sorted[er_sorted['섹터'].astype(str)==chosen].iloc[0]
            detail_rows=[{'기간':h,'ETF 수익률 %':detail.get(f'ETF{h}일_%'),'ETF 상대 %p':detail.get(f'ETF{h}일상대_%p'),'대표기업 상대 %p':detail.get(f'대표기업{h}일상대_%p')} for h in (1,3,5,10,20)]
            st.markdown(f"**{chosen} · {detail.get('ETF','-')} 상세 수익률 비교**")
            st.dataframe(display_dataframe(pd.DataFrame(detail_rows)),hide_index=True,use_container_width=True)
            comp=pd.DataFrame(data.get('etf_comparison',[]))
            if not comp.empty:
                matched=comp[comp['섹터']==chosen] if '섹터' in comp else comp
                with st.expander('동일 표본 후속 반응 비교'):
                    st.dataframe(display_dataframe(matched),hide_index=True,use_container_width=True)
            st.caption('검증: 시간순 마지막 30%, 신호·비신호 각각 20표본 이상. 종가 대비 종가 초과수익이며 실제 체결 수익률이 아닙니다.')
            with st.expander('구성종목·편입 비중·수집 상태 및 원본 이력'):
                collection=pd.DataFrame(data.get('etf_collection',[]))
                if not collection.empty: st.dataframe(display_dataframe(collection),hide_index=True,use_container_width=True)
                holdings=pd.DataFrame(data.get('etf_holdings',[]))
                if not holdings.empty:
                    selected_holdings=holdings[holdings['etf']==detail['ETF']] if 'etf' in holdings else holdings
                    st.dataframe(display_dataframe(selected_holdings),hide_index=True,use_container_width=True)
                identity=pd.DataFrame(data.get('etf_identity_checks',[]))
                if not identity.empty:
                    selected_identity=identity[identity['ETF']==detail['ETF']] if 'ETF' in identity else identity
                    st.dataframe(display_dataframe(selected_identity),hide_index=True,use_container_width=True)
                st.caption(data.get('etf_archive_status','미기록'))
                archive_df=pd.DataFrame(data.get('etf_archive',[]))
                if not archive_df.empty:
                    st.dataframe(display_dataframe(archive_df),hide_index=True,use_container_width=True)
                    st.download_button('ETF 관측 이력 CSV 백업',archive_df.to_csv(index=False).encode('utf-8-sig'),'etf_observations.csv','text/csv')

if tab_regime.open:
    with tab_regime:
        st.subheader('시장 국면별 선행성 · 연구 전용')
        rc=data.get('regime_current',{}) or {}
        st.write(f"현재 세션 국면: {rc.get('시장국면','미산정')} · 기준일 {rc.get('판정기준일') or '미확인'}")
        st.caption(rc.get('판정규칙','미산정 · 재스캔 필요'))
        st.caption('현재 추적 유니버스 동일가중 기준선(공식 지수 아님). 과거 구간 재분석이며 독립적인 신규 수익 검증이 아닙니다.')
        stats=pd.DataFrame(data.get('regime_stats',[]))
        if stats.empty:
            st.info('국면별 연구 표본 없음 · 재스캔 필요')
        else:
            a,b=st.columns(2)
            selected=a.selectbox('국면', ['상승','하락','횡보','반등'],key='regime_choice_v1000')
            part=b.selectbox('기간',['검증','학습'],key='regime_part_v1000')
            view=stats[(stats['시장국면']==selected)&(stats['구간']==part)]
            m1,m2,m3=st.columns(3)
            m1.metric('비교 행수',len(view))
            m2.metric('평가 표본 합계',int(pd.to_numeric(view.get('표본수',pd.Series(dtype=float)),errors='coerce').fillna(0).sum()))
            m3.metric('개선폭 산출',int(pd.to_numeric(view.get('평균개선_pp',pd.Series(dtype=float)),errors='coerce').notna().sum()))
            core=['섹터','ETF','방식','표본수','신호수','비신호수','평균개선_pp','강세율개선_pp','상태']
            st.dataframe(display_dataframe(view.reindex(columns=core)),hide_index=True,use_container_width=True)
            with st.expander('선택 구간 전체 연구 필드'):
                st.dataframe(display_dataframe(view),hide_index=True,use_container_width=True)
            st.caption('신호와 비신호 각각 20건 이상일 때만 개선폭 산출. 시장 국면에 따른 가중치 변경은 하지 않습니다.')
        with st.expander('국면 판정 이력'):
            calendar=pd.DataFrame(data.get('regime_calendar',[]))
            if calendar.empty: st.info('국면 판정 이력 없음')
            else: st.dataframe(display_dataframe(calendar.tail(60)),hide_index=True,use_container_width=True)

if tab_integration.open:
    with tab_integration:
        st.subheader('미국 신호 × 국내 수급 · 연구 전용')
        st.caption(data.get('integration_status','재스캔 필요'))
        st.caption('현재 수급은 관측용이며 과거 선행성 검증에 결합하지 않습니다. 종목 점수 변경 없음.')
        cur=pd.DataFrame(data.get('integration_current',[]))
        if cur.empty:
            st.info('현재 연결 연구 데이터 없음')
        else:
            m1,m2,m3=st.columns(3)
            m1.metric('관측 산업',len(cur))
            m2.metric('동시 강세',int(cur.get('동시강세',pd.Series(False,index=cur.index)).fillna(False).astype(bool).sum()))
            m3.metric('국내 수급 확인',int(cur.get('국내3일순매수확산_%',pd.Series(index=cur.index,dtype=float)).notna().sum()))
            current_cols=['섹터','ETF','시장국면','ETF강세','대표기업강세','동시강세','국내3일순매수확산_%','국내수급확인','국내수급사유','미반영사유']
            st.dataframe(display_dataframe(cur.reindex(columns=current_cols)),hide_index=True,use_container_width=True)
            with st.expander('현재 연결 관측 전체 필드'):
                st.dataframe(display_dataframe(cur),hide_index=True,use_container_width=True)
        st.markdown('**후속 반응 연구**')
        st.caption('D1은 미국 신호 후 첫 한국장 종가. 지연 분석은 D1 초과수익 0 이하일 때 D2 이후만 합산. 중첩 표본 · 실제 거래 수익률 아님.')
        stats=pd.DataFrame(data.get('integration_stats',[]))
        if not stats.empty and {'시장국면','구간','유형','기간','방식'}<=set(stats.columns):
            a,b,c,d=st.columns(4)
            reg=a.selectbox('국면',['전체','상승','하락','횡보','반등'],key='int_reg')
            part=b.selectbox('구간',['검증','학습'],key='int_part')
            typ=c.selectbox('유형',['누적','D1미반영후'],key='int_type')
            h=d.selectbox('종료 거래일',[1,3,5] if typ=='누적' else [3,5],key='int_h_'+typ)
            view=stats[(stats['시장국면']==reg)&(stats['구간']==part)&(stats['유형']==typ)&(stats['기간']==h)]
            if not view.empty:
                st.dataframe(display_dataframe(view.reindex(columns=['섹터','ETF','방식','기간','표본수','신호수','비신호수','평균개선_pp','강세율개선_pp','상태'])),hide_index=True,use_container_width=True)
                with st.expander('후속 반응 연구 전체 필드'):
                    st.dataframe(display_dataframe(view),hide_index=True,use_container_width=True)
            else: st.info('선택한 조건의 표본이 없습니다.')
        else: st.info('공통 표본 부족 또는 연구 처리 실패')
        with st.expander('국내 종목 수급 관측 · 1/3/5/10일'):
            supply_df=pd.DataFrame(data.get('supply_observations',[]))
            if supply_df.empty: st.info('국내 수급 관측 자료 없음')
            else: st.dataframe(display_dataframe(supply_df),hide_index=True,use_container_width=True)

if tab_pattern.open:
    with tab_pattern:
        st.subheader("4가지 매매 패턴 · 연구 전용")
        st.caption(data.get("pattern_status","재스캔 필요"))
        st.caption("확정 일봉 기준. 장중 체결 신호 아님. 기존 점수·손절·목표·홈 진입 판정은 그대로 유지합니다.")
        ps=pd.DataFrame(data.get("pattern_summary",[]))
        if not ps.empty:
            st.dataframe(ps,hide_index=True,use_container_width=True)
        else:
            st.info("전략 연구 결과 없음 · 재스캔 필요")
        pr=pd.DataFrame(data.get("pattern_rows",[]))
        if not pr.empty and {"전략","패턴상태","전략검토상태"}<=set(pr.columns):
            a,b=st.columns(2)
            selected=a.selectbox("전략",["전체","돌파형","눌림목형","추세전환형","상대강세형"],key="pattern_choice")
            matched=b.checkbox("패턴 충족만",value=True,key="pattern_matched")
            pv=pr if selected=="전체" else pr[pr["전략"]==selected]
            if matched: pv=pv[pv["패턴상태"]=="패턴 충족"]
            if pv.empty: st.info("선택 조건에 해당하는 패턴 없음")
            else:
                fields=["섹터","종목명","전략","패턴상태","전략검토상태","전략기준가","전략손절가","전략저항목표","전략순손익비","3일수급강도_%","ETF강세","대표기업강세","전략검토사유"]
                st.dataframe(pv.reindex(columns=fields),hide_index=True,use_container_width=True)
            with st.expander("조건별 미충족·미산정 및 실제 위험가격 상세"):
                st.dataframe(pv,hide_index=True,use_container_width=True)
        st.caption("가설: 돌파=직전20일 고점 상향·거래량, 눌림=정배열·5일 조정 후 회복, 전환=20일 약세 후 20일선 회복, 상대강세=시장 조정 중 5·20일 RS. 실제 저항 없으면 목표 미산정. 보유 기간은 연구용 가설이며 검증 전입니다.")

if tab_backtest.open:
    with tab_backtest:
        st.subheader("가격 기반 통합 백테스트 · 연구 전용")
        st.caption(data.get("backtest_status","재스캔 필요"))
        st.caption("다음 거래일 시가 조건부 체결 · 실제 저항/지지 · 0.23%+1틱 · 1억원, 최대 10종목 · 동일봉 손절 우선")
        st.warning("현재 유니버스의 과거 가격 기반. 과거 수급·매크로·뉴스·100점 전체 전략은 미검증이며, 기존 연구 기간의 재사용입니다.")
        bsum=pd.DataFrame(data.get("backtest_summary",[]))
        if not bsum.empty:
            bp=st.selectbox("기간",["검증","학습"],key="bt_part_v1000")
            bm=st.selectbox("전략 비교",["패턴 단독","미국 동시강세"],key="bt_mode_v1000")
            bview=bsum[(bsum["구간"]==bp)&(bsum["방식"]==bm)]
            m1,m2,m3=st.columns(3)
            m1.metric('전략 수',int(bview['전략'].nunique()) if '전략' in bview else len(bview))
            m2.metric('청산 거래',int(pd.to_numeric(bview.get('청산수',pd.Series(dtype=float)),errors='coerce').fillna(0).sum()))
            m3.metric('미청산',int(pd.to_numeric(bview.get('미청산수',pd.Series(dtype=float)),errors='coerce').fillna(0).sum()))
            summary_cols=['전략','위험통과신호','체결수','청산수','승률_%','평균순수익률_%','PF','포트폴리오수익률_%','MDD_%','미청산수','표본상태']
            st.dataframe(display_dataframe(bview.reindex(columns=summary_cols)),hide_index=True,use_container_width=True)
            with st.expander('백테스트 요약 전체 지표'):
                st.dataframe(display_dataframe(bview),hide_index=True,use_container_width=True)
            eq=pd.DataFrame(data.get("backtest_equity",[]))
            if not eq.empty:
                e=eq[(eq["구간"]==bp)&(eq["방식"]==bm)]
                if not e.empty:
                    chart=e.pivot(index="date",columns="전략",values="평가자산").sort_index()
                    st.line_chart(chart/100_000_000*100-100)
                    st.caption("초기자본 대비 누적 수익률(%) · 낮은 보유비중과 기준선 차이 주의")
            with st.expander("백테스트 진단·거래 내역"):
                diagnostics=pd.DataFrame(data.get("backtest_diagnostics",[]))
                if not diagnostics.empty: st.dataframe(display_dataframe(diagnostics),hide_index=True,use_container_width=True)
                tr=pd.DataFrame(data.get("backtest_trades",[]))
                if not tr.empty:
                    selected_trades=tr[(tr["구간"]==bp)&(tr["방식"]==bm)]
                    st.dataframe(display_dataframe(selected_trades),hide_index=True,use_container_width=True)
                    if not selected_trades.empty:
                        st.download_button("선택 조건 거래 CSV",selected_trades.to_csv(index=False).encode('utf-8-sig'),"backtest_trades.csv","text/csv")
                else: st.info("청산 거래 없음")
        else: st.info("과거 OHLCV 및 처리 상태 확인 필요")
        st.divider()
        st.subheader("전략 개선 연구 · 개발 3구간")
        st.caption(data.get("optimization_status","재스캔 필요"))
        st.warning("기존 검증 구간은 이미 관찰한 기간입니다. 후보 선정은 개발 3구간만 사용하며 실제 배점/자동매매에 반영하지 않습니다.")
        sel=pd.DataFrame(data.get("optimization_selection",[]))
        if not sel.empty: st.dataframe(display_dataframe(sel.reindex(columns=['전략','정책','방식','상태','실제배점반영','자동매매'])),hide_index=True,use_container_width=True)
        comp=pd.DataFrame(data.get("optimization_comparison",[]))
        if not comp.empty:
            with st.expander("80개 고정 조합 및 선정 사유"):
                st.dataframe(display_dataframe(comp),hide_index=True,use_container_width=True)
        wf=pd.DataFrame(data.get("optimization_walkforward",[]))
        if not wf.empty:
            with st.expander("이전 개발 구간으로 선정한 다음 구간 성과"):
                st.dataframe(display_dataframe(wf),hide_index=True,use_container_width=True)
        folds=pd.DataFrame(data.get("optimization_folds",[]))
        if not folds.empty:
            with st.expander("개발 구간 상세 성과"):
                st.dataframe(display_dataframe(folds),hide_index=True,use_container_width=True)
        with st.expander("선정 후보 및 기준선 재현 거래"):
            opt_trades=pd.DataFrame(data.get("optimization_trades",[]))
            if opt_trades.empty: st.info('최적화 거래 자료 없음')
            else: st.dataframe(display_dataframe(opt_trades),hide_index=True,use_container_width=True)

if tab_forward.open:
    with tab_forward:
        st.subheader("모의투자 · 전진 검증 고정 계좌")
        st.caption("V920 후보 3개 + 기존 기준 4개 · 계좌별 1억원 · 최대 10종목 · 실제 주문 없음")
        st.warning("장 시작 전 기록한 계획만 이후 확정 OHLCV로 가상 정산합니다. 수급·매크로는 관측 기록이며 필터가 아닙니다.")
        st.caption("예약 실행은 기존 정책으로 자동 기록 · 저장 스냅샷 조회는 신규 매매를 생성하지 않음")
        st.info(status['운영상태'] + ' · ' + ledger_message)
        st.caption("인증 → 저장소 조회 → 계좌 초기화(최초 1회) → 신규 스캔 기록 → 검증 ZIP 다운로드")
        if ledger_password and not ledger_authorized:
            st.caption("왼쪽 사이드바에서 비밀번호를 입력하세요. 인증 전 ZIP에는 원장이 포함되지 않습니다.")
        if not ledger_password:st.code('QUANT_LEDGER_PASSWORD = "본인이 설정한 비밀번호"',language="toml")
        if ledger_store is not None:st.caption(ledger_store.kind)
        if not ledger_remote:st.caption("로컬 SQLite는 동일 서버 디스크에서만 보존됩니다. Cloud 재배포 전 JSON 백업 필수. 저장소 비밀번호가 필요합니다.")
        if ledger_store is not None and ledger_authorized and ledger_read_ok and ledger_checkpoint_ok and state is None:
            uploaded=st.file_uploader("이전 전진검증 JSON 복원 (빈 저장소만)",type=["json"],key="forward_restore_v1000")
            if uploaded is not None and st.button("기록 복원",key="forward_restore_btn_v1000"):
                try:
                    initialize(ledger_store,pd.Timestamp.now(tz="UTC"),uploaded.getvalue());st.rerun()
                except Exception as exc:st.error("복원 보류: "+type(exc).__name__)
            if st.button("새 전진 검증 시작 (기존 기록이 없을 때만)",key="forward_start_v1000"):
                try:
                    initialize(ledger_store,pd.Timestamp.now(tz="UTC"));st.rerun()
                except Exception as exc:st.error("초기화 보류: "+type(exc).__name__)
        if state is not None and ledger_authorized:
            st.caption(f"관측 {status['전진관측수']}건 · 대기 {status['대기수']}건 · 마지막 관측 {status['마지막관측'] or '아직 없음'}")
            render_review_download("모의계좌 포함 전체 검증 ZIP", "paper_full_review_v1000")
            st.caption(f"시작 {state['created']} · 정산완료 {state['last_session'] or '아직 없음'} · 저장버전 {ledger_rev}")
            st.download_button("전진검증 JSON 백업",lambda: dump_state(state),"forward_ledger_v1000.json","application/json",key="forward_backup_v1000",on_click="ignore")
            fs=pd.DataFrame(forward_summary(state))
            a,b,c=st.columns(3)
            a.metric("모의계좌",len(fs));b.metric("보유 건수",int(fs["보유수"].sum()));c.metric("청산 건수",int(fs["청산수"].sum()))
            st.dataframe(fs,hide_index=True,use_container_width=True)
            for key,title in [("plans","사전 기록 및 대기 계획"),("decisions","가상 체결·미체결 사유"),("trades","청산 매매일지"),("equity","일별 자산 기록"),("observations","시장 관측 이력"),("supply","실제 수급 관측 이력"),("sector_observations","산업 관측 이력"),("news_observations","뉴스 관측 이력"),("stock_observations","종목 점수 관측"),("etf_observations","ETF 구성 관측")]:
                exp=st.expander(title,key="paper_detail_101_"+key,on_change="rerun")
                if exp.open:
                    with exp:
                        rows=state[key]
                        if rows:st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
                        else:st.caption("기록 없음 · 미산정")
            positions=[{**p,"계좌":name} for name,a in state['accounts'].items() for p in a['positions'].values()]
            with st.expander("현재 모의 보유"):
                if positions:st.dataframe(pd.DataFrame(positions),hide_index=True,use_container_width=True)
                else:st.caption("보유 없음")
if tab_target.open:
    with tab_target:
        c1, c2, c3 = st.columns([1.2, 1.3, 0.9])
        with c1:
            sectors = ["전체"] + sorted(df_kr["섹터"].dropna().unique().tolist())
            sel_sec = st.selectbox("섹터 필터", sectors)
        with c2:
            status_opts = ["전체 (우선순위순)", "🧲 시총대비 매집 포착", "👑 최우선 & 🔥 발사대기", "📈 밴드 워킹", "📌 눌림목 감시(과열)", "👀 관심 관찰", "⚠️ 확인 대기·진입 보류"]
            sel_stat = st.selectbox("상태 필터", status_opts)
        with c3:
            limit_opt = st.selectbox("표시 개수", ["상위 15종목", "상위 30종목", "전체 보기"], index=0)

        view = df_kr.copy()
        only_ready=st.checkbox("진입 조건 통과 종목만",value=False)
        if only_ready:
            view=view[view.get("홈진입후보",pd.Series(False,index=view.index)).map(truth)]
        sort_target=st.selectbox("타깃 정렬",["기존 위험·상태 우선 + 신규점수","신규 종합점수","미국 산업 배점","기존 전략 점수"],key="v1000_target_sort")
        sort_col={"신규 종합점수":"통합점수","미국 산업 배점":"미국섹터배점12","기존 전략 점수":"기존통합점수"}.get(sort_target)
        if sort_col in view.columns: view=view.sort_values(sort_col,ascending=False,na_position="last")
        if sel_sec != "전체":
            view = view[view["섹터"] == sel_sec]
        if sel_stat == "🧲 시총대비 매집 포착":
            view = view[view.get("매집포착", pd.Series(False, index=view.index)).fillna(False)]
        elif sel_stat == "👑 최우선 & 🔥 발사대기":
            view = view[view["최종우선순위"].str.contains("최우선|발사 대기", na=False)]
        elif sel_stat == "📈 밴드 워킹":
            view = view[view["최종우선순위"].str.contains("밴드 워킹", na=False)]
        elif sel_stat == "📌 눌림목 감시(과열)":
            view = view[view["최종우선순위"].str.contains("눌림목", na=False)]
        elif sel_stat == "👀 관심 관찰":
            view = view[view["최종우선순위"].str.contains("관심 관찰", na=False)]
        elif sel_stat == "⚠️ 확인 대기·진입 보류":
            view = view[view["최종우선순위"].str.contains("확인 대기|진입 보류|미확인", na=False)]

        total_matched = len(view)
        if limit_opt == "상위 15종목":
            view = view.head(15)
        elif limit_opt == "상위 30종목":
            view = view.head(30)

        st.caption(f"조회 결과: {len(view)}/{total_matched}종목 표시 (단일 100점 만점 기준)")
        with st.expander("진입 검토 · 비용차감 손익비 · 참고 가격 상한",expanded=False):
            st.caption("기존 1차 손익비 1.5 및 비용 경고 기준을 유지합니다. 비용차감 손익비는 참고용이며, 참고 가격 상한은 실제 과거 저항 기준 순손익비 1.5를 별도 가정한 값입니다. 주문가가 아니며 가격 변경 시 재산정해야 합니다.")
            st.dataframe(view.reindex(columns=["종목명","통합점수","진입검토상태","진입검토사유","비용차감손익비","진입위험_ATR","구조저항기준가격상한","가격상한사유"]),hide_index=True,use_container_width=True)
        st.dataframe(view.reindex(columns=['종목명','섹터','현재가','통합점수','수급상태상세','진입검토상태','진입검토사유','손익비']),hide_index=True,use_container_width=True)
        selected_target_code = str(st.session_state.get("target_chart_code", ""))
        if not view.empty:
            choices=view['종목코드'].astype(str).tolist()
            labels=dict(zip(choices,view['종목명'].astype(str)))
            detail_code=st.selectbox("상세 분석 종목",choices,format_func=lambda c: labels[c]+" ("+c+")",key="quant_target_detail_101")
            view=view[view['종목코드'].astype(str)==detail_code]
        for _, r in view.iterrows():
            code_str = str(r.get("종목코드", ""))
            name = str(r.get("종목명", code_str))
            sector = str(r.get("섹터", "-"))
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
            d1_color = "#e53935" if d1 > 0 else ("#42a5f5" if d1 < 0 else "inherit")
            turnover = _safe_int(r.get("거래대금_억"), 0)
            ma20_gap = _safe_float(r.get("20일선이격_%"))
            total_score = _safe_float(r.get("통합점수"))
            if total_score is None:
                total_score = _safe_float(r.get("타깃종합점수"))
            total_text = f"{total_score:.1f}/100점" if total_score is not None else "미산정"
            penalty = _safe_int(r.get("과열감점"), 0)
            rs20_v = _safe_float(r.get("종목RS20_%p"))
            rs_txt = f"{rs20_v:+.1f}%p ({r.get('종목RS등급', '-')})" if rs20_v is not None else "미확인"
            breakdown = (
                f"기술·자금 {_fmt_part(r.get('기술점수60'), 60)} (매집 {_fmt_part(r.get('거래대금매집점수15'), 15)}) · "
                f"RS {_fmt_part(r.get('개별RS점수5'), 5)} · 수급 {_fmt_part(r.get('수급점수15'), 15)} · "
                f"미·국 섹터연계 {_fmt_part(r.get('섹터점수20'), 20)} (확인 {r.get('섹터점수확인배점', 0)}/20) · 과열 {penalty}"
            )
            mcap_v = _safe_float(r.get("시총_억"))
            mcap_pct_1d = _safe_float(r.get("시총대비대금1일_%"))
            mcap_pct_3d = _safe_float(r.get("시총대비대금3일최대_%"))
            mcap_th_v = _safe_float(r.get("시총대비기준_%"))
            accum_lbl = str(r.get("매집패턴") or "특이 매집 없음")
            if mcap_v is not None and mcap_pct_1d is not None:
                mcap_str = f"{mcap_v/10000:.1f}조" if mcap_v >= 10000 else f"{mcap_v:,.0f}억"
                accum_line = f"시총 {mcap_str} · 시총대비 대금 <b>{mcap_pct_1d:.2f}%</b> · <b>{_esc(accum_lbl)}</b>"
            else:
                accum_line = f"거래대금 {turnover:,}억(3일 {_safe_float(r.get('거래대금3일배수'), 0.0):.2f}배) · <b>{_esc(accum_lbl)}</b>"
            pct_b = _safe_float(r.get("볼린저_%B"))
            vol_ratio = _safe_float(r.get("거래량배수"))
            stop_price = _safe_int(r.get("손절가"))
            target1 = _safe_int(r.get("목표가"))
            target2 = _safe_int(r.get("목표2가"))
            rr1 = _safe_float(r.get("손익비"))
            coverage_text = str(r.get("점수기준범위", "확인 범위 미확인"))
            us_score_value = _safe_float(r.get("미국섹터배점12"))
            us_score_text = f"{us_score_value:.2f}/12" if us_score_value is not None else "미산정"
            us_score_reason = str(r.get("미국배점미반영사유") or "미국 배점 미반영 사유 미기록")
            old_us_value = _safe_float(r.get("기존미국배점12"))
            old_us_text = f"{old_us_value:.2f}/12" if old_us_value is not None else "미반영"
            old_us_reason = str(r.get("기존미국배점미반영사유") or "기존 시차 신호 미활성")
            close_state = str(r.get("미국종가적용상태") or r.get("미국흐름상태") or "미국 종가 상태 미확인")
            lag_score = _safe_float(r.get("시차선행점수"))
            lag_score_text = f"{lag_score:.1f}/100" if lag_score is not None else "미산정"
            lag_reason_text = str(r.get("시차선행점수사유") or r.get("시차신호상태") or "시차 점수 미산정 사유 미기록")
            provisional_v = _safe_float(r.get("시차잠정점수"))
            observation_v = _safe_float(r.get("시차관찰점수"))
            provisional_text = f"{provisional_v:.1f}" if provisional_v is not None else "미산정"
            observation_text = f"{observation_v:.1f}" if observation_v is not None else "미산정"
            provisional_reason = str(r.get("시차잠정점수사유") or "잠정점수 미산정 사유 미기록")
            observation_reason = str(r.get("시차관찰점수사유") or "관찰점수 미산정 사유 미기록")
            price_text = f"{price:,}원" if price is not None else "가격 미확인"
            ma_text = f"{ma20_gap:+.2f}%" if ma20_gap is not None else "-"
            pct_text = f"{pct_b:.1f}%" if pct_b is not None else "-"
            vol_text = f"{vol_ratio:.2f}배" if vol_ratio is not None else "-"
            stop_text = f"{stop_price:,}원" if stop_price is not None else "미산정"
            target_text = f"{target1:,}원" if target1 is not None else "미산정"
            target2_text = f"{target2:,}원" if target2 is not None else "미산정"
            rr_text = f"1 : {rr1:.2f}" if rr1 is not None else "미산정"
            link_rank_v = _safe_int(r.get("연계순위"))
            link_score_v = _safe_float(r.get("연계강도점수"))
            link_rank_text = (
                f"{link_rank_v}위 · {link_score_v:.0f}점"
                if link_rank_v is not None and link_score_v is not None
                else "미산정"
            )
            pos_info = calculate_position_size(r.get("기준진입가"), stop_price, capital_krw, risk_pct_cfg, max_weight_cfg)
            pos_text = (
                f"권장 <b>{pos_info['권장주수']:,}주</b> ({pos_info['투입금액_원']//10000:,}만 · 비중 {pos_info['계좌비중_%']:.1f}%)"
                if pos_info.get("가능") else "수량 미산정"
            )
            cost_warn_tags = []
            if r.get("호가경계주의"):
                cost_warn_tags.append(f"⚠️ 호가경계(1틱 {_safe_float(r.get('1틱비중_%'), 0.0):.2f}%)")
            if r.get("비용비중경고"):
                cost_warn_tags.append(f"⚠️ 비용/1R {_safe_float(r.get('비용대비1R비중_%'), 0.0):.0f}%")
            cost_warn_html = (" · <span style='color:#d97706;font-weight:700;'>" + " ".join(cost_warn_tags) + "</span>") if cost_warn_tags else ""

            st.markdown(
                f"""
                <div class="stock-card {card_cls}">
                    <div class="card-top">
                        <span>[{_esc(sector)}] {_esc(name)} <span style="font-size:0.75rem;color:#6b7280;">{_esc(code_str)}</span></span>
                        {badge_html}
                    </div>
                    <div class="card-main">
                        <b>{price_text}</b> (<span style="color:{d1_color};font-weight:700;">{d1:+.2f}%</span> · 5일 {d5:+.1f}%) &nbsp;|&nbsp;
                        <b>종합 {total_text}</b> · 미국 {us_score_text}
                    </div>
                    <div class="card-meta">
                        배점: {breakdown}<br>
                        수급: <b>{_esc(r.get('수급상태상세','미확인'))}</b> · 진입: {_esc(r.get('진입검토상태'))}<br>
                        {_esc(r.get('진입검토사유'))} · 위험: {_esc(r.get('위험주의'))}
                    </div>
                    <div class="card-plan">
                        🛡️ 손절 {stop_text} · 목표1 {target_text} · 목표2 {target2_text} · 손익비 {rr_text} &nbsp;|&nbsp; ⚖️ {pos_text}{cost_warn_html}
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
                risk_exp=st.expander("🛡️ 손절·목표가 및 위험 시나리오",key="target_risk_101_"+code_str,on_change="rerun")
                if risk_exp.open:
                    with risk_exp:
                        p1, p2, p3, p4 = st.columns(4)
                        p1.metric("참고 손절", stop_text, f"{_safe_float(r.get('손절_%')):.2f}%" if _safe_float(r.get('손절_%')) is not None else None)
                        p2.metric("목표 1 · 저항/1.5R", target_text, f"+{_safe_float(r.get('목표_%')):.2f}%" if _safe_float(r.get('목표_%')) is not None else None)
                        p3.metric("목표 2 · 2R", target2_text, f"+{_safe_float(r.get('목표2_%')):.2f}%" if _safe_float(r.get('목표2_%')) is not None else None)
                        p4.metric("목표 1 손익비", rr_text, str(r.get("리스크상태", "-")))
                        entry_price = _safe_int(r.get('기준진입가'))
                        atr_value = _safe_float(r.get('ATR14'))
                        tick_w = _safe_int(r.get('호가단위_원'))
                        tick_p = _safe_float(r.get('1틱비중_%'))
                        est_c = _safe_float(r.get('예상왕복비용_%'))
                        c_1r = _safe_float(r.get('비용대비1R비중_%'))
                        st.caption(
                            f"기준 진입가: {f'{entry_price:,}원' if entry_price is not None else '미산정'} · "
                            f"ATR14: {atr_value if atr_value is not None else '-'} · "
                            f"호가단위: {f'{tick_w:,}원({tick_p:.2f}%)' if tick_w is not None and tick_p is not None else '-'} · "
                            f"예상왕복비용: {f'{est_c:.2f}% (1R 대비 {c_1r:.1f}%)' if est_c is not None and c_1r is not None else '-'}"
                        )
                        if pos_info.get("가능"):
                            cap_note = " (단일종목 비중 상한 적용)" if pos_info.get("비중제한적용") else ""
                            st.write(
                                f"**⚖️ ATR 포지션 사이징 ({int(capital_man):,}만 원 · 리스크 {risk_pct_cfg:.2f}%):** "
                                f"권장 **{pos_info['권장주수']:,}주** · 투입 약 **{pos_info['투입금액_원']:,}원** "
                                f"(계좌 비중 **{pos_info['계좌비중_%']:.1f}%**) · 손절 시 예상손실 **{pos_info['예상손실_원']:,}원**{cap_note}"
                            )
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

            detail_exp=st.expander(f"🔍 {name} 점수·수급·시차 세부 내역",key="target_detail_101_"+code_str,on_change="rerun")
            if detail_exp.open:
                with detail_exp:
                    render_score_detail(r)
                    st.caption(f"미국 기준: {r.get('미국배점기준시각') or r.get('미국확정종가시각')} · {close_state} · {us_score_reason}")
                    st.caption(f"기존 비교 점수: {r.get('기존통합점수')} · 기존 미국: {old_us_text} · {old_us_reason}")
                    st.caption(f"시차: {lag_score_text} · {lag_reason_text} · 잠정: {provisional_text} ({provisional_reason}) · 관찰: {observation_text} ({observation_reason})")
                    st.caption(f"20일선 이격 {ma_text} · %B {pct_text} · 거래량 {vol_text} · 20일 RS {rs_txt} · 기존 1일 연계 {link_rank_text}")
                    st.caption(f"시총 {_esc(mcap_v)}억 · 시총 대비 거래대금 1일 {_esc(mcap_pct_1d)}% · 3일 최대 {_esc(mcap_pct_3d)}% · 기준 {_esc(mcap_th_v)}% · {accum_lbl}")

            if selected_target_code == code_str:
                with st.container(border=True):
                    render_stock_chart(code_str, r, charts_map, key_prefix="target_chart", delay_map=delay_map)

if tab_chart.open:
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
            m1.metric("현재가", f"{_safe_int(row.get('현재가')):,}원" if _safe_int(row.get("현재가")) is not None else "미산정", f"{_safe_float(row.get('1일등락_%')):+.2f}%" if _safe_float(row.get("1일등락_%")) is not None else None)
            score_value = _safe_float(row.get("통합점수"))
            m2.metric("최종 총점", f"{score_value:.1f} / 100점" if score_value is not None else "미산정", f"확인 {row.get('점수커버리지_점', 0)}/100점")
            m3.metric("손익비", f"1 : {row.get('손익비', '-')}", f"목표 1 {_safe_float(row.get('목표_%')):+.1f}%" if _safe_float(row.get("목표_%")) is not None else None)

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
            render_stock_chart(code, row, charts_map, key_prefix="chart_tab", delay_map=delay_map)
            st.markdown(f"##### 📋 {row['종목명']} 100점 세부 내역")
            render_score_detail(row)

if tab_news.open:
    with tab_news:
        a,b=st.columns(2)
        if a.button("뉴스만 갱신 · 조회 전용",key="news_only_101",use_container_width=True):
            try:
                get_cached_news_v1000.clear()
                with st.spinner("뉴스만 수집 중..."):
                    st.session_state['quant_news_display_101']=get_cached_news_v1000()
            except Exception as exc: st.error("뉴스 조회 실패: "+type(exc).__name__)
        if b.button("저장 스냅샷 뉴스로 복귀",key="news_revert_101",use_container_width=True):
            st.session_state.pop('quant_news_display_101',None)
        display_news=st.session_state.get('quant_news_display_101')
        if display_news is not None:
            df_kr_main=pd.DataFrame(display_news.get('kr_main_news',[]))
            df_kr_policy=pd.DataFrame(display_news.get('kr_policy_news',[]))
            df_us_news=pd.DataFrame(display_news.get('us_news',[]))
            st.caption("별도 뉴스 조회: "+str(display_news.get('fetched_at','미확인'))+" · 점수·모의계좌·연구 저장본 불변")
        else: st.caption("스냅샷 뉴스 기준: "+str(data.get('news_updated_at','미확인')))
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
                            <div class="news-title"><a href="{_safe_url(r.get('링크'))}" target="_blank" rel="noopener noreferrer" >{_esc(r.get('제목'))}</a></div>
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
                            <div class="news-title"><a href="{_safe_url(r.get('링크'))}" target="_blank" rel="noopener noreferrer" >{_esc(r.get('제목'))}</a></div>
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
                            <div class="news-title"><a href="{_safe_url(r.get('링크'))}" target="_blank" rel="noopener noreferrer" >{_esc(ko_title)}</a></div>
                            <div class="news-sub">원문: {_esc(r.get('헤드라인', ''))}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            else:
                st.info("수집된 미국 뉴스가 없습니다.")

if tab_supply.open:
    with tab_supply:
        sup_mode = st.radio(
            "수급·미장 보기",
            ["🏆 국내 섹터 수급·순환매", "📊 종목별 국내 수급", "🇺🇸 미국 섹터 선행", "🌙 야간선물·VIX·미장"],
            horizontal=True,
            label_visibility="collapsed",
        )
        ss = pd.DataFrame(data.get("supply_stocks", []))
        sc = pd.DataFrame(data.get("supply_sectors", []))

        if sup_mode == "🏆 국내 섹터 수급·순환매":
            st.subheader("국내 섹터 수급 · 미국 산업 흐름")
            st.caption(
                "현행 종목 점수는 미국 산업 12점 + 국내 섹터 8점 체계입니다. "
                "아래 표는 두 점수의 원천과 검증 상태를 함께 보여줍니다. "
                "구형 미국 60점·국내 40점·통합 100점 필드는 현행 종목 점수에 사용하지 않습니다."
            )
            flow_view = sector_flow.copy() if not sector_flow.empty else pd.DataFrame(columns=["섹터"])
            domestic_cols = [
                "섹터", "국내섹터수급점수", "가격순환점수", "순환점수",
                "섹터순환점수출처", "수급확인", "섹터외인강도_%", "섹터기관강도_%",
                "거래대금점유율변화배수", "순환단계", "국내섹터점수40",
                "미국선행연계점수60", "섹터연계점수", "섹터연계점수구분",
                "연계순위", "연계강도점수", "연계등급"
            ]
            if not sc.empty:
                domestic = sc.reindex(columns=domestic_cols).copy()
                def _domestic8(r):
                    raw = _safe_float(r.get("국내섹터수급점수"))
                    if raw is not None:
                        return round(min(8.0, max(0.0, raw / 35.0 * 8.0)), 2)
                    rotation = _safe_float(r.get("가격순환점수"))
                    if rotation is None:
                        rotation = _safe_float(r.get("순환점수"))
                    if rotation is None:
                        return None
                    source = str(r.get("섹터순환점수출처") or "")
                    denom = 80.0 if "가격 순환" in source else 100.0
                    return round(min(8.0, max(0.0, rotation / denom * 8.0)), 2)
                def _domestic8_reason(r):
                    raw = _safe_float(r.get("국내섹터수급점수"))
                    if raw is not None:
                        return "외인·기관 강도, 거래대금 점유율 변화, 매수 확산을 종합해 산출"
                    rotation = _safe_float(r.get("가격순환점수"))
                    if rotation is None:
                        rotation = _safe_float(r.get("순환점수"))
                    if rotation is not None:
                        return f"국내 수급 표본 부족으로 {r.get('섹터순환점수출처') or '가격 순환 지표'}를 대체 사용해 8점 환산"
                    return f"국내 수급 미확인({r.get('수급확인') or '표본 미확인'}); 가격 순환 지표도 없어 8점 미산정"
                domestic["국내섹터배점8"] = domestic.apply(_domestic8, axis=1)
                domestic["국내섹터배점8사유"] = domestic.apply(_domestic8_reason, axis=1)
                flow_view = flow_view.merge(
                    domestic[["섹터", "국내섹터수급점수", "국내섹터배점8", "국내섹터배점8사유",
                              "수급확인", "섹터외인강도_%", "섹터기관강도_%",
                              "거래대금점유율변화배수", "순환단계", "국내섹터점수40",
                              "미국선행연계점수60", "섹터연계점수", "섹터연계점수구분",
                              "연계순위", "연계강도점수", "연계등급"]],
                    on="섹터", how="left"
                )
            else:
                flow_view["국내섹터배점8"] = None
                flow_view["국내섹터배점8사유"] = "국내 섹터 수급 자료가 생성되지 않음"
            flow_view["미국흐름배점12"] = pd.to_numeric(flow_view.get("미국흐름배점12"), errors="coerce")
            flow_view["국내섹터배점8"] = pd.to_numeric(flow_view.get("국내섹터배점8"), errors="coerce")
            flow_view["현재섹터기여점수20"] = flow_view[["미국흐름배점12", "국내섹터배점8"]].sum(axis=1, min_count=1)
            flow_view["현재섹터확인배점20"] = (
                flow_view["미국흐름배점12"].notna().astype(int) * 12
                + flow_view["국내섹터배점8"].notna().astype(int) * 8
            )
            flow_view["미국배점설명"] = flow_view.apply(
                lambda r: (
                    f"추세 {(_safe_float(r.get('미국추세배점5'),0) or 0):.2f}/5 · "
                    f"확산 {(_safe_float(r.get('미국확산배점3'),0) or 0):.2f}/3 · "
                    f"시차 {(_safe_float(r.get('미국시차배점2'),0) or 0):.2f}/2 · 예약 0/2"
                    if _safe_float(r.get("미국흐름배점12")) is not None
                    else str(r.get("미국흐름상태") or "미국 확정 종가·필수 입력 부족")
                ), axis=1
            )
            _truth = lambda v: str(v).strip().lower() in {"true", "1", "yes"} if pd.notna(v) else False
            flow_view["미국후속검증상태"] = flow_view.get("미국연계검증", pd.Series(False, index=flow_view.index)).map(
                lambda v: "PASS" if _truth(v) else "미통과·관찰"
            )
            flow_view["누적반응상태"] = flow_view.get("흐름누적검증통과", pd.Series(False, index=flow_view.index)).map(
                lambda v: "PASS" if _truth(v) else "미통과·연구용"
            )
            flow_view["첫날미반영지연상태"] = flow_view.get("흐름지연검증통과", pd.Series(False, index=flow_view.index)).map(
                lambda v: "PASS" if _truth(v) else "미통과·연구용"
            )
            flow_view["시차점수판정"] = flow_view.apply(
                lambda r: (
                    f"{_safe_float(r.get('미국시차배점2'),0) or 0:.2f}/2"
                    if _safe_float(r.get("미국시차배점2")) is not None
                    else "미산정"
                ), axis=1
            )
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("미국 산업 배점", f"{flow_view['미국흐름배점12'].notna().sum()}/{len(flow_view)}")
            m2.metric("국내 섹터 배점", f"{flow_view['국내섹터배점8'].notna().sum()}/{len(flow_view)}")
            m3.metric("누적 반응 통과", f"{int(flow_view.get('흐름누적검증통과', pd.Series(False,index=flow_view.index)).fillna(False).sum())}/{len(flow_view)}")
            m4.metric("첫날 미반영 지연 통과", f"{int(flow_view.get('흐름지연검증통과', pd.Series(False,index=flow_view.index)).fillna(False).sum())}/{len(flow_view)}")
            sort_choice = st.selectbox(
                "섹터 정렬",
                ["미국 산업 배점", "국내 섹터 배점", "현재 섹터 기여점수", "미국 후속 검증 신뢰도"],
                key="v1000_sector_sort"
            )
            sort_field = {
                "미국 산업 배점": "미국흐름배점12",
                "국내 섹터 배점": "국내섹터배점8",
                "현재 섹터 기여점수": "현재섹터기여점수20",
                "미국 후속 검증 신뢰도": "연계강도점수",
            }[sort_choice]
            if sort_field in flow_view:
                flow_view = flow_view.sort_values(sort_field, ascending=False, na_position="last")
            display_cols = [
                "섹터", "미국흐름배점12", "미국추세배점5", "미국확산배점3", "미국시차배점2",
                "미국배점설명", "미국배점품질", "미국배점기준시각", "국내섹터배점8", "국내섹터배점8사유",
                "현재섹터기여점수20", "현재섹터확인배점20",
                "미국후속검증상태", "미국선행검증사유",
                "흐름누적선택기간", "누적반응상태", "흐름누적선택사유", "흐름누적검증사유",
                "흐름지연선택기간", "첫날미반영지연상태", "흐름지연선택사유", "흐름지연검증사유",
                "흐름미반영점수", "흐름미반영점수상태", "흐름미반영점수사유", "흐름격차Z", "흐름격차회귀계수",
                "시차신호상태", "시차선행점수사유", "ETF구성상태", "ETF가중분석사유"
            ]
            st.dataframe(display_dataframe(flow_view.reindex(columns=display_cols)), hide_index=True, use_container_width=True)
            with st.expander("구형 60/40·100점 연계 지표 (현행 종목 점수 미사용 · 비교용)"):
                st.warning("아래 구형 지표는 과거 전략 비교 및 호환을 위해 보존한 값입니다. 현재 타깃 점수에는 미국 12점 + 국내 8점만 사용합니다.")
                legacy_cols = [c for c in ["섹터", "미국선행연계점수60", "국내섹터점수40", "섹터연계점수", "섹터연계점수구분", "미국연계상태", "미국선행검증사유"] if c in flow_view.columns]
                if legacy_cols:
                    st.dataframe(display_dataframe(flow_view[legacy_cols]), hide_index=True, use_container_width=True)
            if not sc.empty:
                with st.expander("국내 섹터 수급 원천 데이터"):
                    raw_cols = [c for c in ["섹터", "수급확인", "국내섹터수급점수", "섹터외인강도_%", "섹터기관강도_%", "거래대금점유율변화배수", "순환단계"] if c in sc.columns]
                    st.dataframe(display_dataframe(sc[raw_cols]), hide_index=True, use_container_width=True)

        elif sup_mode == "📊 종목별 국내 수급":
            if not ss.empty:
                target_cols = [
                    "종목코드", "수급점수15", "국내섹터배점8", "미국섹터배점12",
                    "통합점수", "점수커버리지_점", "미국배점미반영사유", "국내섹터배점8사유"
                ]
                target = df_kr.reindex(columns=target_cols).drop_duplicates("종목코드")
                view_supply = ss.merge(target, on="종목코드", how="left", suffixes=("", "_target"))
                x, y = st.columns(2)
                with x:
                    sf = st.selectbox("수급 섹터", ["전체"] + sorted(ss["섹터"].dropna().unique().tolist()), key="supply_stock_sector")
                with y:
                    mode = st.selectbox(
                        "정렬 기준",
                        ["개별 수급 점수15", "외인 3일 강도", "기관 3일 강도", "당일 거래량 배수", "3일 거래량 배수", "거래대금"],
                        key="supply_stock_sort"
                    )
                fields = {
                    "개별 수급 점수15": "수급점수15", "외인 3일 강도": "외인강도_%",
                    "기관 3일 강도": "기관강도_%", "당일 거래량 배수": "당일거래량배수",
                    "3일 거래량 배수": "거래량배수", "거래대금": "거래대금_억"
                }
                view_supply = view_supply.copy() if sf == "전체" else view_supply[view_supply["섹터"] == sf].copy()
                view_supply = view_supply.sort_values(fields[mode], ascending=False, na_position="last")
                def _stock_supply_reason(r):
                    if _safe_float(r.get("수급점수15")) is not None:
                        return "외인·기관 3거래일 수급과 가격 기준일 정합성이 확인되어 15점 배점 산출"
                    detail = r.get("수급오류요약") or r.get("수급상태상세") or r.get("수급상태")
                    return str(detail or "외인·기관 수급 표본 또는 가격 기준일 정합성 부족")
                view_supply["수급점수15사유"] = view_supply.apply(_stock_supply_reason, axis=1)
                display_cols = [
                    "종목명", "섹터", "수급점수15", "외인3일", "기관3일", "외인강도_%",
                    "기관강도_%", "당일거래량배수", "거래량배수", "거래대금_억",
                    "국내섹터배점8", "미국섹터배점12", "통합점수", "점수커버리지_점",
                    "수급상태상세", "수급점수15사유", "미국배점미반영사유", "국내섹터배점8사유"
                ]
                st.dataframe(display_dataframe(view_supply.reindex(columns=display_cols)), hide_index=True, use_container_width=True)
                with st.expander("구형 종목 수급연계 100점 (현행 종목 점수 미사용 · 비교용)"):
                    st.caption("현재 타깃 점수는 개별 수급 15점과 미국 12점·국내 섹터 8점으로 계산합니다. 아래는 구형 비교 필드입니다.")
                    legacy_stock_cols = [c for c in ["종목명", "섹터", "수급연계점수", "수급연계구분", "국내수급점수", "미국선행연계점수60", "섹터연계점수"] if c in view_supply.columns]
                    if legacy_stock_cols:
                        st.dataframe(display_dataframe(view_supply[legacy_stock_cols]), hide_index=True, use_container_width=True)
                with st.expander("⚠️ 수급 미확인·기준일 진단"):
                    diag_cols = ["섹터", "종목명", "가격기준일", "수급기준일", "수급응답최신일", "수급지연거래일", "수급출처", "수급상태", "수급오류요약"]
                    st.dataframe(display_dataframe(view_supply.loc[~view_supply["수급비교가능"].fillna(False), [c for c in diag_cols if c in view_supply.columns]]), hide_index=True, use_container_width=True)

        elif sup_mode == "🇺🇸 미국 섹터 선행":
            leaders = pd.DataFrame(data.get("us_sector_leaders", []))
            st.markdown("##### 🇺🇸 미국 섹터 선행 점수 · 한국 후속 연계 검증")
            st.caption(
                "미국 대표기업 바스켓의 확정 종가를 한국 다음 거래일의 같은 섹터 수익률과 직접 매칭합니다. "
                "미국 강세 신호는 바스켓 +0.5% 이상, SPY 대비 +0.3%p 이상, 상승 기업 비율 60% 이상입니다. "
                "한국 후속 강세는 연결된 한국 거래일 섹터 수익률 양수, 국내 상승 종목 비율 50% 이상, "
                "그리고 당사 추적 국내 종목 유니버스 평균보다 +0.2%p 이상 강한 경우입니다. "
                "이 기준선은 KOSPI/KOSDAQ 공식 지수가 아닌 관심 종목 유니버스의 동일가중 평균입니다. "
                "신호일의 후속 강세율은 비신호일의 후속 강세율과 비교합니다. "
                "학습·검증 구간 모두에서 개선되고 국내 초과수익도 확인된 경우에만 미국 연계 점수를 반영합니다. "
                "위 설명은 기존 1일 검증과 3·5일 누적 진단입니다. 정확 시차 1~5일 검증은 신규 미국 배점에서 최대 2점으로 사용합니다."
            )
            if delay_map:
                st.markdown("**신규: 미국→한국 시차별 선행 신호**")
                st.caption("1일차=미국 신호 이후 첫 한국 거래일. 학습 구간에서 한 시차를 선택하고 이후 검증 및 워크포워드 2구간 이상에서 확인. 이미 국내 반응이 발생한 신호는 제외합니다.")
                delay_table = pd.DataFrame([{"섹터": k, **{f: v.get(f) for f in ("시차선행점수", "시차선행점수사유", "시차유효일", "시차유효일사유", "시차경과일", "시차검증통과", "시차점수반영", "시차검증개선_pp", "시차신호상태", "시차관찰기준일", "시차잠정점수", "시차잠정점수사유", "시차관찰점수", "시차관찰점수사유", "시차추세지속일", "시차갱신유형", "시차장기표본수", "시차기본검증통과", "시차워크포워드유효구간", "시차워크포워드통과구간", "시차미국20일상대_%p", "ETF구성상태", "ETF가중분석사유", "ETF가중표본수", "ETF가중1일_%", "ETF가중5일_%", "ETF가격20일_%", "ETF가격비중커버리지_%")}} for k,v in delay_map.items()])
                st.dataframe(display_dataframe(delay_table.sort_values("시차선행점수", ascending=False, na_position="last")), hide_index=True, use_container_width=True)
                flow_cols = ["흐름미국추세점수","흐름추세상태","흐름미국5일상대_%p","흐름한국5일상대_%p","흐름격차Z","흐름미반영점수","흐름미반영점수사유","흐름누적선택기간","흐름누적선택사유","흐름누적검증통과","흐름누적검증사유","흐름지연선택기간","흐름지연선택사유","흐름지연검증통과","흐름지연검증사유","흐름누적통과구간","흐름지연통과구간","흐름배점반영"]
                st.markdown("**신규 연구: 중기 추세 · 누적/지연 후속 반응**")
                st.caption("첫날 미반영 이후는 첫날 강세 기준 미충족 시 2일차부터의 종가 수익률입니다. 0.2%p 비용 가정·워크포워드 검증. 기존에 검토한 기간을 재사용하므로 신규 점수는 실제 배점 제외.")
                st.dataframe(display_dataframe(pd.DataFrame([{"섹터":k, **{f:v.get(f) for f in flow_cols}} for k,v in delay_map.items()])),hide_index=True,use_container_width=True)
                all_rows = lead_rows(list(delay_map.values()))
                st.download_button("전체 섹터 통합 시차 검증 CSV", pd.DataFrame(all_rows).to_csv(index=False).encode("utf-8-sig"), "lead_lag_all_v1000.csv", "text/csv")
                st.caption("ETF 구성 이력 CSV가 있으면 미국 소재 기업의 비중가중 강도를 별도 관찰합니다. ETF 관찰값은 종목 배점에 미반영합니다.")
                delay_sector = st.selectbox("정확 시차 검증 상세 섹터", list(delay_map), key="delay_sector_v1000")
                selected_delay = delay_map[delay_sector]
                rows_delay = []
                for item in selected_delay.get("시차일별검증", []):
                    for part in ("학습", "검증"):
                        rows_delay.append({"시차": item["시차"], "구간": part, **item[part]})
                if rows_delay:
                    st.dataframe(display_dataframe(pd.DataFrame(rows_delay)), hide_index=True, use_container_width=True)
                    st.caption("검증 결과로 최적 시차를 다시 선택하지 않습니다. 다른 시차의 검증값은 진단용입니다. 수익률은 국내 섹터 종가 대비 종가이며 체결 수익률이 아닙니다.")
                    st.download_button("정확 시차 검증 CSV", pd.DataFrame(rows_delay).to_csv(index=False).encode("utf-8-sig"), f"lead_lag_{delay_sector}.csv", "text/csv")
                else:
                    st.info("정확 시차 검증에 필요한 데이터가 부족합니다.")
                st.markdown("**누적 후속 반응 (진단용)**")
                st.dataframe(display_dataframe(pd.DataFrame(selected_delay.get("시차누적검증", []))), hide_index=True, use_container_width=True)
                st.markdown("**신규 연구: 누적 및 첫날 미반영 이후 검증**")
                st.dataframe(display_dataframe(pd.DataFrame(selected_delay.get("흐름검증상세", []))),hide_index=True,use_container_width=True)
                st.markdown("**워크포워드 검증 (순차 평가)**")
                st.dataframe(display_dataframe(pd.DataFrame(selected_delay.get("시차워크포워드", []))), hide_index=True, use_container_width=True)
            if leaders.empty:
                st.warning("미국 섹터 선행 데이터를 확보하지 못했습니다. 미국 ETF·대표기업 가격 이력을 확인하세요.")
            else:
                valid_leaders = leaders[leaders["미국선행점수"].notna()]
                top_linked = leaders[leaders["연계순위"].notna()].sort_values("연계순위")
                top_link_label = (
                    f"{top_linked.iloc[0]['섹터']} ({float(top_linked.iloc[0]['연계강도점수']):.0f}점)"
                    if not top_linked.empty else "-"
                )
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("미국→한국 연계 1위", top_link_label)
                c2.metric("기존 1일 검증 통과", f"{int(leaders['한국시차검증'].fillna(False).sum())}/{len(leaders)}섹터")
                c3.metric("선행점수 산출", f"{len(valid_leaders)}/{len(leaders)}")
                c4.metric("간접 프록시", f"{int((leaders['미국프록시등급'] == '간접').sum())}개")
                order = st.selectbox("정렬 기준", ["미국→한국 연계순위", "미국 선행점수", "미국 ETF 1일", "미국 ETF 3일", "미국 ETF 5일", "한국 시차 검증"], key="us_sector_lead_sort")
                sort_map = {"미국 선행점수": "미국선행점수", "미국 ETF 1일": "미국ETF1일_%", "미국 ETF 3일": "미국ETF3일_%", "미국 ETF 5일": "미국ETF5일_%", "한국 시차 검증": "한국시차검증통과종목수"}
                if order == "미국→한국 연계순위":
                    view = leaders.sort_values(["연계순위", "연계강도점수"], ascending=[True, False], na_position="last")
                else:
                    view = leaders.sort_values(sort_map[order], ascending=False, na_position="last")
                cols = [
                    "연계순위", "섹터", "연계강도점수", "연계등급",
                    "미국선행순위", "미국선행점수", "미국선행상태",
                    "미국대표ETF", "미국ETF1일_%", "미국대표기업상대강도_1일_%p",
                    "미국대표기업상승비율_1일_%", "미국프록시등급",
                    "한국시차검증상태", "한국시차검증표본", "미국강세신호표본",
                    "미국검증강세신호표본", "미국검증후속강세율_%",
                    "미국검증기본강세율_%", "미국검증비신호후속강세율_%",
                    "미국검증강세개선_pp", "미국검증평균한국수익률개선_pp",
                    "미국검증평균한국초과수익개선_pp", "미국연계관찰등급",
                    "최근매칭한국유니버스대비_%p",
                    "미국바스켓최근수익률_%", "미국바스켓상대강도_%p",
                    "미국바스켓상승비율_%", "국내섹터최신성지연거래일",
                    "국내섹터최신성확인", "최근한국후속반응",
                    "미국신규세션점수반영", "미국데이터커버리지", "미국기준시각"
                ]
                st.dataframe(display_dataframe(view[[c for c in cols if c in view.columns]]), hide_index=True, use_container_width=True)
                with st.expander("섹터별 미국 대표기업 및 점수 산출 세부"):
                    selected_sector = st.selectbox("상세 섹터", leaders["섹터"].tolist(), key="us_lead_detail_sector")
                    detail_row = leaders[leaders["섹터"] == selected_sector].iloc[0]
                    st.caption(f"프록시 성격: {detail_row.get('미국프록시등급')} · {detail_row.get('미국프록시설명')}")
                    st.caption(f"한국 섹터 바스켓 검증: {detail_row.get('한국시차검증통과종목수')}/{detail_row.get('한국시차검증필요종목수')} · {detail_row.get('한국시차검증상태')}")
                    follow_cols = [
                        "한국시차검증표본", "미국강세신호표본", "미국검증강세신호표본",
                        "미국검증후속강세율_%", "미국검증기본강세율_%",
                        "미국검증비신호후속강세율_%", "미국검증강세개선_pp",
                        "미국검증신호일평균한국수익률_%", "미국검증비신호일평균한국수익률_%",
                        "미국검증평균한국수익률개선_pp",
                        "미국검증신호일평균한국초과수익률_%",
                        "미국검증비신호일평균한국초과수익률_%",
                        "미국검증평균한국초과수익개선_pp",
                        "미국연계관찰등급", "미국3일후속진단", "미국5일후속진단",
                        "최근매칭한국유니버스대비_%p", "국내유니버스벤치마크사용종목수",
                        "국내섹터최신성지연거래일", "국내섹터최신성확인",
                        "최근한국후속반응", "미국연계상태"
                    ]
                    def _fmt_horizon_diag(val):
                        if not isinstance(val, dict) or not val.get("표본"):
                            return "표본 없음"
                        kr_r = val.get("신호한국수익률_%")
                        kr_l = val.get("한국수익률개선_pp")
                        hit = val.get("후속양수익률_%")
                        return (
                            f"표본 {val.get('표본')} · 신호 {val.get('미국강세신호', 0)} · "
                            f"KR {f'{kr_r:+.2f}%' if kr_r is not None else '-'} "
                            f"(개선 {f'{kr_l:+.2f}%p' if kr_l is not None else '-'}, 양수 {f'{hit:.1f}%' if hit is not None else '-'})"
                        )

                    formatted_follow = {
                        k: (_fmt_horizon_diag(detail_row.get(k)) if k in ("미국3일후속진단", "미국5일후속진단") else detail_row.get(k))
                        for k in follow_cols
                    }
                    st.dataframe(
                        pd.DataFrame([formatted_follow]),
                        hide_index=True, use_container_width=True
                    )
                    st.markdown("**미국 대표기업 바스켓 구성 및 현재 강도**")
                    st.dataframe(display_dataframe(pd.DataFrame(detail_row.get("미국대표기업상세", []))), hide_index=True, use_container_width=True)
                    st.markdown("**미국→한국 연계 점수 세부 (100점 만점) & 미국 선행 점수 구성**")
                    jc1, jc2 = st.columns(2)
                    with jc1:
                        st.caption(f"연계 순위: {detail_row.get('연계순위', '-')}위 · 총 {detail_row.get('연계강도점수', '-')}점 ({detail_row.get('연계등급', '-')})")
                        st.json(detail_row.get("연계점수구성", {}))
                    with jc2:
                        st.caption(f"미국 선행 순위: {detail_row.get('미국선행순위', '-')}위 · 총 {detail_row.get('미국선행점수', '-')}점")
                        st.json(detail_row.get("점수구성", {}))
                st.info("주의: 미국 대표기업 바스켓의 추세·확산은 신규 후보 배점에 사용하지만, 미검증 후속 관계는 추가 가산하지 않습니다. 일부 섹터는 미국 상장 비교기업이 국내 산업과 완전히 일치하지 않는 간접 프록시일 수 있으므로 프록시 등급도 함께 확인하세요.")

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
                st.markdown("##### 📊 19대 섹터 선행 ETF & 미국 대표기업 (1일 등락)")
                etf_df = df_us[df_us["섹터"] != "매크로"][["섹터", "티커", "명칭", "현재가", "등락률_%"]]
                st.dataframe(display_dataframe(etf_df), use_container_width=True, hide_index=True)

if tab_lab.open or tab_legacy.open:
    with tab_lab:
        lab_mode = st.radio(
            "도구 선택",
            (["🔗 시차·이벤트 분석", "🧪 단기 백테스트 (후순위)"] if tab_legacy.open else ["🩺 통합 데이터 진단", "📚 연구자료 보관 진단", "💾 CSV 저장·종목확장"]),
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
                st.dataframe(display_dataframe(categories), hide_index=True, use_container_width=True)
            else:
                st.info("영역별 진단 자료가 없습니다.")

            st.markdown("##### 수정이 필요한 항목")
            with st.expander("‘미산정’ 표시 읽는 법"):
                st.markdown("""
            - **데이터 미확인:** 원천 가격·수급·기준일 입력을 받지 못함.
            - **미검증:** 학습·독립 검증·워크포워드 기준을 아직 통과하지 못함.
            - **조건 미충족:** 데이터는 있으나 강세·시차·수익률 조건이 맞지 않음.
            - **관찰 만료:** 사전에 정한 관찰 기간이 지남.
            - **국내 반영 확인:** 국내 섹터가 먼저 반응해 선행 관찰 대상에서 제외됨.
            - **이력 미제공:** ETF 과거 구성종목·비중처럼 원천 파일이 없어 계산할 수 없음.
            - **예약 0점:** 검증 전 배점을 의도적으로 반영하지 않은 것이며 결측이 아님.
            """)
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
                st.dataframe(display_dataframe(issue_view), hide_index=True, use_container_width=True)

            with st.expander("전체 검사 항목 보기"):
                checks = pd.DataFrame(dq.get("검사결과", []))
                if not checks.empty:
                    st.dataframe(display_dataframe(checks), hide_index=True, use_container_width=True)
                else:
                    st.info("검사 결과가 없습니다.")

            if not issues.empty:
                st.download_button(
                    "진단 문제 목록 CSV",
                    issues.to_csv(index=False).encode("utf-8-sig"),
                    "korea_quant_v1000_issues.csv",
                    "text/csv",
                    use_container_width=True,
                )
            if not categories.empty:
                st.download_button(
                    "영역별 진단 CSV",
                    categories.to_csv(index=False).encode("utf-8-sig"),
                    "korea_quant_v1000_data_health.csv",
                    "text/csv",
                    use_container_width=True,
                )
            st.info(
                "주의: PASS는 현재 스캔에서 정의된 구조·정합성 검사를 통과했다는 뜻입니다. "
                "미국→한국 선행성이 통과하지 않은 섹터는 오류로 취급하지 않고 WARN/미검증으로 남기며, "
                "실시간 외부 API의 장기 안정성이나 투자 성과를 보증하지 않습니다."
            )

        elif lab_mode == "📚 연구자료 보관 진단":
            st.subheader("기존 연구자료 보관·활용 진단")
            st.caption("현재 선택된 저장 스냅샷의 파일 목록과 연구자료 구성을 읽기 전용으로 확인합니다. 계산·저장·매매 원장은 변경하지 않습니다.")
            if not archive_mode or not archive or not isinstance(archive.get("manifest"), dict):
                st.warning("저장본 조회 모드가 아닙니다. 먼저 '저장 결과 갱신'을 눌러 Supabase에 보관된 스냅샷을 불러오세요.")
            else:
                manifest=archive["manifest"]
                inventory,category_summary,totals=manifest_inventory(manifest)
                m1,m2,m3,m4=st.columns(4)
                m1.metric("보관 파일",f"{totals['파일수']}개")
                m2.metric("고유 객체",f"{totals['고유객체수']}개")
                m3.metric("원본 용량",f"{totals['원본바이트']/1024/1024:.2f} MB")
                m4.metric("압축 용량",f"{totals['압축바이트']/1024/1024:.2f} MB")
                st.caption(f"저장본: {archive.get('path','-')} · 스캔: {manifest.get('scan_source',manifest.get('scan_utc','-'))} · 출처: {manifest.get('source','미확인')} · 릴리스: {manifest.get('release','미확인')}")
                st.info("아래 파일 목록은 저장 manifest에 기록된 메타데이터입니다. 개별 객체의 실제 압축 해제·SHA256 검증은 아래 무결성 검사를 실행해야 완료됩니다.")

                snap=snapshot_metrics(data,manifest)
                st.markdown("**현재 저장본의 종목·진단 범위**")
                q1,q2,q3,q4=st.columns(4)
                q1.metric("종목 행",snap['종목행수'])
                q2.metric("고유 종목",snap['고유종목수'])
                q3.metric("중복 행",snap['중복종목행수'])
                q4.metric("현재 진단",snap['진단판정'])
                st.caption(f"기준일 범위: {snap['기준일최초']} ~ {snap['기준일최종']} · 진단 PASS {snap['진단_PASS']} / WARN {snap['진단_WARN']} / FAIL {snap['진단_FAIL']}")
                st.dataframe(display_dataframe(snap['커버리지']),hide_index=True,use_container_width=True)

                st.markdown("**연구 영역별 보관 현황**")
                st.dataframe(display_dataframe(category_summary),hide_index=True,use_container_width=True)
                coverage=field_coverage(manifest)
                st.dataframe(display_dataframe(coverage),hide_index=True,use_container_width=True)
                with st.expander("파일별 보관 목록"):
                    visible_inventory=inventory.reindex(columns=['영역','파일','형식','원본_KB','압축_KB','SHA256'])
                    st.dataframe(display_dataframe(visible_inventory),hide_index=True,use_container_width=True)

                st.divider()
                st.markdown("**저장 객체 전체 무결성 검사**")
                st.caption("명시적으로 실행할 때만 저장 객체를 내려받아 압축 해제, 크기, SHA256, JSON/CSV 형식을 검사합니다. Supabase에 쓰기 작업은 하지 않습니다.")
                audit_key=archive.get('path')
                previous=st.session_state.get('research_audit_integrity_v102')
                if st.button("전체 객체 무결성 검사 실행",type="primary",use_container_width=True):
                    progress=st.progress(0.0,text="검사 준비 중...")
                    status_line=st.empty()
                    def _update_audit_progress(done,total):
                        progress.progress(done/total if total else 1.0,text=f"객체 확인 {done}/{total}")
                        status_line.caption(f"{done}/{total}개 고유 객체 검사 완료")
                    try:
                        checked=verify_archive_objects(remote_factory,manifest,on_progress=_update_audit_progress,max_workers=4)
                        st.session_state['research_audit_integrity_v102']={'manifest':audit_key,'rows':checked.to_dict('records')}
                    except Exception as exc:
                        st.error("무결성 검사 실패: "+type(exc).__name__+(" · "+str(exc)[:180] if str(exc) else ""))
                    progress.empty()
                    status_line.empty()
                    st.rerun()
                previous=st.session_state.get('research_audit_integrity_v102')
                if previous and previous.get('manifest')==audit_key:
                    checked=pd.DataFrame(previous.get('rows',[]))
                    passed=int(checked.get('검증',pd.Series(dtype=str)).eq('PASS').sum()) if not checked.empty else 0
                    failed=int(checked.get('검증',pd.Series(dtype=str)).eq('FAIL').sum()) if not checked.empty else 0
                    r1,r2,r3=st.columns(3)
                    r1.metric('검사 객체',len(checked))
                    r2.metric('정상',passed)
                    r3.metric('오류',failed)
                    if failed:
                        st.error('일부 저장 객체를 검증하지 못했습니다. 오류 항목을 확인하세요.')
                    else:
                        st.success('검사 대상 객체의 압축 해제·크기·SHA256 검증이 모두 통과했습니다.')
                    st.dataframe(display_dataframe(checked),hide_index=True,use_container_width=True)
                    st.download_button('무결성 검사 결과 CSV',checked.to_csv(index=False).encode('utf-8-sig'),'research_archive_integrity.csv','text/csv')
                st.caption("주의: 이 검사는 현재 선택된 저장 스냅샷 1건의 파일 무결성과 구성 확인입니다. 여러 날짜의 스냅샷을 결합한 시계열 연구는 다음 단계에서 별도로 구축합니다.")

        elif lab_mode == "🧪 단기 백테스트 (후순위)":
            st.caption("기존 기술패턴 단독 백테스트 (신규 시차 점수·과거 수급 제외). 신호일 확정 종가 평가 → 다음 거래일 시가 진입 → 1·3·5·10거래일 청산 (2026 매도세·수수료·슬리피지 반영). 단순 승률 외 1R 기준 순기댓값 E(R), 누적 Net R, 손익분기 승률을 함께 계산합니다.")
            options = {r[1]: r for r in universe}
            with st.form("backtest_v82"):
                codes = st.multiselect("검증 종목 (최대 10개)", list(options), format_func=lambda k: f"{options[k][3]} ({k})", default=list(options)[:2], max_selections=10)
                threshold = st.slider("기술 패턴 환산 최소 점수 (100점 만점)", 0, 100, 70)
                cost = st.number_input("왕복 비용 가정 (%) — 2026 국내 저비용 기준 0.33%", min_value=0.0, max_value=5.0, value=0.33, step=0.05)
                gap = st.number_input("다음날 최대 허용 갭 상승 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5)
                submit = st.form_submit_button("백테스트 실행", use_container_width=True)
            if submit and codes:
                with st.spinner("과거 일봉 수집 및 단기 신호 검증 중..."):
                    st.session_state["bt_v82"] = cached_backtest(tuple(options[c] for c in codes), float(cost), int(threshold), float(gap))
                    st.session_state["bt_params_v82"] = f"{', '.join(codes)} / 최소 {threshold}점 / 비용 {cost}% / 갭 {gap}%"
            bt = st.session_state.get("bt_v82")
            if bt is not None:
                st.caption(st.session_state.get("bt_params_v82", ""))
                st.dataframe(display_dataframe(pd.DataFrame(bt["summary"])), hide_index=True, use_container_width=True)
                st.dataframe(display_dataframe(pd.DataFrame(bt["coverage"])), hide_index=True, use_container_width=True)
                if bt["trades"]:
                    trades = pd.DataFrame(bt["trades"])
                    st.dataframe(display_dataframe(trades), hide_index=True, use_container_width=True)
                    st.download_button("백테스트 거래 CSV", trades.to_csv(index=False).encode("utf-8-sig"), "backtest_trades.csv", "text/csv")
                    st.markdown("**동일 기술신호: 미국 시차 신호 유무 조건부 비교**")
                    base, active = compare_technical_trades(bt["trades"], universe, delay_map)
                    st.caption(f"전체 기술 거래 {len(bt['trades'])}건 · 시차 검증 및 날짜 매칭 {len(base)}건 · 유효 시차 동반 {len(active)}건. 같은 체결·비용을 사용하며, 새 전략의 독립 포트폴리오 백테스트는 아닙니다.")
                    comparison = [{"조건": label, **r} for label, sample in (("시차 확인 가능한 기존 기술신호", base), ("유효 시차 동반 기술신호", active)) for r in summarize_backtest(sample)]
                    st.dataframe(display_dataframe(pd.DataFrame(comparison)), hide_index=True, use_container_width=True)
                    st.markdown("**신규 미국 흐름: 동일 시가 체결 비교 (연구)**")
                    fb,fs,fw=compare_flow_trades(bt["trades"],universe,delay_map)
                    st.caption("진입일 개장 전 미국 추세·확산 8점 중 5점 이상 vs 미만. 같은 기술 신호·시가 진입·거래비용. 사전에 고정한 후보 기준으로 완전한 신규 전략 백테스트는 아닙니다.")
                    st.dataframe(display_dataframe(pd.DataFrame([{"조건":label,"거래표본":len(sample),**r} for label,sample in (("전체 확인",fb),("강도 5/8 이상",fs),("5/8 미만",fw)) for r in summarize_backtest(sample)])),hide_index=True,use_container_width=True)
                    st.caption("현재 유니버스와 최대 800일 요청 이력 기준. 표본 부족·과거 구성종목 변경·거래비용을 고려해야 하며 결과는 탐색용입니다.")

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
                    "연계순위", "섹터", "연계강도점수", "연계등급", "미국연계검증", "미국선행검증사유", "미국바스켓표본",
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
                links_df = pd.DataFrame(links).sort_values(["연계순위", "연계강도점수"], ascending=[True, False], na_position="last")
                st.dataframe(display_dataframe(links_df[[c for c in summary_cols if c in links_df.columns]]), hide_index=True, use_container_width=True)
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
                            st.dataframe(display_dataframe(details[visible_cols]), hide_index=True, use_container_width=True)
            st.divider()
            st.markdown("##### 📰 뉴스·정책 이벤트 방향 후보")
            events = pd.DataFrame(data.get("events", []))
            if events.empty:
                st.info("시각 조건을 통과한 방향성 이벤트가 없습니다.")
            else:
                st.dataframe(display_dataframe(events[["구분", "제목", "관련섹터", "방향", "가감점", "경과시간", "근거키워드", "링크"]]), hide_index=True, use_container_width=True)
            with st.expander("뉴스·정책 공급원별 수집 진단"):
                news_diag = pd.DataFrame(data.get("news_diagnostics", []))
                if news_diag.empty:
                    st.info("뉴스 공급원 진단 데이터가 없습니다.")
                else:
                    st.dataframe(display_dataframe(news_diag), hide_index=True, use_container_width=True)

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

if tab_rank.open:
    with tab_rank:
        st.subheader("배점 기여도 · 부분 연구")
        st.caption(data.get("rank_research_status","재스캔 필요"))
        st.info("과거 전체 100점 재현이 아닙니다. 추세20·개별RS5·국내가격 대용8·미국 동시신호 대용8의 탐색 비교이며 현행 점수는 유지합니다.")
        audit=pd.DataFrame(data.get("rank_current_audit",[]))
        if not audit.empty:
            st.caption(f"현재 수급 기준일 일치: {int(audit['연구용당일수급확인'].sum())}/{len(audit)} · 기존 배점 산식 별도 유지")
            with st.expander("현재 배점 및 최신성 점검"):
                st.dataframe(audit,hide_index=True,use_container_width=True)
        rs=pd.DataFrame(data.get("rank_research_summary",[]))
        if not rs.empty:
            rp=st.selectbox("기간",["학습","재현"],key="rank_part_v1000")
            rn=st.selectbox("상위 종목 수",[5,10,20],key="rank_top_v1000")
            rank_view=rs[(rs["구간"]==rp)&(rs["상위N"]==rn)]
            rank_cols=['구간','방식','상위N','전체평가일','유효평가일','결과미확인일','평균순수익_%','동일후보평균_%','평균개선_%p','양수개선일비율_%','실제배점반영']
            st.dataframe(display_dataframe(rank_view.reindex(columns=rank_cols)),hide_index=True,use_container_width=True)
            st.caption("비중첩 5거래일 · 공통 후보 기준 · 0.33% 비용 가정 · 과거 재사용. 실제 포트폴리오 또는 실전 승인 아님.")
            with st.expander("기간별 상세 및 표본 제약"):
                st.dataframe(display_dataframe(pd.DataFrame(data.get("rank_research_meta",[]))),hide_index=True,use_container_width=True)
                rd=pd.DataFrame(data.get("rank_research_daily",[]))
                if not rd.empty: st.dataframe(display_dataframe(rd),hide_index=True,use_container_width=True)
                st.dataframe(display_dataframe(rank_view),hide_index=True,use_container_width=True)

        st.divider()
        st.subheader("단계별 종목 선정 · 연구용")
        st.caption(data.get("stage_status","재스캔 필요"))
        sr=pd.DataFrame(data.get("stage_summary",[]))
        if not sr.empty:
            st.info("동점 균등 기대는 동점 종목 중 무작위 선정의 기대값입니다. 실제 체결 또는 실전 승인 아님. 미충족 슬롯은 현금으로 처리합니다.")
            c1,c2,c3=st.columns(3)
            with c1: sp=st.selectbox("평가 구간",["학습","재현"],key="stage_part_v1000")
            with c2: sk=st.selectbox("선정 상한",[5,10,20],index=1,key="stage_top_v1000")
            with c3: stie=st.selectbox("동점 정책",["동점 균등 기대","코드 오름차순","코드 내림차순"],key="stage_tie_v1000")
            base=sr[(sr["구간"]==sp)&(sr["상위N"]==sk)&(sr["동점정책"]==stie)]
            stage_cols=['범위','구간','방식','동점정책','상위N','시장국면','전체평가일','유효평가일','평균순수익_%','평균개선_%p','평균투자비중_%','무투자일','표본상태','실제배점반영']
            st.dataframe(display_dataframe(base[base["범위"]=="전체"].reindex(columns=stage_cols)),hide_index=True,use_container_width=True)
            with st.expander("시장 국면별 결과 · 표본 수 주의"):
                st.dataframe(display_dataframe(base[base["범위"]=="국면별"].reindex(columns=stage_cols)),hide_index=True,use_container_width=True)
            with st.expander("기간별 선정 및 현금 비중"):
                sd=pd.DataFrame(data.get("stage_daily",[]))
                if not sd.empty: st.dataframe(display_dataframe(sd[(sd["구간"]==sp)&(sd["상위N"]==sk)&(sd["동점정책"]==stie)]),hide_index=True,use_container_width=True)
