# -*- coding: utf-8 -*-
"""
📱 Korea Quant V5.3 Cloud — 24시간 스마트폰 전용 모바일 웹앱
"""
import pandas as pd
import streamlit as st
from v5_cloud_scanner import run_cloud_scan

st.set_page_config(
    page_title="Korea Quant V5.3",
    page_icon="📡",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2.5rem; padding-left: 0.9rem; padding-right: 0.9rem; }
    .signal-box { padding: 12px 14px; border-radius: 10px; font-weight: 600; font-size: 0.95rem; margin-bottom: 10px; }
    .sig-green { background-color: #e6f4ea; color: #137333; border-left: 5px solid #137333; }
    .sig-red { background-color: #fce8e6; color: #c5221f; border-left: 5px solid #c5221f; }
    .sig-yellow { background-color: #fef7e0; color: #b06000; border-left: 5px solid #f9ab00; }
    .stock-card {
        background-color: #f8f9fa; border: 1px solid #e0e4e8; border-radius: 10px;
        padding: 11px 13px; margin-bottom: 9px;
    }
    .card-top { display: flex; justify-content: space-between; align-items: center; font-weight: 700; font-size: 1.0rem; }
    .card-sub { font-size: 0.83rem; color: #333; margin-top: 5px; line-height: 1.5; }
    .card-plan {
        margin-top: 6px; padding: 6px 9px; background-color: #eef3f8;
        border-radius: 7px; font-size: 0.8rem; color: #1f2937;
    }
    .badge-hot { background: #d93025; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.75rem; }
    .badge-wait { background: #1a73e8; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.75rem; }
    .badge-warn { background: #f29900; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.75rem; }
    .badge-gray { background: #5f6368; color: #fff; padding: 2px 7px; border-radius: 6px; font-size: 0.75rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=600, show_spinner=False)
def get_cached_scan() -> dict:
    return run_cloud_scan()


st.markdown("### 📡 Korea Quant V5.3 Cloud")

col_btn, col_info = st.columns([1.2, 1.8])
with col_btn:
    if st.button("🔄 지금 다시 스캔", use_container_width=True, type="primary"):
        st.cache_data.clear()
        st.rerun()

with st.spinner("미국 선행지표 + 국내 39종목 수급·패턴 스캔 중..."):
    data = get_cached_scan()

with col_info:
    st.caption(f"업데이트: {data.get('updated_at', '-')}\n\n☁️ V5.3 · Wilder RSI · 3일 수급 · 손익비")

sig = data.get("index_signal", "")
sig_cls = "sig-green" if "🟢" in sig else ("sig-red" if "🔴" in sig else "sig-yellow")
corr = data.get("correlation", {})
st.markdown(
    f'<div class="signal-box {sig_cls}">{sig}<br>'
    f'<span style="font-size:0.83rem;font-weight:500;">🔗 20일 NQ=F vs KOSPI 상관계수: {corr.get("상관계수_20일", "-")}</span></div>',
    unsafe_allow_html=True,
)

df_kr = pd.DataFrame(data.get("kr_all", []))
df_us = pd.DataFrame(data.get("us_quotes", []))
df_news = pd.DataFrame(data.get("us_news", []))
charts_map = data.get("charts_30d", {})

tab1, tab2, tab3, tab4 = st.tabs(["🔥 타깃", "📈 차트", "🇺🇸 미장", "📰 속보"])

with tab1:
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

    st.caption(f"조회 결과: {len(view)}종목")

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

        stop_p = int(r["손절가"]) if pd.notna(r.get("손절가")) else 0
        stop_pct = r.get("손절_%", 0) or 0
        tgt_p = int(r["목표가"]) if pd.notna(r.get("목표가")) else 0
        tgt_pct = r.get("목표_%", 0) or 0
        rr = r.get("손익비", 0) or 0
        inv_txt = r.get("수급상태", "-")

        st.markdown(
            f"""
            <div class="stock-card">
                <div class="card-top">
                    <span>[{r.get('섹터')}] {r.get('종목명')} <span style="font-size:0.78rem;color:#666;">({r.get('종목코드')})</span></span>
                    {badge}
                </div>
                <div class="card-sub">
                    <b>{price:,}원</b> (<span style="color:{d1_color};font-weight:700;">{d1:+.2f}%</span> · 5일 {d5:+.1f}%) |
                    <b>패턴 {r.get('패턴점수')}점</b><br>
                    20일선위: <b>{r.get('20일선위')}</b> · 상단거리: {r.get('밴드상단거리_%')}% · 스퀴즈: {r.get('스퀴즈백분위_%')}% · RSI: <b>{r.get('RSI_14')}</b> · 거래량: {r.get('거래량배수')}배<br>
                    수급(3일): <b>{inv_txt}</b> | 미선행: <b>{r.get('미국선행ETF')}</b> {r.get('미국불씨')}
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

with tab2:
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
            cdf["date"] = pd.to_datetime(cdf["date"])
            cdf = cdf.set_index("date")[["close", "ma20", "bb_up", "bb_lo"]]
            cdf.columns = ["종가", "20일선", "밴드상단", "밴드하단"]
            st.line_chart(cdf, use_container_width=True, height=320)
            st.caption(f"상태: {row['최종우선순위']} | 스퀴즈: {row['스퀴즈백분위_%']}% | 미선행: {row['미국선행ETF']} {row['미국불씨']}")

with tab3:
    if not df_us.empty:
        macro = df_us[df_us["섹터"] == "매크로"]
        cols = st.columns(2)
        for i, (_, r) in enumerate(macro.iterrows()):
            val, chg = r["현재가"], r["등락률_%"]
            cols[i % 2].metric(
                label=f"{r['명칭']} ({r['티커']})",
                value=f"{val:,.2f}" if pd.notna(val) else "-",
                delta=f"{chg:+.2f}%" if pd.notna(chg) else None,
            )
        st.divider()
        st.markdown("**8대 섹터 선행 ETF & 대장주**")
        etf_df = df_us[df_us["섹터"] != "매크로"][["섹터", "티커", "명칭", "현재가", "등락률_%"]]
        st.dataframe(etf_df, use_container_width=True, hide_index=True)

with tab4:
    if not df_news.empty:
        only_hot = st.toggle("🔥 HOT 핵심 속보만 보기", value=False)
        nview = df_news[df_news["긴급도"] == "🔥 HOT"] if only_hot else df_news
        for _, r in nview.iterrows():
            tag = "🔥 HOT" if r["긴급도"] == "🔥 HOT" else "일반"
            st.markdown(f"**[{r['섹터']} · {tag}]** [{r['영문헤드라인']}]({r['링크']})")
            st.caption(f"키워드: {r['키워드']} | {r['발행시각']}")
            st.divider()
