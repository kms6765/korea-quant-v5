# -*- coding: utf-8 -*-
"""
Korea Quant V5.7 Cloud Engine
- 10대 섹터 55종목 (화장품 섹터 신설 + 섹터별 핵심주 7종목 보강)
- 거래량 매집 만점 기준 상향: 최근 3일 평균 / 직전 20일 평균 >= 2.0배(200%)
- 미국 원천뉴스 영문 헤드라인 자동 한글 번역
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
    ("매크로", "EWY", "MSCI 한국 ETF (야간대용)"),
    ("매크로", "NQ=F", "나스닥100 선물"),
    ("매크로", "ES=F", "S&P500 선물"),
    ("매크로", "^VIX", "공포지수 (VIX)"),
    ("매크로", "^SOX", "필라델피아 반도체"),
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
    ("통신", "IYZ", "미국 통신 섹터 ETF"),
    ("통신", "TMUS", "T-모바일 (미국 통신)"),
    ("화장품", "ELF", "엘프뷰티 (미국 뷰티 대장)"),
    ("화장품", "EL", "에스티로더 (글로벌 화장품)"),
]

KR_UNIVERSE = [
    # 로봇 (8)
    ("로봇", "277810", ".KQ", "레인보우로보틱스"),
    ("로봇", "454910", ".KS", "두산로보틱스"),
    ("로봇", "108490", ".KQ", "로보티즈"),
    ("로봇", "466100", ".KQ", "클로봇"),
    ("로봇", "058610", ".KQ", "에스피지"),
    ("로봇", "348340", ".KQ", "뉴로메카"),
    ("로봇", "389500", ".KQ", "에스비비테크"),
    ("로봇", "381620", ".KQ", "제닉스로보틱스"),
    # 보안 (6)
    ("보안", "053800", ".KQ", "안랩"),
    ("보안", "411080", ".KQ", "샌즈랩"),
    ("보안", "434480", ".KQ", "모니터랩"),
    ("보안", "263860", ".KQ", "지니언스"),
    ("보안", "042510", ".KQ", "라온시큐어"),
    ("보안", "456010", ".KQ", "아이씨티케이"),
    # 자동차 (5)
    ("자동차", "005380", ".KS", "현대차"),
    ("자동차", "000270", ".KS", "기아"),
    ("자동차", "012330", ".KS", "현대모비스"),
    ("자동차", "005850", ".KS", "에스엘"),
    ("자동차", "204320", ".KS", "HL만도"),
    # 바이오 (7)
    ("바이오", "207940", ".KS", "삼성바이오로직스"),
    ("바이오", "068270", ".KS", "셀트리온"),
    ("바이오", "196170", ".KQ", "알테오젠"),
    ("바이오", "000250", ".KQ", "삼천당제약"),
    ("바이오", "000100", ".KS", "유한양행"),
    ("바이오", "397030", ".KQ", "에이프릴바이오"),
    ("바이오", "053030", ".KQ", "바이넥스"),
    # 반도체 (6)
    ("반도체", "005930", ".KS", "삼성전자"),
    ("반도체", "000660", ".KS", "SK하이닉스"),
    ("반도체", "042700", ".KS", "한미반도체"),
    ("반도체", "058470", ".KQ", "리노공업"),
    ("반도체", "036930", ".KQ", "주성엔지니어링"),
    ("반도체", "403870", ".KQ", "HPSP"),
    # 전력·원전 (4)
    ("전력·원전", "267260", ".KS", "HD현대일렉트릭"),
    ("전력·원전", "298040", ".KS", "효성중공업"),
    ("전력·원전", "010120", ".KS", "LS ELECTRIC"),
    ("전력·원전", "034020", ".KS", "두산에너빌리티"),
    # 방산·조선 (5)
    ("방산·조선", "012450", ".KS", "한화에어로스페이스"),
    ("방산·조선", "079550", ".KS", "LIG넥스원"),
    ("방산·조선", "064350", ".KS", "현대로템"),
    ("방산·조선", "042660", ".KS", "한화오션"),
    ("방산·조선", "329180", ".KS", "HD현대중공업"),
    # 금융·보험 (4)
    ("금융·보험", "105560", ".KS", "KB금융"),
    ("금융·보험", "055550", ".KS", "신한지주"),
    ("금융·보험", "138040", ".KS", "메리츠금융지주"),
    ("금융·보험", "005830", ".KS", "DB손해보험"),
    # 통신 (5)
    ("통신", "017670", ".KS", "SK텔레콤"),
    ("통신", "030200", ".KS", "KT"),
    ("통신", "032640", ".KS", "LG유플러스"),
    ("통신", "032500", ".KQ", "케이엠더블유"),
    ("통신", "073490", ".KQ", "LIG아큐버"),
    # 화장품 (5)
    ("화장품", "278470", ".KS", "에이피알"),
    ("화장품", "257720", ".KQ", "실리콘투"),
    ("화장품", "192820", ".KS", "코스맥스"),
    ("화장품", "161890", ".KS", "한국콜마"),
    ("화장품", "090430", ".KS", "아모레퍼시픽"),
]

US_NEWS_QUERIES = [
    ("매크로·연준", '"Federal Reserve" OR "Powell" OR "US tariff" OR "CPI" OR "Treasury yield" when:2d'),
    ("반도체·AI", '"NVIDIA" OR "TSMC" OR "AI chips" OR "semiconductor export" OR "Micron" when:2d'),
    ("로봇", '"Boston Dynamics" OR "Tesla Optimus" OR "humanoid robot" when:2d'),
    ("보안", '"Palo Alto Networks" OR "CrowdStrike" OR "cyberattack" when:2d'),
    ("자동차", '"auto tariff" OR "Hyundai Motor" OR "Tesla FSD" when:2d'),
    ("바이오", '"FDA approval" OR "Eli Lilly" OR "Phase 3 biotech" when:2d'),
    ("전력·원전", '"data center power" OR "nuclear power" OR "Eaton Corporation" OR "Generac" when:2d'),
    ("방산·조선", '"defense contract" OR "US Navy" OR "Lockheed Martin" OR "shipbuilding" when:2d'),
    ("통신", '"5G" OR "6G" OR "T-Mobile" OR "Verizon" OR "telecom AI network" when:2d'),
    ("화장품", '"K-beauty" OR "e.l.f. Beauty" OR "Estee Lauder" OR "cosmetics export" when:2d'),
]

KR_POLICY_QUERIES = [
    ("반도체·AI·로봇", '(산업통상자원부 OR 과기정통부 OR 정부) (반도체 OR AI OR 로봇 OR 첨단전략산업) (지원 OR 보조금 OR 예산 OR 발표) when:3d'),
    ("통신·6G·인프라", '(과기정통부 OR 방통위 OR 정부) (통신 OR 6G OR 주파수 OR AI데이터센터 OR 통신요금 OR 망사용료) when:3d'),
    ("원전·전력망", '(산업부 OR 한전 OR 정부) (원전 OR SMR OR 전력망 OR 데이터센터) (수주 OR 착공 OR 계획 OR 확정) when:3d'),
    ("방산·조선·수출", '(방사청 OR 국방부 OR 산업부) (방산 OR K-방산 OR 조선 OR MRO OR 수출) (계약 OR 수주 OR 지원) when:3d'),
    ("금융·밸류업·금리", '(금융위원회 OR 기재부 OR 한국은행) (밸류업 OR 기준금리 OR 세제 OR 배당 OR 공매도) when:3d'),
    ("바이오·화장품·관세", '(복지부 OR 식약처 OR 정부) (바이오 OR 신약 OR K뷰티 OR 화장품 OR 관세 OR 수출지원) when:3d'),
]

US_HOT_KW = [
    "nvidia", "tsmc", "export", "tariff", "powell", "fed", "cpi", "yield",
    "boston dynamics", "atlas", "optimus", "humanoid", "contract", "deal",
    "fda", "approval", "hack", "breach", "surge", "jump",
    "blackout", "grid", "nuclear", "navy", "defense", "6g", "spectrum", "k-beauty"
]

KR_POLICY_HOT_KW = [
    "확정", "발표", "예산", "보조금", "지원", "수주", "계약",
    "밸류업", "기준금리", "통과", "규제완화", "세액공제", "승인", "착공", "주파수"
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
    "통신": "IYZ",
    "화장품": "ELF",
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


def translate_en_to_ko(text: str) -> str:
    """영문 뉴스 헤드라인 한글 자동 번역 (실패 시 원문 반환)"""
    if not text:
        return ""
    try:
        url = (
            "https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl=en&tl=ko&dt=t&q={urllib.parse.quote(text)}"
        )
        r = requests.get(url, headers=HEADERS, timeout=5)
        if r.ok:
            data = r.json()
            translated = "".join(seg[0] for seg in data[0] if seg and seg[0])
            if translated:
                return translated.strip()
    except Exception:
        pass
    return text


def fetch_kospi_night_futures() -> dict:
    urls = [
        "https://m.stock.naver.com/api/index/FUT/basic",
        "https://finance.naver.com/sise/night.naver",
    ]
    try:
        r = requests.get(urls[0], headers=HEADERS, timeout=8)
        if r.ok:
            data = r.json()
            price_s = str(data.get("closePrice") or data.get("nowVal") or "").replace(",", "")
            rate_s = str(data.get("fluctuationsRatio") or data.get("changeRate") or "").replace(",", "").replace("%", "")
            if price_s:
                return {
                    "섹터": "매크로",
                    "티커": "KOSPI200F",
                    "명칭": "코스피200 선물/야간",
                    "현재가": round(float(price_s), 2),
                    "등락률_%": round(float(rate_s), 2) if rate_s else 0.0,
                    "상태": "OK",
                }
    except Exception:
        pass

    try:
        r = requests.get(urls[1], headers=HEADERS, timeout=8)
        if r.ok:
            html = r.content.decode("euc-kr", errors="ignore")
            m_price = re.search(r'id="now_value"[^>]*>([\d,\.]+)<', html)
            m_rate = re.search(r'([+-]?\d+\.\d+)%', html)
            if m_price:
                return {
                    "섹터": "매크로",
                    "티커": "KOSPI200F",
                    "명칭": "코스피200 야간선물",
                    "현재가": round(float(m_price.group(1).replace(",", "")), 2),
                    "등락률_%": round(float(m_rate.group(1)), 2) if m_rate else 0.0,
                    "상태": "OK",
                }
    except Exception:
        pass

    return {"섹터": "매크로", "티커": "KOSPI200F", "명칭": "코스피200 야간선물", "현재가": None, "등락률_%": None, "상태": "EWY대체"}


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
                open_v, high_v, low_v, close_v, vol_v = (
                    float(parts[1]), float(parts[2]), float(parts[3]), float(parts[4]), float(parts[5])
                )
                if close_v > 0:
                    if open_v <= 0:
                        open_v = close_v
                    if high_v <= 0:
                        high_v = close_v
                    if low_v <= 0:
                        low_v = close_v
                    rows.append((parts[0], open_v, high_v, low_v, close_v, vol_v))
        if len(rows) < 60:
            return None
        df = pd.DataFrame(rows, columns=["날짜", "시가", "고가", "저가", "종가", "거래량"])
        df["날짜"] = pd.to_datetime(df["날짜"], format="%Y%m%d")
        df = df.set_index("날짜").sort_index()
        return df[~df.index.duplicated(keep="last")]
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
                {"시가": q["open"], "고가": q["high"], "저가": q["low"], "종가": q["close"], "거래량": q["volume"]},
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
            hits = [k for k in US_HOT_KW if k in title.lower()]
            ko_title = translate_en_to_ko(title)
            rows.append({
                "섹터": sector,
                "긴급도": "🔥 HOT" if hits else "일반",
                "키워드": ", ".join(hits) if hits else "-",
                "한글제목": ko_title,
                "헤드라인": title,
                "발행시각": pub,
                "링크": link,
            })
    except Exception:
        pass
    return rows


def fetch_kr_policy_news(item: tuple) -> list[dict]:
    theme, query = item
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=ko&gl=KR&ceid=KR:ko"
    rows = []
    try:
        root = ET.fromstring(requests.get(url, headers=HEADERS, timeout=10).content)
        for node in root.findall(".//item")[:4]:
            title = (node.findtext("title") or "").strip()
            pub = (node.findtext("pubDate") or "").strip()
            link = (node.findtext("link") or "").strip()
            hits = [k for k in KR_POLICY_HOT_KW if k in title]
            rows.append({
                "테마": theme,
                "중요도": "🏛️ 핵심정책" if hits else "정책동향",
                "키워드": ", ".join(hits) if hits else "-",
                "제목": title,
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
        return {
            "섹터": sector, "종목코드": ticker, "종목명": name,
            "패턴점수": 0, "수급가점": 0, "상태분류": "데이터부족", "점수상세": []
        }, []

    inv = fetch_naver_investor_3d(ticker)

    open_s = df["시가"].astype(float)
    high = df["고가"].astype(float)
    low_s = df["저가"].astype(float)
    close = df["종가"].astype(float)
    vol = df["거래량"].astype(float)

    ma20 = close.rolling(20).mean()
    std20 = close.rolling(20).std()
    bb_up = ma20 + 2 * std20
    bb_lo = ma20 - 2 * std20
    bb_width = (bb_up - bb_lo) / ma20
    width_pct = float((bb_width.tail(60) <= bb_width.iloc[-1]).mean() * 100.0)

    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    macd_hist = macd - signal

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi14 = float((100 - (100 / (1 + rs))).iloc[-1])

    # 거래량 매집 배수: 최근 3거래일 평균 ÷ 직전 20거래일 평균
    vol_ratio = float(vol.tail(3).mean() / max(1.0, vol.tail(23).head(20).mean()))

    c_now = float(close.iloc[-1])
    m20_now = float(ma20.iloc[-1])
    up_now = float(bb_up.iloc[-1])
    ret_1d = float((close.iloc[-1] / close.iloc[-2] - 1.0) * 100.0)
    ret_5d = float((close.iloc[-1] / close.iloc[-6] - 1.0) * 100.0)
    dist_to_up_pct = float((up_now - c_now) / c_now * 100.0)
    trade_val_eok = round((c_now * float(vol.iloc[-1])) / 1e8, 0)

    stop_raw = (m20_now * 0.99) if (c_now > m20_now * 1.015) else (c_now * 0.95)
    stop_loss = int(round(stop_raw, -1))
    high_60 = float(high.tail(60).max())
    target_raw = high_60 if (high_60 > c_now * 1.05) else (c_now * 1.12)
    target_price = int(round(target_raw, -1))

    stop_pct = round((stop_loss / c_now - 1.0) * 100.0, 1)
    target_pct = round((target_price / c_now - 1.0) * 100.0, 1)
    rr_ratio = round(target_pct / abs(stop_pct), 2) if stop_pct < 0 else 0.0

    # 항목별 채점 계산 (거래량 기준 200% 상향 적용)
    above_ma20 = c_now >= m20_now
    s_ma20 = 25 if above_ma20 else 0

    if -2.0 <= dist_to_up_pct <= 6.0:
        s_bb = 25
    elif -5.0 <= dist_to_up_pct < -2.0 or 6.0 < dist_to_up_pct <= 10.0:
        s_bb = 12
    else:
        s_bb = 0

    if width_pct <= 35.0:
        s_sqz = 20
    elif width_pct <= 55.0:
        s_sqz = 10
    else:
        s_sqz = 0

    macd_ok = bool(macd_hist.iloc[-1] > 0 and macd_hist.iloc[-1] >= macd_hist.iloc[-2])
    s_macd = 8 if macd_ok else 0

    s_rsi = 7 if (48.0 <= rsi14 <= 66.0) else 0

    if vol_ratio >= 2.0:
        s_vol = 15
    elif vol_ratio >= 1.5:
        s_vol = 10
    else:
        s_vol = 0

    s_inv = int(inv["수급가점"])
    raw_score = s_ma20 + s_bb + s_sqz + s_macd + s_rsi + s_vol + s_inv
    score = max(0, min(100, raw_score))

    overheat_reasons = []
    if rsi14 >= 70.0:
        overheat_reasons.append(f"RSI {rsi14:.1f}≥70")
    if ret_5d >= 25.0:
        overheat_reasons.append(f"5일 {ret_5d:+.1f}%≥25%")
    if dist_to_up_pct < -4.0:
        overheat_reasons.append(f"상단돌파 {dist_to_up_pct:.1f}%")

    if overheat_reasons:
        status = "📌 눌림목 감시(단기과열)"
        s_overheat = -20
        score = max(0, score + s_overheat)
        overheat_val = ", ".join(overheat_reasons)
    else:
        s_overheat = 0
        overheat_val = "정상 (감점 없음)"
        if score >= 70 and above_ma20:
            status = "🔥 발사 대기(선취매 명당)"
        elif score >= 50 and above_ma20:
            status = "👀 관심 관찰(에너지 축적)"
        else:
            status = "⏸️ 관망(추세 미완성)"

    score_details = [
        {"항목": "① 20일선 안착", "현재 수치": f"{'위 (O)' if above_ma20 else '아래 (X)'} · 20일선 {int(m20_now):,}원", "배점 기준": "20일선 이상 (25점)", "획득": f"+{s_ma20}"},
        {"항목": "② 밴드 상단 거리", "현재 수치": f"{dist_to_up_pct:+.2f}%", "배점 기준": "-2~+6% (25점) / 근접 (12점)", "획득": f"+{s_bb}"},
        {"항목": "③ 볼린저 스퀴즈", "현재 수치": f"하위 {width_pct:.1f}%", "배점 기준": "≤35% (20점) / ≤55% (10점)", "획득": f"+{s_sqz}"},
        {"항목": "④ MACD 상승", "현재 수치": "양전·확대 (O)" if macd_ok else "미충족 (X)", "배점 기준": "히스토그램 양수·상승 (8점)", "획득": f"+{s_macd}"},
        {"항목": "⑤ RSI(14) 초입", "현재 수치": f"{rsi14:.1f}", "배점 기준": "48~66 구간 (7점)", "획득": f"+{s_rsi}"},
        {"항목": "⑥ 거래량 매집 (3일/20일)", "현재 수치": f"{vol_ratio:.2f}배 ({int(vol_ratio * 100)}%)", "배점 기준": "≥2.0배(200%) 15점 / ≥1.5배 10점", "획득": f"+{s_vol}"},
        {"항목": "⑦ 3일 외인·기관 수급", "현재 수치": inv["수급상태"], "배점 기준": "동반+10 / 단독+5 / 동반매도-5", "획득": f"{s_inv:+d}"},
        {"항목": "⑧ 단기 과열 브레이크", "현재 수치": overheat_val, "배점 기준": "과열 시 -20점 감점", "획득": f"{s_overheat:+d}" if s_overheat else "0"},
    ]

    chart_df = pd.DataFrame({
        "date": pd.to_datetime(df.index).strftime("%Y-%m-%d"),
        "open": open_s.round(0),
        "high": high.round(0),
        "low": low_s.round(0),
        "close": close.round(0),
        "volume": vol.round(0),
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
        "거래대금_억": int(trade_val_eok),
        "20일선위": "O" if above_ma20 else "X",
        "밴드상단거리_%": round(dist_to_up_pct, 2),
        "스퀴즈백분위_%": round(width_pct, 1),
        "RSI_14": round(rsi14, 1) if not math.isnan(rsi14) else 50.0,
        "거래량배수": round(vol_ratio, 2),
        "수급상태": inv["수급상태"],
        "수급가점": s_inv,
        "외인3일": inv["외인3일"],
        "기관3일": inv["기관3일"],
        "손절가": stop_loss,
        "손절_%": stop_pct,
        "목표가": target_price,
        "목표_%": target_pct,
        "손익비": rr_ratio,
        "패턴점수": int(score),
        "상태분류": status,
        "점수상세": score_details,
    }
    return metrics, chart_df.to_dict(orient="records")


def build_sector_ranking(df_kr: pd.DataFrame, us_chg_map: dict) -> list[dict]:
    if df_kr.empty:
        return []
    rows = []
    for sec, g in df_kr.groupby("섹터"):
        total_cnt = len(g)
        buy_cnt = int((g["수급가점"] > 0).sum())
        both_cnt = int((g["수급가점"] >= 10).sum())
        sell_cnt = int((g["수급가점"] < 0).sum())
        avg_score = round(float(g["패턴점수"].mean()), 1)
        avg_5d = round(float(g["5일등락_%"].mean()), 1)
        supply_score = int(g["수급가점"].sum())
        etf = SECTOR_TO_US_ETF.get(sec, "")
        etf_chg = us_chg_map.get(etf)
        etf_str = f"{etf}({etf_chg:+.2f}%)" if (etf_chg is not None and not pd.isna(etf_chg)) else etf

        if both_cnt >= 1 or (buy_cnt / max(1, total_cnt)) >= 0.6:
            flow = "🔥 수급 강세"
        elif buy_cnt > sell_cnt:
            flow = "🟢 유입 우위"
        elif sell_cnt > buy_cnt:
            flow = "🔻 이탈 우위"
        else:
            flow = "⚖️ 혼조"

        rows.append({
            "섹터": sec,
            "수급흐름": flow,
            "매수우위": f"{buy_cnt}/{total_cnt}종목",
            "수급합산": supply_score,
            "평균점수": avg_score,
            "5일평균_%": avg_5d,
            "미국선행": etf_str,
        })

    rank_df = pd.DataFrame(rows).sort_values(
        by=["수급합산", "평균점수", "5일평균_%"], ascending=[False, False, False]
    ).reset_index(drop=True)
    rank_df.insert(0, "순위", range(1, len(rank_df) + 1))
    return rank_df.to_dict(orient="records")


def run_cloud_scan() -> dict:
    now_str = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST")

    with ThreadPoolExecutor(max_workers=12) as ex:
        fut_night = ex.submit(fetch_kospi_night_futures)
        us_rows = list(ex.map(fetch_yahoo_quote, US_WATCHLIST))
        us_news_lists = list(ex.map(fetch_us_news, US_NEWS_QUERIES))
        kr_policy_lists = list(ex.map(fetch_kr_policy_news, KR_POLICY_QUERIES))
        kr_results = list(ex.map(analyze_kr_item, KR_UNIVERSE))
        night_row = fut_night.result()

    if night_row.get("상태") == "OK":
        us_rows = [night_row] + us_rows

    df_us = pd.DataFrame(us_rows)
    us_chg_map = df_us.set_index("티커")["등락률_%"].to_dict()
    us_price_map = df_us.set_index("티커")["현재가"].to_dict()
    corr_info = calc_nq_kospi_correlation(20)

    df_us_news = pd.DataFrame([row for sub in us_news_lists for row in sub])
    df_kr_policy = pd.DataFrame([row for sub in kr_policy_lists for row in sub])
    hot_sectors = set(df_us_news.loc[df_us_news["긴급도"] == "🔥 HOT", "섹터"].tolist()) if not df_us_news.empty else set()
    if "반도체·AI" in hot_sectors:
        hot_sectors.add("반도체")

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

    sector_ranking = build_sector_ranking(df_kr, us_chg_map)

    nq_val = 0.0 if pd.isna(us_chg_map.get("NQ=F")) else float(us_chg_map.get("NQ=F"))
    krw_val = 0.0 if pd.isna(us_chg_map.get("KRW=X")) else float(us_chg_map.get("KRW=X"))
    ewy_chg = us_chg_map.get("EWY")
    night_chg = night_row.get("등락률_%") if night_row.get("상태") == "OK" else None
    vix_val = us_price_map.get("^VIX")
    sox_chg = us_chg_map.get("^SOX")

    kr_night_val = night_chg if night_chg is not None else (float(ewy_chg) if (ewy_chg is not None and not pd.isna(ewy_chg)) else 0.0)
    night_tag = (
        f" · 야간선물({night_chg:+.2f}%)" if night_chg is not None
        else (f" · EWY({ewy_chg:+.2f}%)" if (ewy_chg is not None and not pd.isna(ewy_chg)) else "")
    )
    sox_tag = f" · SOX({sox_chg:+.2f}%)" if (sox_chg is not None and not pd.isna(sox_chg)) else ""

    vix_tag = ""
    if vix_val is not None and not pd.isna(vix_val):
        if vix_val >= 25.0:
            vix_tag = f" | 🚨 VIX 공포({vix_val:.1f})"
        elif vix_val >= 20.0:
            vix_tag = f" | ⚠️ VIX 경계({vix_val:.1f})"
        else:
            vix_tag = f" | 😌 VIX 안정({vix_val:.1f})"

    if (nq_val >= 0.7 or kr_night_val >= 0.7) and krw_val <= 0.1:
        idx_sig = f"🟢 [지수/시초가 강세] NQ=F({nq_val:+.2f}%){night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"
    elif (nq_val <= -0.7 or kr_night_val <= -0.7) and krw_val >= 0.2:
        idx_sig = f"🔴 [코스피 인버스 경보] NQ=F({nq_val:+.2f}%){night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"
    else:
        idx_sig = f"🟡 [지수 관망/섹터 선별] NQ=F({nq_val:+.2f}%){night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"

    return {
        "version": "V5.7 Cloud",
        "updated_at": now_str,
        "index_signal": idx_sig,
        "correlation": corr_info,
        "sector_ranking": sector_ranking,
        "kr_all": df_kr.to_dict(orient="records"),
        "us_quotes": df_us.to_dict(orient="records"),
        "us_news": df_us_news.to_dict(orient="records"),
        "kr_policy_news": df_kr_policy.to_dict(orient="records"),
        "charts_30d": charts_map,
    }
