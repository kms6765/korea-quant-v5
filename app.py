# -*- coding: utf-8 -*-
"""
📱 Korea Quant V8.1 Cloud — 단일 100점 정밀 채점 체계 & 모바일 통합판
"""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from v5_cloud_scanner import run_cloud_scan, KR_UNIVERSE, parse_universe_csv, run_backtest

st.set_page_config(
    page_title="Korea Quant V8.1",
    page_icon="📡",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 0.9rem; padding-bottom: 2.5rem; padding-left: 0.75rem; padding-right: 0.75rem; }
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
        background-color: #ffffff; border: 1px solid #dfe3e8; border-radius: 10px;
        padding: 10px 12px; margin-bottom: 5px; box-shadow: 0 1px 2px rgba(0,0,0,0.03);
    }
    .card-hot { border-left: 4px solid #d93025; }
    .card-wait { border-left: 4px solid #1a73e8; }
    .card-warn { border-left: 4px solid #f29900; }
    .card-gray { border-left: 4px solid #9aa0a6; }
    .card-top { display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: 0.96rem; gap: 6px; }
    .card-main { font-size: 0.85rem; color: #111827; margin-top: 5px; line-height: 1.45; }
    .card-meta { font-size: 0.78rem; color: #374151; margin-top: 3px; line-height: 1.45; }
    .card-plan {
        margin-top: 6px; padding: 5px 8px; background-color: #f3f6fa;
        border-radius: 6px; font-size: 0.77rem; color: #1f2937;
    }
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
def get_cached_scan_v81(universe) -> dict:
    return run_cloud_scan(universe)


@st.cache_data(ttl=3600, show_spinner=False, max_entries=6)
def cached_backtest(items, cost, threshold, gap):
    return run_backtest(items, cost, threshold, gap)


def _flow_text(value):
    return f"{int(value):+,}주" if pd.notna(value) else "미확인"


def _fmt_part(val, max_p):
    return f"{float(val):.1f}/{max_p}" if (val is not None and pd.notna(val)) else f"-/{max_p}"


def render_score_detail(row: pd.Series) -> None:
    details = row.get("점수상세", [])
    if isinstance(details, list) and len(details) > 0:
        ddf = pd.DataFrame(details)
        st.dataframe(ddf, use_container_width=True, hide_index=True)
        st.dataframe(pd.DataFrame([
            {"항목": "외국인 순매수", "1일": _flow_text(row.get("외인1일")), "3일": _flow_text(row.get("외인3일")), "5일": _flow_text(row.get("외인5일")), "강도(3일)": row.get("외인강도_%"), "수급점수": f"{row.get('외인점수')}/15"},
            {"항목": "기관 순매수", "1일": _flow_text(row.get("기관1일")), "3일": _flow_text(row.get("기관3일")), "5일": _flow_text(row.get("기관5일")), "강도(3일)": row.get("기관강도_%"), "수급점수": f"{row.get('기관점수')}/15"},
        ]), hide_index=True, use_container_width=True)
        tot_s = row.get("통합점수")
        tot_s = tot_s if pd.notna(tot_s) else row.get("패턴점수", "-")
        news_adj = row.get("뉴스정책가감점", 0) or 0
        st.caption(
            f"📌 최종 총점: **{tot_s} / 100점** ({row.get('점수기준범위', '100점 만점 기준')}) · "
            f"뉴스가감 `{news_adj:+.0f}점` | "
            f"가격기준 {row.get('기준일','-')} · 수급기준 {row.get('수급기준일','-')} ({row.get('수급출처','-')})"
        )
    else:
        st.caption("점수 세부 내역이 없습니다. 상단 [🔄 지금 다시 스캔]을 눌러주세요.")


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
        height=440,
        margin=dict(l=6, r=6, t=34, b=6),
        title=dict(text=f"{row.get('종목명', code)} ({code})", x=0.01, xanchor="left", font=dict(size=15)),
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        hovermode="x unified",
        plot_bgcolor="white", paper_bgcolor="white",
        uirevision=f"{key_prefix}_{code}",
    )
    fig.update_xaxes(type="category", nticks=7, showgrid=False, row=1, col=1)
    fig.update_xaxes(type="category", nticks=7, showgrid=False, row=2, col=1)
    fig.update_yaxes(tickformat=",", showgrid=True, gridcolor="#eeeeee", row=1, col=1)
    fig.update_yaxes(tickformat="~s", showgrid=True, gridcolor="#f2f2f2", row=2, col=1)
    st.plotly_chart(fig, use_container_width=True, key=f"{key_prefix}_{code}")


st.markdown("### 📡 Korea Quant V8.1 Cloud")

universe = tuple(KR_UNIVERSE)
with st.sidebar:
    st.header("관심종목 확장")
    st.caption("기본 55종목 + 추가 최대 45종목 CSV 업로드")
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
        get_cached_scan_v81.clear()
        st.rerun()

with st.spinner(f"{len(universe)}종목 단일 100점 정밀 채점·수급·메인뉴스 스캔 중..."):
    data = get_cached_scan_v81(universe)

with col_info:
    st.caption(f"업데이트: {data.get('updated_at', '-')}\n\n☁️ V8.1 · 단일 100점 만점 · 모바일·메인뉴스")

sig = data.get("index_signal", "")
sig_cls = "sig-green" if "🟢" in sig else ("sig-red" if "🔴" in sig else "sig-yellow")
corr = data.get("correlation", {})
st.markdown(
    f'<div class="signal-box {sig_cls}">{sig}<br>'
    f'<span style="font-size:0.79rem;font-weight:500;">🔗 20일 NQ=F vs KOSPI 참고 상관: {corr.get("상관계수_20일", "-")} ({corr.get("동조화판정", "")})</span></div>',
    unsafe_allow_html=True,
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

top_sec_name, top_sec_sub = "-", "수급 확인 중"
if not sc_df.empty and "섹터연계점수" in sc_df.columns:
    valid_sc = sc_df[sc_df["섹터연계점수"].notna()].sort_values("섹터연계점수", ascending=False)
    if not valid_sc.empty:
        r0 = valid_sc.iloc[0]
        top_sec_name = str(r0["섹터"])
        top_sec_sub = f"연계 {r0['섹터연계점수']:.0f}점 · {r0.get('순환단계','-')}"
elif not df_rank.empty:
    top_sec_name = str(df_rank.iloc[0]["섹터"])
    top_sec_sub = str(df_rank.iloc[0].get("순환단계", "-"))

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
            <div class="kpi-label">🔥 수급 1위 섹터</div>
            <div class="kpi-val">{top_sec_name}</div>
            <div class="kpi-sub">{top_sec_sub}</div>
        </div>
        <div class="kpi-box">
            <div class="kpi-label">📰 증시 메인뉴스</div>
            <div class="kpi-val">{main_news_cnt}건 수집</div>
            <div class="kpi-sub">{top_headline_src} 외 주요지</div>
        </div>
    </div>
    <div class="headline-strip">📰 <b>오늘의 메인:</b> {top_headline}</div>
    """,
    unsafe_allow_html=True,
)

if data.get("market_risk"):
    st.warning("🚨 시장 위험 경보: 신규 진입 후보를 위험 확인 대기로 분류했습니다.")
elif not data.get("market_known"):
    st.warning("⚠️ 주요 시장 지표 미확인: 최우선 타깃 승격을 보류합니다.")

coverage = data.get("coverage", {})
with st.expander(f"ℹ️ 분석 상태 ({coverage.get('valid',len(df_kr))}/{coverage.get('total',len(df_all))}종목 · 수급 {coverage.get('investor',0)}종목)"):
    st.caption("단일 100점 체계: 기술(75점) + 개별수급(15점) + 섹터·미국(10점) + 과열감점(0~-15점). 수급 미확인 시 확인된 만점 대비 100점 환산.")
    if not failed.empty:
        st.dataframe(failed[["섹터", "종목명", "데이터상태"]], hide_index=True, use_container_width=True)

if df_kr.empty:
    st.warning("분석 가능한 확정 일봉이 없습니다. [지금 다시 스캔]을 눌러주세요.")

tab_target, tab_chart, tab_news, tab_supply, tab_lab = st.tabs(
    ["🔥 타깃", "📈 차트", "📰 메인뉴스", "💰 수급·미장", "🧪 검증·설정"]
)

with tab_target:
    c1, c2 = st.columns(2)
    with c1:
        sectors = ["전체"] + sorted(df_kr["섹터"].dropna().unique().tolist())
        sel_sec = st.selectbox("섹터 필터", sectors)
    with c2:
        status_opts = ["전체 (우선순위순)", "👑 최우선 & 🔥 발사대기", "📈 밴드 워킹", "📌 눌림목 감시(과열)", "👀 관심 관찰", "⚠️ 확인 대기"]
        sel_stat = st.selectbox("상태 필터", status_opts)

    view = df_kr.copy()
    if sel_sec != "전체":
        view = view[view["섹터"] == sel_sec]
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
        code_str = str(r.get("종목코드"))
        prio = str(r.get("최종우선순위", ""))
        if "최우선" in prio:
            badge = f'<span class="badge-hot">{prio}</span>'
            card_cls = "card-hot"
        elif "발사 대기" in prio or "밴드 워킹" in prio:
            badge = f'<span class="badge-wait">{prio}</span>'
            card_cls = "card-wait"
        elif "눌림목" in prio:
            badge = f'<span class="badge-warn">{prio}</span>'
            card_cls = "card-warn"
        else:
            badge = f'<span class="badge-gray">{prio}</span>'
            card_cls = "card-gray"

        price = int(r["현재가"]) if pd.notna(r.get("현재가")) else 0
        d1 = r.get("1일등락_%", 0) or 0
        d5 = r.get("5일등락_%", 0) or 0
        d1_color = "#d93025" if d1 > 0 else ("#1a73e8" if d1 < 0 else "#111827")
        tv = int(r.get("거래대금_억", 0) or 0)
        ma20_gap = r.get("20일선이격_%", 0) or 0

        tot_val = r.get("통합점수")
        if tot_val is None or pd.isna(tot_val):
            tot_val = r.get("패턴점수", 0)
        pen_val = int(r.get("과열감점") or 0)
        pen_txt = f" · 과열{pen_val}" if pen_val < 0 else ""
        breakdown = f"기술 {_fmt_part(r.get('기술점수75'), 75)} · 수급 {_fmt_part(r.get('수급점수15'), 15)} · 섹터 {_fmt_part(r.get('섹터점수10'), 10)}{pen_txt}"

        stop_p = int(r["손절가"]) if pd.notna(r.get("손절가")) else 0
        stop_pct = r.get("손절_%", 0) or 0
        tgt_p = int(r["목표가"]) if pd.notna(r.get("목표가")) else 0
        tgt_pct = r.get("목표_%", 0) or 0
        rr = r.get("손익비", 0) or 0

        st.markdown(
            f"""
            <div class="stock-card {card_cls}">
                <div class="card-top">
                    <span>[{r.get('섹터')}] {r.get('종목명')} <span style="font-size:0.75rem;color:#6b7280;">{code_str}</span></span>
                    {badge}
                </div>
                <div class="card-main">
                    <b>{price:,}원</b> (<span style="color:{d1_color};font-weight:700;">{d1:+.2f}%</span> · 5일 {d5:+.1f}%) &nbsp;|&nbsp;
                    <b>총점 {float(tot_val):.1f} / 100점</b>
                </div>
                <div class="card-meta">
                    배점: {breakdown}<br>
                    20선 <b>{r.get('20일선위')}</b>({ma20_gap:+.1f}%) · 60선정배열 <b>{r.get('60일선정배열','-')}</b> · %B <b>{r.get('볼린저_%B')}%</b> · 거래량 <b>{r.get('거래량배수')}배</b> · 대금 {tv:,}억<br>
                    수급: <b>{r.get('수급상태상세','수급 미확인')}</b> · 미선행: <b>{r.get('미국선행ETF')}</b>
                </div>
                <div class="card-plan">
                    🛡️ 손절 <b>{stop_p:,}원</b> ({stop_pct:+.1f}%) &nbsp;|&nbsp;
                    🎯 목표 <b>{tgt_p:,}원</b> ({tgt_pct:+.1f}%) &nbsp;|&nbsp;
                    ⚖️ 손익비 <b>1 : {rr}</b>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        b1, b2 = st.columns(2)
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
            with st.expander("🔍 100점 세부 내역"):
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
        m2.metric("최종 총점", f"{row['패턴점수']} / 100점", f"기술 {row.get('기술점수75','-')}/75")
        m3.metric("손익비", f"1 : {row.get('손익비', '-')}", f"목표 {row.get('목표_%', 0):+.1f}%")

        st.info(
            f"**{row.get('수급상태상세', '-')}** | 🛡️ 손절: **{int(row.get('손절가', 0)):,}원 ({row.get('손절_%', 0):+.1f}%)** | "
            f"🎯 목표: **{int(row.get('목표가', 0)):,}원 ({row.get('목표_%', 0):+.1f}%)**"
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
                        <div class="news-meta"><b>[{r.get('중요도')}]</b> {r.get('섹터')} · {r.get('언론사')} · {r.get('발행시각')}</div>
                        <div class="news-title"><a href="{r.get('링크')}" target="_blank" style="text-decoration:none;color:#111827;">{r.get('제목')}</a></div>
                        <div class="news-sub">핵심어: {r.get('키워드', '-')}</div>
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
                        <div class="news-meta"><b>[{r.get('테마')} · {r.get('중요도')}]</b> {r.get('언론사', '-')} · {r.get('발행시각')}</div>
                        <div class="news-title"><a href="{r.get('링크')}" target="_blank" style="text-decoration:none;color:#111827;">{r.get('제목')}</a></div>
                        <div class="news-sub">핵심어: {r.get('키워드', '-')}</div>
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
                        <div class="news-meta"><b>[{r.get('섹터')} · {r.get('긴급도')}]</b> {r.get('언론사', '-')} · {r.get('발행시각')}</div>
                        <div class="news-title"><a href="{r.get('링크')}" target="_blank" style="text-decoration:none;color:#111827;">{ko_title}</a></div>
                        <div class="news-sub">원문: {r.get('헤드라인', '')}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.info("수집된 미국 뉴스가 없습니다.")

with tab_supply:
    sup_mode = st.radio(
        "수급·미장 보기",
        ["🏆 섹터 수급·순환매", "📊 종목별 수급·거래량", "🌙 야간선물·VIX·미장"],
        horizontal=True,
        label_visibility="collapsed",
    )
    ss = pd.DataFrame(data.get("supply_stocks", []))
    sc = pd.DataFrame(data.get("supply_sectors", []))

    if sup_mode == "🏆 섹터 수급·순환매":
        if not sc.empty:
            m1, m2, m3 = st.columns(3)
            m1.metric("수급 비교 가능", f"{int(ss['수급비교가능'].sum())}/{len(ss)}" if not ss.empty else "-")
            m2.metric("국내 섹터 확인", f"{sc['국내섹터수급점수'].notna().sum()}/{len(sc)}")
            m3.metric("미국 시차 충족", f"{int(sc['미국연계검증'].sum())}/{len(sc)}")

            sector_order = st.selectbox("섹터 정렬", ["국내+미국 연계", "국내 수급", "외인 수급", "기관 수급", "거래대금 비중", "기존 순환매"], key="supply_sector_sort")
            sortcols = {"국내+미국 연계": "섹터연계점수", "국내 수급": "국내섹터수급점수", "외인 수급": "섹터외인강도_%", "기관 수급": "섹터기관강도_%", "거래대금 비중": "거래대금점유율변화배수", "기존 순환매": "순환점수"}
            if sector_order == "국내+미국 연계":
                sc_view = sc.assign(_group=sc["섹터연계점수구분"].map({"시차 기준 충족": 0, "잠정": 1, "미산정": 2})).sort_values(["_group", "섹터연계점수"], ascending=[True, False], na_position="last").drop(columns="_group")
            else:
                sc_view = sc.sort_values(sortcols[sector_order], ascending=False, na_position="last")

            st.dataframe(
                sc_view[["섹터", "섹터연계순위", "섹터연계점수", "국내섹터수급점수", "섹터외인강도_%", "섹터기관강도_%", "미국등락률_%", "순환단계", "수급확인"]],
                hide_index=True, use_container_width=True,
            )
            with st.expander("🔍 섹터 점수 세부 내역 및 순환매 상세"):
                chosen = st.selectbox("섹터 선택", sc_view["섹터"].tolist(), key="supply_sector_detail")
                rr = sc_view.loc[sc_view["섹터"] == chosen].iloc[0]
                st.dataframe(pd.DataFrame([
                    {"항목": k, "획득": rr.get(f), "배점": mx}
                    for k, f, mx in [("외인 강도", "섹터외인점수", 10), ("기관 강도", "섹터기관점수", 10), ("거래대금 점유율 변화", "섹터거래대금점수", 10), ("순매수 종목 확산", "섹터매수확산점수", 5), ("미국 관련 가격 강도", "미국연계점수", 25)]
                ]), hide_index=True, use_container_width=True)
                st.caption(f"미국 기준시각: {rr.get('미국기준시각') or '-'} / {rr.get('미국연계상태')}")
        if not df_rank.empty:
            with st.expander("📈 관심 섹터 순환매 100점 표"):
                st.dataframe(df_rank[["순위", "섹터", "순환단계", "순환점수", "RS3_%p", "점유율변화배수", "상승비율_%"]], hide_index=True, use_container_width=True)

    elif sup_mode == "📊 종목별 수급·거래량":
        if not ss.empty:
            x, y = st.columns(2)
            with x:
                sf = st.selectbox("수급 섹터", ["전체"] + sorted(ss["섹터"].unique()), key="supply_stock_sector")
            with y:
                mode = st.selectbox("정렬 기준", ["수급연계 100점", "국내 수급 75점", "외인 3일 강도", "기관 3일 강도", "당일 거래량 배수", "3일 거래량 배수", "거래대금"], key="supply_stock_sort")
            fields = {"수급연계 100점": "수급연계점수", "국내 수급 75점": "국내수급점수", "외인 3일 강도": "외인강도_%", "기관 3일 강도": "기관강도_%", "당일 거래량 배수": "당일거래량배수", "3일 거래량 배수": "거래량배수", "거래대금": "거래대금_억"}
            view_supply = ss.copy() if sf == "전체" else ss[ss["섹터"] == sf].copy()
            if mode == "수급연계 100점":
                view_supply = view_supply.assign(_group=view_supply["수급연계구분"].map({"시차 기준 충족": 0, "잠정": 1, "미산정": 2})).sort_values(["_group", "수급연계점수"], ascending=[True, False], na_position="last").drop(columns="_group")
            else:
                view_supply = view_supply.sort_values(fields[mode], ascending=False, na_position="last")

            st.dataframe(
                view_supply[["종목명", "섹터", "수급연계순위", "수급연계점수", "외인3일", "기관3일", "외인강도_%", "기관강도_%", "당일거래량배수", "수급상태상세"]],
                hide_index=True, use_container_width=True,
            )
            with st.expander("⚠️ 수급 미확인·기준일 진단"):
                diag_cols = ["섹터", "종목명", "가격기준일", "수급기준일", "수급응답최신일", "수급지연거래일", "수급출처", "수급상태"]
                st.dataframe(ss.loc[~ss["수급비교가능"], [c for c in diag_cols if c in ss.columns]], hide_index=True, use_container_width=True)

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
            st.markdown("##### 📊 10대 섹터 선행 ETF & 대장주 (1일 등락)")
            etf_df = df_us[df_us["섹터"] != "매크로"][["섹터", "티커", "명칭", "현재가", "등락률_%"]]
            st.dataframe(etf_df, use_container_width=True, hide_index=True)

with tab_lab:
    lab_mode = st.radio(
        "도구 선택",
        ["🧪 단기 백테스트", "🔗 시차·이벤트 분석", "💾 CSV 저장·종목확장"],
        horizontal=True,
        label_visibility="collapsed",
    )

    if lab_mode == "🧪 단기 백테스트":
        st.caption("신호일 확정 종가 평가 → 다음 거래일 시가 진입 → 1·3·5·10거래일 청산 (기술 패턴 100점 환산 기준 검증)")
        options = {r[1]: r for r in universe}
        with st.form("backtest_v81"):
            codes = st.multiselect("검증 종목 (최대 10개)", list(options), format_func=lambda k: f"{options[k][3]} ({k})", default=list(options)[:2], max_selections=10)
            threshold = st.slider("기술 패턴 최소 점수 (100점 만점)", 0, 100, 70)
            cost = st.number_input("왕복 비용 가정 (%)", min_value=0.0, max_value=5.0, value=0.3, step=0.05)
            gap = st.number_input("다음날 최대 허용 갭 상승 (%)", min_value=0.0, max_value=20.0, value=5.0, step=0.5)
            submit = st.form_submit_button("백테스트 실행", use_container_width=True)
        if submit and codes:
            with st.spinner("과거 일봉 수집 및 단기 신호 검증 중..."):
                st.session_state["bt_v81"] = cached_backtest(tuple(options[c] for c in codes), float(cost), int(threshold), float(gap))
                st.session_state["bt_params_v81"] = f"{', '.join(codes)} / 최소 {threshold}점 / 비용 {cost}% / 갭 {gap}%"
        bt = st.session_state.get("bt_v81")
        if bt is not None:
            st.caption(st.session_state.get("bt_params_v81", ""))
            st.dataframe(pd.DataFrame(bt["summary"]), hide_index=True, use_container_width=True)
            st.dataframe(pd.DataFrame(bt["coverage"]), hide_index=True, use_container_width=True)
            if bt["trades"]:
                trades = pd.DataFrame(bt["trades"])
                st.dataframe(trades, hide_index=True, use_container_width=True)
                st.download_button("백테스트 거래 CSV", trades.to_csv(index=False).encode("utf-8-sig"), "backtest_trades.csv", "text/csv")

    elif lab_mode == "🔗 시차·이벤트 분석":
        st.markdown("##### 🇺🇸 → 🇰🇷 미국 시차 연계 검증")
        links = data.get("us_links", [])
        if links:
            st.dataframe(pd.DataFrame([{k: v for k, v in r.items() if k != "연계상세"} for r in links]), hide_index=True, use_container_width=True)
        st.divider()
        st.markdown("##### 📰 뉴스·정책 이벤트 방향 후보")
        events = pd.DataFrame(data.get("events", []))
        if events.empty:
            st.info("시각 조건을 통과한 방향성 이벤트가 없습니다.")
        else:
            st.dataframe(events[["구분", "제목", "관련섹터", "방향", "가감점", "경과시간", "근거키워드", "링크"]], hide_index=True, use_container_width=True)

    else:
        st.markdown("##### 📂 관심종목 CSV 확장 (모바일·PC 겸용)")
        st.caption("기본 55종목 외에 최대 45종목을 CSV로 추가할 수 있습니다.")
        st.download_button("추가 종목 CSV 양식 받기", data="섹터,종목코드,시장,종목명\n".encode("utf-8-sig"), file_name="universe_template.csv", mime="text/csv")
        extra_tab = st.file_uploader("관심종목 CSV 업로드 (UTF-8)", type=["csv"], key="tab_universe_uploader")
        if extra_tab is not None:
            try:
                st.session_state["custom_universe"] = parse_universe_csv(extra_tab.getvalue())
                st.success(f"총 {len(st.session_state['custom_universe'])}종목 적용 완료! [지금 다시 스캔]을 눌러 반영하세요.")
            except Exception as exc:
                st.error(f"CSV 오류: {exc}")
        st.divider()
        st.markdown("##### 💾 스캔 결과 CSV 백업")
        if not df_all.empty:
            export = df_all.drop(columns=["점수상세"], errors="ignore").copy()
            export.insert(0, "스캔시각", data.get("updated_at"))
            st.download_button("종목 통합 스냅샷 CSV", export.to_csv(index=False).encode("utf-8-sig"), "quant_snapshot.csv", "text/csv")
