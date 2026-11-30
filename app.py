# -*- coding: utf-8 -*-
"""
📱 Korea Quant V6.1 Cloud — 100점 패턴 · 돌파 거래량 · 밴드 워킹
"""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from v5_cloud_scanner import run_cloud_scan

st.set_page_config(
    page_title="Korea Quant V6.1",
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
def get_cached_scan_v61() -> dict:
    return run_cloud_scan()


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
            f"📌 최종 총점: **{row.get('패턴점수')} / 100점** | "
            f"최근 3일 순매수 — 외국인 `{f3_text}` · 기관 `{o3_text}`"
        )
    else:
        st.caption("점수 세부 내역이 없습니다. 상단 [🔄 지금 다시 스캔]을 눌러주세요.")


st.markdown("### 📡 Korea Quant V6.1 Cloud")

col_btn, col_info = st.columns([1.2, 1.8])
with col_btn:
    if st.button("🔄 지금 다시 스캔", use_container_width=True, type="primary"):
        st.cache_data.clear()
        st.rerun()

with st.spinner("10대 섹터(55종목) V6.1 정밀 100점 채점·수급·정책 스캔 중..."):
    data = get_cached_scan_v61()

with col_info:
    st.caption(f"업데이트: {data.get('updated_at', '-')}\n\n☁️ V6.1 · 일봉 확정 기준 · 밴드 워킹 · 섹터 순환매")

sig = data.get("index_signal", "")
sig_cls = "sig-green" if "🟢" in sig else ("sig-red" if "🔴" in sig else "sig-yellow")
corr = data.get("correlation", {})
st.markdown(
    f'<div class="signal-box {sig_cls}">{sig}<br>'
    f'<span style="font-size:0.81rem;font-weight:500;">🔗 20일 NQ=F vs KOSPI 상관계수: {corr.get("상관계수_20일", "-")} ({corr.get("동조화판정", "")})</span></div>',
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

tab1, tab2, tab3, tab4, tab5 = st.tabs(["🔥 수급·타깃", "🇰🇷 정책·정부", "🌙 야간·미장", "📰 미국속보", "📈 차트"])

with tab1:
    if not df_rank.empty:
        st.markdown("##### 🏆 10대 관심 섹터 순환매 (100점)")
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
        st.caption("종목의 기존 거래량·과열·수급 필터 및 최우선 조건 유지. 동일 상태 내 정렬은 패턴 70% + 섹터 30%; 섹터 미확인 종목은 동일 상태의 확인 종목 다음에 배치합니다.")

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

    st.caption(f"조회 결과: {len(view)}종목 (종목 아래 버튼을 누르면 10개 항목 점수 세부 내역이 펼쳐집니다)")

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
        combined = r.get("종합정렬점수")
        sec_text = f"{sector_score:.0f}/100" if pd.notna(sector_score) else "미확인"
        combined_text = f"{combined:.1f}" if pd.notna(combined) else "미산정"
        st.markdown(
            f"""
            <div class="stock-card">
                <div class="card-top">
                    <span>[{r.get('섹터')}] {r.get('종목명')} <span style="font-size:0.78rem;color:#666;">({r.get('종목코드')})</span></span>
                    {badge}
                </div>
                <div class="card-sub">
                    <b>{price:,}원</b> (<span style="color:{d1_color};font-weight:700;">{d1:+.2f}%</span> · 5일 {d5:+.1f}%) |
                    <b>총점 {r.get('패턴점수')}점</b> · 추정 거래대금 {tv:,}억<br>
                    20일선: <b>{r.get('20일선위')}</b>({ma20_gap:+.1f}%) · %B: <b>{r.get('볼린저_%B')}%</b> · 스퀴즈: {r.get('스퀴즈백분위_%')}% · RSI: <b>{r.get('RSI_14')}</b> · 거래량: {r.get('거래량배수')}배<br>
                    섹터 순환: <b>{sec_text}</b> · {r.get('섹터순환단계','-')} · 종합정렬 {combined_text}<br>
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
        with st.expander(f"🔍 {r.get('종목명')} 점수 세부 내역 ({r.get('패턴점수')} / 100점)"):
            render_score_detail(r)

with tab2:
    st.markdown("##### 🏛️ 국내 정부 부처·정책 관련 뉴스 (최근 3일)")
    st.caption("검색 키워드 기준 분류입니다. 공식 발표 확인 및 종목 수혜 점수화는 아직 미적용.")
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
        st.markdown("##### 📊 10대 섹터 선행 ETF & 대장주 (전일 대비 1일 등락)")
        etf_df = df_us[df_us["섹터"] != "매크로"][["섹터", "티커", "명칭", "현재가", "등락률_%"]]
        st.dataframe(etf_df, use_container_width=True, hide_index=True)

with tab4:
    st.markdown("##### 🇺🇸 미국 관련 뉴스 — 한글 자동 번역 (10대 분야)")
    st.caption("HOT은 중요 키워드 포함 표시이며 호재 판정이 아닙니다. 뉴스만으로 최우선 승격하지 않습니다.")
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
            f"🎯 참고 목표: **{int(row.get('목표가', 0)):,}원 ({row.get('목표_%', 0):+.1f}%)**"
        )

        chart_data = charts_map.get(code, [])
        if chart_data:
            cdf = pd.DataFrame(chart_data)
            fig = make_subplots(
                rows=2, cols=1, shared_xaxes=True,
                vertical_spacing=0.04, row_heights=[0.74, 0.26]
            )

            if {"open", "high", "low", "close"}.issubset(cdf.columns):
                fig.add_trace(go.Candlestick(
                    x=cdf["date"], open=cdf["open"], high=cdf["high"],
                    low=cdf["low"], close=cdf["close"], name="캔들",
                    increasing_line_color="#e53935", increasing_fillcolor="#e53935",
                    decreasing_line_color="#1e88e5", decreasing_fillcolor="#1e88e5",
                ), row=1, col=1)

            fig.add_trace(go.Scatter(
                x=cdf["date"], y=cdf["close"], mode="lines", name="종가",
                line=dict(color="#000000", width=1.8),
            ), row=1, col=1)

            fig.add_trace(go.Scatter(
                x=cdf["date"], y=cdf["ma20"], mode="lines", name="20일선",
                line=dict(color="#FFD600", width=2.6),
            ), row=1, col=1)

            fig.add_trace(go.Scatter(
                x=cdf["date"], y=cdf["bb_up"], mode="lines", name="밴드상단",
                line=dict(color="#9e9e9e", width=1.1, dash="dot"),
            ), row=1, col=1)
            fig.add_trace(go.Scatter(
                x=cdf["date"], y=cdf["bb_lo"], mode="lines", name="밴드하단",
                line=dict(color="#9e9e9e", width=1.1, dash="dot"),
            ), row=1, col=1)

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

        st.caption("손절·목표 가격은 ATR 및 직전 고점 기반 가정값이며 실제 체결가 또는 예상 수익률이 아닙니다.")
        st.markdown(f"##### 📋 {row['종목명']} 점수 세부 내역")
        render_score_detail(row)
