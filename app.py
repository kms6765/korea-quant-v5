# -*- coding: utf-8 -*-
"""
📱 Korea Quant V5.6 Cloud — 종목별 점수 세부 내역 + 캔들·거래량 통합판
"""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from v5_cloud_scanner import run_cloud_scan

st.set_page_config(
    page_title="Korea Quant V5.6",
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
def get_cached_scan_v56() -> dict:
    return run_cloud_scan()


def render_score_detail(row: pd.Series) -> None:
    """종목별 8대 채점 항목 세부 내역 표 출력"""
    details = row.get("점수상세", [])
    if isinstance(details, list) and len(details) > 0:
        ddf = pd.DataFrame(details)
        st.dataframe(ddf, use_container_width=True, hide_index=True)
        f3 = int(row.get("외인3일", 0) or 0)
        o3 = int(row.get("기관3일", 0) or 0)
        st.caption(
            f"📌 최종 점수: **{row.get('패턴점수')}점** (최대 100점 상한 적용) | "
            f"최근 3일 순매수 — 외국인 `{f3:+,}주` · 기관 `{o3:+,}주`"
        )
    else:
        st.caption("점수 세부 내역이 없습니다. 상단 [🔄 지금 다시 스캔]을 눌러주세요.")


st.markdown("### 📡 Korea Quant V5.6 Cloud")

col_btn, col_info = st.columns([1.2, 1.8])
with col_btn:
    if st.button("🔄 지금 다시 스캔", use_container_width=True, type="primary"):
        st.cache_data.clear()
        st.rerun()

with st.spinner("야간선물·VIX·SOX + 9대 섹터(43종목) 수급·정부정책 스캔 중..."):
    data = get_cached_scan_v56()

with col_info:
    st.caption(f"업데이트: {data.get('updated_at', '-')}\n\n☁️ V5.6 · 점수상세 · 캔들+거래량")

sig = data.get("index_signal", "")
sig_cls = "sig-green" if "🟢" in sig else ("sig-red" if "🔴" in sig else "sig-yellow")
corr = data.get("correlation", {})
st.markdown(
    f'<div class="signal-box {sig_cls}">{sig}<br>'
    f'<span style="font-size:0.81rem;font-weight:500;">🔗 20일 NQ=F vs KOSPI 상관계수: {corr.get("상관계수_20일", "-")} ({corr.get("동조화판정", "")})</span></div>',
    unsafe_allow_html=True,
)

df_rank = pd.DataFrame(data.get("sector_ranking", []))
df_kr = pd.DataFrame(data.get("kr_all", []))
df_us = pd.DataFrame(data.get("us_quotes", []))
df_us_news = pd.DataFrame(data.get("us_news", []))
df_kr_policy = pd.DataFrame(data.get("kr_policy_news", []))
charts_map = data.get("charts_30d", {})

tab1, tab2, tab3, tab4, tab5 = st.tabs(["🔥 수급·타깃", "🇰🇷 정책·정부", "🌙 야간·미장", "📰 미국속보", "📈 차트"])

# [탭 1] 9대 섹터 수급 순위표 + 종목 카드 + 클릭 시 점수 세부 내역 펼침
with tab1:
    if not df_rank.empty:
        st.markdown("##### 🏆 9대 섹터 수급·자금 흐름 순위")
        show_rank = df_rank[["순위", "섹터", "수급흐름", "매수우위", "평균점수", "5일평균_%", "미국선행"]]
        st.dataframe(show_rank, use_container_width=True, hide_index=True)

    st.divider()
    c1, c2 = st.columns(2)
    with c1:
        sectors = ["전체"] + sorted(df_kr["섹터"].dropna().unique().tolist())
        sel_sec = st.selectbox("섹터 필터", sectors)
    with c2:
        status_opts = ["전체 (우선순위순)", "👑 최우선 & 🔥 발사대기", "📌 눌림목 감시(과열)", "👀 관심 관찰"]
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

    st.caption(f"조회 결과: {len(view)}종목 (종목 아래 버튼을 누르면 점수 세부 내역이 펼쳐집니다)")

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

        stop_p = int(r["손절가"]) if pd.notna(r.get("손절가")) else 0
        stop_pct = r.get("손절_%", 0) or 0
        tgt_p = int(r["목표가"]) if pd.notna(r.get("목표가")) else 0
        tgt_pct = r.get("목표_%", 0) or 0
        rr = r.get("손익비", 0) or 0

        st.markdown(
            f"""
            <div class="stock-card">
                <div class="card-top">
                    <span>[{r.get('섹터')}] {r.get('종목명')} <span style="font-size:0.78rem;color:#666;">({r.get('종목코드')})</span></span>
                    {badge}
                </div>
                <div class="card-sub">
                    <b>{price:,}원</b> (<span style="color:{d1_color};font-weight:700;">{d1:+.2f}%</span> · 5일 {d5:+.1f}%) |
                    <b>패턴 {r.get('패턴점수')}점</b> · 거래대금 {tv:,}억<br>
                    20일선: <b>{r.get('20일선위')}</b> · 상단거리: {r.get('밴드상단거리_%')}% · 스퀴즈: {r.get('스퀴즈백분위_%')}% · RSI: <b>{r.get('RSI_14')}</b> · 거래량: {r.get('거래량배수')}배<br>
                    수급(3일): <b>{r.get('수급상태', '-')}</b> | 미선행: <b>{r.get('미국선행ETF')}</b> {r.get('미국불씨')}
                </div>
                <div class="card-plan">
                    🛡️ 손절 <b>{stop_p:,}원</b> ({stop_pct:+.1f}%) &nbsp;|&nbsp;
                    🎯 1차목표 <b>{tgt_p:,}원</b> ({tgt_pct:+.1f}%) &nbsp;|&nbsp;
                    ⚖️ 손익비 <b>1 : {rr}</b>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        with st.expander(f"🔍 {r.get('종목명')} 점수 세부 내역 ({r.get('패턴점수')}점)"):
            render_score_detail(r)

# [탭 2] 국내 정부 정책·실행 뉴스
with tab2:
    st.markdown("##### 🏛️ 국내 정부 부처·정책 실행 속보 (최근 3일)")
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

# [탭 3] 야간선물 · EWY · 미국 매크로(VIX/SOX) & 9대 섹터 ETF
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
        st.caption("※ VIX 20 미만 안정 / 20~25 경계 / 25 이상 공포 · EWY는 미장 한국 야간선물 대용 지표")
        st.divider()
        st.markdown("##### 📊 9대 섹터 선행 ETF & 대장주 (전일 대비 1일 등락)")
        etf_df = df_us[df_us["섹터"] != "매크로"][["섹터", "티커", "명칭", "현재가", "등락률_%"]]
        st.dataframe(etf_df, use_container_width=True, hide_index=True)

# [탭 4] 미국 원천뉴스 속보 (9대 분야)
with tab4:
    st.markdown("##### 🇺🇸 미국 원천뉴스 속보 (9대 분야)")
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
            st.markdown(f"**[{r['섹터']} · {tag}]** [{r['헤드라인']}]({r['링크']})")
            st.caption(f"키워드: {r['키워드']} | {r['발행시각']}")
            st.divider()

# [탭 5] 30일 캔들+거래량 차트 & 점수 세부 내역 동시 표시
with tab5:
    if not df_kr.empty:
        stock_labels = [f"[{r['섹터']}] {r['종목명']} ({r['종목코드']}) - {r['패턴점수']}점" for _, r in df_kr.iterrows()]
        sel_idx = st.selectbox("종목 선택 (우선순위순)", range(len(stock_labels)), format_func=lambda i: stock_labels[i])
        row = df_kr.iloc[sel_idx]
        code = str(row["종목코드"])

        m1, m2, m3 = st.columns(3)
        m1.metric("현재가", f"{int(row['현재가']):,}원", f"{row['1일등락_%']:+.2f}%")
        m2.metric("패턴 점수", f"{row['패턴점수']}점", f"RSI {row['RSI_14']}")
        m3.metric("손익비", f"1 : {row.get('손익비', '-')}", f"목표 {row.get('목표_%', 0):+.1f}%")

        st.info(
            f"**{row.get('수급상태', '-')}** | 🛡️ 손절: **{int(row.get('손절가', 0)):,}원 ({row.get('손절_%', 0):+.1f}%)** | "
            f"🎯 1차목표: **{int(row.get('목표가', 0)):,}원 ({row.get('목표_%', 0):+.1f}%)**"
        )

        chart_data = charts_map.get(code, [])
        if chart_data:
            cdf = pd.DataFrame(chart_data)
            fig = make_subplots(
                rows=2, cols=1, shared_xaxes=True,
                vertical_spacing=0.04, row_heights=[0.74, 0.26]
            )

            # 1) 캔들 (양봉 빨강 / 음봉 파랑)
            if {"open", "high", "low", "close"}.issubset(cdf.columns):
                fig.add_trace(go.Candlestick(
                    x=cdf["date"], open=cdf["open"], high=cdf["high"],
                    low=cdf["low"], close=cdf["close"], name="캔들",
                    increasing_line_color="#e53935", increasing_fillcolor="#e53935",
                    decreasing_line_color="#1e88e5", decreasing_fillcolor="#1e88e5",
                ), row=1, col=1)

            # 2) 종가선 (검정색)
            fig.add_trace(go.Scatter(
                x=cdf["date"], y=cdf["close"], mode="lines", name="종가",
                line=dict(color="#000000", width=1.8),
            ), row=1, col=1)

            # 3) 20일선 (노란색)
            fig.add_trace(go.Scatter(
                x=cdf["date"], y=cdf["ma20"], mode="lines", name="20일선",
                line=dict(color="#FFD600", width=2.6),
            ), row=1, col=1)

            # 4) 볼린저밴드 상·하단
            fig.add_trace(go.Scatter(
                x=cdf["date"], y=cdf["bb_up"], mode="lines", name="밴드상단",
                line=dict(color="#9e9e9e", width=1.1, dash="dot"),
            ), row=1, col=1)
            fig.add_trace(go.Scatter(
                x=cdf["date"], y=cdf["bb_lo"], mode="lines", name="밴드하단",
                line=dict(color="#9e9e9e", width=1.1, dash="dot"),
            ), row=1, col=1)

            # 5) 하단 거래량 막대
            if "volume" in cdf.columns:
                vol_colors = [
                    "#ef5350" if c >= o else "#42a5f5"
                    for o, c in zip(cdf["open"], cdf["close"])
                ]
                fig.add_trace(go.Bar(
                    x=cdf["date"], y=cdf["volume"], name="거래량",
                    marker_color=vol_colors, showlegend=False,
                ), row=2, col=1)

            fig.update_layout(
                height=440,
                margin=dict(l=8, r=8, t=28, b=10),
                xaxis_rangeslider_visible=False,
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                plot_bgcolor="white",
                paper_bgcolor="white",
            )
            fig.update_xaxes(type="category", nticks=6)
            fig.update_yaxes(tickformat=",", showgrid=True, gridcolor="#eeeeee", row=1, col=1)
            fig.update_yaxes(tickformat=",", showgrid=True, gridcolor="#f2f2f2", row=2, col=1)
            st.plotly_chart(fig, use_container_width=True)

        st.markdown(f"##### 📋 {row['종목명']} 점수 세부 내역")
        render_score_detail(row)
