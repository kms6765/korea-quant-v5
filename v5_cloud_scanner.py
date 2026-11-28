# -*- coding: utf-8 -*-
"""
Korea Quant V5.3 Cloud Engine
- 국내 일봉: 네이버 금융 공식 수정주가 직결 (실패 시 야후 백업)
- RSI(14): 증권사 MTS 표준 Wilder's RMA 공식 적용
- 수급 필터: 네이버 금융 최근 3거래일 외국인·기관 순매수 가산점 반영
- 실전 기준선: 자동 손절가(20일선 이탈), 1차 목표가(60일 고점), 손익비 계산
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import math
import re
import urllib.parse
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import requests

KST = timezone(timedelta(hours=9))
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Referer": "https://m.stock.naver.com/",
}

US_WATCHLIST = [
    ("매크로", "NQ=F", "나스닥100 선물"),
    ("매크로", "ES=F", "S&P500 선물"),
    ("매크로", "KRW=X", "원/달러 환율"),
    ("매크로", "^TNX", "미 10년물 금리"),
    ("반도체", "SOXX", "미국 반도체 ETF"),
    ("반도체", "NVDA", "엔비디아"),
    ("반도체", "MU", "마이크론"),
    ("로봇", "BOTZ", "글로벌X 로봇·AI ETF"),
    ("로봇", "TSLA", "테슬라 (옵티머스/FSD)"),
    ("보안", "CIBR", "사이버보안 ETF"),
    ("보안", "PANW", "팔로알토 네트웍스"),
    ("자동차", "CARZ", "글로벌 자동차 ETF"),
    ("바이오", "XBI", "미국 중소형 바이오 ETF"),
    ("바이오", "LLY", "일라이 릴리"),
    ("전력·원전", "GRID", "글로벌 스마트그리드 ETF"),
    ("전력·원전", "CEG", "컨스텔레이션 에너지(원전)"),
    ("전력·원전", "GNRC", "제너락 (비상발전기)"),
    ("방산·조선", "ITA", "미국 항공우주·방산 ETF"),
    ("방산·조선", "LMT", "록히드마틴"),
    ("금융·보험", "XLF", "미국 금융 섹터 ETF"),
]

KR_UNIVERSE = [
    ("로봇", "277810", ".KQ", "레인보우로보틱스"),
    ("로봇", "454910", ".KS", "두산로보틱스"),
    ("로봇", "108490", ".KQ", "로보티즈"),
    ("로봇", "466100", ".KQ", "클로봇"),
    ("로봇", "058610", ".KQ", "에스피지"),
    ("로봇", "348340", ".KQ", "뉴로메카"),
    ("로봇", "389500", ".KQ", "에스비비테크"),
    ("보안", "053800", ".KQ", "안랩"),
    ("보안", "411080", ".KQ", "샌즈랩"),
    ("보안", "434480", ".KQ", "모니터랩"),
    ("보안", "263860", ".KQ", "지니언스"),
    ("보안", "042510", ".KQ", "라온시큐어"),
    ("자동차", "005380", ".KS", "현대차"),
    ("자동차", "000270", ".KS", "기아"),
    ("자동차", "012330", ".KS", "현대모비스"),
    ("자동차", "005850", ".KS", "에스엘"),
    ("자동차", "204320", ".KS", "HL만도"),
    ("바이오", "207940", ".KS", "삼성바이오로직스"),
    ("바이오", "068270", ".KS", "셀트리온"),
    ("바이오", "196170", ".KQ", "알테오젠"),
    ("바이오", "000250", ".KQ", "삼천당제약"),
    ("바이오", "000100", ".KS", "유한양행"),
    ("반도체", "005930", ".KS", "삼성전자"),
    ("반도체", "000660", ".KS", "SK하이닉스"),
    ("반도체", "042700", ".KS", "한미반도체"),
    ("반도체", "058470", ".KQ", "리노공업"),
    ("반도체", "036930", ".KQ", "주성엔지니어링"),
    ("전력·원전", "267260", ".KS", "HD현대일렉트릭"),
    ("전력·원전", "298040", ".KS", "효성중공업"),
    ("전력·원전", "010120", ".KS", "LS ELECTRIC"),
    ("전력·원전", "034020", ".KS", "두산에너빌리티"),
    ("방산·조선", "012450", ".KS", "한화에어로스페이스"),
    ("방산·조선", "079550", ".KS", "LIG넥스원"),
    ("방산·조선", "042660", ".KS", "한화오션"),
    ("방산·조선", "329180", ".KS", "HD현대중공업"),
    ("금융·보험", "105560", ".KS", "KB금융"),
    ("금융·보험", "055550", ".KS", "신한지주"),
    ("금융·보험", "138040", ".KS", "메리츠금융지주"),
    ("금융·보험", "005830", ".KS", "DB손해보험"),
]

NEWS_QUERIES = [
    ("로봇", '"Boston Dynamics" OR "Tesla Optimus" OR "humanoid robot" when:2d'),
    ("보안", '"Palo Alto Networks" OR "CrowdStrike" OR "cyberattack" when:2d'),
    ("자동차", '"auto tariff" OR "Hyundai Motor" OR "Tesla FSD" when:2d'),
    ("바이오", '"FDA approval" OR "Eli Lilly" OR "Phase 3 biotech" when:2d'),
    ("전력·원전", '"data center power" OR "nuclear power" OR "Eaton Corporation" OR "Generac" when:2d'),
    ("방산·조선", '"defense contract" OR "US Navy" OR "Lockheed Martin" OR "shipbuilding" when:2d'),
    ("금융·보험", '"Federal Reserve" OR "Treasury yield" OR "US bank earnings" when:2d'),
]

HOT_KW = [
    "boston dynamics", "atlas", "optimus", "humanoid", "contract", "deal",
    "fda", "approval", "tariff", "hack", "breach", "surge", "jump",
    "blackout", "grid", "nuclear", "navy", "defense", "fed", "yield"
]

SECTOR_TO_US_ETF = {
    "로봇": "BOTZ",
    "보안": "CIBR",
    "자동차": "CARZ",
    "바이오": "XBI",
    "반도체": "SOXX",
    "전력·원전": "GRID",
    "방산·조선": "ITA",
    "금융·보험": "XLF",
}

PRIORITY_RANK = {
    "👑 최우선 타깃": 1,
    "🔥 발사 대기(선취매 명당)": 2,
    "📌 눌림목 감시(단기과열)": 3,
    "👀 관심 관찰(에너지 축적)": 4,
    "⏸️ 관망(추세 미완성)": 5,
}


def _parse_int(val) -> int:
    if val is None:
        return 0
    s = str(val).replace(",", "").replace("+", "").strip()
    try:
        return int(float(s))
    except Exception:
        return 0


def fetch_yahoo_quote(item: tuple) -> dict:
    sec, sym, nm = item
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=1d"
    try:
        r = requests.get(url, headers=HEADERS, timeout=10).json()
        meta = r["chart"]["result"][0]["meta"]
        price = float(meta.get("regularMarketPrice", 0))
        prev = float(meta.get("previousClose") or meta.get("chartPreviousClose") or 0)
        chg = ((price - prev) / prev * 100.0) if prev > 0 else 0.0
        return {"섹터": sec, "티커": sym, "명칭": nm, "현재가": round(price, 2), "등락률_%": round(chg, 2), "상태": "OK"}
    except Exception as e:
        return {"섹터": sec, "티커": sym, "명칭": nm, "현재가": None, "등락률_%": None, "상태": f"ERR({type(e).__name__})"}


def fetch_naver_ohlcv(ticker: str, count: int = 160) -> pd.DataFrame | None:
    """네이버 금융 공식 수정주가 일봉 (고가·저가·종가·거래량)"""
    url = f"https://fchart.stock.naver.com/sise.nhn?symbol={ticker}&timeframe=day&count={count}&requestType=0"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        text = resp.content.decode("euc-kr", errors="ignore")
        items = re.findall(r'data="([^"]+)"', text)
        rows = []
        for raw in items:
            parts = raw.split("|")
            if len(parts) >= 6:
                high_v = float(parts[2])
                low_v = float(parts[3])
                close_v = float(parts[4])
                vol_v = float(parts[5])
                if close_v > 0:
                    rows.append((parts[0], high_v, low_v, close_v, vol_v))
        if len(rows) < 60:
            return None
        df = pd.DataFrame(rows, columns=["날짜", "고가", "저가", "종가", "거래량"])
        df["날짜"] = pd.to_datetime(df["날짜"], format="%Y%m%d")
        df = df.set_index("날짜").sort_index()
        df = df[~df.index.duplicated(keep="last")]
        return df
    except Exception:
        return None


def fetch_yahoo_ohlcv_backup(ticker: str, suffix: str) -> pd.DataFrame | None:
    alt = ".KQ" if suffix == ".KS" else ".KS"
    for sfx in (suffix, alt):
        sym = f"{ticker}{sfx}"
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=6mo"
        try:
            res = requests.get(url, headers=HEADERS, timeout=10).json()["chart"]["result"][0]
            ts = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert(KST).tz_localize(None)
            q = res["indicators"]["quote"][0]
            df = pd.DataFrame(
                {"고가": q["high"], "저가": q["low"], "종가": q["close"], "거래량": q["volume"]},
                index=ts,
            ).dropna()
            df.index = df.index.normalize()
            df = df[~df.index.duplicated(keep="last")]
            if len(df) >= 60:
                return df
        except Exception:
            continue
    return None


def fetch_naver_investor_3d(ticker: str) -> dict:
    """네이버 모바일 API에서 최근 3거래일 외국인·기관 순매수 합계 조회"""
    url = f"https://m.stock.naver.com/api/stock/{ticker}/trend?pageSize=3"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=8)
        resp.raise_for_status()
        data = resp.json()
        rows = data if isinstance(data, list) else data.get("datas", [])
        if not rows:
            return {"수급상태": "조회없음", "수급가점": 0, "외인3일": 0, "기관3일": 0}

        f_sum = sum(_parse_int(r.get("foreignerPureBuyQuant")) for r in rows[:3])
        o_sum = sum(_parse_int(r.get("organPureBuyQuant")) for r in rows[:3])

        if f_sum > 0 and o_sum > 0:
            label, bonus = "🤝 외인·기관 동반매수", 10
        elif f_sum > 0:
            label, bonus = "🌍 외국인 매수우위", 5
        elif o_sum > 0:
            label, bonus = "🏛️ 기관 매수우위", 5
        elif f_sum < 0 and o_sum < 0:
            label, bonus = "🔻 외인·기관 동반매도", -5
        else:
            label, bonus = "⚖️ 수급 중립", 0

        return {"수급상태": label, "수급가점": bonus, "외인3일": f_sum, "기관3일": o_sum}
    except Exception:
        return {"수급상태": "수급조회대기", "수급가점": 0, "외인3일": 0, "기관3일": 0}


def calc_nq_kospi_correlation(days: int = 20) -> dict:
    try:
        def get_daily_ret(sym):
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=3mo"
            res = requests.get(url, headers=HEADERS, timeout=10).json()["chart"]["result"][0]
            ts = pd.to_datetime(res["timestamp"], unit="s").normalize()
            closes = pd.Series(res["indicators"]["quote"][0]["close"], index=ts).dropna()
            return closes[~closes.index.duplicated(keep="last")].pct_change().dropna()

        r_nq = get_daily_ret("NQ=F")
        r_ks = get_daily_ret("^KS11")
        merged = pd.concat([r_nq.rename("NQ"), r_ks.rename("KS")], axis=1).dropna()
        corr_20 = float(merged.tail(days)["NQ"].corr(merged.tail(days)["KS"]))
        status = (
            "🟢 동조화(선물 추종 유효)" if corr_20 >= 0.35
            else ("🟡 보통(환율·수급 확인 필수)" if corr_20 >= 0.20 else "🔴 탈동조화(선물 추격 주의)")
        )
        return {"상관계수_20일": round(corr_20, 3), "동조화판정": status}
    except Exception:
        return {"상관계수_20일": None, "동조화판정": "조회실패"}


def fetch_us_news(item: tuple) -> list[dict]:
    sector, query = item
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en"
    rows = []
    try:
        root = ET.fromstring(requests.get(url, headers=HEADERS, timeout=10).content)
        for node in root.findall(".//item")[:3]:
            title = (node.findtext("title") or "").strip()
            pub = (node.findtext("pubDate") or "").strip()
            link = (node.findtext("link") or "").strip()
            hits = [k for k in HOT_KW if k in title.lower()]
            rows.append({
                "섹터": sector,
                "긴급도": "🔥 HOT" if hits else "일반",
                "키워드": ", ".join(hits) if hits else "-",
                "영문헤드라인": title,
                "발행시각": pub,
                "링크": link,
            })
    except Exception:
        pass
    return rows


def analyze_kr_item(item: tuple) -> tuple[dict, list[dict]]:
    sector, ticker, suffix, name = item
    df = fetch_naver_ohlcv(ticker, count=160)
    if df is None:
        df = fetch_yahoo_ohlcv_backup(ticker, suffix)
    if df is None or len(df) < 60:
        return {"섹터": sector, "종목코드": ticker, "종목명": name, "패턴점수": 0, "상태분류": "데이터부족"}, []

    inv = fetch_naver_investor_3d(ticker)

    close = df["종가"].astype(float)
    high = df["고가"].astype(float)
    vol = df["거래량"].astype(float)

    # 1) 볼린저밴드 (20, 2)
    ma20 = close.rolling(20).mean()
    std20 = close.rolling(20).std()
    bb_up = ma20 + 2 * std20
    bb_lo = ma20 - 2 * std20
    bb_width = (bb_up - bb_lo) / ma20
    width_pct = float((bb_width.tail(60) <= bb_width.iloc[-1]).mean() * 100.0)

    # 2) MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    macd_hist = macd - signal

    # 3) RSI (14) — 증권사 MTS 표준 Wilder's RMA 공식
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi14 = float((100 - (100 / (1 + rs))).iloc[-1])

    # 4) 거래량 매집
    vol_ratio = float(vol.tail(3).mean() / max(1.0, vol.tail(23).head(20).mean()))

    c_now = float(close.iloc[-1])
    m20_now = float(ma20.iloc[-1])
    up_now = float(bb_up.iloc[-1])
    ret_1d = float((close.iloc[-1] / close.iloc[-2] - 1.0) * 100.0)
    ret_5d = float((close.iloc[-1] / close.iloc[-6] - 1.0) * 100.0)
    dist_to_up_pct = float((up_now - c_now) / c_now * 100.0)

    # 5) 자동 손절가 · 1차 목표가 · 손익비 계산
    stop_raw = (m20_now * 0.99) if (c_now > m20_now * 1.015) else (c_now * 0.95)
    stop_loss = int(round(stop_raw, -1))
    high_60 = float(high.tail(60).max())
    target_raw = high_60 if (high_60 > c_now * 1.05) else (c_now * 1.12)
    target_price = int(round(target_raw, -1))

    stop_pct = round((stop_loss / c_now - 1.0) * 100.0, 1)
    target_pct = round((target_price / c_now - 1.0) * 100.0, 1)
    rr_ratio = round(target_pct / abs(stop_pct), 2) if stop_pct < 0 else 0.0

    # 6) 패턴 점수 (기술적 100점 + 수급 가감)
    score = 0
    above_ma20 = c_now >= m20_now
    if above_ma20:
        score += 25
    if -2.0 <= dist_to_up_pct <= 6.0:
        score += 25
    elif -5.0 <= dist_to_up_pct < -2.0 or 6.0 < dist_to_up_pct <= 10.0:
        score += 12
    if width_pct <= 35.0:
        score += 20
    elif width_pct <= 55.0:
        score += 10
    if macd_hist.iloc[-1] > 0 and macd_hist.iloc[-1] >= macd_hist.iloc[-2]:
        score += 8
    if 48.0 <= rsi14 <= 66.0:
        score += 7
    if vol_ratio >= 1.5:
        score += 15
    elif vol_ratio >= 1.15:
        score += 10

    score = max(0, min(100, score + inv["수급가점"]))

    # 7) 과열 브레이크 (-20점 감점)
    if rsi14 >= 70.0 or ret_5d >= 25.0 or dist_to_up_pct < -4.0:
        status = "📌 눌림목 감시(단기과열)"
        score = max(0, score - 20)
    elif score >= 70 and above_ma20:
        status = "🔥 발사 대기(선취매 명당)"
    elif score >= 50 and above_ma20:
        status = "👀 관심 관찰(에너지 축적)"
    else:
        status = "⏸️ 관망(추세 미완성)"

    chart_df = pd.DataFrame({
        "date": pd.to_datetime(df.index).strftime("%Y-%m-%d"),
        "close": close.round(0),
        "ma20": ma20.round(0),
        "bb_up": bb_up.round(0),
        "bb_lo": bb_lo.round(0),
    }).tail(30)

    metrics = {
        "섹터": sector,
        "종목코드": ticker,
        "종목명": name,
        "현재가": int(c_now),
        "1일등락_%": round(ret_1d, 2),
        "5일등락_%": round(ret_5d, 2),
        "20일선위": "O" if above_ma20 else "X",
        "밴드상단거리_%": round(dist_to_up_pct, 2),
        "스퀴즈백분위_%": round(width_pct, 1),
        "RSI_14": round(rsi14, 1) if not math.isnan(rsi14) else 50.0,
        "거래량배수": round(vol_ratio, 2),
        "수급상태": inv["수급상태"],
        "수급가점": inv["수급가점"],
        "손절가": stop_loss,
        "손절_%": stop_pct,
        "목표가": target_price,
        "목표_%": target_pct,
        "손익비": rr_ratio,
        "패턴점수": int(score),
        "상태분류": status,
    }
    return metrics, chart_df.to_dict(orient="records")


def run_cloud_scan() -> dict:
    now_str = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST")

    with ThreadPoolExecutor(max_workers=8) as ex:
        us_rows = list(ex.map(fetch_yahoo_quote, US_WATCHLIST))
        news_lists = list(ex.map(fetch_us_news, NEWS_QUERIES))
        kr_results = list(ex.map(analyze_kr_item, KR_UNIVERSE))

    df_us = pd.DataFrame(us_rows)
    us_chg_map = df_us.set_index("티커")["등락률_%"].to_dict()
    corr_info = calc_nq_kospi_correlation(20)

    news_rows = [row for sub in news_lists for row in sub]
    df_news = pd.DataFrame(news_rows)
    hot_sectors = set(df_news.loc[df_news["긴급도"] == "🔥 HOT", "섹터"].tolist()) if not df_news.empty else set()

    kr_rows = []
    charts_map = {}
    for res, chart_30d in kr_results:
        sec = res["섹터"]
        if chart_30d:
            charts_map[res["종목코드"]] = chart_30d
        us_etf = SECTOR_TO_US_ETF.get(sec, "")
        us_etf_chg = us_chg_map.get(us_etf)
        us_fire = (us_etf_chg is not None and not pd.isna(us_etf_chg) and us_etf_chg >= 1.2) or (sec in hot_sectors)
        res["미국선행ETF"] = f"{us_etf}({us_etf_chg:+.2f}%)" if (us_etf_chg is not None and not pd.isna(us_etf_chg)) else us_etf
        res["미국불씨"] = "🔥 점화" if us_fire else "-"
        res["최종우선순위"] = (
            "👑 최우선 타깃"
            if (res.get("상태분류") == "🔥 발사 대기(선취매 명당)" and us_fire)
            else res.get("상태분류", "")
        )
        res["_rank"] = PRIORITY_RANK.get(res["최종우선순위"], 9)
        kr_rows.append(res)

    df_kr = (
        pd.DataFrame(kr_rows)
        .sort_values(by=["_rank", "패턴점수", "거래량배수"], ascending=[True, False, False])
        .drop(columns=["_rank"])
        .reset_index(drop=True)
    )

    nq_chg = us_chg_map.get("NQ=F")
    krw_chg = us_chg_map.get("KRW=X")
    nq_val = 0.0 if (nq_chg is None or pd.isna(nq_chg)) else float(nq_chg)
    krw_val = 0.0 if (krw_chg is None or pd.isna(krw_chg)) else float(krw_chg)

    if nq_val >= 0.7 and krw_val <= 0.1:
        idx_sig = f"🟢 [지수/반도체 선취매] NQ=F({nq_val:+.2f}%) + 환율안정({krw_val:+.2f}%) | {corr_info['동조화판정']}"
    elif nq_val <= -0.7 and krw_val >= 0.2:
        idx_sig = f"🔴 [코스피 인버스 경보] NQ=F({nq_val:+.2f}%) + 환율상승({krw_val:+.2f}%) | {corr_info['동조화판정']}"
    else:
        idx_sig = f"🟡 [지수 관망/섹터 선별] NQ=F({nq_val:+.2f}%), 환율({krw_val:+.2f}%) | {corr_info['동조화판정']}"

    return {
        "version": "V5.3 Cloud",
        "updated_at": now_str,
        "index_signal": idx_sig,
        "correlation": corr_info,
        "kr_all": df_kr.to_dict(orient="records"),
        "us_quotes": df_us.to_dict(orient="records"),
        "us_news": df_news.to_dict(orient="records"),
        "charts_30d": charts_map,
    }
