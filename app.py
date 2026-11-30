# -*- coding: utf-8 -*-
"""
📱 Korea Quant V7.4 Cloud — 타깃 종목 클릭 차트 연동
"""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from v5_cloud_scanner import run_cloud_scan, KR_UNIVERSE, parse_universe_csv, run_backtest

st.set_page_config(
    page_title="Korea Quant V7.4",
    page_icon="📡",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.1rem; padding-bottom: 2.5rem; padding-left: 0.85rem; padding-right: 0.85rem; }
    .signal-box { padding: 12px 14px; border-radius: 10px; font-weight: 600; font-size: 0.91rem; margin-bottom: 10px; line-height: 1.45; }
    .sig-green { background-color: #e6f4ea; color: #137333; border-left: 5px solid #137333; }
    .sig-red { background-color: #fce8e6; color: #c5221f; border-left: 5px solid #c5221f; }
    .sig-yellow { background-color: #fef7e0; color: #b06000; border-left: 5px solid #f9ab00; }
    .stock-card {
        background-color: #f8f9fa; border: 1px solid #e0e4e8; border-radius: 10px;
        padding: 11px 13px; margin-bottom: 4px;
    }
    .card-top { display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: 0.98rem; }
    .card-sub { font-size: 0.82rem; color: #333; margin-top: 5px; line-height: 1.5; }
    .card-plan {
        margin-top: 6px; padding: 6px 9px; background-color: #eef3f8;
        border-radius: 7px; font-size: 0.79rem; color: #1f2937;
    }
    .badge-hot { background: #d93025; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.74rem; }
    .badge-wait { background: #1a73e8; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.74rem; }
    .badge-warn { background: #f29900; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.74rem; }
    .badge-gray { background: #5f6368; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.74rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=600, show_spinner=False)
def get_cached_scan_v74(universe) -> dict:
    return run_cloud_scan(universe)


@st.cache_data(ttl=3600, show_spinner=False, max_entries=6)
def cached_backtest(items, cost, threshold, gap):
    return run_backtest(items, cost, threshold, gap)


def _flow_text(value):
    return f"{int(value):+,}주" if pd.notna(value) else "미확인"


def render_score_detail(row: pd.Series) -> None:
    details = row.get("점수상세", [])
    if isinstance(details, list) and len(details) > 0:
        ddf = pd.DataFrame(details)
        st.dataframe(ddf, use_container_width=True, hide_index=True)
        f3 = row.get("외인3일")
        o3 = row.get("기관3일")
        f3_text = f"{int(f3):+,}주" if pd.notna(f3) else "미확인"
        o3_text = f"{int(o3):+,}주" if pd.notna(o3) else "미확인"
        st.caption(
            f"📌 기술 패턴 환산: **{row.get('기술패턴환산점수','미산정')} / 100점** | "
            f"기존 상세 점수 {row.get('패턴점수')}점(기존 수급 보조 10점 포함)"
        )
        st.caption(f"최근 3일 순매수 — 외국인 `{f3_text}` · 기관 `{o3_text}`")
        st.dataframe(pd.DataFrame([
            {"항목":"외국인 순매수", "1일":_flow_text(row.get('외인1일')), "3일":_flow_text(row.get('외인3일')), "5일":_flow_text(row.get('외인5일')), "강도(3일)":row.get('외인강도_%'), "배점":f"{row.get('외인점수')}/15"},
            {"항목":"기관 순매수", "1일":_flow_text(row.get('기관1일')), "3일":_flow_text(row.get('기관3일')), "5일":_flow_text(row.get('기관5일')), "강도(3일)":row.get('기관강도_%'), "배점":f"{row.get('기관점수')}/15"},
        ]), hide_index=True, use_container_width=True)
        st.caption(
            f"타깃 종합점수: **{row.get('통합점수') if pd.notna(row.get('통합점수')) else '미산정'}** | "
            f"수급 반영 범위: {row.get('타깃수급반영범위','수급 미확인')} ({row.get('수급평가커버리지','0/100')} 커버리지) | "
            f"수급 기준일: {row.get('수급기준일','-')} (지연 {row.get('수급지연거래일','-')}거래일)"
        )
    else:
        st.caption("점수 세부 내역이 없습니다. 상단 [🔄 지금 다시 스캔]을 눌러주세요.")


def sync_chart_tab_selection() -> None:
    """When the dedicated chart selector changes, mirror it to the target tab."""
    selected = st.session_state.get("chart_stock_selector")
    if selected:
        st.session_state["target_chart_code"] = str(selected)


def render_stock_chart(code: str, row: pd.Series, charts_map: dict, key_prefix: str = "stock_chart") -> None:
    """Render a selected stock's candlestick, Bollinger bands, MA20 and volume chart."""
    chart_data = charts_map.get(str(code), [])
    if not chart_data:
        st.warning(f"{row.get('종목명', code)} 차트 데이터가 없습니다. 가격 데이터 수집 상태를 확인하세요.")
        return

    cdf = pd.DataFrame(chart_data).copy()
    required = {"date", "close"}
    if not required.issubset(cdf.columns):
        st.warning("차트 데이터에 날짜 또는 종가가 없어 차트를 표시할 수 없습니다.")
        return

    for col in ("open", "high", "low", "close", "volume", "ma20", "bb_up", "bb_lo"):
        if col in cdf.columns:
            cdf[col] = pd.to_numeric(cdf[col], errors="coerce")

    cdf = cdf.dropna(subset=["date", "close"]).sort_values("date")
    if cdf.empty:
        st.warning("표시 가능한 차트 데이터가 없습니다.")
        return

    st.markdown(f"#### 📈 {row.get('종목명', code)} 주가 차트")
    st.caption("일봉 · 캔들 · 20일 이동평균선 · 볼린저밴드 · 거래량")

    latest = cdf.iloc[-1]
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("기준일", str(latest["date"]))
    k2.metric("종가", f"{int(latest['close']):,}원")
    ma20_value = latest.get("ma20")
    k3.metric("20일선", f"{int(ma20_value):,}원" if pd.notna(ma20_value) else "미확인")
    pct_b = row.get("볼린저_%B")
    k4.metric("볼린저 %B", f"{float(pct_b):.1f}%" if pd.notna(pct_b) else "미확인")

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
        height=510,
        margin=dict(l=8, r=8, t=42, b=8),
        title=dict(text=f"{row.get('종목명', code)} ({code})", x=0.01, xanchor="left", font=dict(size=16)),
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        hovermode="x unified",
        plot_bgcolor="white", paper_bgcolor="white",
        uirevision=f"{key_prefix}_{code}",
    )
    fig.update_xaxes(type="category", nticks=8, showgrid=False, row=1, col=1)
    fig.update_xaxes(type="category", nticks=8, showgrid=False, row=2, col=1)
    fig.update_yaxes(tickformat=",", showgrid=True, gridcolor="#eeeeee", title_text="주가", row=1, col=1)
    fig.update_yaxes(tickformat="~s", showgrid=True, gridcolor="#f2f2f2", title_text="거래량", row=2, col=1)
    st.plotly_chart(fig, use_container_width=True, key=f"{key_prefix}_{code}")



st.markdown("### 📡 Korea Quant V7.4 Cloud")

universe = tuple(KR_UNIVERSE)
with st.sidebar:
    st.header("관심종목 확장")
    st.caption("기본 55종목 + 직접 분류한 추가 최대 45종목. 전체 시장 자동 스캔은 아닙니다.")
    st.download_button("추가 종목 CSV 양식", data="섹터,종목코드,시장,종목명\n".encode("utf-8-sig"), file_name="universe_template.csv", mime="text/csv")
    extra = st.file_uploader("관심종목 CSV (UTF-8)", type=["csv"])
    if extra is not None:
        try:
            universe = parse_universe_csv(extra.getvalue())
            st.success(f"총 {len(universe)}종목 적용")
        except Exception as exc:
            st.error(f"추가 목록 미적용: {exc}")
    st.caption("섹터 분류는 사용자가 확인해야 합니다. 기존 종목코드는 중복 등록되지 않습니다.")

col_btn, col_info = st.columns([1.2, 1.8])
with col_btn:
    if st.button("🔄 지금 다시 스캔", use_container_width=True, type="primary"):
        get_cached_scan_v74.clear()
        st.rerun()

with st.spinner(f"{len(universe)}종목 V7.4 분석 중..."):
    data = get_cached_scan_v74(universe)

with col_info:
    st.caption(f"업데이트: {data.get('updated_at', '-')}\n\n☁️ V7.4 · 타깃 종목 클릭 시 차트 바로보기 · 차트 탭 종목 선택 연동")

sig = data.get("index_signal", "")
sig_cls = "sig-green" if "🟢" in sig else ("sig-red" if "🔴" in sig else "sig-yellow")
corr = data.get("correlation", {})
st.markdown(
    f'<div class="signal-box {sig_cls}">{sig}<br>'
    f'<span style="font-size:0.81rem;font-weight:500;">🔗 동일 날짜 NQ=F vs KOSPI 참고 상관: {corr.get("상관계수_20일", "-")} ({corr.get("동조화판정", "")})</span></div>',
    unsafe_allow_html=True,
)

df_rank = pd.DataFrame(data.get("sector_ranking", []))
df_all = pd.DataFrame(data.get("kr_all", []))
# 실패 종목은 별도로 표시하며 수치/차트 렌더링에서 제외.
if not df_all.empty and "패턴점수" in df_all.columns:
    df_kr = df_all[df_all["패턴점수"].notna()].copy()
    failed = df_all[df_all["패턴점수"].isna()]
else:
    df_kr = pd.DataFrame(columns=["섹터", "최종우선순위"])
    failed = pd.DataFrame()
coverage = data.get("coverage", {})
st.caption(f"가격 분석 {coverage.get('valid',len(df_kr))}/{coverage.get('total',len(df_all))}종목 · 수급 확인 {coverage.get('investor',0)}종목 · KST 16시 이전 당일 미완성 봉 제외")
if not failed.empty:
    with st.expander(f"⚠️ 가격 분석 제외 {len(failed)}종목"):
        st.dataframe(failed[["섹터","종목명","데이터상태"]],hide_index=True,use_container_width=True)
if df_kr.empty:
    st.warning("분석 가능한 확정 일봉이 없습니다. 재스캔하거나 데이터 공급 상태를 확인하세요.")
df_us = pd.DataFrame(data.get("us_quotes", []))
df_us_news = pd.DataFrame(data.get("us_news", []))
df_kr_policy = pd.DataFrame(data.get("kr_policy_news", []))
charts_map = data.get("charts_30d", {})

tab1, tab8, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs(["🔥 타깃", "💰 수급·순환매", "🇰🇷 정책·정부", "🌙 야간·미장", "📰 미국속보", "📈 차트", "🔎 테마·연계", "🧪 백테스트"])
if data.get("market_risk"):
    st.warning("시장 위험 경보: 신규 진입 후보를 위험 확인 대기로 분류했습니다. 내부 기준이며 매매 지시가 아닙니다.")
elif not data.get("market_known"):
    st.warning("주요 시장 지표 미확인: 최우선 타깃 승격을 보류합니다.")
else:
    st.caption("시장 위험 경보 없음은 안전을 보장하지 않습니다. 지표 결측·시각을 함께 확인하세요.")

with tab1:
    st.caption("종목 진입 우선순위입니다. 별도의 외인·기관·섹터·미국 연계 순위는 수급·순환매 탭에서 확인하세요.")
    st.divider()
    c1, c2 = st.columns(2)
    with c1:
        sectors = ["전체"] + sorted(df_kr["섹터"].dropna().unique().tolist())
        sel_sec = st.selectbox("섹터 필터", sectors)
    with c2:
        status_opts = ["전체 (우선순위순)", "👑 최우선 & 🔥 발사대기", "📌 눌림목 감시(과열)", "👀 관심 관찰", "📈 밴드 워킹", "⚠️ 확인 대기"]
        sel_stat = st.selectbox("상태 필터", status_opts)

    view = df_kr.copy()
    if sel_sec != "전체":
        view = view[view["섹터"] == sel_sec]
    if sel_stat == "👑 최우선 & 🔥 발사대기":
        view = view[view["최종우선순위"].str.contains("최우선|발사 대기", na=False)]
    elif sel_stat == "📌 눌림목 감시(과열)":
        view = view[view["최종우선순위"].str.contains("눌림목", na=False)]
    elif sel_stat == "👀 관심 관찰":
        view = view[view["최종우선순위"].str.contains("관심 관찰", na=False)]

    elif sel_stat == "📈 밴드 워킹":
        view = view[view["최종우선순위"].str.contains("밴드 워킹", na=False)]
    elif sel_stat == "⚠️ 확인 대기":
        view = view[view["최종우선순위"].str.contains("확인 대기", na=False)]

    st.caption(f"조회 결과: {len(view)}종목 · 종목명 버튼을 누르면 해당 종목 차트가 바로 펼쳐집니다.")

    selected_target_code = str(st.session_state.get("target_chart_code", ""))
    for _, r in view.iterrows():
        prio = str(r.get("최종우선순위", ""))
        if "최우선" in prio:
            badge = f'<span class="badge-hot">{prio}</span>'
        elif "발사 대기" in prio:
            badge = f'<span class="badge-wait">{prio}</span>'
        elif "눌림목" in prio:
            badge = f'<span class="badge-warn">{prio}</span>'
        else:
            badge = f'<span class="badge-gray">{prio}</span>'

        price = int(r["현재가"]) if pd.notna(r.get("현재가")) else 0
        d1 = r.get("1일등락_%", 0) or 0
        d5 = r.get("5일등락_%", 0) or 0
        d1_color = "#d93025" if d1 > 0 else ("#1a73e8" if d1 < 0 else "#333")
        tv = int(r.get("거래대금_억", 0) or 0)
        ma20_gap = r.get("20일선이격_%", 0) or 0

        stop_p = int(r["손절가"]) if pd.notna(r.get("손절가")) else 0
        stop_pct = r.get("손절_%", 0) or 0
        tgt_p = int(r["목표가"]) if pd.notna(r.get("목표가")) else 0
        tgt_pct = r.get("목표_%", 0) or 0
        rr = r.get("손익비", 0) or 0

        sector_score = r.get("섹터순환점수")
        combined = r.get("통합점수")
        sec_text = f"{sector_score:.0f}/100" if pd.notna(sector_score) else "미확인"
        combined_text = f"{combined:.1f}" if pd.notna(combined) else "미산정"
        target_total = r.get('통합점수')
        target_text = f"{target_total:.1f}" if pd.notna(target_total) else "미산정(수급 확인 필요)"
        foreign_text = f"외인 1/3/5일 {_flow_text(r.get('외인1일'))} / {_flow_text(r.get('외인3일'))} / {_flow_text(r.get('외인5일'))}"
        institution_text = f"기관 1/3/5일 {_flow_text(r.get('기관1일'))} / {_flow_text(r.get('기관3일'))} / {_flow_text(r.get('기관5일'))}"
        supply_text = f"{r.get('수급평가점수'):.1f}/100 ({r.get('타깃수급반영범위','수급 미확인')}, {r.get('수급평가커버리지','0/100')} 커버리지)" if pd.notna(r.get('수급평가점수')) else "미산정"
        st.markdown(
            f"""
            <div class="stock-card">
                <div class="card-top">
                    <span>[{r.get('섹터')}] {r.get('종목명')} <span style="font-size:0.78rem;color:#666;">({r.get('종목코드')})</span></span>
                    {badge}
                </div>
                <div class="card-sub">
                    <b>{price:,}원</b> (<span style="color:{d1_color};font-weight:700;">{d1:+.2f}%</span> · 5일 {d5:+.1f}%) |
                    기술 패턴 <b>{r.get('기술패턴환산점수','-')} / 100점</b> · 기존 상세 {r.get('패턴점수')}점 · 추정 거래대금 {tv:,}억<br>
                    <b>타깃 종합점수 {target_text}</b> · 수급 평가 {supply_text}<br>
                    20일선: <b>{r.get('20일선위')}</b>({ma20_gap:+.1f}%) · %B: <b>{r.get('볼린저_%B')}%</b> · 스퀴즈: {r.get('스퀴즈백분위_%')}% · RSI: <b>{r.get('RSI_14')}</b> · 거래량: {r.get('거래량배수')}배<br>
                    섹터 순환: <b>{sec_text}</b> · {r.get('섹터순환단계','-')} · 통합점수 <b>{combined_text}</b> · 미국 {r.get("미국가감점",0):+.1f} · 뉴스/정책 {r.get("뉴스정책가감점",0):+.1f}<br>
                    수급 연계(100점): <b>{r.get('수급연계점수') if pd.notna(r.get('수급연계점수')) else '부분/미산정'}</b> · {r.get('수급연계구분','-')}<br>
                    {foreign_text}<br>{institution_text}<br>
                    수급 상태: <b>{r.get('수급상태상세','수급 미확인')}</b> · 기준일 {r.get('수급기준일','-')} · 데이터 출처 {r.get('수급출처','-')}<br>
                    상승 단계: <b>{r.get('상승단계','-')}</b> · 상단 이격 {r.get('상단이격_%','-')}% · 당일 거래량 {r.get('당일거래량배수','-')}배<br>
                    기준일: {r.get('기준일','-')} ({r.get('가격출처','-')}) · 수급(3일): <b>{r.get('수급상태', '-')}</b> | 미선행: <b>{r.get('미국선행ETF')}</b> {r.get('미국불씨')}
                </div>
                <div class="card-plan">
                    🛡️ 가정 손절 <b>{stop_p:,}원</b> ({stop_pct:+.1f}%) &nbsp;|&nbsp;
                    🎯 참고 목표 <b>{tgt_p:,}원</b> ({tgt_pct:+.1f}%) &nbsp;|&nbsp;
                    ⚖️ 손익비 <b>1 : {rr}</b>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        chart_col, hint_col = st.columns([1.0, 2.4])
        with chart_col:
            if st.button(
                f"📈 {r.get('종목명')} 차트 보기",
                key=f"target_chart_button_{str(r.get('종목코드'))}",
                use_container_width=True,
            ):
                st.session_state["target_chart_code"] = str(r.get("종목코드"))
                st.session_state["chart_stock_selector"] = str(r.get("종목코드"))
                selected_target_code = str(r.get("종목코드"))
        with hint_col:
            if selected_target_code == str(r.get("종목코드")):
                st.caption("선택된 종목 · 아래 차트 표시 중")
        if selected_target_code == str(r.get("종목코드")):
            with st.container(border=True):
                render_stock_chart(str(r.get("종목코드")), r, charts_map, key_prefix="target_chart")
                if st.button("차트 닫기", key=f"close_target_chart_{str(r.get('종목코드'))}"):
                    st.session_state.pop("target_chart_code", None)
                    st.rerun()
        with st.expander(f"🔍 {r.get('종목명')} 점수 세부 내역 ({r.get('패턴점수')} / 100점)"):
            render_score_detail(r)

with tab8:
    st.subheader("수급 · 섹터 순환매 · 미국 연계")
    st.caption("종목 외인·기관 수급 40점 + 국내 섹터 수급 35점 + 미국 관련 섹터 주가 강도 25점. 기존 진입 점수와 별도이며, 미국 점수는 미국 투자자 순매수 데이터가 아닙니다.")
    ss=pd.DataFrame(data.get('supply_stocks',[]))
    sc=pd.DataFrame(data.get('supply_sectors',[]))
    if not ss.empty and not sc.empty:
        m1,m2,m3=st.columns(3)
        m1.metric('수급 비교 가능',f"{int(ss['수급비교가능'].sum())}/{len(ss)}")
        m2.metric('국내 섹터 확인',f"{sc['국내섹터수급점수'].notna().sum()}/{len(sc)}")
        m3.metric('미국 시차 기준 충족',f"{int(sc['미국연계검증'].sum())}/{len(sc)}")
        if not ss['수급비교가능'].any():
            st.warning('가격 기준일과 일치하는 외인·기관 수급이 없습니다. 아래 조회 상태를 확인하세요. 미확인 값은 0점/0주로 대체하지 않습니다.')
        st.markdown('##### ① 섹터별 수급·미국 연계 순위 (60점)')
        sector_order=st.selectbox('섹터 정렬',['국내+미국 연계','국내 수급','외인 수급','기관 수급','거래대금 비중','기존 순환매'],key='supply_sector_sort')
        sortcols={'국내+미국 연계':'섹터연계점수','국내 수급':'국내섹터수급점수','외인 수급':'섹터외인강도_%','기관 수급':'섹터기관강도_%','거래대금 비중':'거래대금점유율변화배수','기존 순환매':'순환점수'}
        if sector_order=='국내+미국 연계':
            sc=sc.assign(_group=sc['섹터연계점수구분'].map({'시차 기준 충족':0,'잠정':1,'미산정':2})).sort_values(['_group','섹터연계점수'],ascending=[True,False],na_position='last').drop(columns='_group')
        else: sc=sc.sort_values(sortcols[sector_order],ascending=False,na_position='last')
        sc_cols=['섹터','섹터연계순위','섹터연계점수','섹터연계점수구분','국내섹터수급순위','국내섹터수급점수','섹터외인강도_%','섹터기관강도_%','거래대금점유율변화배수','미국티커','미국등락률_%','미국연계점수','미국연계상태','순환매순위','순환단계','수급확인']
        st.dataframe(sc[['섹터','섹터연계순위','섹터연계점수','섹터연계점수구분','국내섹터수급점수','섹터외인강도_%','섹터기관강도_%','미국등락률_%','미국연계점수','순환매순위','수급확인']],hide_index=True,use_container_width=True)
        with st.expander('섹터 전체 수치 · 연계 티커 및 순환 단계'):
            st.dataframe(sc[sc_cols],hide_index=True,use_container_width=True)
        st.caption('섹터 점수는 국내 35 + 미국 25 = 60점. 순위는 시차 기준 충족/잠정 그룹별로 산정하며, 국내 순위는 미국 확인 여부와 무관합니다.')
        with st.expander('섹터 점수 세부 내역'):
            chosen=st.selectbox('섹터 선택',sc['섹터'].tolist(),key='supply_sector_detail')
            rr=sc.loc[sc['섹터']==chosen].iloc[0]
            st.dataframe(pd.DataFrame([{'항목':k,'획득':rr.get(f),'배점':mx} for k,f,mx in [('외인 강도','섹터외인점수',10),('기관 강도','섹터기관점수',10),('거래대금 점유율 변화','섹터거래대금점수',10),('순매수 종목 확산','섹터매수확산점수',5),('미국 관련 가격 강도','미국연계점수',25)]]),hide_index=True,use_container_width=True)
            st.write(f"미국 기준시각: {rr.get('미국기준시각') or '-'} / {rr.get('미국연계상태')}")
        st.markdown('##### ② 종목별 외인·기관·거래량 및 연계 순위 (100점)')
        x,y=st.columns(2)
        with x: sf=st.selectbox('수급 섹터',['전체']+sorted(ss['섹터'].unique()),key='supply_stock_sector')
        with y: mode=st.selectbox('정렬 기준',['수급연계 100점','국내 수급 75점','외인 3일 강도','기관 3일 강도','당일 거래량 배수','3일 거래량 배수','거래대금','외인 1일 순매수(주)','기관 1일 순매수(주)','외인 5일 순매수(주)','기관 5일 순매수(주)'],key='supply_stock_sort')
        fields={'수급연계 100점':'수급연계점수','국내 수급 75점':'국내수급점수','외인 3일 강도':'외인강도_%','기관 3일 강도':'기관강도_%','당일 거래량 배수':'당일거래량배수','3일 거래량 배수':'거래량배수','거래대금':'거래대금_억','외인 1일 순매수(주)':'외인1일','기관 1일 순매수(주)':'기관1일','외인 5일 순매수(주)':'외인5일','기관 5일 순매수(주)':'기관5일'}
        view_supply=ss.copy() if sf=='전체' else ss[ss['섹터']==sf].copy()
        if mode=='수급연계 100점':
            view_supply=view_supply.assign(_group=view_supply['수급연계구분'].map({'시차 기준 충족':0,'잠정':1,'미산정':2})).sort_values(['_group','수급연계점수'],ascending=[True,False],na_position='last').drop(columns='_group')
        else: view_supply=view_supply.sort_values(fields[mode],ascending=False,na_position='last')
        cols=['종목명','섹터','수급연계순위','수급연계점수','수급연계구분','국내수급순위','국내수급점수','종목수급점수','국내섹터수급점수','미국연계점수','외인순위','기관순위','외인강도_%','기관강도_%','외인1일','기관1일','외인3일','기관3일','외인5일','기관5일','당일거래량배수','거래량배수','거래대금_억','수급기준일','수급지연거래일','수급출처','수급상태']
        st.dataframe(view_supply.reindex(columns=['종목명','섹터','수급연계순위','수급연계점수','수급평가점수','수급연계구분','외인1일','외인3일','외인5일','기관1일','기관3일','기관5일','외인강도_%','기관강도_%','당일거래량배수','국내섹터수급점수','미국연계점수','수급상태']),hide_index=True,use_container_width=True)
        with st.expander('종목별 1·3·5일 수급 및 전체 순위'):
            st.dataframe(view_supply.reindex(columns=cols),hide_index=True,use_container_width=True)
        st.caption('수급 강도 = 3일 순매수 주수 ÷ 동일 3일 거래량 × 100. 1/3/5일 값은 주 단위이며 순매수 금액이 아닙니다. 거래대금은 종가×거래량 추정. 순위는 전체 관심종목 기준입니다.')
        st.caption('수급 기준일은 실제 응답 날짜로 표시합니다. 최신 가격일보다 1거래일 늦은 확정 수급은 지연 표시와 함께 사용하며, 2거래일 이상 지연되거나 가격 날짜와 공통 날짜가 없으면 미확인 처리합니다.')
        if not view_supply.empty:
            with st.expander('종목별 점수 세부 내역'):
                code=st.selectbox('수급 종목',view_supply['종목코드'].tolist(),format_func=lambda k:str(view_supply.loc[view_supply['종목코드']==k,'종목명'].iloc[0]),key='supply_stock_detail')
                r=view_supply.loc[view_supply['종목코드']==code].iloc[0]
                st.dataframe(pd.DataFrame([{'항목':n,'획득':r.get(f),'배점':mx} for n,f,mx in [('외인 강도','외인점수',15),('기관 강도','기관점수',15),('합산 순매수 지속','수급지속점수',10),('국내 섹터','국내섹터수급점수',35),('미국 관련 섹터','미국연계점수',25)]]),hide_index=True,use_container_width=True)
                st.write(f"미국: {r.get('미국티커') or '-'} / {r.get('미국기준시각') or '-'} / {r.get('미국연계상태')}")
        with st.expander('조회 실패 및 기준일 진단'):
            diag_cols=['섹터','종목명','기준일','가격기준일','수급기준일','수급응답최신일','수급지연거래일','수급응답행수','수급완전행수','수급출처','수급상태','수급오류요약','수급가격일자샘플','수급응답일자샘플','수급조회경로','데이터상태']
            st.dataframe(ss.loc[~ss['수급비교가능'],[c for c in diag_cols if c in ss.columns]],hide_index=True,use_container_width=True)
        st.download_button('종목 수급 CSV',ss.to_csv(index=False).encode('utf-8-sig'),'supply_stocks.csv','text/csv')
        st.download_button('섹터 수급 CSV',sc.to_csv(index=False).encode('utf-8-sig'),'supply_sectors.csv','text/csv')
    else:
        st.info('수급 분석 결과가 없습니다.')
    st.divider()
    if not df_rank.empty:
        st.markdown("##### 🏆 관심 섹터 순환매 (100점)")
        rm = data.get("rotation_meta", {})
        st.caption(f"기준일 {rm.get('기준일') or '미확인'} · 동일 기준일/27일 이력 {rm.get('비교종목',0)}/{rm.get('전체종목',0)}종목. 관심종목 기준이며 시장 전체 순위가 아닙니다.")
        if df_rank["순환점수"].isna().all():
            st.warning("확인 가능한 종합 순환매 순위가 없습니다. 가격 기반 잠정 점수(80점)와 데이터 확인률을 참고하세요.")
        st.dataframe(df_rank[["순위","섹터","순환단계","순환점수","가격순환점수","RS3_%p","점유율변화배수","수급강도_%","상승비율_%","RS순위개선","가격확인","수급확인"]], use_container_width=True, hide_index=True)
        st.caption("RS=관심종목 동일가중 수익률 대비 초과수익률. 거래대금=종가×거래량 추정. 점유율 변화=최근 3일 평균 / 직전 20일 평균. 양의 RS순위개선=3거래일 전보다 상승. 수급 미확인 시 종합점수/순위 미부여.")
        with st.expander("🔍 섹터별 세부 점수·수급·순환 변화"):
            sec_name = st.selectbox("세부 섹터", df_rank["섹터"].tolist(), key="rotation_detail")
            sr = df_rank.loc[df_rank["섹터"]==sec_name].iloc[0]
            st.dataframe(pd.DataFrame(sr["점수상세"]),hide_index=True,use_container_width=True)
            st.write(f"3일 RS: {sr['이전RS3_%p']} → {sr['RS3_%p']} %p · RS 순위: {sr['3일전RS순위']} → {sr['RS순위']}")
            st.write(f"3일 평균 거래대금 점유율: {sr['거래대금점유율_%']}% · 20일선 돌파 확산: {sr['20일선돌파비율_%']}%")
            st.write(f"수급: {sr['수급흐름']} · {sr['매수우위']} · 미국 참고: {sr['미국선행']}")
        st.caption("거래량·과열·수급 필터 유지. 기본 정렬=패턴 70% + 섹터 30%; 통합점수는 미국 시차 가감점(±5) 및 뉴스·정책 가감점(±2)을 더하고 0~100으로 제한합니다. 섹터 미확인 종목은 통합점수 미산정.")


with tab2:
    st.markdown("##### 🏛️ 국내 정부 부처·정책 관련 뉴스 (최근 3일)")
    st.caption("뉴스 헤드라인 기반 방향 추정은 테마·연계 탭에서 확인할 수 있습니다. 공식 발표 및 개별 기업 직접 수혜는 미확인입니다.")
    if not df_kr_policy.empty:
        pc1, pc2 = st.columns([1.4, 1.0])
        with pc1:
            themes = ["전체"] + df_kr_policy["테마"].dropna().unique().tolist()
            sel_theme = st.selectbox("정책 분야", themes)
        with pc2:
            only_core = st.toggle("🏛️ 핵심정책만", value=False)

        pview = df_kr_policy.copy()
        if sel_theme != "전체":
            pview = pview[pview["테마"] == sel_theme]
        if only_core:
            pview = pview[pview["중요도"] == "🏛️ 핵심정책"]

        for _, r in pview.iterrows():
            st.markdown(f"**[{r['테마']} · {r['중요도']}]** [{r['제목']}]({r['링크']})")
            st.caption(f"핵심어: {r['키워드']} | {r['발행시각']}")
            st.divider()
    else:
        st.info("수집된 국내 정책 뉴스가 없습니다. [지금 다시 스캔]을 눌러주세요.")

with tab3:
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
        st.caption("VIX 구간은 내부 참고 기준 · EWY는 미국 상장 한국 주식 ETF이며 야간선물과 동일하지 않습니다.")
        st.divider()
        st.markdown("##### 📊 관심 섹터 ETF & 대장주 (전일 대비 1일 등락)")
        etf_df = df_us[df_us["섹터"] != "매크로"][["섹터", "티커", "명칭", "현재가", "등락률_%"]]
        st.dataframe(etf_df, use_container_width=True, hide_index=True)

with tab4:
    st.markdown("##### 🇺🇸 미국 관련 뉴스 — 한글 자동 번역 (10대 분야)")
    st.caption("HOT은 중요 키워드 포함 표시이며 호재 판정이 아닙니다. 테마·연계 탭에서 방향 추정을 확인하세요. 뉴스만으로 최우선 승격하지 않습니다.")
    if not df_us_news.empty:
        nc1, nc2 = st.columns([1.4, 1.0])
        with nc1:
            n_secs = ["전체"] + df_us_news["섹터"].dropna().unique().tolist()
            sel_nsec = st.selectbox("미국 뉴스 분야", n_secs)
        with nc2:
            only_hot = st.toggle("🔥 HOT만 보기", value=False)

        nview = df_us_news.copy()
        if sel_nsec != "전체":
            nview = nview[nview["섹터"] == sel_nsec]
        if only_hot:
            nview = nview[nview["긴급도"] == "🔥 HOT"]

        for _, r in nview.iterrows():
            tag = "🔥 HOT" if r["긴급도"] == "🔥 HOT" else "일반"
            ko_title = r.get("한글제목") or r.get("헤드라인", "")
            st.markdown(f"**[{r['섹터']} · {tag}]** [{ko_title}]({r['링크']})")
            st.caption(f"원문: {r.get('헤드라인', '')} | 키워드: {r['키워드']} | {r['발행시각']}")
            st.divider()

with tab5:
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
            "종목 선택 (타깃에서 선택한 종목과 연동)",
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
        m2.metric("패턴 점수", f"{row['패턴점수']}점", f"RSI {row['RSI_14']}")
        m3.metric("손익비", f"1 : {row.get('손익비', '-')}", f"목표 {row.get('목표_%', 0):+.1f}%")

        st.info(
            f"**{row.get('수급상태', '-')}** | 🛡️ 손절: **{int(row.get('손절가', 0)):,}원 ({row.get('손절_%', 0):+.1f}%)** | "
            f"🎯 참고 목표: **{int(row.get('목표가', 0)):,}원 ({row.get('목표_%', 0):+.1f}%)**"
        )
        render_stock_chart(code, row, charts_map, key_prefix="chart_tab")
        st.caption("손절·목표 가격은 ATR 및 직전 고점 기반 가정값이며 실제 체결가 또는 예상 수익률이 아닙니다.")
        st.markdown(f"##### 📋 {row['종목명']} 점수 세부 내역")
        render_score_detail(row)


with tab6:
    st.subheader("미국 → 한국 시차 연계")
    st.caption("한국 개장(09:00 KST) 이전에 확정된 최근 미국 정규장 종가만 매칭. 최대 80쌍, 앞 70% / 뒤 30% 상관을 표시합니다. 인과관계 또는 예측 성능을 증명하지 않습니다.")
    links=data.get('us_links',[])
    if links:
        st.dataframe(pd.DataFrame([{k:v for k,v in r.items() if k!='연계상세'} for r in links]),hide_index=True,use_container_width=True)
        details=[a for r in links for a in r['연계상세']]
        if details:
            st.dataframe(pd.DataFrame(details),hide_index=True,use_container_width=True)
        st.caption("30쌍 이상, 학습상관 ≥0.2, 뒤 검증상관 >0인 종목의 아직 국내 확정 일봉에 반영되지 않은 미국 수익률만 가감점에 사용합니다. 매핑은 사업 연관성 가설입니다.")
    st.divider()
    st.subheader("정부 정책 · 미국 뉴스 방향 후보")
    events=pd.DataFrame(data.get('events',[]))
    if events.empty:
        st.info("신선도와 시각 조건을 통과한 뉴스가 없습니다. 뉴스 없음이 호재·악재 없음이라는 뜻은 아닙니다.")
    else:
        st.dataframe(events[['구분','제목','관련섹터','방향','가감점','경과시간','근거키워드','발행시각','검증','링크']], hide_index=True,use_container_width=True)
        st.download_button("이벤트 CSV 다운로드",events.to_csv(index=False).encode('utf-8-sig'),"event_snapshot.csv","text/csv")
        watch=set(r[0] for r in universe)
        discovered=sorted({sec.strip() for txt in events['관련섹터'] for sec in txt.split(',') if sec.strip() not in watch and sec.strip()!='미분류'})
        st.write("현재 관심목록 외 뉴스 테마 후보: " + (', '.join(discovered) if discovered else '없음'))
        st.caption("신규 테마는 추가 검색 키워드 기반 후보입니다. 종목 자동 수혜 매핑은 하지 않으며 사이드바 CSV로 확장할 수 있습니다.")
    st.divider()
    st.subheader("스캔 결과 보관")
    st.caption("클라우드에 영구 저장하지 않습니다. CSV로 내려받아 날짜별 기록을 직접 보관하세요.")
    if not df_all.empty:
        export=df_all.drop(columns=['점수상세'],errors='ignore').copy()
        export.insert(0,'스캔시각',data.get('updated_at'))
        st.download_button("종목 통합 스냅샷 CSV",export.to_csv(index=False).encode('utf-8-sig'),"quant_snapshot.csv","text/csv")

with tab7:
    st.subheader("단기 가격·거래량 백테스트")
    st.warning("과거 외인·기관 수급, 당시 정책/뉴스, 당시 종목 구성 이력이 없어 가격·거래량 90점 전략만 검증합니다. V7.3 전체 전략의 수익률이 아닙니다.")
    st.caption("신호일 확정 종가까지 평가 → 다음 거래일 시가 가정 진입 → 1·3·5·10거래일째 종가 가정 청산. 종목별 10일 신호 중복 제외. 거래비용은 입력한 왕복 비율 차감. 체결·상하한가·기업행동은 완전 재현하지 못합니다.")
    options={r[1]:r for r in universe}
    with st.form('backtest_v70'):
        codes=st.multiselect("검증 종목 (최대 10개)",list(options),format_func=lambda k:f"{options[k][3]} ({k})",default=list(options)[:2],max_selections=10)
        threshold=st.slider("가격 패턴 최소 점수 (90점 만점)",0,90,65)
        cost=st.number_input("왕복 비용 가정 (%)",min_value=0.0,max_value=5.0,value=.3,step=.05)
        gap=st.number_input("다음날 최대 허용 갭 상승 (%)",min_value=0.0,max_value=20.0,value=5.0,step=.5)
        submit=st.form_submit_button("백테스트 실행")
    if submit and codes:
        with st.spinner("과거 일봉 수집 및 단기 신호 검증 중..."):
            st.session_state['bt_v70']=cached_backtest(tuple(options[c] for c in codes),float(cost),int(threshold),float(gap))
            st.session_state['bt_params_v70']=f"{', '.join(codes)} / 최소 {threshold}점 / 비용 {cost}% / 갭 {gap}%"
    bt=st.session_state.get('bt_v70')
    if bt is not None:
        st.caption(st.session_state.get('bt_params_v70',''))
        st.dataframe(pd.DataFrame(bt['summary']),hide_index=True,use_container_width=True)
        st.dataframe(pd.DataFrame(bt['coverage']),hide_index=True,use_container_width=True)
        if bt['trades']:
            trades=pd.DataFrame(bt['trades'])
            st.dataframe(trades,hide_index=True,use_container_width=True)
            st.download_button("백테스트 거래 CSV",trades.to_csv(index=False).encode('utf-8-sig'),"backtest_trades.csv","text/csv")
        else:
            st.info("조건을 충족한 거래 표본이 없습니다. 0% 수익률로 해석하면 안 됩니다.")
        st.caption("현재 관심종목을 과거에 적용하는 생존편향 가능성 및 데이터 공급자 수정주가 차이가 있습니다. 수익률은 거래별 표본이며 포트폴리오 누적 성과가 아닙니다.")
