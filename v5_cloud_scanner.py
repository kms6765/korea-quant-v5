# -*- coding: utf-8 -*-
"""
Korea Quant V8.5.0 Cloud Engine — 12개 대분류 · ETF 최신 구성종목 기반 미국 섹터 분석
기술 75 + 개별수급 15 + 섹터·미국 10, 확인 배점 기준 100점 환산.
가중치와 임계값은 백테스트 전 초기 설정이다.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import math
import re
import urllib.parse
import xml.etree.ElementTree as ET
from html import unescape as html_unescape

import numpy as np
import pandas as pd
import requests

KST = timezone(timedelta(hours=9))


def _as_ns_datetime_index(values):
    """Return a DatetimeIndex whose integer representation is always nanoseconds.

    Pandas 3.x preserves/infer datetime resolutions (s/ms/us/ns), so `.asi8`
    is no longer guaranteed to be nanoseconds. Matching against Timedelta.value
    therefore requires an explicit common unit.
    """
    index = pd.DatetimeIndex(values)
    as_unit = getattr(index, "as_unit", None)
    return as_unit("ns") if callable(as_unit) else index


def _nth_weekday(year, month, weekday, n):
    first = pd.Timestamp(year=year, month=month, day=1).date()
    return first + timedelta(days=(weekday-first.weekday()) % 7 + 7*(n-1))

def _last_weekday(year, month, weekday):
    import calendar
    last = calendar.monthrange(year, month)[1]
    day = pd.Timestamp(year=year, month=month, day=last).date()
    return day - timedelta(days=(day.weekday()-weekday) % 7)

def _easter_sunday(year):
    # Gregorian Easter algorithm (Meeus/Jones/Butcher).
    a = year % 19; b = year // 100; c = year % 100
    d = b // 4; e = b % 4; f = (b + 8) // 25; g = (b - f + 1) // 3
    h = (19*a + b - d - g + 15) % 30; i = c // 4; k = c % 4
    l = (32 + 2*e + 2*i - h - k) % 7; m = (a + 11*h + 22*l) // 451
    month = (h + l - 7*m + 114) // 31
    day = ((h + l - 7*m + 114) % 31) + 1
    return pd.Timestamp(year=year, month=month, day=day).date()

def us_market_holidays(year):
    """Major NYSE full-day holidays. This is a lightweight calendar, not an exchange feed."""
    holidays = set()
    for month, day in ((1, 1), (6, 19), (7, 4), (12, 25)):
        d = pd.Timestamp(year=year, month=month, day=day).date()
        if d.weekday() == 5:
            d -= timedelta(days=1)
        elif d.weekday() == 6:
            d += timedelta(days=1)
        holidays.add(d)
    holidays.update({
        _nth_weekday(year, 1, 0, 3),       # MLK Day
        _nth_weekday(year, 2, 0, 3),       # Presidents Day
        _easter_sunday(year) - timedelta(days=2),  # Good Friday
        _last_weekday(year, 5, 0),         # Memorial Day
        _nth_weekday(year, 9, 0, 1),       # Labor Day
        _nth_weekday(year, 11, 3, 4),      # Thanksgiving
    })
    return holidays

def us_early_close_dates(year):
    """Known recurring 1pm ET early closes used to timestamp daily history."""
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    dates = {thanksgiving + timedelta(days=1)}
    christmas_eve = pd.Timestamp(year=year, month=12, day=24).date()
    if christmas_eve.weekday() < 5 and christmas_eve not in us_market_holidays(year):
        dates.add(christmas_eve)
    return dates

def us_regular_close_hour(day):
    return 13 if day in us_early_close_dates(day.year) else 16

def us_market_session_status(asof=None, latest_us_close=None):
    """Current NYSE session state in ET, with last observed US close date."""
    now = pd.Timestamp(asof or datetime.now(KST))
    if now.tzinfo is None:
        now = now.tz_localize(KST)
    et = now.tz_convert('America/New_York')
    day = et.date()
    if day.weekday() >= 5:
        status = '주말 휴장'
    elif day in us_market_holidays(day.year):
        status = '미국 공휴일 휴장'
    else:
        minute = et.hour * 60 + et.minute
        if minute < 9*60+30:
            status = '정규장 개장 전'
        elif minute < us_regular_close_hour(day)*60:
            status = '정규장 거래 중'
        else:
            status = '정규장 마감 후'
    latest = None
    if latest_us_close is not None:
        try:
            latest = pd.Timestamp(latest_us_close).tz_convert(KST).strftime('%Y-%m-%d %H:%M KST')
        except Exception:
            latest = str(latest_us_close)
    return {
        '상태': status,
        '미국현재시각': et.strftime('%Y-%m-%d %H:%M ET'),
        '최신미국확정종가': latest,
        '설명': f'{status} · 최신 미국 확정 종가 {latest or "미확인"}'
    }
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Referer": "https://m.stock.naver.com/",
}

US_SECTOR_CONFIG = {
    "반도체": {"etf": ("SOXX", "미국 반도체 ETF"), "leaders": [("NVDA", "엔비디아"), ("MU", "마이크론"), ("AMD", "AMD")], "quality": "직접", "note": "미국 반도체 기업 바스켓"},
    "로봇": {"etf": ("BOTZ", "글로벌 로봇·AI ETF"), "leaders": [("TER", "테라다인"), ("ISRG", "인튜이티브 서지컬")] , "quality": "혼합", "note": "글로벌 ETF와 미국 자동화 기업"},
    "보안": {"etf": ("CIBR", "사이버보안 ETF"), "leaders": [("PANW", "팔로알토 네트웍스"), ("CRWD", "크라우드스트라이크")] , "quality": "직접", "note": "사이버보안 기업 바스켓"},
    "자동차": {"etf": ("CARZ", "글로벌 자동차 ETF"), "leaders": [("TSLA", "테슬라"), ("GM", "제너럴 모터스")] , "quality": "직접", "note": "완성차·전기차 수요 참고"},
    "바이오": {"etf": ("XBI", "미국 바이오 ETF"), "leaders": [("LLY", "일라이 릴리"), ("REGN", "리제네론")] , "quality": "혼합", "note": "바이오텍 ETF와 대형 제약·바이오 기업"},
    "원전·SMR": {"etf": ("NLR", "우라늄·원전 글로벌 ETF"), "leaders": [("CEG", "컨스텔레이션 에너지"), ("BWXT", "BWX 테크놀로지"), ("CCJ", "카메코")] , "quality": "혼합", "note": "NLR 2026-11-19 보유내역에 한전기술(052690)이 포함되어 ETF는 참고용으로만 표시하고 시차검증·점수는 미국 상장 기업만 사용"},
    "전력기기·전력망": {"etf": ("GRID", "스마트그리드 글로벌 ETF"), "leaders": [("ETN", "이튼"), ("PWR", "퀀타 서비스"), ("GEV", "GE 버노바")] , "quality": "혼합", "note": "GRID 2026-12-01 보유내역에 HD현대일렉트릭(267260)·LS ELECTRIC(010120)이 포함되어 ETF는 참고용으로만 표시하고 시차검증·점수는 미국 상장 기업만 사용"},
    "방산": {"etf": ("ITA", "미국 항공우주·방산 ETF"), "leaders": [("LMT", "록히드마틴"), ("RTX", "RTX")], "quality": "직접", "note": "미국 방산 계약·방산 대형주 중심"},
    "우주항공·위성": {"etf": ("ARKX", "우주탐사·항공우주 ETF"), "leaders": [("RKLB", "로켓랩"), ("ASTS", "AST 스페이스모바일")], "quality": "혼합", "note": "미국 상장 발사체·위성통신 기업 중심; 국내 기업별 실제 매출·수주 노출은 별도 검증"},
    "조선·해양플랜트": {"etf": ("XLI", "미국 산업재 ETF"), "leaders": [("HII", "헌팅턴 잉걸스"), ("GD", "제너럴 다이내믹스")], "quality": "간접", "note": "미국 상장 상선 조선업 비교군이 제한적이어서 해군 조선·산업재를 간접 참고"},
    "금융·보험": {"etf": ("XLF", "미국 금융 섹터 ETF"), "leaders": [("JPM", "JP모건"), ("GS", "골드만삭스")] , "quality": "혼합", "note": "은행·자본시장 대표기업; 보험은 KIE 보조지표"},
    "통신서비스": {"etf": ("IYZ", "미국 통신서비스 ETF"), "leaders": [("TMUS", "T-모바일"), ("VZ", "버라이즌")] , "quality": "직접", "note": "통신서비스 사업자 중심"},
    "네트워크·광통신": {"etf": ("XTL", "미국 통신장비 ETF"), "leaders": [("ANET", "아리스타 네트웍스"), ("CIEN", "시에나")] , "quality": "직접", "note": "네트워크 장비·광통신 기업 중심"},
    "화장품": {"etf": ("XLY", "미국 경기소비재 ETF"), "leaders": [("ELF", "엘프뷰티"), ("EL", "에스티로더")] , "quality": "간접", "note": "미국 전용 화장품 ETF 대체가 아닌 소비·뷰티 기업 참고 바스켓"},
    "2차전지·ESS": {"etf": ("LIT", "리튬·배터리 글로벌 ETF"), "leaders": [("ALB", "앨버말"), ("FLNC", "플루언스 에너지"), ("QS", "퀀텀스케이프")], "quality": "혼합", "note": "LIT 2026-10-02 보유내역에 삼성SDI(006400)·LG에너지솔루션(373220)이 포함되어 ETF는 참고용으로만 표시하고 시차검증·점수는 미국 상장 기업만 사용"},
    "AI·데이터센터": {"etf": ("AIQ", "AI·기술 ETF"), "leaders": [("MSFT", "마이크로소프트"), ("ORCL", "오라클"), ("VRT", "버티브")] , "quality": "혼합", "note": "AI·클라우드·데이터센터 전력·냉각을 함께 관찰"},
    "태양광·신재생": {"etf": ("TAN", "미국 태양광 ETF"), "leaders": [("FSLR", "퍼스트솔라"), ("ENPH", "인페이즈 에너지"), ("NXT", "넥스트파워")], "quality": "혼합", "note": "태양광 제조·전력변환·추적장치 대표기업; 정책·금리 민감도 높음"},
    "에너지·정유": {"etf": ("XLE", "미국 에너지 섹터 ETF"), "leaders": [("XOM", "엑슨모빌"), ("CVX", "셰브론"), ("SLB", "슐럼버거")], "quality": "직접", "note": "원유·가스·에너지 서비스 기업 바스켓"},
    "소재·금속": {"etf": ("XLB", "미국 소재 섹터 ETF"), "leaders": [("FCX", "프리포트맥모란"), ("NUE", "뉴코"), ("AA", "알코아")], "quality": "혼합", "note": "구리·철강·알루미늄 등 산업 소재 참고"},
}

US_WATCHLIST = [
    ("매크로", "EWY", "MSCI 한국 ETF (야간대용)"),
    ("매크로", "NQ=F", "나스닥100 선물"),
    ("매크로", "ES=F", "S&P500 선물"),
    ("매크로", "SPY", "S&P500 ETF (미국시장 기준)"),
    ("매크로", "^VIX", "공포지수 (VIX)"),
    ("매크로", "^SOX", "필라델피아 반도체"),
    ("매크로", "KRW=X", "원/달러 환율"),
    ("매크로", "^TNX", "미 10년물 금리"),
]
for _sector, _cfg in US_SECTOR_CONFIG.items():
    US_WATCHLIST.append((_sector, _cfg["etf"][0], _cfg["etf"][1]))
    US_WATCHLIST.extend((_sector, sym, name) for sym, name in _cfg.get("leaders", []))

KR_UNIVERSE = [
    ("로봇", "277810", ".KQ", "레인보우로보틱스"),
    ("로봇", "454910", ".KS", "두산로보틱스"),
    ("로봇", "108490", ".KQ", "로보티즈"),
    ("로봇", "466100", ".KQ", "클로봇"),
    ("로봇", "058610", ".KQ", "에스피지"),
    ("로봇", "348340", ".KQ", "뉴로메카"),
    ("로봇", "389500", ".KQ", "에스비비테크"),
    ("로봇", "381620", ".KQ", "제닉스로보틱스"),
    ("보안", "053800", ".KQ", "안랩"),
    ("보안", "411080", ".KQ", "샌즈랩"),
    ("보안", "434480", ".KQ", "모니터랩"),
    ("보안", "263860", ".KQ", "지니언스"),
    ("보안", "042510", ".KQ", "라온시큐어"),
    ("보안", "456010", ".KQ", "아이씨티케이"),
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
    ("바이오", "397030", ".KQ", "에이프릴바이오"),
    ("바이오", "053030", ".KQ", "바이넥스"),
    ("반도체", "005930", ".KS", "삼성전자"),
    ("반도체", "000660", ".KS", "SK하이닉스"),
    ("반도체", "042700", ".KS", "한미반도체"),
    ("반도체", "058470", ".KQ", "리노공업"),
    ("반도체", "036930", ".KQ", "주성엔지니어링"),
    ("반도체", "403870", ".KQ", "HPSP"),
    ("전력기기·전력망", "267260", ".KS", "HD현대일렉트릭"),
    ("전력기기·전력망", "298040", ".KS", "효성중공업"),
    ("전력기기·전력망", "010120", ".KS", "LS ELECTRIC"),
    ("전력기기·전력망", "103590", ".KS", "일진전기"),
    ("전력기기·전력망", "062040", ".KS", "산일전기"),
    ("원전·SMR", "034020", ".KS", "두산에너빌리티"),
    ("원전·SMR", "052690", ".KS", "한전기술"),
    ("원전·SMR", "083650", ".KQ", "BHI"),
    ("방산", "012450", ".KS", "한화에어로스페이스"),
    ("방산", "079550", ".KS", "LIG넥스원"),
    ("방산", "064350", ".KS", "현대로템"),
    ("방산", "272210", ".KS", "한화시스템"),
    ("우주항공·위성", "047810", ".KS", "한국항공우주"),
    ("우주항공·위성", "211270", ".KQ", "AP위성"),
    ("우주항공·위성", "462350", ".KQ", "이노스페이스"),
    ("조선·해양플랜트", "042660", ".KS", "한화오션"),
    ("조선·해양플랜트", "329180", ".KS", "HD현대중공업"),
    ("조선·해양플랜트", "010140", ".KS", "삼성중공업"),
    ("조선·해양플랜트", "009540", ".KS", "HD한국조선해양"),
    ("금융·보험", "105560", ".KS", "KB금융"),
    ("금융·보험", "055550", ".KS", "신한지주"),
    ("금융·보험", "138040", ".KS", "메리츠금융지주"),
    ("금융·보험", "005830", ".KS", "DB손해보험"),
    ("통신서비스", "017670", ".KS", "SK텔레콤"),
    ("통신서비스", "030200", ".KS", "KT"),
    ("통신서비스", "032640", ".KS", "LG유플러스"),
    ("네트워크·광통신", "032500", ".KQ", "케이엠더블유"),
    ("네트워크·광통신", "073490", ".KQ", "LIG아큐버"),
    ("화장품", "278470", ".KS", "에이피알"),
    ("화장품", "257720", ".KQ", "실리콘투"),
    ("화장품", "192820", ".KS", "코스맥스"),
    ("화장품", "161890", ".KS", "한국콜마"),
    ("화장품", "090430", ".KS", "아모레퍼시픽"),
    ("2차전지·ESS", "373220", ".KS", "LG에너지솔루션"),
    ("2차전지·ESS", "006400", ".KS", "삼성SDI"),
    ("2차전지·ESS", "247540", ".KQ", "에코프로비엠"),
    ("2차전지·ESS", "003670", ".KS", "포스코퓨처엠"),
    ("AI·데이터센터", "018260", ".KS", "삼성SDS"),
    ("AI·데이터센터", "035420", ".KS", "NAVER"),
    ("AI·데이터센터", "066570", ".KS", "LG전자"),
    ("AI·데이터센터", "083450", ".KQ", "GST"),
    ("에너지·정유", "010950", ".KS", "S-Oil"),
    ("에너지·정유", "078930", ".KS", "GS"),
    ("에너지·정유", "018670", ".KS", "SK가스"),
    ("소재·금속", "005490", ".KS", "POSCO홀딩스"),
    ("소재·금속", "010130", ".KS", "고려아연"),
    ("소재·금속", "004020", ".KS", "현대제철"),
    ("태양광·신재생", "009830", ".KS", "한화솔루션"),
    ("태양광·신재생", "010060", ".KS", "OCI홀딩스"),
    ("태양광·신재생", "322000", ".KS", "HD현대에너지솔루션"),
]

US_NEWS_QUERIES = [
    ("🇺🇸 미장 메인", '"Wall Street" OR "S&P 500" OR "Nasdaq" OR "Stock market today" OR "Fed" when:1d'),
    ("매크로·연준", '"Federal Reserve" OR "Powell" OR "US tariff" OR "CPI" OR "Treasury yield" when:2d'),
    ("반도체·AI", '"NVIDIA" OR "TSMC" OR "AI chips" OR "semiconductor export" OR "Micron" when:2d'),
    ("AI·데이터센터", '"AI data center" OR "hyperscaler capex" OR "data center cooling" OR "cloud infrastructure" when:2d'),
    ("로봇·자동화", '"industrial robotics" OR "humanoid robot" OR "robotics automation" OR "Tesla Optimus" when:2d'),
    ("보안·네트워크", '"Palo Alto Networks" OR "CrowdStrike" OR "cybersecurity" OR "optical networking" when:2d'),
    ("자동차·배터리", '"EV demand" OR "battery storage" OR "lithium" OR "Tesla" OR "automotive tariff" when:2d'),
    ("바이오·제약", '"FDA approval" OR "Eli Lilly" OR "biotech" OR "Phase 3 trial" when:2d'),
    ("원전·SMR", '"nuclear power" OR "small modular reactor" OR "uranium" OR "BWXT" OR "Constellation Energy" when:2d'),
    ("전력망·전력기기", '"power grid" OR "transformer demand" OR "Eaton" OR "GE Vernova" OR "Quanta Services" when:2d'),
    ("방산", '"defense contract" OR "Lockheed Martin" OR "RTX" OR "NATO defense spending" when:2d'),
    ("조선·해양", '"shipbuilding" OR "US Navy" OR "HII" OR "offshore vessel" when:2d'),
    ("우주항공·위성", '"Rocket Lab" OR "AST SpaceMobile" OR "satellite launch" OR "space economy" when:2d'),
    ("금융·보험", '"US banks" OR "financial sector" OR "insurance stocks" OR "bank earnings" when:2d'),
    ("통신·광통신", '"5G" OR "6G" OR "telecom network" OR "Arista Networks" OR "Ciena" when:2d'),
    ("화장품·뷰티", '"e.l.f. Beauty" OR "Estee Lauder" OR "Ulta Beauty" OR "beauty retail" when:2d'),
    ("에너지·소재", '"crude oil" OR "refining margins" OR "copper" OR "industrial metals" OR "materials stocks" when:2d'),
    ("태양광·신재생", '"solar energy" OR "First Solar" OR "Enphase" OR "solar tariffs" OR "clean energy policy" when:2d'),
]

KR_MAIN_QUERIES = [
    ("증시시황", '(코스피 OR 코스닥 OR 증시 마감 OR 외국인 순매수 OR 기관 순매수) when:1d'),
    ("주도주·실적", '(삼성전자 OR SK하이닉스 OR 한화에어로스페이스 OR HD현대중공업 OR LG에너지솔루션 OR LS ELECTRIC) (주가 OR 실적 OR 수주 OR 급등 OR 목표가) when:1d'),
    ("특징주·테마", '(특징주 OR 신고가 OR 상한가 OR 수급) (반도체 OR 로봇 OR 바이오 OR 방산 OR 우주항공 OR 원전 OR 전력망 OR 2차전지 OR AI데이터센터 OR 태양광) when:1d'),
]

KR_POLICY_QUERIES = [
    ("반도체·AI·로봇", '(산업통상자원부 OR 과기정통부 OR 정부) (반도체 OR AI OR 로봇 OR 첨단전략산업) (지원 OR 보조금 OR 예산 OR 확정) when:3d'),
    ("AI데이터센터·통신", '(과기정통부 OR 산업부 OR 정부) (AI데이터센터 OR 데이터센터 OR 클라우드 OR 광통신 OR 6G) (투자 OR 구축 OR 지원 OR 확정) when:3d'),
    ("원전·SMR", '(산업부 OR 한전 OR 정부) (원전 OR SMR OR 핵연료 OR 우라늄) (수주 OR 착공 OR 계획 OR 확정) when:3d'),
    ("전력망·전력기기", '(산업부 OR 한전 OR 정부) (전력망 OR 송전 OR 변압기 OR 배전 OR 전력기기) (투자 OR 증설 OR 수주 OR 확정) when:3d'),
    ("방산·조선·우주", '(방사청 OR 국방부 OR 산업부) (방산 OR K-방산 OR 조선 OR MRO OR 우주항공 OR 위성) (계약 OR 수주 OR 지원) when:3d'),
    ("2차전지·ESS", '(산업부 OR 환경부 OR 정부) (2차전지 OR 배터리 OR ESS OR 전고체) (지원 OR 투자 OR 수출 OR 확정) when:3d'),
    ("태양광·신재생", '(산업부 OR 환경부 OR 정부) (태양광 OR 재생에너지 OR 신재생에너지 OR 분산에너지) (보급 OR 입찰 OR 지원 OR 예산 OR 확정) when:3d'),
    ("금융·에너지·소재", '(금융위원회 OR 기재부 OR 한국은행 OR 산업부) (밸류업 OR 기준금리 OR 정유 OR 구리 OR 철강 OR 소재) (정책 OR 세제 OR 지원 OR 확정) when:3d'),
]

KR_NOISE_KW = (
    "[표]", "[공시]", "[코스닥공시]", "[유가증권공시]", "[인사]", "[부고]", "[포토]",
    "분양", "아파트", "로또", "날씨", "운세", "뉴스와이어", "보도자료", "주식초고수"
)

US_TIER1_PRESS = (
    "CNBC", "Reuters", "Bloomberg", "The Wall Street Journal", "WSJ",
    "MarketWatch", "Yahoo Finance", "Barron's", "Financial Times", "Investor's Business Daily"
)

US_NOISE_PRESS = (
    "PR Newswire", "GlobeNewswire", "Business Wire", "ACCESSWIRE",
    "MarketBeat", "TipRanks", "Zacks", "Motley Fool"
)


# News ranking/filter keywords. These constants are deliberately defined
# alongside the query configuration so every provider uses the same vocabulary.
KR_MAIN_HOT_KW = (
    "코스피", "코스닥", "외국인", "기관", "순매수", "신고가", "상한가",
    "실적", "수주", "반도체", "AI", "로봇", "원전", "SMR", "전력망",
    "변압기", "방산", "우주항공", "조선", "2차전지", "ESS", "데이터센터",
    "광통신", "태양광", "정책", "금리",
)

KR_TIER1_PRESS = (
    "연합뉴스", "한국경제", "매일경제", "서울경제", "이데일리",
    "머니투데이", "뉴스1", "뉴시스", "조선비즈", "파이낸셜뉴스",
    "아시아경제", "전자신문", "디지털타임스", "한겨레", "경향신문",
)

KR_POLICY_HOT_KW = (
    "지원", "보조금", "예산", "확정", "투자", "수주", "정책",
    "규제", "세액공제", "법안", "공급망", "전략", "인허가",
    "착공", "증설", "입찰", "국책", "금융지원",
)

US_HOT_KW = (
    "fed", "federal reserve", "powell", "cpi", "tariff", "treasury yield",
    "nvidia", "tsmc", "semiconductor", "ai chips", "micron",
    "ai data center", "hyperscaler", "cloud infrastructure", "robotics",
    "cybersecurity", "palo alto", "crowdstrike", "ev demand", "battery",
    "lithium", "biotech", "fda approval", "nuclear power", "small modular reactor",
    "uranium", "power grid", "transformer", "eaton", "ge vernova",
    "defense contract", "lockheed martin", "shipbuilding", "rocket lab",
    "satellite", "bank earnings", "telecom", "optical networking",
    "beauty", "crude oil", "copper", "industrial metals", "solar energy",
)

SECTOR_TO_US_ETF = {sector: cfg["etf"][0] for sector, cfg in US_SECTOR_CONFIG.items()}

# 화면용 12개 대분류. 기존 19개 세부 섹터와 국내 종목 매핑은 그대로 보존한다.
MACRO_SECTOR_GROUPS = {
    "반도체": ["반도체"],
    "AI·디지털": ["AI·데이터센터", "보안", "통신서비스", "네트워크·광통신"],
    "원전": ["원전·SMR"],
    "전력": ["전력기기·전력망"],
    "방산·우주": ["방산", "우주항공·위성"],
    "조선·해양": ["조선·해양플랜트"],
    "로봇·자동화": ["로봇"],
    "2차전지·ESS": ["2차전지·ESS"],
    "바이오·헬스케어": ["바이오"],
    "자동차·모빌리티": ["자동차"],
    "에너지·소재": ["에너지·정유", "소재·금속", "태양광·신재생"],
    "내수·금융": ["화장품", "금융·보험"],
}
LEGACY_TO_MACRO = {
    child: parent
    for parent, children in MACRO_SECTOR_GROUPS.items()
    for child in children
}

PRIORITY_RANK = {
    "👑 최우선 타깃": 1,
    "🔥 발사 대기(선취매 명당)": 2,
    "📌 눌림목 감시(단기과열)": 5,
    "📈 밴드 워킹(추세 지속)": 3,
    "👀 관심 관찰(에너지 축적)": 4,
    "⚠️ 거래량 확인 대기": 4,
    "⚠️ 수급 확인 대기": 5,
    "⚠️ 수급 우위 미확인": 5,
    "⚠️ 데이터 확인 대기": 6,
    "⚠️ 손절폭 과다·진입 보류": 6,
    "⚠️ 보상 여력 부족·진입 보류": 6,
    "⚠️ 시장 위험 확인 대기": 6,
    "⏸️ 관망(추세 미완성)": 7,
}


def translate_en_to_ko(text: str) -> str:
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
        if not np.isfinite(price) or not np.isfinite(prev) or price <= 0 or prev <= 0:
            raise ValueError("quote incomplete")
        stamp = pd.to_datetime(meta.get('regularMarketTime'), unit='s', utc=True)
        if pd.isna(stamp) or not -pd.Timedelta(minutes=5)<=pd.Timestamp.now(tz='UTC')-stamp<=pd.Timedelta(days=4):
            raise ValueError('quote stale or undated')
        chg = (price - prev) / prev * 100.0
        return {"섹터": sec, "티커": sym, "명칭": nm, "현재가": round(price, 2), "등락률_%": round(chg, 2), "상태": "OK", "시세시각":str(stamp.tz_convert(KST))}
    except Exception as e:
        return {"섹터": sec, "티커": sym, "명칭": nm, "현재가": None, "등락률_%": None, "상태": f"ERR({type(e).__name__})"}


def fetch_naver_ohlcv(ticker: str, count: int = 180) -> pd.DataFrame | None:
    """120일 밴드폭 백분위 + 5일 lookback을 위해 180거래일 수집"""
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
                    if min(open_v, high_v, low_v) <= 0:
                        continue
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
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=1y"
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


def missing_investor(reason="수급조회대기", source="-", **diagnostics):
    base = {
        "수급상태": reason, "수급점수": None, "수급방향": None,
        "외인3일": None, "기관3일": None, "순매수일수": None,
        "외인1일": None, "기관1일": None, "외인5일": None, "기관5일": None,
        "외인순매수일수": None, "기관순매수일수": None,
        "수급기준일": None, "수급일자목록": None,
        "수급지연거래일": None, "수급출처": source,
        "수급응답최신일": diagnostics.get("수급응답최신일"),
        "수급응답행수": diagnostics.get("수급응답행수", 0),
        "수급완전행수": diagnostics.get("수급완전행수", 0),
        "수급조회경로": diagnostics.get("수급조회경로", "-"),
        "수급오류요약": diagnostics.get("수급오류요약", ""),
        "수급가격일자샘플": diagnostics.get("수급가격일자샘플"),
        "수급응답일자샘플": diagnostics.get("수급응답일자샘플"),
    }
    return base


_INV_DATE_KEYS = ("bizdate", "bizDate", "localTradedAt", "localDate", "date",
                   "tradeDate", "tradingDate", "businessDate", "baseDate", "trdDd",
                   "tradeDt", "tradedAt", "tradingDateTime")
_INV_FOREIGN_KEYS = ("foreignerPureBuyQuant", "foreignPureBuyQuant",
                     "foreignerNetBuyQuant", "foreignNetBuyQuant",
                     "foreignerNetBuyQuantity", "foreignNetBuyQuantity",
                     "foreignerNetBuyQty", "foreignNetBuyQty", "frgnNetBuyQuant")
_INV_ORG_KEYS = ("organPureBuyQuant", "organizationPureBuyQuant",
                 "institutionPureBuyQuant", "organNetBuyQuant",
                 "organizationNetBuyQuant", "institutionNetBuyQuant",
                 "organizationNetBuyQuantity", "institutionNetBuyQuantity",
                 "organNetBuyQuantity", "organNetBuyQty", "institutionNetBuyQty")


def _investor_date_key(value):
    if value is None:
        return None
    raw = str(value).strip()
    digits = re.sub(r"\D", "", raw)
    # Date-only numeric values are YYYYMMDD. Do not misread 10/13-digit epochs as dates.
    if len(digits) == 8:
        try:
            return pd.Timestamp(digits).strftime("%Y%m%d")
        except Exception:
            return None
    if len(digits) in (10, 13) and raw.replace(".", "", 1).isdigit():
        try:
            unit = "s" if len(digits) == 10 else "ms"
            return pd.to_datetime(int(digits), unit=unit, utc=True).tz_convert(KST).strftime("%Y%m%d")
        except Exception:
            return None
    if len(digits) > 8:
        try:
            return pd.Timestamp(digits[:8]).strftime("%Y%m%d")
        except Exception:
            pass
    try:
        return pd.Timestamp(raw).strftime("%Y%m%d")
    except Exception:
        return None


def _investor_number(value):
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return None
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return int(value) if np.isfinite(value) else None
    raw = str(value).strip().replace(",", "").replace("−", "-").replace("＋", "+")
    if raw in ("", "-", "—", "N/A", "null", "None"):
        return None
    negative = raw.startswith("(") and raw.endswith(")")
    match = re.search(r"[+-]?\d+(?:\.\d+)?", raw)
    if not match:
        return None
    try:
        number = int(float(match.group(0)))
        return -abs(number) if negative else number
    except Exception:
        return None


def _extract_investor_rows(payload):
    """Extract partial or complete dated foreign/institution net-buy quantities."""
    found = {}

    def visit(node):
        if isinstance(node, dict):
            date_value = next((node.get(k) for k in _INV_DATE_KEYS if node.get(k) not in (None, "")), None)
            f_raw = next((node.get(k) for k in _INV_FOREIGN_KEYS if node.get(k) is not None), None)
            o_raw = next((node.get(k) for k in _INV_ORG_KEYS if node.get(k) is not None), None)
            date_key = _investor_date_key(date_value)
            f_value, o_value = _investor_number(f_raw), _investor_number(o_raw)
            if date_key and (f_value is not None or o_value is not None):
                row = found.setdefault(date_key, {"외인": None, "기관": None})
                if row["외인"] is None and f_value is not None:
                    row["외인"] = f_value
                if row["기관"] is None and o_value is not None:
                    row["기관"] = o_value
            for value in node.values():
                if isinstance(value, (dict, list)):
                    visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(payload)
    return found


def _complete_investor_row(row):
    return (row.get("외인") is not None and row.get("기관") is not None)


def fetch_naver_investor_3d(ticker: str, dates) -> dict:
    """Collect investor flows from current Naver public endpoints.

    The freshest response is selected rather than stopping at the first non-empty
    endpoint. A one-trading-session publication lag is accepted and displayed as
    stale; the flow window is aligned to the actual investor-data date, never
    relabelled as the latest price date.
    """
    price_keys = []
    try:
        for d in dates:
            key = pd.Timestamp(d).strftime("%Y%m%d")
            if key not in price_keys:
                price_keys.append(key)
        price_keys = sorted(price_keys)
        if len(price_keys) < 3:
            return missing_investor("수급 비교용 가격일 3개 미만",
                                    수급가격일자샘플=price_keys[-8:])

        latest_price = price_keys[-1]
        # Current Naver API catalog documents the front-api trend/integration
        # endpoints and the domestic detail trend endpoint. Older public paths
        # remain fallbacks, not the only source.
        urls = [
            ("Naver front-api integration",
             f"https://m.stock.naver.com/front-api/stock/domestic/integration?code={ticker}&endType=stock"),
            ("Naver front-api trend",
             f"https://m.stock.naver.com/front-api/stock/domestic/trend?code={ticker}"),
            ("Naver stock integration",
             f"https://m.stock.naver.com/api/stock/{ticker}/integration"),
            ("Naver domestic detail trend",
             f"https://m.stock.naver.com/api/domestic/detail/{ticker}/trend?tradeType=KRX&startIdx=0&pageSize=20"),
            ("Naver investor-trend v2",
             f"https://m.stock.naver.com/api/stockSecurity/investor-trend/v2/domestic/{ticker}?exchangeType=all&size=20"),
        ]
        merged = {}
        used_labels = []
        attempts = []
        stop_reason = None

        for label, url in urls:
            try:
                resp = requests.get(url, headers=HEADERS, timeout=6)
                if resp.status_code in (403, 429):
                    attempts.append(f"{label}: HTTP {resp.status_code}")
                    stop_reason = f"HTTP {resp.status_code} 접근 제한 — 추가 요청 중단"
                    break
                resp.raise_for_status()
                candidate = _extract_investor_rows(resp.json())
                if not candidate:
                    attempts.append(f"{label}: 수급 행 없음")
                    continue
                used_labels.append(label)
                attempts.append(f"{label}: {max(candidate)} / {len(candidate)}행")
                # Keep the first non-null value per field/date, but merge missing
                # fields from later endpoints. This prevents one partial endpoint
                # from erasing the other investor's value.
                for day, values in candidate.items():
                    row = merged.setdefault(day, {"외인": None, "기관": None, "출처": []})
                    for field in ("외인", "기관"):
                        if row[field] is None and values.get(field) is not None:
                            row[field] = values[field]
                    if label not in row["출처"]:
                        row["출처"].append(label)

                # Stop early only when the latest price date has a complete row
                # and the three most recent price sessions are complete.
                if latest_price in merged and _complete_investor_row(merged[latest_price]):
                    idx = price_keys.index(latest_price)
                    recent3 = price_keys[max(0, idx-2):idx+1]
                    if len(recent3) == 3 and all(k in merged and _complete_investor_row(merged[k]) for k in recent3):
                        break
            except Exception as exc:
                attempts.append(f"{label}: {type(exc).__name__}")
                continue

        response_dates = sorted(merged)
        complete_dates = [k for k in response_dates if _complete_investor_row(merged[k])]
        source_used = " + ".join(used_labels) if used_labels else "-"
        diagnostics = {
            "수급응답최신일": response_dates[-1] if response_dates else None,
            "수급응답행수": len(response_dates),
            "수급완전행수": len(complete_dates),
            "수급조회경로": " | ".join(attempts),
            "수급오류요약": stop_reason or " / ".join(attempts[-3:]),
            "수급가격일자샘플": price_keys[-8:],
            "수급응답일자샘플": response_dates[-8:],
        }

        matched_indices = [i for i, key in enumerate(price_keys)
                           if key in merged and _complete_investor_row(merged[key])]
        if not matched_indices:
            partial = sum(1 for k in response_dates if merged[k].get("외인") is not None or merged[k].get("기관") is not None)
            if stop_reason:
                reason = stop_reason
            elif complete_dates:
                reason = (f"수급 기준일 불일치 (가격 최신 {latest_price}, "
                          f"응답 최신 {response_dates[-1]}; 가격일자와 공통 날짜 없음)")
            else:
                reason = (f"외인·기관 동시 데이터 없음 (가격 최신 {latest_price}, "
                          f"응답 최신 {response_dates[-1] if response_dates else '없음'}, 부분행 {partial})")
            return missing_investor(reason, source_used, **diagnostics)

        last_idx = matched_indices[-1]
        lag = len(price_keys) - 1 - last_idx
        if lag > 1:
            return missing_investor(
                f"수급 데이터 지연 ({lag}거래일; 가격 최신 {latest_price}, 응답 최신 {response_dates[-1]})",
                source_used, **diagnostics)
        if last_idx < 2:
            return missing_investor("수급 연속 3거래일 부족", source_used, **diagnostics)

        keys3 = price_keys[last_idx-2:last_idx+1]
        if not all(k in merged and _complete_investor_row(merged[k]) for k in keys3):
            return missing_investor(
                f"수급 최근 3거래일 연속 행 부족 (수급 최신 {price_keys[last_idx]})",
                source_used, **diagnostics)

        f3_rows = [merged[k]["외인"] for k in keys3]
        o3_rows = [merged[k]["기관"] for k in keys3]
        fs, os = sum(f3_rows), sum(o3_rows)
        total = fs + os
        positive_days = sum(a+b > 0 for a,b in zip(f3_rows,o3_rows))
        if fs > 0 and os > 0:
            base, label = 6, "🤝 외인·기관 동반매수"
        elif fs > 0 and os < 0:
            base, label = (3 if total > 0 else 1), "🌍 외국인 매수·기관 매도"
        elif os > 0 and fs < 0:
            base, label = (3 if total > 0 else 1), "🏛️ 기관 매수·외국인 매도"
        elif fs > 0:
            base, label = 3, "🌍 외국인 순매수 우위"
        elif os > 0:
            base, label = 3, "🏛️ 기관 순매수 우위"
        elif fs < 0 and os < 0:
            base, label = 0, "🔻 외인·기관 동반매도"
        elif total < 0:
            base, label = 0, "🔻 합산 순매도"
        else:
            base, label = 0, "⚖️ 수급 중립"
        direction = 10 if fs > 0 and os > 0 else (5 if total > 0 else (-5 if total < 0 else 0))

        keys5 = price_keys[last_idx-4:last_idx+1] if last_idx >= 4 else []
        if len(keys5) == 5 and all(k in merged and _complete_investor_row(merged[k]) for k in keys5):
            f5 = sum(merged[k]["외인"] for k in keys5)
            o5 = sum(merged[k]["기관"] for k in keys5)
        else:
            f5 = o5 = None
        used_dates = keys3
        used_sources = sorted({src for k in used_dates for src in merged[k].get("출처", [])})
        source_used = " + ".join(used_sources) if used_sources else source_used
        delay_text = f" (확정 수급 {lag}거래일 지연)" if lag else ""
        return {
            "수급상태": label + delay_text,
            "수급점수": base + (4 if positive_days >= 2 and total > 0 else 0),
            "수급방향": direction,
            "외인3일": fs, "기관3일": os, "순매수일수": positive_days,
            "외인1일": f3_rows[-1], "기관1일": o3_rows[-1],
            "외인5일": f5, "기관5일": o5,
            "외인순매수일수": sum(x > 0 for x in f3_rows),
            "기관순매수일수": sum(x > 0 for x in o3_rows),
            "수급기준일": pd.Timestamp(keys3[-1]).strftime("%Y-%m-%d"),
            "수급일자목록": [pd.Timestamp(k).strftime("%Y-%m-%d") for k in keys3],
            "수급지연거래일": lag, "수급출처": source_used,
            **diagnostics,
        }
    except Exception as exc:
        return missing_investor(f"수급 처리 실패 ({type(exc).__name__})")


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
        if not np.isfinite(corr_20) or len(merged) < days:
            return {"상관계수_20일": None, "동조화판정": "표본 부족/상관 미확인"}
        status = (
            "동일 날짜 양의 상관(선행 미검증)" if corr_20 >= 0.35
            else ("동일 날짜 약한 양의 상관" if corr_20 >= 0.20 else "동일 날짜 낮은/음의 상관")
        )
        return {"상관계수_20일": round(corr_20, 3), "동조화판정": status}
    except Exception:
        return {"상관계수_20일": None, "동조화판정": "조회실패"}


def _split_title_press(raw_title: str, default_press: str = "-") -> tuple[str, str]:
    t = re.sub(r"\s+", " ", (raw_title or "")).strip()
    if " - " in t:
        head, tail = t.rsplit(" - ", 1)
        if 1 <= len(tail.strip()) <= 30:
            return head.strip(), tail.strip()
    return t, default_press


def _norm_news_key(title: str) -> str:
    clean = re.sub(r"\[[^\]]*\]", "", title or "")
    clean = re.sub(r"[^0-9A-Za-z가-힣]+", "", clean).lower()
    return clean[:16]


def _detect_kr_sector(title: str) -> str:
    low = (title or "").lower()
    for sec, terms in SECTOR_TERMS.items():
        if any(k in low for k in terms):
            return sec
    return "증시전체"


class NewsRows(list):
    """List-compatible news result carrying source-level diagnostics."""
    def __init__(self, values=(), diagnostics=None):
        super().__init__(values)
        self.diagnostics = list(diagnostics or [])


def _news_diag(source, query, status, raw_count=0, candidate_count=0, kept_count=0, detail=""):
    return {
        "출처": str(source), "검색어": str(query), "상태": str(status),
        "원시항목": int(raw_count or 0), "필터후후보": int(candidate_count or 0),
        "최종수집": int(kept_count or 0), "상세": str(detail)[:240],
    }


def fetch_naver_finance_main_news(limit: int = 15) -> list[dict]:
    """네이버증권 주요뉴스 직접 수집 (모바일 API -> 웹 메인뉴스 백업), 출처별 진단 포함."""
    rows = NewsRows()
    diagnostics = []
    seen = set()
    api_urls = [
        "https://m.stock.naver.com/api/news/list?category=mainnews&pageSize=20",
        "https://m.stock.naver.com/front-api/news/list?category=mainnews&pageSize=20",
    ]
    for url in api_urls:
        try:
            r = requests.get(url, headers=HEADERS, timeout=7)
            if not r.ok:
                diagnostics.append(_news_diag("Naver Finance API", url.split("/")[3], "HTTP_ERROR", detail=f"HTTP {r.status_code}"))
                continue
            payload = r.json()
            items = payload if isinstance(payload, list) else (
                payload.get("items") or payload.get("datas") or payload.get("result") or []
            )
            before = len(rows)
            for it in items:
                if not isinstance(it, dict):
                    continue
                title = re.sub(r"<[^>]+>", "", str(it.get("tit") or it.get("title") or "")).strip()
                if not title or any(nk in title for nk in KR_NOISE_KW):
                    continue
                key = _norm_news_key(title)
                if not key or key in seen:
                    continue
                seen.add(key)
                press = str(it.get("ohnm") or it.get("officeName") or "네이버증권").strip()
                oid = str(it.get("oid") or it.get("officeId") or "").strip()
                aid = str(it.get("aid") or it.get("articleId") or "").strip()
                link = str(it.get("link") or it.get("url") or "").strip()
                if not link and oid and aid:
                    link = f"https://n.news.naver.com/mnews/article/{oid}/{aid}"
                dt_raw = str(it.get("dt") or it.get("datetime") or "").strip()
                if len(dt_raw) >= 12 and dt_raw[:12].isdigit():
                    pub = f"{dt_raw[:4]}-{dt_raw[4:6]}-{dt_raw[6:8]} {dt_raw[8:10]}:{dt_raw[10:12]}"
                else:
                    pub = dt_raw or datetime.now(KST).strftime("%Y-%m-%d %H:%M")
                sec = _detect_kr_sector(title)
                hits = [k for k in KR_MAIN_HOT_KW if k.lower() in title.lower()]
                rows.append({
                    "구분": "네이버증권 메인", "섹터": sec,
                    "중요도": "📌 메인시황" if sec == "증시전체" else "🔥 주도섹터",
                    "언론사": press, "키워드": ", ".join(hits[:4]) if hits else "-",
                    "제목": title, "발행시각": pub,
                    "링크": link or "https://finance.naver.com/news/mainnews.naver",
                })
                if len(rows) >= limit:
                    break
            diagnostics.append(_news_diag(
                "Naver Finance API", url.split("/")[3],
                "OK" if len(rows) > before else ("EMPTY_AFTER_FILTER" if items else "EMPTY_RESPONSE"),
                raw_count=len(items), candidate_count=len(items), kept_count=len(rows)-before,
                detail=f"HTTP {r.status_code}"
            ))
            if rows:
                rows.diagnostics = diagnostics
                return rows
        except Exception as exc:
            diagnostics.append(_news_diag("Naver Finance API", url.split("/")[3], "REQUEST_OR_PARSE_ERROR", detail=f"{type(exc).__name__}: {exc}"))

    try:
        r = requests.get("https://finance.naver.com/news/mainnews.naver", headers=HEADERS, timeout=7)
        if not r.ok:
            diagnostics.append(_news_diag("Naver Finance HTML", "mainnews.naver", "HTTP_ERROR", detail=f"HTTP {r.status_code}"))
        else:
            html = r.content.decode("euc-kr", errors="ignore")
            # Naver markup varies in attribute order, quote style and nested spans.
            # Parse the articleSubject container first, then its first anchor.
            subject_blocks = re.findall(
                r'<dd\b[^>]*class\s*=\s*["\'][^"\']*articleSubject[^"\']*["\'][^>]*>(.*?)</dd>',
                html, flags=re.IGNORECASE | re.DOTALL,
            )
            matches = []
            for block in subject_blocks:
                anchor = re.search(
                    r'<a\b[^>]*href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                    block, flags=re.IGNORECASE | re.DOTALL,
                )
                if anchor:
                    raw_title = re.sub(r"<[^>]+>", " ", anchor.group(2))
                    matches.append((anchor.group(1), html_unescape(raw_title)))
            before = len(rows)
            for href, raw_t in matches:
                title = re.sub(r"\s+", " ", raw_t).strip()
                if not title or any(nk in title for nk in KR_NOISE_KW):
                    continue
                key = _norm_news_key(title)
                if not key or key in seen:
                    continue
                seen.add(key)
                link = href if href.startswith("http") else f"https://finance.naver.com{href}"
                sec = _detect_kr_sector(title)
                hits = [k for k in KR_MAIN_HOT_KW if k.lower() in title.lower()]
                rows.append({
                    "구분": "네이버증권 메인", "섹터": sec,
                    "중요도": "📌 메인시황" if sec == "증시전체" else "🔥 주도섹터",
                    "언론사": "네이버증권", "키워드": ", ".join(hits[:4]) if hits else "-",
                    "제목": title, "발행시각": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
                    "링크": link,
                })
                if len(rows) >= limit:
                    break
            diagnostics.append(_news_diag(
                "Naver Finance HTML", "mainnews.naver",
                "OK" if len(rows) > before else ("EMPTY_AFTER_FILTER" if matches else ("SELECTOR_MISS" if html.strip() else "EMPTY_RESPONSE")),
                raw_count=len(matches), candidate_count=len(matches), kept_count=len(rows)-before,
                detail=f"HTTP {r.status_code}"
            ))
    except Exception as exc:
        diagnostics.append(_news_diag("Naver Finance HTML", "mainnews.naver", "REQUEST_OR_PARSE_ERROR", detail=f"{type(exc).__name__}: {exc}"))
    rows.diagnostics = diagnostics
    return rows

def fetch_kr_main_news() -> list[dict]:
    """네이버증권 주요뉴스 + 메이저 경제언론 증시 메인 헤드라인 통합 수집."""
    base_rows = fetch_naver_finance_main_news(limit=12)
    rows = NewsRows(base_rows, diagnostics=getattr(base_rows, "diagnostics", []))
    seen = {_norm_news_key(r["제목"]) for r in rows}

    for cat, query in KR_MAIN_QUERIES:
        url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=ko&gl=KR&ceid=KR:ko"
        try:
            response = requests.get(url, headers=HEADERS, timeout=10)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            items = root.findall(".//item")[:10]
            candidates = []
            for node in items:
                raw_title = (node.findtext("title") or "").strip()
                pub = (node.findtext("pubDate") or "").strip()
                link = (node.findtext("link") or "").strip()
                title, press = _split_title_press(raw_title, "경제뉴스")
                if not title or any(nk in title for nk in KR_NOISE_KW):
                    continue
                is_tier1 = any(p in press for p in KR_TIER1_PRESS)
                candidates.append((0 if is_tier1 else 1, title, press, pub, link))
            candidates.sort(key=lambda x: x[0])

            added = 0
            for _, title, press, pub, link in candidates:
                key = _norm_news_key(title)
                if not key or key in seen:
                    continue
                seen.add(key)
                sec = _detect_kr_sector(title)
                hits = [k for k in KR_MAIN_HOT_KW if k.lower() in title.lower()]
                rows.append({
                    "구분": cat, "섹터": sec,
                    "중요도": "📌 메인시황" if cat == "증시시황" else ("🔥 주도섹터" if hits else "주요뉴스"),
                    "언론사": press, "키워드": ", ".join(hits[:4]) if hits else "-",
                    "제목": title, "발행시각": pub, "링크": link,
                })
                added += 1
                if added >= 4:
                    break
            rows.diagnostics.append(_news_diag(
                "Google News KR RSS", query,
                "OK" if added else ("EMPTY_AFTER_FILTER" if items else "EMPTY_RESPONSE"),
                raw_count=len(items), candidate_count=len(candidates), kept_count=added,
                detail=f"HTTP {response.status_code}"
            ))
        except Exception as exc:
            rows.diagnostics.append(_news_diag("Google News KR RSS", query, "REQUEST_OR_PARSE_ERROR", detail=f"{type(exc).__name__}: {exc}"))
    return rows

def fetch_us_news(item: tuple) -> list[dict]:
    sector, query = item
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en"
    rows = NewsRows()
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        root = ET.fromstring(response.content)
        items = root.findall(".//item")[:10]
        candidates = []
        for node in items:
            raw_title = (node.findtext("title") or "").strip()
            pub = (node.findtext("pubDate") or "").strip()
            link = (node.findtext("link") or "").strip()
            title, press = _split_title_press(raw_title, "US Market")
            if not title or any(np_name.lower() in press.lower() for np_name in US_NOISE_PRESS):
                continue
            is_tier1 = any(tp.lower() in press.lower() for tp in US_TIER1_PRESS)
            candidates.append((0 if is_tier1 else 1, title, press, pub, link))
        candidates.sort(key=lambda x: x[0])

        limit = 5 if sector == "🇺🇸 미장 메인" else 3
        seen = set()
        for _, title, press, pub, link in candidates:
            key = _norm_news_key(title)
            if not key or key in seen:
                continue
            seen.add(key)
            hits = [k for k in US_HOT_KW if k in title.lower()]
            ko_title = translate_en_to_ko(title)
            rows.append({
                "섹터": sector,
                "긴급도": "📌 메인" if sector == "🇺🇸 미장 메인" else ("🔥 HOT" if hits else "일반"),
                "언론사": press, "키워드": ", ".join(hits[:4]) if hits else "-",
                "한글제목": ko_title, "헤드라인": title,
                "발행시각": pub, "링크": link,
            })
            if len(rows) >= limit:
                break
        rows.diagnostics = [_news_diag(
            "Google News US RSS", query,
            "OK" if rows else ("EMPTY_AFTER_FILTER" if items else "EMPTY_RESPONSE"),
            raw_count=len(items), candidate_count=len(candidates), kept_count=len(rows),
            detail=f"HTTP {response.status_code}"
        )]
    except Exception as exc:
        rows.diagnostics = [_news_diag("Google News US RSS", query, "REQUEST_OR_PARSE_ERROR", detail=f"{type(exc).__name__}: {exc}")]
    return rows


def fetch_kr_policy_news(item: tuple) -> list[dict]:
    theme, query = item
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=ko&gl=KR&ceid=KR:ko"
    rows = NewsRows()
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        root = ET.fromstring(response.content)
        items = root.findall(".//item")[:10]
        candidates = []
        for node in items:
            raw_title = (node.findtext("title") or "").strip()
            pub = (node.findtext("pubDate") or "").strip()
            link = (node.findtext("link") or "").strip()
            title, press = _split_title_press(raw_title, "경제정책")
            if not title or any(nk in title for nk in KR_NOISE_KW):
                continue
            is_tier1 = any(p in press for p in KR_TIER1_PRESS)
            hits = [k for k in KR_POLICY_HOT_KW if k in title]
            candidates.append((0 if is_tier1 else 1, 0 if hits else 1, title, press, hits, pub, link))
        candidates.sort(key=lambda x: (x[0], x[1]))

        seen = set()
        for _, _, title, press, hits, pub, link in candidates:
            key = _norm_news_key(title)
            if not key or key in seen:
                continue
            seen.add(key)
            rows.append({
                "테마": theme, "중요도": "🏛️ 핵심정책" if hits else "정책동향",
                "언론사": press, "키워드": ", ".join(hits[:4]) if hits else "-",
                "제목": title, "발행시각": pub, "링크": link,
            })
            if len(rows) >= 4:
                break
        rows.diagnostics = [_news_diag(
            "Google News KR Policy RSS", query,
            "OK" if rows else ("EMPTY_AFTER_FILTER" if items else "EMPTY_RESPONSE"),
            raw_count=len(items), candidate_count=len(candidates), kept_count=len(rows),
            detail=f"HTTP {response.status_code}"
        )]
    except Exception as exc:
        rows.diagnostics = [_news_diag("Google News KR Policy RSS", query, "REQUEST_OR_PARSE_ERROR", detail=f"{type(exc).__name__}: {exc}")]
    return rows

def wilder_rsi(close, n=14):
    """첫 n개 변화량의 단순평균으로 시작하는 Wilder RSI."""
    delta = close.diff().to_numpy(dtype=float)
    out = np.full(len(close), np.nan)
    if len(close) <= n:
        return pd.Series(out, index=close.index)
    up, down = np.maximum(delta[1:], 0), np.maximum(-delta[1:], 0)
    gain, loss = float(up[:n].mean()), float(down[:n].mean())
    for i in range(n, len(close)):
        if i > n:
            gain = (gain*(n-1) + up[i-1])/n
            loss = (loss*(n-1) + down[i-1])/n
        out[i] = 50 if gain == loss == 0 else (100 if loss == 0 else 100 - 100/(1+gain/loss))
    return pd.Series(out, index=close.index)


def completed_daily_bars(df, now=None):
    """KST 16시 이전 당일 봉 제외. 휴장/특별 연장장 달력은 별도 연동 필요."""
    if df is None:
        return None
    now = now or datetime.now(KST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)
    now = now.astimezone(KST)
    today = pd.Timestamp(now.date())
    idx = pd.DatetimeIndex(df.index)
    if idx.tz is not None:
        idx = idx.tz_convert(KST).tz_localize(None)
    df = df.copy()
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df.loc[df.index < today] if now.hour < 16 else df.loc[df.index <= today]


def unavailable(item, reason):
    sector, ticker, _, name = item
    return {"섹터": sector, "종목코드": ticker, "종목명": name,
            "패턴점수": None, "기술점수75": None, "기술환산점수": None,
            "수급점수15": None, "섹터점수10": None, "과열감점": 0,
            "수급점수": None, "수급방향": None, "기술패턴환산점수": None,
            "5일등락_%": None, "거래량배수": None, "상태분류": "데이터부족",
            "기준진입가": None, "ATR14": None, "ATR14_%": None,
            "손절가": None, "손절_%": None, "손절기준": "산정 불가",
            "기준지지선": None, "목표가": None, "목표_%": None, "목표2가": None,
            "목표2_%": None, "목표기준": "산정 불가", "손익비": None, "손익비2": None,
            "손절폭경고": True, "리스크상태": "산정 불가", "리스크설명": reason,
            "점수체계버전": "V8.2_SINGLE_100", "섹터점수확인배점": 0,
            "점수커버리지_점": 0, "점수커버리지_%": 0.0,
            "점수기준범위": "산정 불가", "점수확인범위": "가격 데이터 미확인",
            "데이터상태": reason, "점수상세": []}, []


def analyze_kr_item(item):
    try:
        _, ticker, suffix, _ = item
        now = datetime.now(KST)
        df = completed_daily_bars(fetch_naver_ohlcv(ticker, count=180), now)
        source = "Naver"
        if df is None or len(df) < 144:
            df = completed_daily_bars(fetch_yahoo_ohlcv_backup(ticker, suffix), now)
            source = "Yahoo"
        if df is None or len(df) < 144:
            return unavailable(item, "확정 일봉 144개 미만/조회 실패")
        if (pd.Timestamp(now.date()) - df.index[-1]).days > 7:
            return unavailable(item, "가격 데이터 7일 초과 지연")
        inv = fetch_naver_investor_3d(ticker, df.index)
        return score_kr_history(item, df, inv, source, history_len=180)
    except Exception as exc:
        return unavailable(item, f"분석 실패: {type(exc).__name__}")


def _volume_wait_reason(index, relvol, returns, clv, wick, events, near):
    """Human-readable explanation for an upper-band volume-confirmation wait."""
    if not near:
        return "아직 볼린저 상단 접근 구간이 아닙니다."
    recent_events = [i for i in events if index - i <= 20]
    if not recent_events:
        return "상단권에 있지만 최근 20거래일 내 신규 상단 진입 이벤트가 확인되지 않았습니다."
    i = recent_events[-1]
    failures = []
    rv = relvol.iloc[i]
    ret = returns.iloc[i]
    close_loc = clv.iloc[i]
    upper_wick = wick.iloc[i]
    if pd.isna(rv) or float(rv) < 1.5:
        failures.append(f"상대거래량 {float(rv):.2f}배(<1.5배)" if pd.notna(rv) else "상대거래량 미확인")
    if pd.isna(ret) or float(ret) <= 0:
        failures.append("당일 양봉 조건 미충족")
    if pd.isna(close_loc) or float(close_loc) < 0.65:
        failures.append(f"종가 위치 {float(close_loc):.2f}(<0.65)" if pd.notna(close_loc) else "종가 위치 미확인")
    if pd.isna(upper_wick) or float(upper_wick) > 0.35:
        failures.append(f"윗꼬리 비율 {float(upper_wick):.2f}(>0.35)" if pd.notna(upper_wick) else "윗꼬리 비율 미확인")
    if not failures:
        failures.append("최근 유효 확인 이벤트가 20거래일 내에 없습니다.")
    return f"최근 상단 진입일 {i}: " + " · ".join(failures)


def _wilder_atr(high, low, close, n=14):
    prev = close.shift(1)
    tr = pd.concat([(high-low), (high-prev).abs(), (low-prev).abs()], axis=1).max(axis=1)
    out = pd.Series(np.nan, index=close.index, dtype=float)
    if len(tr) <= n:
        return out
    seed = float(tr.iloc[1:n+1].mean())
    out.iloc[n] = seed
    value = seed
    for i in range(n+1, len(tr)):
        value = (value*(n-1) + float(tr.iloc[i]))/n
        out.iloc[i] = value
    return out


def calculate_trade_plan(now, atr, low, high, confirm_idx=None,
                         confirm_age=None, band_walk=False):
    """Reference-only risk scenario from the latest completed close.

    Stop: recent confirmed breakout low (if <=5 sessions), otherwise 5-session
    low for a band walk or 10-session swing low, minus max(0.5 ATR, 0.5% price).
    Target 1: 1.5R, capped at a nearer prior 20/60-session high resistance.
    Target 2: 2R. Wide stop (>8% or >3 ATR) and low reward/risk are flagged.
    """
    now = float(now) if now is not None and np.isfinite(now) else 0.0
    atr = float(atr) if atr is not None and np.isfinite(atr) else 0.0
    empty = {
        '기준진입가': None, 'ATR14': None, 'ATR14_%': None,
        '손절가': None, '손절_%': None, '손절기준': '계산 불가',
        '기준지지선': None, '손절버퍼_ATR': None,
        '목표가': None, '목표_%': None, '목표기준': '계산 불가',
        '목표2가': None, '목표2_%': None, '손익비': None, '손익비2': None,
        '저항20일': None, '저항60일': None, '근접저항': None,
        '저항까지손익비': None, '손절폭경고': True,
        '리스크상태': '산정 불가', '리스크설명': '가격/ATR 데이터 부족',
        '진입위험': '위험가격 미산정', '확인봉거래량배수': None,
    }
    if now <= 0 or atr <= 0 or len(low) < 10 or len(high) < 10:
        return empty

    if confirm_idx is not None and confirm_age is not None and confirm_age <= 5:
        support = float(low.iloc[int(confirm_idx)])
        support_label = '최근 거래량 확인봉 저가'
    elif band_walk:
        support = float(low.tail(5).min())
        support_label = '최근 5거래일 저점'
    else:
        support = float(low.tail(10).min())
        support_label = '최근 10거래일 저점'

    buffer = max(0.5 * atr, now * 0.005)
    stop_raw = support - buffer
    if not np.isfinite(stop_raw) or stop_raw <= 0 or stop_raw >= now:
        stop_raw = now - max(atr, now * 0.02)
        support_label = 'ATR 대체 기준 (구조 지지선 확인 필요)'
    stop = max(1, int(math.floor(stop_raw)))
    risk_amount = now - stop
    if risk_amount <= 0:
        return empty

    h20 = float(high.iloc[-21:-1].max()) if len(high) >= 21 else None
    h60 = float(high.iloc[-61:-1].max()) if len(high) >= 61 else None
    resistance_candidates = [x for x in (h20, h60)
                              if x is not None and np.isfinite(x) and x > now]
    nearest = min(resistance_candidates) if resistance_candidates else None

    target_1_5r = now + 1.5 * risk_amount
    target_2r = now + 2.0 * risk_amount
    if nearest is not None and nearest < target_1_5r:
        target1_raw = nearest
        target_basis = '가까운 20/60거래일 저항 우선 (1.5R 미달 가능)'
    else:
        target1_raw = target_1_5r
        target_basis = '손절 위험폭 기준 1.5R 참고 목표'
    target1 = max(int(math.ceil(now)) + 1, int(math.ceil(target1_raw)))
    target2 = max(target1 + 1, int(math.ceil(target_2r)))

    risk_pct_abs = risk_amount / now * 100.0
    risk_atr = risk_amount / atr
    rr1 = (target1 - now) / risk_amount
    rr2 = (target2 - now) / risk_amount
    resistance_rr = (nearest - now) / risk_amount if nearest is not None else None
    too_wide = bool(risk_pct_abs > 8.0 or risk_atr > 3.0)
    if too_wide:
        risk_state = '손절폭 과다'
        risk_text = f'손절 위험 {risk_pct_abs:.2f}% / {risk_atr:.2f} ATR. 단기 매매 기준으로 손절폭이 큽니다.'
    elif rr1 < 1.5:
        risk_state = '보상 여력 부족'
        risk_text = f'가까운 저항 때문에 1차 손익비가 1:{rr1:.2f}입니다. 내부 참고 기준 1:1.5 미만입니다.'
    else:
        risk_state = '참고 시나리오'
        risk_text = f'1차 손익비 1:{rr1:.2f}, 2차 손익비 1:{rr2:.2f}. 최근 확정 종가 기준 참고값입니다.'

    return {
        '기준진입가': int(round(now)), 'ATR14': round(atr, 2),
        'ATR14_%': round(atr / now * 100, 2),
        '손절가': stop, '손절_%': round((stop / now - 1) * 100, 2),
        '손절기준': f'{support_label} - {buffer / atr:.2f} ATR 버퍼',
        '기준지지선': int(math.floor(support)), '손절버퍼_ATR': round(buffer / atr, 2),
        '목표가': target1, '목표_%': round((target1 / now - 1) * 100, 2),
        '목표기준': target_basis,
        '목표2가': target2, '목표2_%': round((target2 / now - 1) * 100, 2),
        '손익비': round(rr1, 2), '손익비2': round(rr2, 2),
        '저항20일': int(math.ceil(h20)) if h20 is not None else None,
        '저항60일': int(math.ceil(h60)) if h60 is not None else None,
        '근접저항': int(math.ceil(nearest)) if nearest is not None else None,
        '저항까지손익비': round(resistance_rr, 2) if resistance_rr is not None else None,
        '손절폭경고': too_wide, '리스크상태': risk_state, '리스크설명': risk_text,
        '진입위험': '손절폭 과다' if too_wide else ('보상 여력 부족' if rr1 < 1.5 else '기준 위험 범위'),
        '확인봉거래량배수': None,
    }


def score_kr_history(item, df, inv=None, source="test", history_len=30):
    """단일 100점 만점 정밀 채점 엔진 (기술 75점 + 수급 15점 + 섹터·미국 10점 + 과열감점 0~-15점)."""
    sector, ticker, _, name = item
    if len(df) < 144:
        return unavailable(item, "확정 일봉 144개 미만")
    df = df.sort_index()
    x = df[["시가", "고가", "저가", "종가", "거래량"]].astype(float)
    if (not np.isfinite(x.to_numpy()).all() or (x.iloc[:, :4] <= 0).any().any()
            or (x["거래량"] < 0).any() or (x["고가"] < x[["시가", "종가", "저가"]].max(axis=1)).any()
            or (x["저가"] > x[["시가", "종가"]].min(axis=1)).any()):
        return unavailable(item, "OHLCV 값 이상")
    o, h, l, c, v = (x[k] for k in ("시가", "고가", "저가", "종가", "거래량"))
    if v.iloc[-1] <= 0 or v.iloc[-23:-3].mean() <= 0:
        return unavailable(item, "거래량 0/거래 여부 확인 필요")
    inv = inv or missing_investor()

    ma = c.rolling(20).mean()
    ma60 = c.rolling(60).mean()
    sd = c.rolling(20).std(ddof=0)
    up, lo = ma + 2 * sd, ma - 2 * sd
    width = (up - lo) / ma * 100
    pb = (c - lo) / (up - lo).replace(0, np.nan) * 100
    relvol = v / v.shift(1).rolling(20).mean().replace(0, np.nan)
    clv = ((c - l) / (h - l).replace(0, np.nan)).fillna(0.5)
    wick = ((h - pd.concat([o, c], axis=1).max(axis=1)) / (h - l).replace(0, np.nan)).fillna(0)
    ret = c.pct_change()

    now, m, m60, u = float(c.iloc[-1]), float(ma.iloc[-1]), float(ma60.iloc[-1]), float(up.iloc[-1])
    pct = float(pb.iloc[-1]) if pd.notna(pb.iloc[-1]) else 50.0
    nonflat = bool(pd.notna(pb.iloc[-1]))
    gap = (u / m - 1) * 100
    dist = (now / m - 1) * 100
    r1, r5 = float(ret.iloc[-1] * 100), float((now / c.iloc[-6] - 1) * 100)

    above = bool(now > m)
    rising = bool(ma.iloc[-1] > ma.iloc[-6])
    mid_aligned = bool((now > m60) or (m > m60))
    above_series = c > ma
    crosses = np.flatnonzero((above_series & (c.shift(1) <= ma.shift(1))).to_numpy())
    cross_i = int(crosses[-1]) if len(crosses) and above else None
    age = len(c) - 1 - cross_i if cross_i is not None else None
    cross_rv = float(relvol.iloc[cross_i]) if cross_i is not None and pd.notna(relvol.iloc[cross_i]) else None

    episode = cross_i if cross_i is not None else len(c)
    events = [i for i in range(episode, len(c)) if pd.notna(pb.iloc[i]) and pb.iloc[i] >= 80
              and (i == episode or pd.isna(pb.iloc[i - 1]) or pb.iloc[i - 1] < 80)]

    def confirms(i):
        return bool(pd.notna(relvol.iloc[i]) and relvol.iloc[i] >= 1.5 and ret.iloc[i] > 0
                    and clv.iloc[i] >= 0.65 and wick.iloc[i] <= 0.35)

    first_i = events[0] if events else None
    confirmed_events = [i for i in events if confirms(i) and len(c) - 1 - i <= 20]
    breakouts = [i for i in range(max(episode, len(c) - 21, 1), len(c))
                 if pb.iloc[i] >= 100 and pb.iloc[i - 1] < 100 and confirms(i)]
    confirmed = sorted(set(confirmed_events + breakouts))
    confirm_i = confirmed[-1] if confirmed else None
    confirm_age = len(c) - 1 - confirm_i if confirm_i is not None else None

    rv = float(relvol.iloc[-1]) if pd.notna(relvol.iloc[-1]) else 0.0
    first_rv = float(relvol.iloc[first_i]) if first_i is not None and pd.notna(relvol.iloc[first_i]) else None
    near = nonflat and pct >= 80
    upper_rising = bool(up.iloc[-1] > up.iloc[-4])
    walk = bool(near and (pb.tail(5) >= 80).sum() >= 3 and upper_rising and above_series.tail(3).all())
    expanding = bool(width.iloc[-1] > width.iloc[-2] and up.iloc[-1] > up.iloc[-2])
    reject = bool(h.iloc[-1] >= up.iloc[-1] and (pct < 80 or (wick.iloc[-1] >= 0.5 and clv.iloc[-1] < 0.5)))

    # ① 추세·이평선 구조 (20점: 위 5 + 3일연속 5 + 20일상승 5 + 60일정배열 5)
    if not above:
        s1 = 0
    else:
        s1 = 5 + 5 * int(above_series.tail(3).all()) + 5 * int(rising) + 5 * int(mid_aligned)

    # ② 볼린저 위치·워킹 %B (15점: 위치 9 + 상단우상향 3 + 워킹유지 3)
    if not nonflat:
        s2 = 0
    else:
        s2_pos = (9 if 80 <= pct <= 105 else 7 if (105 < pct <= 112 or (pct > 112 and dist <= 6.0)) else 5 if 65 <= pct < 80 else 2 if (50 <= pct < 65 or 112 < pct <= 125) else 0)
        s2_walk = (3 * int(near and upper_rising) + 3 * int(walk))
        s2 = s2_pos + s2_walk

    # ③ 변동성 압축·확장 스퀴즈 (15점: 압축응축 10 + 상향확장전환 5)
    base_gap = float((width.tail(5) / 2).min())
    q20 = width.shift(1).rolling(120).quantile(0.2)
    q40 = width.shift(1).rolling(120).quantile(0.4)
    squeezed = bool((width.tail(5) <= q20.tail(5)).any())
    ref = width.iloc[-121:-1]
    percentile = float((ref <= width.iloc[-1]).mean() * 100)
    if not nonflat:
        s3 = 0
    else:
        s3_comp = 10 if (squeezed or base_gap <= 3.5) else (7 if (base_gap <= 5.5 or width.iloc[-1] <= q40.iloc[-1]) else (4 if base_gap <= 8.0 else 0))
        s3_exp = 5 if (s3_comp >= 7 and expanding and above) else (2 if (up.iloc[-1] > up.iloc[-2] and above) else 0)
        s3 = s3_comp + s3_exp

    # ④ 거래량·돌파·종가품질 (20점: 돌파4 + 상단확인6 + 3일비율4 + 상승비중3 + 종가품질3)
    def rv_score(val_r, mx):
        if val_r is None or not np.isfinite(val_r):
            return 0
        return mx if val_r >= 2.0 else round(mx * 0.75) if val_r >= 1.5 else round(mx * 0.4) if val_r >= 1.2 else 0

    ratio = float(v.tail(3).mean() / v.iloc[-23:-3].mean())
    up_share = float(v.tail(3)[ret.tail(3) > 0].sum() / max(1.0, v.tail(3).sum()) * 100)
    v_cross = rv_score(cross_rv, 4) if (age is not None and age <= 20 and ret.iloc[cross_i] > 0) else 0
    v_upper = rv_score(float(relvol.iloc[confirm_i]), 6) if confirm_i is not None else 0
    v_ratio = 4 if ratio >= 1.5 else (3 if ratio >= 1.2 else (1 if ratio >= 1.0 else 0))
    v_up = (3 if up_share >= 70 else (2 if up_share >= 60 else 0)) if ratio >= 1.0 else 0
    v_close = 3 if (ret.iloc[-1] > 0 and clv.iloc[-1] >= 0.7 and wick.iloc[-1] <= 0.3) else (1 if (ret.iloc[-1] > 0 and clv.iloc[-1] >= 0.5) else 0)
    s4 = int(v_cross + v_upper + v_ratio + v_up + v_close)

    # ⑤ 모멘텀 건전성 MACD·RSI (5점: MACD 3 + RSI 2)
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    sig = macd.ewm(span=9, adjust=False).mean()
    hist = macd - sig
    gc = bool(((hist > 0) & (hist.shift(1) <= 0)).tail(3).any())
    s5_macd = int(hist.iloc[-1] > 0) + int(gc and hist.iloc[-1] > 0) + int(hist.iloc[-1] > hist.iloc[-2] > hist.iloc[-3])
    rsi = wilder_rsi(c)
    r = float(rsi.iloc[-1])
    s5_rsi = 2 if (50 <= r < 68 and r >= rsi.iloc[-4]) else (1 if 45 <= r < 72 else 0)
    s5 = int(s5_macd + s5_rsi)

    tech_75 = int(s1 + s2 + s3 + s4 + s5)
    tech_100 = round(tech_75 / 75.0 * 100.0, 1)

    # ⑥ 개별종목 외인·기관 수급 (15점 만점 — attach_supply_to_targets에서 거래량 대비 강도 재산정)
    inv_ok = inv.get("수급점수") is not None and pd.notna(inv.get("수급점수"))
    s6_temp = round(float(inv["수급점수"]) / 10.0 * 15.0, 1) if inv_ok else 0.0

    # ⑧ 단기 과열 브레이크 감점 (0 ~ -15점)
    pen_dist = -10 if dist > 12.0 else (-5 if dist > 8.0 else 0)
    pen_r5 = -5 if r5 > 15.0 else 0
    s8_pen = int(pen_dist + pen_r5)

    avail_base = 75.0 + (15.0 if inv_ok else 0.0)
    raw_avail = tech_75 + (s6_temp if inv_ok else 0.0)
    prelim_score = round(float(np.clip(raw_avail / avail_base * 100.0 + s8_pen, 0.0, 100.0)), 1)

    over = bool(dist > 12 or r5 > 20 or r >= 80 or (pct > 125 and dist > 6.0))
    eligible = bool(above and rising and near and confirm_age is not None and not reject and not over and inv_ok)

    if not above:
        status, stage = "⏸️ 관망(추세 미완성)", "20일선 아래/추세 미완성"
    elif over or reject:
        status, stage = "📌 눌림목 감시(단기과열)", "상단 밀림/돌파 실패 후보" if reject else "단기과열(이격·급등)"
    elif not inv_ok:
        status, stage = "⚠️ 데이터 확인 대기", "수급 미확인"
    elif near and confirm_age is None:
        status, stage = "⚠️ 거래량 확인 대기", "상단 접근·거래량 확인 부족"
    elif eligible and walk and prelim_score >= 68:
        status, stage = "📈 밴드 워킹(추세 지속)", "확인 거래량 이후 상단 추종"
    elif eligible and confirm_age <= 3 and prelim_score >= 68:
        status, stage = "🔥 발사 대기(선취매 명당)", "상단 거래량 점화 초기"
    elif age is not None and age <= 3:
        status, stage = "👀 관심 관찰(에너지 축적)", "20일선 돌파 초기"
    else:
        status, stage = "👀 관심 관찰(에너지 축적)", "추세 확인/수렴 관찰"

    atr_series = _wilder_atr(h, l, c, 14)
    atr = float(atr_series.iloc[-1]) if len(atr_series) and pd.notna(atr_series.iloc[-1]) else 0.0
    if not np.isfinite(atr) or atr <= 0:
        atr = float((h - l).tail(14).mean())
    trade_plan = calculate_trade_plan(now, atr, l, h, confirm_i, confirm_age, walk)
    volume_wait_reason = _volume_wait_reason(len(c) - 1, relvol, ret, clv, wick, events, near)
    confirm_rv = float(relvol.iloc[confirm_i]) if confirm_i is not None and pd.notna(relvol.iloc[confirm_i]) else None

    def fmt(z):
        return "-" if z is None or not np.isfinite(z) else f"{z:.2f}"

    details = [
        {"항목": "① 추세·이평선 구조 (20)", "현재 수치": f"20선위 {above} · 3일연속 {bool(above_series.tail(3).all())} · 20선상승 {rising} · 60선정배열 {mid_aligned}", "배점 기준": "위5 · 3일유지5 · 20선상승5 · 60선정배열5", "배점": 20, "획득": f"+{s1}"},
        {"항목": "② 볼린저 위치·워킹 %B (15)", "현재 수치": f"%B {pct:.1f}% · 상단상승 {upper_rising} · 워킹 {walk}", "배점 기준": "%B 위치(9) + 상단상승(3) + 워킹유지(3)", "배점": 15, "획득": f"+{s2}"},
        {"항목": "③ 변동성 압축·확장 (15)", "현재 수치": f"최소상단폭 {base_gap:.2f}% · 120일백분위 {percentile:.1f}% · 확장 {expanding}", "배점 기준": "압축응축(10) + 상향확장전환(5)", "배점": 15, "획득": f"+{s3}"},
        {"항목": "④ 거래량·돌파·종가 (20)", "현재 수치": f"돌파 {fmt(cross_rv)}배 / 확인봉 {fmt(confirm_rv)}배 / 오늘 {rv:.2f}배 / 3일 {ratio:.2f}배 / 상승비중 {up_share:.0f}%", "배점 기준": "돌파4 · 확인봉6 · 3일4 · 상승비중3 · 종가3", "배점": 20, "획득": f"+{s4}"},
        {"항목": "⑤ 모멘텀 MACD·RSI (5)", "현재 수치": f"MACD히스토 {hist.iloc[-1]:.2f} (GC {gc}) · RSI {r:.1f}", "배점 기준": "MACD(3) + RSI건전구간(2)", "배점": 5, "획득": f"+{s5}"},
        {"항목": "⑥ 외인·기관 수급 (15)", "현재 수치": inv.get("수급상태", "수급 미확인"), "배점 기준": "거래량 대비 외인·기관 순매수 강도+지속일", "배점": 15, "획득": f"+{s6_temp}" if inv_ok else "미확인 (환산 제외)"},
        {"항목": "⑦ 섹터·미국 동력 (10)", "현재 수치": "국내 섹터 순환(6) + 검증된 신규 미국 세션(4)", "배점 기준": "국내 섹터(6) + 미국 시차 검증·미반영 세션(4)", "배점": 10, "획득": "수급 집계 후 반영"},
        {"항목": "⑧ 단기 과열 감점 (-15)", "현재 수치": f"20선 이격 {dist:+.2f}% / 5일 등락 {r5:+.2f}%", "배점 기준": "이격8%↑(-5)·12%↑(-10) / 5일15%↑(-5)", "배점": -15, "획득": f"{s8_pen}" if s8_pen < 0 else "0"},
    ]

    chart = pd.DataFrame({"date": df.index.strftime("%Y-%m-%d"), "open": o, "high": h, "low": l, "close": c, "volume": v, "ma20": ma, "bb_up": up, "bb_lo": lo}).tail(history_len)
    for detail in details[:5]:
        detail["확인배점"] = detail.get("배점")
    details[5]["확인배점"] = 15 if inv_ok else 0
    details[6]["확인배점"] = 0
    details[7]["확인배점"] = "감점 항목"

    metrics = {
        "섹터": sector, "종목코드": ticker, "종목명": name, "현재가": int(now),
        "1일등락_%": round(r1, 2), "5일등락_%": round(r5, 2),
        "거래대금_억": round(now * v.iloc[-1] / 1e8, 1),
        "20일선위": "O" if above else "X", "60일선정배열": "O" if mid_aligned else "X",
        "20일선이격_%": round(dist, 2), "상단이격_%": round(gap, 2),
        "돌파경과일": age, "볼린저_%B": round(pct, 1) if nonflat else None,
        "스퀴즈백분위_%": round(percentile, 1), "RSI_14": round(r, 1),
        "거래량배수": round(ratio, 2), "당일거래량배수": round(rv, 2),
        "최초상단거래량배수": first_rv,
        "확인거래량배수": float(relvol.iloc[confirm_i]) if confirm_i is not None else None,
        "거래량확인경과일": confirm_age, "상승거래량비중_%": round(up_share, 1),
        "밴드워킹": walk, "거래량확인": confirm_i is not None, "상승단계": stage,
        "수급상태": inv.get("수급상태", "수급 미확인"), "수급점수": inv.get("수급점수"), "수급방향": inv.get("수급방향"),
        "외인3일": inv.get("외인3일"), "기관3일": inv.get("기관3일"),
        **trade_plan,
        "거래량확인기준": "상대거래량 1.5배 이상 + 양봉 + 종가 위치 65% 이상 + 윗꼬리 35% 이하",
        "거래량대기이유": volume_wait_reason,
        "확인봉거래량배수": confirm_rv,
        "가격패턴충족": bool(above and rising and near and confirm_age is not None and not reject and not over and (walk or confirm_age <= 3)),
        "기술점수75": tech_75, "기술환산점수": tech_100,
        "수급점수15": s6_temp if inv_ok else None, "섹터점수10": None, "과열감점": s8_pen,
        "점수체계버전": "V8.2_SINGLE_100", "점수커버리지_점": 75,
        "점수커버리지_%": 75.0, "점수기준범위": "기술 75/75 기준 임시 환산 (수급·섹터 반영 전)",
        "점수확인범위": "기술 75/75 · 개별수급·섹터·미국은 집계 후 반영",
        "패턴점수": prelim_score, "상태분류": status, "점수상세": details,
        "데이터상태": "가격 정상 / 수급 원천 확인" if inv_ok else "가격 정상 / 수급 미확인",
        "기준일": df.index[-1].strftime("%Y-%m-%d"), "가격출처": source,
        "기술패턴환산점수": tech_100,
    }
    metrics.update({k: inv.get(k) for k in ("외인1일", "기관1일", "외인5일", "기관5일", "외인순매수일수", "기관순매수일수", "수급기준일", "수급일자목록", "수급지연거래일", "수급출처", "순매수일수", "수급응답최신일", "수급응답행수", "수급완전행수", "수급조회경로", "수급오류요약", "수급가격일자샘플", "수급응답일자샘플")})
    return metrics, chart.to_dict(orient="records")


def build_rotation_ranking(df_kr, charts_map, us_chg_map):
    """Same-date, fixed-cohort rotation for the configured watchlist, no new API calls.

    Current and t-3 RS ranks use identical members. Turnover is close*volume,
    not official trading value. Missing observations never become zero flow.
    """
    if df_kr.empty:
        return [], {"기준일": None, "비교종목": 0, "전체종목": 0}
    latest_dates = [str(r["date"]) for bars in charts_map.values() if bars for r in bars[-1:]]
    latest = max(latest_dates, default=None)
    panels = {}
    # Use a common 27-session calendar from the most frequent latest-date history.
    from collections import Counter
    calendars = Counter(tuple(str(r['date']) for r in bars[-27:]) for bars in charts_map.values()
                        if len(bars)>=27 and str(bars[-1]['date'])==latest)
    calendar = sorted(calendars, key=lambda k:(-calendars[k],k))[0] if calendars else ()
    for _, row in df_kr.iterrows():
        code = str(row['종목코드'])
        bars = charts_map.get(code, [])[-27:]
        if not calendar or pd.isna(row.get('패턴점수')) or row.get('기준일')!=latest or tuple(str(b['date']) for b in bars)!=calendar:
            continue
        try:
            a = pd.DataFrame(bars)[['close','volume','ma20']].astype(float)
            if not np.isfinite(a.to_numpy()).all() or (a[['close','ma20']]<=0).any().any() or (a.volume<0).any() or (a.volume.iloc[-3:]<=0).any():
                continue
            panels[code] = a
        except (KeyError, ValueError, TypeError):
            continue
    total = len(df_kr); count = len(panels)
    meta = {"기준일":latest,"비교종목":count,"전체종목":total,"비교일수":len(calendar),"비교종목코드":list(panels),"기준":"관심종목 동일가중 수익률 / 종가×거래량 추정 거래대금"}
    enough = count >= math.ceil(total*.7)
    groups = {sec:g for sec,g in df_kr.groupby('섹터')}
    members = {sec:[str(code) for code in g['종목코드'] if str(code) in panels] for sec,g in groups.items()}
    valid_secs = [sec for sec, ids in members.items() if enough and len(ids)>=max(2,math.ceil(len(groups[sec])*.6))]
    if len(valid_secs)<2: valid_secs=[]
    closes = pd.DataFrame({k:v.close for k,v in panels.items()})
    turnover = pd.DataFrame({k:v.close*v.volume for k,v in panels.items()})
    def rel(ids,n,lag=0):
        r=closes.iloc[-1-lag]/closes.iloc[-1-lag-n]-1
        return float((r[ids].mean()-r.mean())*100)
    rs3 = {s:rel(members[s],3) for s in valid_secs}
    prev_rs3 = {s:rel(members[s],3,3) for s in valid_secs}
    def ranks(vals):
        return {k:1+sum(x>v+1e-9 for x in vals.values()) for k,v in vals.items()}
    curr_rank, prev_rank = ranks(rs3), ranks(prev_rs3)
    rows=[]
    for sec,g in groups.items():
        ids=members[sec]; valid=g[g['종목코드'].astype(str).isin(ids)]
        aligned_rows=[]; flow_vals=[]
        for _,r in valid.iterrows():
            code=str(r['종목코드']); bars=charts_map.get(code,[])[-27:]
            f,o=r.get('외인3일'),r.get('기관3일')
            dates=r.get('수급일자목록')
            if not isinstance(dates,(list,tuple)) or len(dates)!=3:
                if (r.get('수급기준일')==r.get('기준일') or
                    (r.get('수급기준일') is None and r.get('수급점수') is not None and bars and r.get('기준일')==str(bars[-1]['date']))):
                    dates=[str(x['date']) for x in bars[-3:]]
                else:
                    dates=[]
            date_to_vol={str(x['date']):float(x['volume']) for x in bars}
            positions=[next((i for i,x in enumerate(bars) if str(x['date'])==str(d)),None) for d in dates]
            contiguous=(len(positions)==3 and all(x is not None for x in positions)
                        and positions[1]==positions[0]+1 and positions[2]==positions[1]+1)
            lag=(len(bars)-1-positions[-1]) if contiguous else 999
            denom=sum(date_to_vol.get(str(d),0) for d in dates) if contiguous else 0
            if pd.notna(f) and pd.notna(o) and contiguous and lag<=1 and denom>0:
                flow_vals.append((float(f)+float(o))/denom*100); aligned_rows.append(r)
        known=pd.DataFrame(aligned_rows)
        n=len(flow_vals); buy=sum(1 for r in aligned_rows if r.get('수급방향',0)>0); sell=sum(1 for r in aligned_rows if r.get('수급방향',0)<0)
        flow_ok=bool(ids and n>=math.ceil(len(ids)*.5))
        flow=float(np.mean(flow_vals)) if flow_ok else None
        etf=SECTOR_TO_US_ETF.get(sec,''); chg=us_chg_map.get(etf)
        row={"섹터":sec,"순위":None,"순환점수":None,"가격순환점수":None,"순환단계":"데이터 부족",
             "기준일":latest,"가격확인":f"{len(ids)}/{len(g)}","수급확인":f"{n}/{len(ids)}","수급강도_%":round(flow,2) if flow is not None else None,
             "수급흐름":"수급 확인 부족" if not flow_ok else ("유입 우위" if buy>sell else "이탈 우위" if sell>buy else "혼조"),
             "매수우위":f"{buy}/{len(known)} 확인","수급평균":round(float(known['수급점수'].mean()),2) if flow_ok else None,
             "평균점수":round(float(valid['패턴점수'].mean()),1) if len(valid) else None,
             "5일평균_%":round(float(valid['5일등락_%'].mean()),1) if len(valid) else None,
             "미국선행":f"{etf}({chg:+.2f}%)" if chg is not None and pd.notna(chg) else etf,
             "RS1_%p":None,"RS3_%p":None,"이전RS3_%p":None,"거래대금점유율_%":None,"점유율변화배수":None,"상승비율_%":None,"20일선돌파비율_%":None,"RS순위":None,"3일전RS순위":None,"RS순위개선":None,"점수상세":[]}
        if sec not in valid_secs:
            rows.append(row); continue
        r1,r3=rel(ids,1),rs3[sec]
        share=turnover[ids].sum(axis=1)/turnover.sum(axis=1).replace(0,np.nan)
        recent,base=float(share.iloc[-3:].mean()),float(share.iloc[-23:-3].mean())
        if not np.isfinite(recent) or not np.isfinite(base) or base<=0:
            rows.append(row); continue
        mult=recent/base
        breadth=float((closes[ids].iloc[-1]>closes[ids].iloc[-2]).mean()*100)
        cross_pct=100*sum(bool(((panels[k].close>panels[k].ma20)&(panels[k].close.shift(1)<=panels[k].ma20.shift(1))).tail(3).any()) for k in ids)/len(ids)
        improve=prev_rank[sec]-curr_rank[sec]
        def rs_score(v,mx): return mx if v>=2 else round(mx*.75) if v>=1 else round(mx*.5) if v>0 else 0
        s1=rs_score(r1,8)+rs_score(r3,12)
        s2=25 if mult>=1.5 else 20 if mult>=1.25 else 15 if mult>=1.1 else 8 if mult>1 else 0
        s3=None if flow is None else (20 if flow>=5 else 15 if flow>=2 else 10 if flow>0 else 0)
        s4=10 if breadth>=80 else 7 if breadth>=60 else 4 if breadth>=50 else 0
        s5=10 if cross_pct>=50 else 7 if cross_pct>=30 else 4 if cross_pct>0 else 0
        s6=(15 if improve>=3 else 10 if improve==2 else 6 if improve==1 else 0) if r3>prev_rs3[sec]+1e-9 else 0
        price_score=s1+s2+s4+s5+s6
        full=price_score+s3 if s3 is not None else None
        if r3>0 and r3>prev_rs3[sec] and improve>0 and mult>=1.1 and breadth>=50:
            stage='순환 진입 후보'
        elif r3<=0 and r3>prev_rs3[sec] and improve>0 and mult>=1.1:
            stage='회복 감시'
        elif r3>0 and mult>=1 and breadth>=50:
            stage='주도 유지'
        elif r3<prev_rs3[sec] and (improve<0 or mult<1):
            stage='약화·이탈 주의'
        else: stage='혼조·관찰'
        if flow is None: stage+=' (수급 미확인)'
        elif flow<0: stage+=' (합산 순매도 우위)'
        row.update({"순환점수":full,"가격순환점수":price_score,"순환단계":stage,"RS1_%p":round(r1,2),"RS3_%p":round(r3,2),"이전RS3_%p":round(prev_rs3[sec],2),
                    "거래대금점유율_%":round(recent*100,2),"점유율변화배수":round(mult,3),"상승비율_%":round(breadth,1),"20일선돌파비율_%":round(cross_pct,1),"RS순위":curr_rank[sec],"3일전RS순위":prev_rank[sec],"RS순위개선":improve,
                    "점수상세":[{"항목":a,"배점":m,"획득":p} for a,m,p in [('상대강도',20,s1),('거래대금 점유율 변화',25,s2),('외인·기관 순매수 강도',20,s3),('상승 종목 비율',10,s4),('20일선 돌파 확산',10,s5),('RS순위 개선',15,s6)]]})
        rows.append(row)
    rows.sort(key=lambda r:(r['순환점수'] is not None,r['순환점수'] if r['순환점수'] is not None else -1,r['가격순환점수'] if r['가격순환점수'] is not None else -1),reverse=True)
    for r in rows:
        if r['순환점수'] is not None:
            r['순위']=1+sum(x['순환점수'] is not None and x['순환점수']>r['순환점수'] for x in rows)
    return rows,meta


# V7.0: all weights are initial rules, not estimated probabilities.
SECTOR_TERMS = {
    '반도체': ('반도체','hbm','semiconductor','nvidia','tsmc','micron','ai chip'),
    '로봇': ('로봇','robot','optimus','humanoid','automation'),
    '보안': ('사이버보안','정보보안','cybersecurity','palo alto','crowdstrike'),
    '자동차': ('자동차','완성차','auto tariff','hyundai motor','vehicle','automotive','ev'),
    '바이오': ('바이오','신약','제약','biotech','fda','drug','eli lilly'),
    '원전·SMR': ('원전','smr','nuclear','uranium','원자로','핵연료'),
    '전력기기·전력망': ('전력기기','전력망','변압기','송전','배전','smart grid','power grid','eaton','ge vernova'),
    '방산': ('방산','defense','lockheed','missile','무기체계','유도무기'),
    '우주항공·위성': ('우주항공','위성','발사체','satellite','space launch','rocket lab','ast spacemobile'),
    '조선·해양플랜트': ('조선','해양플랜트','shipbuilding','offshore plant','lng carrier','us navy shipbuilding'),
    '금융·보험': ('금융','은행','보험','밸류업','banking','bank','financial','insurance'),
    '통신서비스': ('통신서비스','통신사','5g','6g','telecom carrier','t-mobile','verizon'),
    '네트워크·광통신': ('광통신','광트랜시버','네트워크 장비','optical networking','optical transceiver','arista','ciena'),
    '화장품': ('화장품','뷰티','cosmetics','k-beauty','estee lauder','e.l.f.'),
    '2차전지·ESS': ('2차전지','이차전지','배터리','battery','lithium','ess','energy storage'),
    'AI·데이터센터': ('ai 데이터센터','ai data center','데이터센터','data center','cloud computing','냉각','liquid cooling','gpu server'),
    '에너지·정유': ('정유','석유','원유','oil refinery','crude oil','petroleum','refining margin','oil and gas'),
    '태양광·신재생': ('태양광','태양전지','태양광 모듈','solar','photovoltaic','renewable energy','clean energy'),
    '소재·금속': ('소재','금속','구리','철강','알루미늄','copper','steel','aluminum','materials'),
}
# Additional search-only themes: no assumed equity membership.

# Additional search-only themes: no assumed equity membership.
EXTRA_US_NEWS = [('신규 테마', '"battery investment" OR "software contract" OR "satellite launch" OR "energy investment" when:2d')]
EXTRA_POLICY = [('신규 테마', '(정부 OR 산업부 OR 과기정통부) (배터리 OR 우주항공 OR 소프트웨어 OR 에너지) (확정 OR 지원 OR 규제) when:3d')]
POS = ('contract awarded','wins contract','secures contract','receives approval','fda approves','approved by','raises guidance','subsidy approved','funding approved','investment announced','수주 확정','계약 체결','허가 획득','승인 획득','예산 확정','지원 확정','보조금 확정','규제 완화','규제완화','세액공제 확대','투자 확정')
NEG = ('export ban','export restrictions','tariff hike','tariffs imposed','rejects','rejected','denies approval','approval denied','contract cancelled','contract canceled','cuts guidance','sanctions','수출 규제','수출규제','관세 인상','관세 부과','승인 거절','승인 취소','계약 취소','수주 취소','지원 축소','예산 삭감','규제 강화','규제강화','실적 하향')
UNCERTAIN = ('may ','could ','might ','rumor','reportedly','considering','proposal','proposed','not ','거론','검토','추진','가능성','전망','예정','미확정','부인','아니다')


def parse_universe_csv(raw, base=None, max_extra=45):
    """UTF-8 CSV, user-supplied membership; no inferred business relationship."""
    import io
    base = list(KR_UNIVERSE if base is None else base)
    if len(raw)>200_000: raise ValueError('CSV 200KB 이하')
    df=pd.read_csv(io.BytesIO(raw), dtype=str, encoding='utf-8-sig').fillna('')
    required=['섹터','종목코드','시장','종목명']
    if not set(required)<=set(df.columns): raise ValueError('필수 열: '+', '.join(required))
    if len(df)>max_extra: raise ValueError(f'추가 목록은 {max_extra}개 이하')
    seen={r[1] for r in base}
    for sec,code,market,name in df[required].itertuples(index=False,name=None):
        sec,code,market,name=(s.strip() for s in (sec,code,market,name))
        if not re.fullmatch(r'\d{6}',code) or market not in ('KOSPI','KOSDAQ','.KS','.KQ') or not sec or not name or len(sec)>40 or len(name)>60 or any(ch in sec+name for ch in '<>&\n\r'):
            raise ValueError(f'잘못된 종목 행: {code}')
        if code in seen: continue
        base.append((sec,code,{'KOSPI':'.KS','KOSDAQ':'.KQ'}.get(market,market),name)); seen.add(code)
    return tuple(base)


def _yahoo_symbol_for_query(symbol):
    """Convert US share-class tickers (e.g. BRK.B) to Yahoo's BRK-B form."""
    raw = str(symbol or "").strip().upper()
    if not raw:
        return raw
    suffix = raw.rsplit(".", 1)[-1] if "." in raw else ""
    if "." in raw and suffix not in FOREIGN_EXCHANGE_SUFFIXES:
        return raw.replace(".", "-")
    return raw


def fetch_us_history(symbol):
    """US-listed daily returns timestamped at the actual regular-session close."""
    try:
        query_symbol = _yahoo_symbol_for_query(symbol)
        url = f'https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(query_symbol)}?interval=1d&range=1y'
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        result = response.json()['chart']['result'][0]
        dates = pd.to_datetime(result['timestamp'], unit='s', utc=True).tz_convert('America/New_York').tz_localize(None).normalize()
        quote = result['indicators']['quote'][0]
        closes = pd.Series(quote['close'], index=dates, dtype=float).sort_index()
        closes = closes[~closes.index.duplicated(keep='last')].where(lambda x: x > 0)
        close_stamps = [
            pd.Timestamp(day.date()).replace(hour=us_regular_close_hour(day.date())).tz_localize('America/New_York').tz_convert('UTC')
            for day in closes.index
        ]
        returns = closes.pct_change(fill_method=None)
        out = pd.Series(returns.to_numpy() * 100.0, index=pd.DatetimeIndex(close_stamps)).dropna()
        return out.loc[out.index <= pd.Timestamp.now(tz='UTC')]
    except Exception:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz='UTC'))


FOREIGN_EXCHANGE_SUFFIXES = {
    "KR", "KS", "KQ", "JP", "HK", "CN", "CH", "FR", "DE", "GB", "AU",
    "TW", "IT", "BR", "NL", "CA", "FI", "NO", "SE", "DK", "ES", "BE",
    "PT", "AT", "TR", "SG", "IN", "MX", "IL", "IE", "NZ", "ZA",
    "TO", "V", "L", "T", "SW", "PA", "AS", "MI", "MC", "SA", "TA",
    "JK", "BK", "NS", "BO", "KL", "JO", "OL", "ST", "CO", "HE",
    "WA", "IS", "VI", "LS", "DU", "F", "MU", "SZ", "SS", "TWO",
}
TICKERINSIDE_API = "https://tickerinside.com/api/v1/fund/{ticker}.json"


def is_us_listed_holdings_symbol(symbol):
    """Keep US-listed tickers/ADRs; exclude foreign-exchange-suffixed holdings."""
    raw = str(symbol or "").strip().upper()
    if not raw or any(ch.isspace() for ch in raw) or raw in {"CASH", "USD", "CASH.US"}:
        return False
    if raw[0].isdigit():
        return False
    if "." in raw:
        suffix = raw.rsplit(".", 1)[-1]
        if suffix in FOREIGN_EXCHANGE_SUFFIXES:
            return False
    return bool(re.fullmatch(r"[A-Z][A-Z0-9.-]{0,14}", raw))


def _parse_etf_holdings_payload(sector, ticker, payload):
    """Normalize one TickerInside fund payload into a dated holdings record."""
    url = f"https://tickerinside.com/etf/{str(ticker).lower()}/"
    base = {
        "섹터": sector, "ETF": ticker, "상태": "ERROR",
        "구성기준일": None, "API기준일": None, "자료출처": None,
        "출처URL": url, "라이선스": None, "전체보유수": 0,
        "미국상장보유수": 0, "제외해외보유수": 0,
        "미국상장보유비중합_%": 0.0, "제외해외보유비중_%": 0.0,
        "점수사용가능": False, "보유종목": [], "미국상장상위종목": [], "오류": "",
    }
    try:
        holdings = payload.get("holdings")
        if not isinstance(holdings, dict) or not holdings:
            raise ValueError("holdings 필드가 비어 있거나 형식이 다름")

        all_rows, us_rows, excluded_rows = [], [], []
        for symbol, weight in holdings.items():
            try:
                w = float(weight)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(w) or w <= 0:
                continue
            row = {"티커": str(symbol).upper(), "비중_%": w}
            all_rows.append(row)
            (us_rows if is_us_listed_holdings_symbol(symbol) else excluded_rows).append(row)

        all_rows.sort(key=lambda x: x["비중_%"], reverse=True)
        us_rows.sort(key=lambda x: x["비중_%"], reverse=True)
        excluded_rows.sort(key=lambda x: x["비중_%"], reverse=True)

        asof_raw = payload.get("holdings_as_of") or payload.get("report_date")
        holdings_date = pd.to_datetime(asof_raw, errors="coerce")
        age_days = None
        if not pd.isna(holdings_date):
            age_days = max(0, (pd.Timestamp.now(tz=KST).date() - holdings_date.date()).days)

        source_layer = str(payload.get("source_layer") or "unknown")
        if source_layer == "issuer":
            freshness = "발행사 자료"
        elif source_layer == "sec_nport":
            freshness = "SEC 분기공시"
        else:
            freshness = "출처유형 미확인"

        score_eligible = bool(age_days is not None and age_days <= 120 and len(us_rows) >= 3)
        base.update({
            "상태": "OK",
            "구성기준일": str(asof_raw) if asof_raw else None,
            "API기준일": payload.get("as_of"),
            "자료출처": source_layer,
            "자료유형": freshness,
            "자료경과일": age_days,
            "출처URL": payload.get("page_url") or url,
            "출처인용": payload.get("cite_as"),
            "라이선스": payload.get("license"),
            "전체보유수": len(all_rows),
            "미국상장보유수": len(us_rows),
            "제외해외보유수": len(excluded_rows),
            "미국상장보유비중합_%": round(sum(x["비중_%"] for x in us_rows), 3),
            "제외해외보유비중_%": round(sum(x["비중_%"] for x in excluded_rows), 3),
            "점수사용가능": score_eligible,
            "보유종목": all_rows,
            "미국상장상위종목": us_rows[:8],
            "오류": "" if score_eligible else (
                f"구성정보는 수집했으나 점수 기준 미충족: 기준일 경과 {age_days}일, "
                f"미국 상장 종목 {len(us_rows)}개"
            ),
        })
        return base
    except Exception as exc:
        base["오류"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        return base


def fetch_etf_holdings(item):
    """Fetch one ETF holdings file; used as the batch fallback path."""
    sector, ticker = item
    url = TICKERINSIDE_API.format(ticker=str(ticker).lower())
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        return _parse_etf_holdings_payload(sector, ticker, response.json())
    except Exception as exc:
        return {
            "섹터": sector, "ETF": ticker, "상태": "ERROR",
            "구성기준일": None, "API기준일": None, "자료출처": None,
            "출처URL": f"https://tickerinside.com/etf/{str(ticker).lower()}/",
            "라이선스": None, "전체보유수": 0, "미국상장보유수": 0,
            "제외해외보유수": 0, "미국상장보유비중합_%": 0.0,
            "제외해외보유비중_%": 0.0, "점수사용가능": False,
            "보유종목": [], "미국상장상위종목": [],
            "오류": f"{type(exc).__name__}: {str(exc)[:180]}",
        }


def fetch_etf_holdings_batch(items):
    """Fetch up to 10 ETF holdings files per request, with per-ETF fallback on batch failure."""
    items = list(items or [])
    results = []
    for offset in range(0, len(items), 10):
        chunk = items[offset:offset + 10]
        tickers = [str(ticker).upper() for _, ticker in chunk]
        batch_url = "https://tickerinside.com/api/v1/batch?" + urllib.parse.urlencode({
            "funds": ",".join(tickers)
        })
        try:
            response = requests.get(batch_url, headers=HEADERS, timeout=15)
            response.raise_for_status()
            payload = response.json()
            funds = payload.get("funds", {}) if isinstance(payload, dict) else {}
            for sector, ticker in chunk:
                fund_payload = funds.get(str(ticker).upper()) or funds.get(str(ticker).lower())
                if isinstance(fund_payload, dict):
                    results.append(_parse_etf_holdings_payload(sector, ticker, fund_payload))
                else:
                    results.append(fetch_etf_holdings((sector, ticker)))
        except Exception:
            # A failed batch must not hide all constituent data; retry each ETF separately.
            results.extend(fetch_etf_holdings(item) for item in chunk)
    return results
def lead_pairs(us, kr):
    """
    Match each Korean trading-day open to the latest preceding US close.

    Avoid pandas.merge_asof: mixed or naive timezone dtypes can raise
    pandas.errors.MergeError in some deployment environments. Integer UTC
    nanoseconds make matching timezone-normalized and pandas-version robust.
    """
    columns = ['US', 'KR', 'US시각']
    if us is None or kr is None or len(us) == 0 or len(kr) == 0:
        return pd.DataFrame(columns=columns)

    # Normalize US timestamps to UTC, regardless of source timezone.
    us_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(us.index, errors='coerce', utc=True)))
    us_values = pd.to_numeric(pd.Series(us.to_numpy()), errors='coerce').to_numpy(dtype=float)
    valid_us = (~us_idx.isna()) & np.isfinite(us_values)
    if not valid_us.any():
        return pd.DataFrame(columns=columns)

    us_ns = us_idx.asi8[valid_us]
    us_values = us_values[valid_us]
    order = np.argsort(us_ns, kind='mergesort')
    us_ns = us_ns[order]
    us_values = us_values[order]

    # Naive Korean dates are interpreted as KST exchange dates. Aware dates
    # are converted to KST before extracting their calendar date.
    kr_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr.index, errors='coerce')))
    if kr_idx.tz is None:
        kr_days = _as_ns_datetime_index(kr_idx.normalize())
    else:
        kr_days = _as_ns_datetime_index(kr_idx.tz_convert(KST).tz_localize(None).normalize())

    kr_values = pd.to_numeric(pd.Series(kr.to_numpy()), errors='coerce').to_numpy(dtype=float)
    valid_kr = (~kr_idx.isna()) & np.isfinite(kr_values)
    if not valid_kr.any():
        return pd.DataFrame(columns=columns)

    kr_days = kr_days[valid_kr]
    kr_values = kr_values[valid_kr]
    opens = _as_ns_datetime_index((kr_days + pd.Timedelta(hours=9)).tz_localize(KST).tz_convert('UTC'))
    open_ns = opens.asi8

    # side='left' minus one excludes an exact-time match: US close must
    # strictly precede the Korean open.
    matched = np.searchsorted(us_ns, open_ns, side='left') - 1
    valid = matched >= 0
    if not valid.any():
        return pd.DataFrame(columns=columns)

    safe_matched = np.maximum(matched, 0)
    age_ns = open_ns - us_ns[safe_matched]
    tolerance_ns = pd.Timedelta(days=4).value
    valid &= (age_ns >= 0) & (age_ns <= tolerance_ns)
    if not valid.any():
        return pd.DataFrame(columns=columns)

    selected = matched[valid]
    out = pd.DataFrame({
        'US': us_values[selected],
        'KR': kr_values[valid],
        'US시각': pd.to_datetime(us_ns[selected], utc=True),
    })
    # A US session cannot be reused for multiple Korean trading dates.
    return (
        out.sort_values('US시각')
           .drop_duplicates('US시각', keep='first')
           .reset_index(drop=True)
    )



def _compound_return_pct(series, periods):
    """Compound the latest N completed daily returns; return None if incomplete."""
    if series is None:
        return None
    values = pd.to_numeric(pd.Series(series), errors='coerce').dropna().tail(int(periods))
    if len(values) < int(periods):
        return None
    result = (float(np.prod(1.0 + values.to_numpy(dtype=float) / 100.0)) - 1.0) * 100.0
    return result if np.isfinite(result) else None


def _threshold_points(value, bands):
    if value is None or not np.isfinite(value):
        return None
    for threshold, points in bands:
        if value >= threshold:
            return points
    return 0


def _current_etf_holdings_metrics(holdings_meta, histories):
    """Calculate live constituent return/breadth from the latest dated holdings snapshot."""
    holdings_meta = holdings_meta or {}
    details = []
    valid = []
    for item in holdings_meta.get("미국상장상위종목", []) or []:
        symbol = str(item.get("티커", "")).upper()
        weight = float(item.get("비중_%", 0) or 0)
        hist = _clean_us_daily_returns((histories or {}).get(symbol))
        values = {h: _compound_return_pct(hist, h) for h in (1, 3, 5)}
        ok = weight > 0 and all(values[h] is not None for h in (1, 3, 5))
        row = {
            "티커": symbol, "비중_%": round(weight, 4),
            "1일등락률_%": round(values[1], 3) if values[1] is not None else None,
            "3일등락률_%": round(values[3], 3) if values[3] is not None else None,
            "5일등락률_%": round(values[5], 3) if values[5] is not None else None,
            "가격데이터": "확인" if ok else "미확인",
        }
        details.append(row)
        if ok:
            valid.append({"weight": weight, **values, "symbol": symbol})

    total_weight = sum(x["weight"] for x in valid)
    source_weight = sum(float(x.get("비중_%", 0) or 0) for x in holdings_meta.get("미국상장상위종목", []) or [])
    metrics = {}
    if total_weight > 0:
        for h in (1, 3, 5):
            metrics[f"가중수익률_{h}일_%"] = sum(x["weight"] * x[h] for x in valid) / total_weight
        for h in (1, 3):
            metrics[f"가중상승비율_{h}일_%"] = (
                sum(x["weight"] for x in valid if x[h] > 0) / total_weight * 100.0
            )
    else:
        for h in (1, 3, 5):
            metrics[f"가중수익률_{h}일_%"] = None
        for h in (1, 3):
            metrics[f"가중상승비율_{h}일_%"] = None

    metrics.update({
        "유효구성종목수": len(valid),
        "대상구성종목수": len(holdings_meta.get("미국상장상위종목", []) or []),
        "가격데이터커버리지_%": round(len(valid) / max(1, len(holdings_meta.get("미국상장상위종목", []) or [])) * 100.0, 1),
        "비중커버리지_%": round(total_weight / source_weight * 100.0, 1) if source_weight > 0 else 0.0,
        "상세": details,
    })
    return metrics


def build_us_sector_leaders(histories, links, holdings_by_sector=None):
    """Current US ETF strength board using dated ETF holdings; historical validation remains ETF-price based."""
    benchmark = _clean_us_daily_returns((histories or {}).get("SPY"))
    benchmark_returns = {n: _compound_return_pct(benchmark, n) for n in (1, 3, 5)}
    link_map = {row.get("섹터"): row for row in (links or [])}
    legacy_mode = holdings_by_sector is None
    holdings_by_sector = holdings_by_sector or {}
    rows = []

    for sector, cfg in US_SECTOR_CONFIG.items():
        etf = cfg["etf"][0]
        etf_hist = _clean_us_daily_returns((histories or {}).get(etf))
        etf_returns = {n: _compound_return_pct(etf_hist, n) for n in (1, 3, 5)}
        spy_ok = all(benchmark_returns[n] is not None for n in (1, 3, 5))
        etf_ok = all(etf_returns[n] is not None for n in (1, 3, 5))
        legacy_data = []
        if legacy_mode:
            for symbol, name in cfg.get("leaders", []):
                hist = _clean_us_daily_returns((histories or {}).get(symbol))
                vals = {n: _compound_return_pct(hist, n) for n in (1, 3, 5)}
                if all(vals[n] is not None for n in (1, 3, 5)):
                    legacy_data.append({
                        "티커": symbol, "명칭": name,
                        **{f"{n}일등락률_%": vals[n] for n in (1, 3, 5)}
                    })
        etf_relative = {
            n: (etf_returns[n] - benchmark_returns[n])
            if etf_returns[n] is not None and benchmark_returns[n] is not None else None
            for n in (1, 3, 5)
        }

        holdings_meta = holdings_by_sector.get(sector, {})
        holdings_metrics = _current_etf_holdings_metrics(holdings_meta, histories)
        holdings_ok = bool(
            holdings_meta.get("상태") == "OK"
            and holdings_meta.get("점수사용가능")
            and holdings_metrics["유효구성종목수"] >= 3
            and holdings_metrics["비중커버리지_%"] >= 60.0
        )
        holdings_relative = {
            n: (
                holdings_metrics.get(f"가중수익률_{n}일_%") - benchmark_returns[n]
                if holdings_metrics.get(f"가중수익률_{n}일_%") is not None and benchmark_returns[n] is not None
                else None
            )
            for n in (1, 3, 5)
        }

        score = None
        components = {}
        if spy_ok and etf_ok and holdings_ok and all(holdings_relative[n] is not None for n in (1, 3, 5)):
            etf_points = (
                _threshold_points(etf_relative[1], [(1.5, 15), (0.5, 12), (0.0, 8), (-0.5, 4)])
                + _threshold_points(etf_relative[3], [(2.5, 15), (1.0, 12), (0.0, 8), (-1.0, 4)])
                + _threshold_points(etf_relative[5], [(3.0, 10), (1.5, 8), (0.0, 5), (-1.5, 2)])
            )
            holding_points = (
                _threshold_points(holdings_relative[1], [(1.5, 10), (0.5, 8), (0.0, 5), (-0.5, 2)])
                + _threshold_points(holdings_relative[3], [(2.5, 10), (1.0, 8), (0.0, 5), (-1.0, 2)])
                + _threshold_points(holdings_relative[5], [(3.0, 10), (1.5, 8), (0.0, 5), (-1.5, 2)])
            )
            breadth_points = (
                _threshold_points(holdings_metrics["가중상승비율_1일_%"], [(80, 15), (60, 12), (50, 8), (40, 4)])
                + _threshold_points(holdings_metrics["가중상승비율_3일_%"], [(80, 15), (60, 12), (50, 8), (40, 4)])
            )
            score = float(etf_points + holding_points + breadth_points)
            components = {
                "ETF상대강도_1·3·5일": int(etf_points),
                "ETF구성종목가중상대강도_1·3·5일": int(holding_points),
                "ETF구성종목가중상승확산_1·3일": int(breadth_points),
            }

        if legacy_mode:
            # Backward compatibility for older direct callers/tests only.
            # The production scan always passes a holdings map and never uses this branch.
            if spy_ok and len(legacy_data) >= 2:
                legacy_rel = {
                    n: float(np.median([x[f"{n}일등락률_%"] for x in legacy_data])) - benchmark_returns[n]
                    for n in (1, 3, 5)
                }
                legacy_breadth = {
                    n: 100.0 * sum(x[f"{n}일등락률_%"] > 0 for x in legacy_data) / len(legacy_data)
                    for n in (1, 3)
                }
                momentum_points = (
                    _threshold_points(legacy_rel[1], [(1.5, 20), (0.5, 16), (0.0, 12), (-0.5, 6)])
                    + _threshold_points(legacy_rel[3], [(2.5, 20), (1.0, 16), (0.0, 12), (-1.0, 6)])
                    + _threshold_points(legacy_rel[5], [(3.0, 20), (1.5, 16), (0.0, 12), (-1.5, 6)])
                )
                breadth_points = (
                    _threshold_points(legacy_breadth[1], [(80, 20), (60, 16), (50, 12), (40, 6)])
                    + _threshold_points(legacy_breadth[3], [(80, 20), (60, 16), (50, 12), (40, 6)])
                )
                score = float(momentum_points + breadth_points)
                holdings_relative = legacy_rel
                holdings_metrics = {
                    "유효구성종목수": len(legacy_data),
                    "대상구성종목수": len(cfg.get("leaders", [])),
                    "가격데이터커버리지_%": round(len(legacy_data) / max(1, len(cfg.get("leaders", []))) * 100.0, 1),
                    "비중커버리지_%": 100.0,
                    "가중상승비율_1일_%": legacy_breadth[1],
                    "가중상승비율_3일_%": legacy_breadth[3],
                    "상세": [
                        {
                            "티커": x["티커"], "비중_%": round(100.0 / len(legacy_data), 3),
                            "1일등락률_%": round(x["1일등락률_%"], 3),
                            "3일등락률_%": round(x["3일등락률_%"], 3),
                            "5일등락률_%": round(x["5일등락률_%"], 3),
                            "가격데이터": "확인",
                        } for x in legacy_data
                    ],
                }
                components = {
                    "미국대표기업상대강도_1·3·5일": int(momentum_points),
                    "미국대표기업상승확산_1·3일": int(breadth_points),
                }
                holdings_ok = True
            else:
                score = None

        link = link_map.get(sector, {})
        kr_validation = bool(link.get("미국연계검증", False))
        latest_stamp = etf_hist.index[-1] if len(etf_hist) else None
        if score is None:
            if legacy_mode:
                state = "미국 대표기업 데이터 부족" if spy_ok else "SPY 데이터 부족"
            elif not holdings_meta or holdings_meta.get("상태") != "OK":
                state = "ETF 구성정보 미확인"
            elif not holdings_meta.get("점수사용가능"):
                state = "ETF 구성정보 기준일 확인 필요"
            elif holdings_metrics["유효구성종목수"] < 3:
                state = "ETF 구성종목 가격 데이터 부족"
            elif holdings_metrics["비중커버리지_%"] < 60:
                state = "ETF 구성종목 비중 커버리지 부족"
            else:
                state = "ETF·SPY 가격 데이터 부족"
        elif score >= 70:
            state = "미국 ETF·구성종목 동반 강세"
        elif score >= 45:
            state = "미국 ETF·구성종목 중립"
        else:
            state = "미국 ETF·구성종목 약세"

        metric_detail_by_ticker = {
            item.get("티커"): item for item in holdings_metrics.get("상세", [])
        }
        holdings_detail = []
        if legacy_mode:
            holdings_detail = [dict(x, **{"ETF비중_%": round(100.0 / max(1, len(legacy_data)), 3), "상장시장": "레거시 미국 대표종목", "미국선행계산포함": True, "가격데이터": "확인"}) for x in legacy_data]
        for holding in (holdings_meta.get("보유종목", []) or [])[:15]:
            symbol = str(holding.get("티커", "")).upper()
            is_us = is_us_listed_holdings_symbol(symbol)
            perf = metric_detail_by_ticker.get(symbol, {})
            holdings_detail.append({
                "티커": symbol,
                "ETF비중_%": round(float(holding.get("비중_%", 0) or 0), 4),
                "상장시장": "미국 상장/ADR" if is_us else "해외 상장",
                "미국선행계산포함": bool(is_us and perf),
                "1일등락률_%": perf.get("1일등락률_%"),
                "3일등락률_%": perf.get("3일등락률_%"),
                "5일등락률_%": perf.get("5일등락률_%"),
                "가격데이터": perf.get("가격데이터", "가격 미수집" if is_us else "미국 선행 계산 제외"),
            })
        rows.append({
            "섹터": sector,
            "대분류": LEGACY_TO_MACRO.get(sector, "기타"),
            "미국대표ETF": etf,
            "미국ETF1일_%": round(etf_returns[1], 3) if etf_returns[1] is not None else None,
            "미국ETF3일_%": round(etf_returns[3], 3) if etf_returns[3] is not None else None,
            "미국ETF5일_%": round(etf_returns[5], 3) if etf_returns[5] is not None else None,
            "미국ETF_대SPY_1일_%p": round(etf_relative[1], 3) if etf_relative[1] is not None else None,
            "미국ETF_대SPY_3일_%p": round(etf_relative[3], 3) if etf_relative[3] is not None else None,
            "미국ETF_대SPY_5일_%p": round(etf_relative[5], 3) if etf_relative[5] is not None else None,
            "미국대표기업상승비율_1일_%": holdings_metrics.get("가중상승비율_1일_%"),
            "미국대표기업상승비율_3일_%": holdings_metrics.get("가중상승비율_3일_%"),
            "미국대표기업상대강도_1일_%p": holdings_relative[1],
            "미국대표기업상대강도_3일_%p": holdings_relative[3],
            "미국대표기업상대강도_5일_%p": holdings_relative[5],
            "미국선행점수": round(score, 1) if score is not None else None,
            "미국선행상태": state,
            "미국프록시등급": cfg.get("quality", "미분류"),
            "미국프록시설명": cfg.get("note", ""),
            "미국데이터커버리지": (
                f"ETF {'확인' if etf_ok else '미확인'} · 미국 대표기업 {len(legacy_data)}/{len(cfg.get('leaders', []))} · SPY {'확인' if spy_ok else '미확인'}"
                if legacy_mode else
                f"ETF {'확인' if etf_ok else '미확인'} · "
                f"보유종목 {holdings_metrics['유효구성종목수']}/{holdings_metrics['대상구성종목수']} · "
                f"보유기준일 {holdings_meta.get('구성기준일') or '미확인'}"
            ),
            "미국대표기업확인수": holdings_metrics["유효구성종목수"],
            "미국대표기업필요수": 2 if legacy_mode else 3,
            "미국대표기업대상수": holdings_metrics["대상구성종목수"],
            "미국대표기업커버리지_%": holdings_metrics["가격데이터커버리지_%"],
            "미국대표기업비중커버리지_%": holdings_metrics["비중커버리지_%"],
            "미국ETF데이터확인": bool(etf_ok),
            "SPY데이터확인": bool(spy_ok),
            "미국선행점수산정사유": (
                "ETF·SPY 1·3·5일 및 상위 미국상장 ETF 구성종목 3개 이상·비중 커버리지 확보"
                if score is not None else
                holdings_meta.get("오류") or state
            ),
            "한국시차검증": kr_validation,
            "한국시차검증통과종목수": 1 if kr_validation else 0,
            "한국시차검증필요종목수": 1,
            "한국시차검증상태": (
                "미국 ETF → 한국 다음 거래일 후속 강세 검증 통과"
                if kr_validation else link.get("미국선행검증사유", "ETF 후속 검증 미통과")
            ),
            "한국시차검증표본": link.get("미국바스켓표본", 0),
            "미국강세신호표본": link.get("미국강세신호표본", 0),
            "미국검증강세신호표본": link.get("미국검증강세신호표본", 0),
            "미국검증후속강세율_%": link.get("미국검증후속강세율_%"),
            "미국검증기본강세율_%": link.get("미국검증기본강세율_%"),
            "미국검증비신호후속강세율_%": link.get("미국검증비신호후속강세율_%"),
            "미국검증강세개선_pp": link.get("미국검증강세개선_pp"),
            "미국검증평균한국수익률개선_pp": link.get("미국검증평균한국수익률개선_pp"),
            "미국검증평균한국초과수익개선_pp": link.get("미국검증평균한국초과수익개선_pp"),
            "미국검증신호일평균한국수익률_%": link.get("미국검증신호일평균한국수익률_%"),
            "미국연계관찰등급": link.get("미국연계관찰등급"),
            "미국3일후속진단": link.get("미국3일후속진단"),
            "미국5일후속진단": link.get("미국5일후속진단"),
            "최근한국후속반응": link.get("최근한국후속반응"),
            "최근매칭한국유니버스대비_%p": link.get("최근매칭한국유니버스대비_%p"),
            "국내유니버스벤치마크사용종목수": link.get("국내유니버스벤치마크사용종목수"),
            "미국연계검증": kr_validation,
            "미국신규세션점수반영": bool(link.get("미국신규세션점수반영", False)),
            "미국연계상태": link.get("미국연계상태"),
            "미국현재강세신호": bool(link.get("미국현재강세신호", False)),
            "국내섹터최신성지연거래일": link.get("국내섹터최신성지연거래일"),
            "국내섹터최신성확인": link.get("국내섹터최신성확인", False),
            "미국바스켓최근수익률_%": link.get("미국바스켓최근수익률_%"),
            "미국바스켓상대강도_%p": link.get("미국바스켓상대강도_%p"),
            "미국바스켓상승비율_%": link.get("미국바스켓상승비율_%"),
            "미국기준시각": str(latest_stamp.tz_convert(KST)) if latest_stamp is not None else None,
            "ETF구성기준일": holdings_meta.get("구성기준일"),
            "ETF구성자료출처": holdings_meta.get("자료출처"),
            "ETF구성자료경과일": holdings_meta.get("자료경과일"),
            "ETF미국상장보유비중_%": holdings_meta.get("미국상장보유비중합_%"),
            "ETF한국등해외보유비중_%": holdings_meta.get("제외해외보유비중_%"),
            "ETF구성종목상세": holdings_detail,
            "미국대표기업상세": holdings_detail,
            "점수구성": components,
        })

    rows.sort(key=lambda x: (x["미국선행점수"] is not None, x["미국선행점수"] if x["미국선행점수"] is not None else -1), reverse=True)
    for i, row in enumerate(rows, 1):
        row["미국선행순위"] = i if row["미국선행점수"] is not None else None
    return rows


def build_us_macro_sector_leaders(us_sector_leaders):
    """Aggregate 19 detailed sector rows into 12 concise display groups.

    Parent scores are descriptive dashboard averages only; they never feed
    target ranking. Individual sub-sector validation remains independent.
    """
    by_sector = {row.get("섹터"): row for row in (us_sector_leaders or [])}
    rows = []
    for parent, children in MACRO_SECTOR_GROUPS.items():
        child_rows = [by_sector[s] for s in children if s in by_sector]
        score_values = [float(r["미국선행점수"]) for r in child_rows if r.get("미국선행점수") is not None]
        etf1 = [float(r["미국ETF1일_%"]) for r in child_rows if r.get("미국ETF1일_%") is not None]
        etf3 = [float(r["미국ETF3일_%"]) for r in child_rows if r.get("미국ETF3일_%") is not None]
        etf5 = [float(r["미국ETF5일_%"]) for r in child_rows if r.get("미국ETF5일_%") is not None]
        validated = sum(bool(r.get("한국시차검증")) for r in child_rows)
        rows.append({
            "대분류": parent,
            "세부섹터수": len(children),
            "데이터확인세부수": sum(bool(r.get("미국ETF데이터확인")) for r in child_rows),
            "미국선행점수_참고": round(float(np.mean(score_values)), 1) if score_values else None,
            "미국ETF1일_중앙값_%": round(float(np.median(etf1)), 3) if etf1 else None,
            "미국ETF3일_중앙값_%": round(float(np.median(etf3)), 3) if etf3 else None,
            "미국ETF5일_중앙값_%": round(float(np.median(etf5)), 3) if etf5 else None,
            "한국시차검증통과세부수": validated,
            "하위섹터상세": child_rows,
            "점수용도": "대분류 화면 참고용 평균이며 타깃 점수에 직접 사용하지 않음",
        })
    return rows
def lead_pairs_horizon(us, kr, horizon=1):
    """Pair trailing US returns before KRX open with forward KRX returns over 1/3/5 sessions.

    Diagnostic only: it does not alter the existing score-eligibility gate.
    """
    horizon = int(horizon)
    columns = ["US", "KR", "US시각", "한국기준일"]
    if horizon < 1 or us is None or kr is None or len(us) < horizon or len(kr) < horizon:
        return pd.DataFrame(columns=columns)

    us_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(us.index, errors="coerce", utc=True)))
    us_values = pd.to_numeric(pd.Series(us.to_numpy()), errors="coerce").to_numpy(dtype=float)
    valid_us = (~us_idx.isna()) & np.isfinite(us_values)
    us_ns = us_idx.asi8[valid_us]
    us_values = us_values[valid_us]
    if len(us_ns) < horizon:
        return pd.DataFrame(columns=columns)
    order = np.argsort(us_ns, kind="mergesort")
    us_ns, us_values = us_ns[order], us_values[order]

    kr_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr.index, errors="coerce")))
    if kr_idx.tz is None:
        kr_days = _as_ns_datetime_index(kr_idx.normalize())
    else:
        kr_days = _as_ns_datetime_index(kr_idx.tz_convert(KST).tz_localize(None).normalize())
    kr_values = pd.to_numeric(pd.Series(kr.to_numpy()), errors="coerce").to_numpy(dtype=float)
    valid_kr = (~kr_idx.isna()) & np.isfinite(kr_values)
    kr_days, kr_values = kr_days[valid_kr], kr_values[valid_kr]
    if len(kr_values) < horizon:
        return pd.DataFrame(columns=columns)
    kr_order = np.argsort(kr_days.asi8, kind="mergesort")
    kr_days, kr_values = kr_days[kr_order], kr_values[kr_order]
    keep_kr = ~kr_days.duplicated(keep="last")
    kr_days, kr_values = kr_days[keep_kr], kr_values[keep_kr]
    if len(kr_values) < horizon:
        return pd.DataFrame(columns=columns)

    opens = _as_ns_datetime_index((kr_days + pd.Timedelta(hours=9)).tz_localize(KST).tz_convert("UTC")).asi8
    rows = []
    max_age_ns = pd.Timedelta(days=4).value
    for i in range(0, len(kr_values) - horizon + 1):
        j = int(np.searchsorted(us_ns, opens[i], side="left") - 1)
        if j < horizon - 1:
            continue
        age_ns = int(opens[i] - us_ns[j])
        if age_ns < 0 or age_ns > max_age_ns:
            continue
        us_window = us_values[j - horizon + 1:j + 1]
        kr_window = kr_values[i:i + horizon]
        if len(us_window) != horizon or len(kr_window) != horizon:
            continue
        us_comp = (float(np.prod(1.0 + us_window / 100.0)) - 1.0) * 100.0
        kr_comp = (float(np.prod(1.0 + kr_window / 100.0)) - 1.0) * 100.0
        if not np.isfinite(us_comp) or not np.isfinite(kr_comp):
            continue
        rows.append({
            "US": us_comp, "KR": kr_comp,
            "US시각": pd.Timestamp(us_ns[j], tz="UTC"),
            "한국기준일": str(kr_days[i].date()),
        })

    if not rows:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rows).drop_duplicates("US시각", keep="first").reset_index(drop=True)


def _lead_corr_summary(frame):
    """Chronological 70/30 train/holdout diagnostics with explicit sample counts."""
    n = len(frame)
    split = int(n * 0.7)

    def corr(part):
        if len(part) < 8:
            return None
        if part["US"].std() == 0 or part["KR"].std() == 0:
            return None
        value = part["US"].corr(part["KR"])
        return round(float(value), 3) if np.isfinite(value) else None

    train = frame.iloc[:split]
    hold = frame.iloc[split:]
    hold_valid = hold[(hold["US"] != 0) & (hold["KR"] != 0)]
    hit = (
        round(float((np.sign(hold_valid["US"]) == np.sign(hold_valid["KR"])).mean()), 3)
        if len(hold_valid) else None
    )
    return {
        "표본": n, "학습표본": len(train), "검증표본": len(hold),
        "학습상관": corr(train), "검증상관": corr(hold),
        "검증방향일치율": hit,
    }

def _build_sector_kr_return_series(group, charts, latest_global_kr_date=None, include_breadth=False):
    """Build a Korean sector return series from available constituents.

    Each date uses the available constituents for that sector, not a single
    exact global date shared by every stock. Optional breadth is the share of
    available constituents with a positive daily return.
    """
    series_by_code = {}
    latest_by_code = {}
    rejected = []

    for row in group:
        code = str(row.get("종목코드", ""))
        bars = charts.get(code, []) or []
        if not bars:
            rejected.append((code, "차트 없음"))
            continue
        try:
            frame = pd.DataFrame(bars)
            if not {"date", "close"}.issubset(frame.columns):
                rejected.append((code, "date/close 컬럼 없음"))
                continue

            dates = pd.DatetimeIndex(pd.to_datetime(frame["date"], errors="coerce"))
            if dates.tz is not None:
                dates = dates.tz_convert(KST).tz_localize(None)
            dates = dates.normalize()
            close = pd.to_numeric(frame["close"], errors="coerce").to_numpy(dtype=float)
            valid = (~dates.isna()) & np.isfinite(close) & (close > 0)
            if not valid.any():
                rejected.append((code, "유효한 종가 없음"))
                continue

            local = pd.Series(close[valid], index=dates[valid]).sort_index()
            local = local[~local.index.duplicated(keep="last")]
            if len(local) < 31:
                rejected.append((code, f"일봉 이력 부족({len(local)}/31)"))
                continue

            last_date = pd.Timestamp(local.index[-1]).normalize()
            if latest_global_kr_date is not None:
                lag_days = (pd.Timestamp(latest_global_kr_date).normalize() - last_date).days
                if lag_days < -1 or lag_days > 7:
                    rejected.append((code, f"최신일 지연({lag_days}일)"))
                    continue

            returns = local.pct_change(fill_method=None) * 100.0
            returns = returns.replace([np.inf, -np.inf], np.nan).dropna()
            if len(returns) < 30:
                rejected.append((code, f"수익률 이력 부족({len(returns)}/30)"))
                continue
            series_by_code[code] = returns
            latest_by_code[code] = str(last_date.date())
        except Exception as exc:
            rejected.append((code, f"파싱 오류({type(exc).__name__})"))

    empty = pd.Series(dtype=float)
    if len(series_by_code) < 2:
        meta = {
            "사용종목수": len(series_by_code),
            "구성종목수": len(group),
            "필요종목수": max(2, math.ceil(len(group) * 0.6)),
            "최신일": max(latest_by_code.values(), default=None),
            "일별표본수": 0,
            "제외사유": rejected,
            "사유": f"국내 섹터 유효 구성종목 부족({len(series_by_code)}/2)",
        }
        return (empty, empty, meta) if include_breadth else (empty, meta)

    frame = pd.concat(series_by_code, axis=1).sort_index()
    min_daily_members = max(2, math.ceil(len(series_by_code) * 0.5))
    counts = frame.notna().sum(axis=1)
    sector_returns = frame.mean(axis=1, skipna=True).where(counts >= min_daily_members).dropna()
    breadth = (
        frame.gt(0).sum(axis=1).div(counts.replace(0, np.nan)).mul(100.0)
        .where(counts >= min_daily_members)
        .reindex(sector_returns.index)
    )

    required_members = max(2, math.ceil(len(group) * 0.6))
    coverage_ok = len(series_by_code) >= required_members
    if len(sector_returns) < 30:
        reason = f"국내 섹터 공통 수익률 표본 부족({len(sector_returns)}/30)"
    elif not coverage_ok:
        reason = f"국내 섹터 구성종목 커버리지 부족({len(series_by_code)}/{required_members})"
    else:
        reason = "국내 섹터 수익률 생성 완료"

    meta = {
        "사용종목수": len(series_by_code),
        "구성종목수": len(group),
        "필요종목수": required_members,
        "최신일": str(pd.Timestamp(sector_returns.index[-1]).date()) if len(sector_returns) else max(latest_by_code.values(), default=None),
        "일별표본수": int(len(sector_returns)),
        "일별최소구성수": min_daily_members,
        "커버리지통과": bool(coverage_ok),
        "제외사유": rejected,
        "사유": reason,
    }
    return (sector_returns, breadth, meta) if include_breadth else (sector_returns, meta)


def _clean_us_daily_returns(series):
    """Normalize a US daily-return series to unique UTC close timestamps."""
    if series is None or len(series) == 0:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    idx = pd.DatetimeIndex(pd.to_datetime(series.index, errors="coerce", utc=True))
    values = pd.to_numeric(pd.Series(series.to_numpy()), errors="coerce").to_numpy(dtype=float)
    valid = (~idx.isna()) & np.isfinite(values)
    out = pd.Series(values[valid], index=idx[valid], dtype=float).sort_index()
    return out[~out.index.duplicated(keep="last")]


def _build_us_sector_basket_series(sector, histories, holdings_data=None):
    """Build historical US sector signal from ETF returns, with legacy fallback only for old callers.

    Production scans pass a holdings map (even when a provider request fails), so
    they use the ETF's own historical return series. The static leader basket is
    retained only for compatibility with old tests/callers that do not pass the
    new holdings argument at all.
    """
    cfg = US_SECTOR_CONFIG.get(sector, {})
    etf = cfg.get("etf", ("", ""))[0]
    etf_returns = _clean_us_daily_returns((histories or {}).get(etf))
    spy = _clean_us_daily_returns((histories or {}).get("SPY"))

    if etf_returns.empty and holdings_data is None:
        series_by_symbol = {}
        for symbol, _ in cfg.get("leaders", []):
            series = _clean_us_daily_returns((histories or {}).get(symbol))
            if len(series) >= 30:
                series_by_symbol[symbol] = series
        required = max(2, math.ceil(len(cfg.get("leaders", [])) * 0.5))
        if len(series_by_symbol) >= required and not spy.empty:
            panel = pd.concat(series_by_symbol, axis=1).sort_index()
            counts = panel.notna().sum(axis=1)
            basket = panel.median(axis=1, skipna=True).where(counts >= required)
            breadth = panel.gt(0).sum(axis=1).div(counts.replace(0, np.nan)).mul(100.0).where(counts >= required)
            aligned = pd.DataFrame({"US": basket, "SPY": spy.reindex(basket.index), "US상승비율": breadth, "US구성수": counts})
            aligned = aligned.dropna(subset=["US", "SPY"])
            aligned["US상대"] = aligned["US"] - aligned["SPY"]
            return aligned, {
                "사용티커수": len(series_by_symbol), "필요티커수": required,
                "전체티커수": len(cfg.get("leaders", [])), "일별표본수": int(len(aligned)),
                "ETF": etf, "레거시대체": True, "제외사유": [],
                "사유": "ETF 가격 이력 없음 · 레거시 대표기업 바스켓 대체(호환 모드)",
            }

    if etf_returns.empty or spy.empty:
        return pd.DataFrame(columns=["US", "SPY", "US상대", "US상승비율", "US구성수"]), {
            "사용티커수": int(not etf_returns.empty),
            "필요티커수": 1,
            "전체티커수": 1,
            "일별표본수": 0,
            "제외사유": [],
            "ETF": etf,
            "사유": "미국 ETF 또는 SPY 가격 이력 없음",
        }

    aligned = pd.concat(
        [etf_returns.rename("US"), spy.rename("SPY")],
        axis=1,
        join="inner",
    ).dropna().sort_index()
    if aligned.empty:
        return pd.DataFrame(columns=["US", "SPY", "US상대", "US상승비율", "US구성수"]), {
            "사용티커수": 0, "필요티커수": 1, "전체티커수": 1,
            "일별표본수": 0, "제외사유": [], "ETF": etf,
            "사유": "미국 ETF와 SPY 거래일 공통 구간 없음",
        }

    aligned["US상대"] = aligned["US"] - aligned["SPY"]
    aligned["US상승비율"] = np.nan
    aligned["US구성수"] = np.nan
    meta = {
        "사용티커수": 1,
        "필요티커수": 1,
        "전체티커수": 1,
        "일별표본수": int(len(aligned)),
        "ETF": etf,
        "레거시대체": False,
        "최신미국종가": str(aligned.index[-1].tz_convert(KST)) if len(aligned) else None,
        "제외사유": [],
        "사유": "미국 ETF 과거 수익률 시계열 생성 완료",
        "과거검증기준": "ETF 자체 과거 수익률(SPY 대비), 최신 구성종목을 과거에 소급 적용하지 않음",
        "구성정보기준일": (holdings_data or {}).get(sector, {}).get("구성기준일"),
    }
    return aligned, meta
def _build_kr_universe_benchmark(charts_map):
    """Equal-weight return/breadth proxy for the currently monitored KR universe.

    This is explicitly a watchlist-universe benchmark, not an official KOSPI or
    KOSDAQ index. It is used to distinguish a genuinely leading sector from a
    sector that merely rises with the whole monitored list.
    """
    series_by_code = {}
    for code, bars in (charts_map or {}).items():
        if not bars:
            continue
        try:
            frame = pd.DataFrame(bars)
            if not {"date", "close"}.issubset(frame.columns):
                continue
            dates = pd.DatetimeIndex(pd.to_datetime(frame["date"], errors="coerce"))
            if dates.tz is not None:
                dates = dates.tz_convert(KST).tz_localize(None)
            dates = dates.normalize()
            close = pd.to_numeric(frame["close"], errors="coerce").to_numpy(dtype=float)
            valid = (~dates.isna()) & np.isfinite(close) & (close > 0)
            if not valid.any():
                continue
            prices = pd.Series(close[valid], index=dates[valid]).sort_index()
            prices = prices[~prices.index.duplicated(keep="last")]
            if len(prices) < 31:
                continue
            returns = (prices.pct_change(fill_method=None) * 100.0).replace([np.inf, -np.inf], np.nan).dropna()
            if len(returns) >= 30:
                series_by_code[str(code)] = returns
        except Exception:
            continue

    empty = pd.Series(dtype=float)
    if len(series_by_code) < 2:
        return empty, empty, {
            "사용종목수": len(series_by_code), "일별표본수": 0,
            "사유": f"국내 추적 유니버스 벤치마크 구성 부족({len(series_by_code)}/2)",
        }

    panel = pd.concat(series_by_code, axis=1).sort_index()
    counts = panel.notna().sum(axis=1)
    minimum = max(2, math.ceil(len(series_by_code) * 0.5))
    market_return = panel.mean(axis=1, skipna=True).where(counts >= minimum).dropna()
    market_breadth = (
        panel.gt(0).sum(axis=1).div(counts.replace(0, np.nan)).mul(100.0)
        .where(counts >= minimum).reindex(market_return.index)
    )
    meta = {
        "사용종목수": len(series_by_code),
        "일별최소구성수": minimum,
        "일별표본수": int(len(market_return)),
        "최신일": str(market_return.index[-1].date()) if len(market_return) else None,
        "사유": "국내 추적 유니버스 기준선 생성 완료" if len(market_return) >= 30 else f"국내 추적 유니버스 이력 부족({len(market_return)}/30)",
    }
    return market_return, market_breadth, meta


def _pair_us_sector_to_kr(us_basket, kr_returns, kr_breadth, kr_market_returns=None, max_age_days=4):
    """Match the last completed US close before each KRX open to that KRX day."""
    columns = ["US", "KR", "KR시장", "KR상대", "US상대", "US상승비율", "KR상승비율", "US구성수", "US시각", "한국기준일"]
    if us_basket is None or us_basket.empty or kr_returns is None or kr_returns.empty:
        return pd.DataFrame(columns=columns)

    us = us_basket.copy().sort_index()
    us_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(us.index, errors="coerce", utc=True)))
    us_ns = us_idx.asi8
    valid_us = ~us_idx.isna()
    us = us.loc[valid_us]
    us_idx = us_idx[valid_us]
    us_ns = us_idx.asi8
    order = np.argsort(us_ns, kind="mergesort")
    us = us.iloc[order]
    us_idx = us_idx[order]
    us_ns = us_idx.asi8

    kr_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr_returns.index, errors="coerce")))
    if kr_idx.tz is None:
        kr_days = _as_ns_datetime_index(kr_idx.normalize())
    else:
        kr_days = _as_ns_datetime_index(kr_idx.tz_convert(KST).tz_localize(None).normalize())
    kr_values = pd.to_numeric(pd.Series(kr_returns.to_numpy()), errors="coerce").to_numpy(dtype=float)
    valid_kr = (~kr_idx.isna()) & np.isfinite(kr_values)
    kr_days, kr_values = kr_days[valid_kr], kr_values[valid_kr]
    order_kr = np.argsort(kr_days.asi8, kind="mergesort")
    kr_days, kr_values = kr_days[order_kr], kr_values[order_kr]

    breadth_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr_breadth.index, errors="coerce")))
    if breadth_idx.tz is not None:
        breadth_idx = breadth_idx.tz_convert(KST).tz_localize(None)
    breadth_values = pd.to_numeric(pd.Series(kr_breadth.to_numpy()), errors="coerce").to_numpy(dtype=float)
    breadth_valid = (~breadth_idx.isna()) & np.isfinite(breadth_values)
    breadth_map = {
        pd.Timestamp(day).normalize(): float(value)
        for day, value in zip(breadth_idx[breadth_valid], breadth_values[breadth_valid])
    }

    market_map = {}
    if kr_market_returns is not None and len(kr_market_returns):
        market_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr_market_returns.index, errors="coerce")))
        if market_idx.tz is not None:
            market_idx = market_idx.tz_convert(KST).tz_localize(None)
        market_values = pd.to_numeric(pd.Series(kr_market_returns.to_numpy()), errors="coerce").to_numpy(dtype=float)
        market_valid = (~market_idx.isna()) & np.isfinite(market_values)
        market_map = {
            pd.Timestamp(day).normalize(): float(value)
            for day, value in zip(market_idx[market_valid], market_values[market_valid])
        }

    opens = _as_ns_datetime_index((kr_days + pd.Timedelta(hours=9)).tz_localize(KST).tz_convert("UTC")).asi8
    rows = []
    tolerance_ns = pd.Timedelta(days=max_age_days).value
    for i, open_ns in enumerate(opens):
        j = int(np.searchsorted(us_ns, open_ns, side="left") - 1)
        if j < 0:
            continue
        age_ns = int(open_ns - us_ns[j])
        if age_ns < 0 or age_ns > tolerance_ns:
            continue
        day = pd.Timestamp(kr_days[i]).normalize()
        kr_breadth_value = breadth_map.get(day)
        kr_market_value = market_map.get(day)
        us_row = us.iloc[j]
        required_values = [us_row.get("US"), us_row.get("US상대")]
        if kr_breadth_value is None or kr_market_value is None or not all(pd.notna(value) for value in required_values):
            continue
        rows.append({
            "US": float(us_row["US"]),
            "KR": float(kr_values[i]),
            "KR시장": float(kr_market_value),
            "KR상대": float(kr_values[i] - kr_market_value),
            "US상대": float(us_row["US상대"]),
            "US상승비율": float(us_row["US상승비율"]) if pd.notna(us_row.get("US상승비율")) else None,
            "KR상승비율": float(kr_breadth_value),
            "US구성수": int(us_row.get("US구성수", 0)) if pd.notna(us_row.get("US구성수")) else None,
            "US시각": us_idx[j],
            "한국기준일": str(day.date()),
        })

    if not rows:
        return pd.DataFrame(columns=columns)
    return (
        pd.DataFrame(rows).sort_values("한국기준일")
        .drop_duplicates("US시각", keep="first").reset_index(drop=True)
    )


def _sector_followthrough_summary(frame):
    """Evaluate US-sector strength followed by next-KRX-session sector strength.

    The primary lift compares US-signal days with NON-signal days. The previous
    implementation compared signal days with an all-days baseline that already
    included the signal days, diluting the measured incremental effect.

    The all-days baseline is retained as a separate diagnostic for continuity.
    """
    empty = {
        "표본": 0, "학습표본": 0, "검증표본": 0,
        "미국강세신호표본": 0, "학습강세신호표본": 0, "검증강세신호표본": 0,
        "학습비신호표본": 0, "검증비신호표본": 0,
        "학습후속강세율_%": None, "학습기본강세율_%": None,
        "검증후속강세율_%": None, "검증기본강세율_%": None,
        "학습비신호후속강세율_%": None, "검증비신호후속강세율_%": None,
        "학습강세개선_pp": None, "검증강세개선_pp": None,
        "학습전체기준개선_pp": None, "검증전체기준개선_pp": None,
        "학습신호일평균한국수익률_%": None,
        "학습비신호일평균한국수익률_%": None,
        "학습평균한국수익률개선_pp": None,
        "검증신호일평균한국수익률_%": None,
        "검증비신호일평균한국수익률_%": None,
        "검증평균한국수익률개선_pp": None,
        "학습신호일평균한국초과수익률_%": None,
        "학습비신호일평균한국초과수익률_%": None,
        "학습평균한국초과수익개선_pp": None,
        "검증신호일평균한국초과수익률_%": None,
        "검증비신호일평균한국초과수익률_%": None,
        "검증평균한국초과수익개선_pp": None,
        "학습신호일평균한국수익률중앙값_%": None,
        "검증신호일평균한국수익률중앙값_%": None,
        "전체상관": None, "학습상관": None, "검증상관": None,
        "연계검증": False, "연계관찰등급": "데이터 부족",
        "검증실패사유": "미국·한국 매칭 표본 없음",
    }
    if frame is None or frame.empty:
        return empty

    data = frame.copy().sort_values("한국기준일").reset_index(drop=True)
    numeric_cols = ["US", "KR", "KR상대", "US상대", "KR상승비율"]
    for col in numeric_cols:
        if col not in data.columns:
            data[col] = np.nan
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=numeric_cols).reset_index(drop=True)
    n = len(data)
    if n < 2:
        out = dict(empty)
        out.update({"표본": n, "검증실패사유": f"매칭 표본 부족({n}/60)"})
        return out

    us_strong = (data["US"] >= 0.5) & (data["US상대"] >= 0.3)
    kr_strong = (
        (data["KR"] > 0.0)
        & (data["KR상승비율"] >= 50.0)
        & (data["KR상대"] >= 0.2)
    )
    split = max(1, min(n - 1, int(n * 0.7)))
    train = data.iloc[:split].copy()
    hold = data.iloc[split:].copy()
    train_signal = us_strong.iloc[:split].to_numpy(dtype=bool)
    hold_signal = us_strong.iloc[split:].to_numpy(dtype=bool)
    train_response = kr_strong.iloc[:split].to_numpy(dtype=bool)
    hold_response = kr_strong.iloc[split:].to_numpy(dtype=bool)

    def _rate(values):
        return float(np.mean(values)) if len(values) else None

    def _mean(values):
        values = pd.to_numeric(pd.Series(values), errors="coerce").dropna()
        return float(values.mean()) if len(values) else None

    train_signal_n = int(train_signal.sum())
    hold_signal_n = int(hold_signal.sum())
    train_non_n = int((~train_signal).sum())
    hold_non_n = int((~hold_signal).sum())

    train_hit = _rate(train_response[train_signal])
    hold_hit = _rate(hold_response[hold_signal])
    train_base_all = _rate(train_response)
    hold_base_all = _rate(hold_response)
    train_base_non = _rate(train_response[~train_signal])
    hold_base_non = _rate(hold_response[~hold_signal])

    # Incremental predictive value is signal days versus non-signal days.
    train_lift = (
        (train_hit - train_base_non) * 100.0
        if train_hit is not None and train_base_non is not None else None
    )
    hold_lift = (
        (hold_hit - hold_base_non) * 100.0
        if hold_hit is not None and hold_base_non is not None else None
    )
    train_all_lift = (
        (train_hit - train_base_all) * 100.0
        if train_hit is not None and train_base_all is not None else None
    )
    hold_all_lift = (
        (hold_hit - hold_base_all) * 100.0
        if hold_hit is not None and hold_base_all is not None else None
    )

    train_signal_kr = _mean(train.loc[train_signal, "KR"])
    train_non_kr = _mean(train.loc[~train_signal, "KR"])
    hold_signal_kr = _mean(hold.loc[hold_signal, "KR"])
    hold_non_kr = _mean(hold.loc[~hold_signal, "KR"])
    train_kr_lift = (
        train_signal_kr - train_non_kr
        if train_signal_kr is not None and train_non_kr is not None else None
    )
    hold_kr_lift = (
        hold_signal_kr - hold_non_kr
        if hold_signal_kr is not None and hold_non_kr is not None else None
    )

    train_signal_rel = _mean(train.loc[train_signal, "KR상대"])
    train_non_rel = _mean(train.loc[~train_signal, "KR상대"])
    hold_signal_rel = _mean(hold.loc[hold_signal, "KR상대"])
    hold_non_rel = _mean(hold.loc[~hold_signal, "KR상대"])
    train_rel_lift = (
        train_signal_rel - train_non_rel
        if train_signal_rel is not None and train_non_rel is not None else None
    )
    hold_rel_lift = (
        hold_signal_rel - hold_non_rel
        if hold_signal_rel is not None and hold_non_rel is not None else None
    )

    corr_summary = _lead_corr_summary(data[["US", "KR"]])
    if n < 60:
        reason = f"미국·한국 매칭 표본 부족({n}/60)"
    elif train_signal_n < 10:
        reason = f"학습구간 미국 강세 신호 부족({train_signal_n}/10)"
    elif hold_signal_n < 5:
        reason = f"검증구간 미국 강세 신호 부족({hold_signal_n}/5)"
    elif train_lift is None or train_lift <= 0:
        reason = (
            f"학습구간 개선 부족(비신호 대비 {train_lift:.1f}%p)"
            if train_lift is not None else "학습구간 비신호 비교 불가"
        )
    elif hold_lift is None or hold_lift < 5.0:
        reason = (
            f"검증구간 비신호 대비 후속강세 개선 부족({hold_lift:.1f}%p)"
            if hold_lift is not None else "검증구간 비신호 비교 불가"
        )
    elif hold_signal_kr is None or hold_signal_kr <= 0:
        reason = "검증구간 미국 강세일의 한국 평균 수익률 0 이하"
    elif hold_rel_lift is None or hold_rel_lift <= 0:
        reason = "검증구간 미국 강세일의 한국 초과수익이 비신호일보다 낮음"
    else:
        reason = "미국 강세 후 한국 섹터 후속 강세 확인"

    validated = reason == "미국 강세 후 한국 섹터 후속 강세 확인"
    if n < 60 or train_signal_n < 10 or hold_signal_n < 5:
        evidence_grade = "표본 부족"
    elif train_lift is not None and hold_lift is not None and train_lift > 0 and hold_lift > 0 and hold_rel_lift is not None and hold_rel_lift > 0:
        evidence_grade = "선행 후보"
    elif hold_lift is not None and hold_lift < 0:
        evidence_grade = "검증구간 역행"
    else:
        evidence_grade = "관찰"

    def _pct(value):
        return round(value * 100.0, 1) if value is not None else None

    def _r3(value):
        return round(value, 3) if value is not None else None

    return {
        "표본": n,
        "학습표본": len(train),
        "검증표본": len(hold),
        "미국강세신호표본": int(us_strong.sum()),
        "학습강세신호표본": train_signal_n,
        "검증강세신호표본": hold_signal_n,
        "학습비신호표본": train_non_n,
        "검증비신호표본": hold_non_n,
        "학습후속강세율_%": _pct(train_hit),
        "학습기본강세율_%": _pct(train_base_all),
        "검증후속강세율_%": _pct(hold_hit),
        "검증기본강세율_%": _pct(hold_base_all),
        "학습비신호후속강세율_%": _pct(train_base_non),
        "검증비신호후속강세율_%": _pct(hold_base_non),
        "학습강세개선_pp": _r3(train_lift),
        "검증강세개선_pp": _r3(hold_lift),
        "학습전체기준개선_pp": _r3(train_all_lift),
        "검증전체기준개선_pp": _r3(hold_all_lift),
        "학습신호일평균한국수익률_%": _r3(train_signal_kr),
        "학습비신호일평균한국수익률_%": _r3(train_non_kr),
        "학습평균한국수익률개선_pp": _r3(train_kr_lift),
        "검증신호일평균한국수익률_%": _r3(hold_signal_kr),
        "검증비신호일평균한국수익률_%": _r3(hold_non_kr),
        "검증평균한국수익률개선_pp": _r3(hold_kr_lift),
        "학습신호일평균한국초과수익률_%": _r3(train_signal_rel),
        "학습비신호일평균한국초과수익률_%": _r3(train_non_rel),
        "학습평균한국초과수익개선_pp": _r3(train_rel_lift),
        "검증신호일평균한국초과수익률_%": _r3(hold_signal_rel),
        "검증비신호일평균한국초과수익률_%": _r3(hold_non_rel),
        "검증평균한국초과수익개선_pp": _r3(hold_rel_lift),
        "학습신호일평균한국수익률중앙값_%": _r3(_mean(train.loc[train_signal, "KR"].median()) if train_signal_n else None),
        "검증신호일평균한국수익률중앙값_%": _r3(_mean(hold.loc[hold_signal, "KR"].median()) if hold_signal_n else None),
        "전체상관": round(float(data["US"].corr(data["KR"])), 3) if data["US"].std() and data["KR"].std() else None,
        "학습상관": corr_summary.get("학습상관"),
        "검증상관": corr_summary.get("검증상관"),
        "연계검증": bool(validated),
        "연계관찰등급": evidence_grade,
        "검증실패사유": reason,
    }


def _build_sector_horizon_pairs(us_basket, kr_returns, kr_market_returns, horizon):
    """Build aligned US trailing / Korean forward compounded-return pairs.

    US horizon ends at the latest completed US close before the KRX open.
    Korean horizon starts with that KRX session. Used for 3/5-session
    diagnostics only; it does not change the predeclared 1-session score gate.
    """
    columns = ["US", "SPY", "US상대", "US상승비율", "KR", "KR시장", "KR상대", "US시각", "한국기준일"]
    if us_basket is None or us_basket.empty or kr_returns is None or kr_returns.empty:
        return pd.DataFrame(columns=columns)

    us_pair = lead_pairs_horizon(us_basket["US"], kr_returns, horizon)
    spy_pair = lead_pairs_horizon(us_basket["SPY"], kr_returns, horizon)
    market_pair = lead_pairs_horizon(us_basket["US"], kr_market_returns, horizon)
    if us_pair.empty or spy_pair.empty or market_pair.empty:
        return pd.DataFrame(columns=columns)

    keys = ["US시각", "한국기준일"]
    out = us_pair.rename(columns={"US": "US", "KR": "KR"})
    out = out.merge(
        spy_pair[keys + ["US"]].rename(columns={"US": "SPY"}),
        on=keys, how="inner",
    )
    out = out.merge(
        market_pair[keys + ["KR"]].rename(columns={"KR": "KR시장"}),
        on=keys, how="inner",
    )
    if out.empty:
        return pd.DataFrame(columns=columns)

    breadth_col = f"US상승비율_{int(horizon)}일"
    if breadth_col not in us_basket.columns:
        breadth_col = "US상승비율"
    breadth_map = pd.to_numeric(us_basket[breadth_col], errors="coerce")
    out["US상승비율"] = np.nan  # 최신 ETF 구성종목을 과거 시점에 소급하지 않음
    out["US상대"] = out["US"] - out["SPY"]
    out["KR상대"] = out["KR"] - out["KR시장"]
    required = ["US", "SPY", "US상대", "KR", "KR시장", "KR상대", "US시각", "한국기준일"]
    out = out.replace([np.inf, -np.inf], np.nan).dropna(subset=required)
    return out[columns].sort_values("한국기준일").reset_index(drop=True)


def _summarize_sector_horizon(frame):
    """Descriptive 3/5-session signal-vs-nonsignal returns; never score-gated."""
    if frame is None or frame.empty:
        return {
            "표본": 0, "미국강세신호": 0, "검증신호": 0,
            "신호한국수익률_%": None, "비신호한국수익률_%": None,
            "한국수익률개선_pp": None, "신호한국초과수익률_%": None,
            "비신호한국초과수익률_%": None, "한국초과수익개선_pp": None,
            "후속양수익률_%": None, "비신호후속양수익률_%": None,
            "후속양수익개선_pp": None,
        }
    data = frame.copy()
    for col in ["US", "US상대", "KR", "KR상대"]:
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=["US", "US상대", "KR", "KR상대"])
    signal = (data["US"] >= 0.5) & (data["US상대"] >= 0.3)
    non = ~signal
    if not signal.any() or not non.any():
        return {
            "표본": len(data), "미국강세신호": int(signal.sum()), "검증신호": 0,
            "신호한국수익률_%": None, "비신호한국수익률_%": None,
            "한국수익률개선_pp": None, "신호한국초과수익률_%": None,
            "비신호한국초과수익률_%": None, "한국초과수익개선_pp": None,
            "후속양수익률_%": None, "비신호후속양수익률_%": None,
            "후속양수익개선_pp": None,
        }
    s_kr = float(data.loc[signal, "KR"].mean())
    n_kr = float(data.loc[non, "KR"].mean())
    s_rel = float(data.loc[signal, "KR상대"].mean())
    n_rel = float(data.loc[non, "KR상대"].mean())
    s_hit = float((data.loc[signal, "KR"] > 0).mean())
    n_hit = float((data.loc[non, "KR"] > 0).mean())
    return {
        "표본": int(len(data)),
        "미국강세신호": int(signal.sum()),
        "검증신호": int(signal.sum()),
        "신호한국수익률_%": round(s_kr, 3),
        "비신호한국수익률_%": round(n_kr, 3),
        "한국수익률개선_pp": round(s_kr - n_kr, 3),
        "신호한국초과수익률_%": round(s_rel, 3),
        "비신호한국초과수익률_%": round(n_rel, 3),
        "한국초과수익개선_pp": round(s_rel - n_rel, 3),
        "후속양수익률_%": round(s_hit * 100.0, 1),
        "비신호후속양수익률_%": round(n_hit * 100.0, 1),
        "후속양수익개선_pp": round((s_hit - n_hit) * 100.0, 1),
    }

def _lead_pair_match_probe(us, kr):
    """Explain whether zero lead pairs come from missing history or date matching."""
    if us is None or kr is None or len(us) == 0 or len(kr) == 0:
        return {"한국개장일수": len(kr) if kr is not None else 0,
                "이전미국종가존재": 0, "4일이내매칭": 0}
    us_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(us.index, errors="coerce", utc=True)))
    us_idx = us_idx[~us_idx.isna()]
    if len(us_idx) == 0:
        return {"한국개장일수": len(kr), "이전미국종가존재": 0, "4일이내매칭": 0}
    us_ns = np.sort(us_idx.asi8)
    kr_idx = _as_ns_datetime_index(pd.DatetimeIndex(pd.to_datetime(kr.index, errors="coerce")))
    if kr_idx.tz is None:
        kr_days = _as_ns_datetime_index(kr_idx.normalize())
    else:
        kr_days = _as_ns_datetime_index(kr_idx.tz_convert(KST).tz_localize(None).normalize())
    valid = ~kr_idx.isna()
    kr_days = kr_days[valid]
    opens = _as_ns_datetime_index((kr_days + pd.Timedelta(hours=9)).tz_localize(KST).tz_convert("UTC")).asi8
    j = np.searchsorted(us_ns, opens, side="left") - 1
    has_previous = j >= 0
    safe = np.maximum(j, 0)
    age = opens - us_ns[safe]
    within = has_previous & (age >= 0) & (age <= pd.Timedelta(days=4).value)
    return {
        "한국개장일수": int(len(opens)),
        "이전미국종가존재": int(has_previous.sum()),
        "4일이내매칭": int(within.sum()),
    }


def build_us_links(kr_rows, charts, histories, asof=None, holdings_by_sector=None):
    """Validate US ETF sector strength -> next KRX-session Korean sector follow-through.

    The ETF historical price series is the primary signal. Current ETF holdings
    are used for live breadth/score and detail display, not retroactively applied
    to historical dates. Individual US ticker correlations remain diagnostics.
    """
    now = pd.Timestamp(asof or datetime.now(KST))
    if now.tzinfo is None:
        now = now.tz_localize(KST)
    asof_utc = now.tz_convert("UTC")

    all_kr_days = set()
    for bars in (charts or {}).values():
        for bar in (bars or []):
            try:
                all_kr_days.add(pd.Timestamp(bar["date"]).normalize())
            except Exception:
                continue
    latest_kr_day = max(all_kr_days) if all_kr_days else None
    latest_kr_date = str(latest_kr_day.date()) if latest_kr_day is not None else None
    session_reference_symbols = (
        {cfg.get("etf", ("", ""))[0] for cfg in US_SECTOR_CONFIG.values()}
        | {sym for sec, sym, _ in US_WATCHLIST if sec == "매크로"}
    )
    latest_us = max(
        (
            histories[symbol].index[-1]
            for symbol in session_reference_symbols
            if symbol in (histories or {})
            and histories[symbol] is not None
            and not histories[symbol].empty
        ),
        default=None,
    )
    market_state = us_market_session_status(asof_utc, latest_us)
    kr_market_returns, kr_market_breadth, kr_market_meta = _build_kr_universe_benchmark(charts)
    result = []

    # Emit every configured US sector, even when the domestic universe has no
    # mapped constituents. Missing Korean coverage must be visible, not silently
    # omitted from the 19-sector diagnostics.
    configured_sectors = set(US_SECTOR_CONFIG)
    observed_sectors = {r["섹터"] for r in (kr_rows or []) if r.get("섹터")}
    sector_order = sorted(observed_sectors) + sorted(configured_sectors - observed_sectors)
    for sector in sector_order:
        group = [r for r in (kr_rows or []) if r.get("섹터") == sector]
        kr, kr_breadth, kr_meta = _build_sector_kr_return_series(
            group, charts, latest_kr_date, include_breadth=True
        )
        us_basket, us_meta = _build_us_sector_basket_series(sector, histories, holdings_by_sector)
        paired = _pair_us_sector_to_kr(us_basket, kr, kr_breadth, kr_market_returns)
        summary = _sector_followthrough_summary(paired)
        horizon_diagnostics = {
            horizon: _summarize_sector_horizon(
                _build_sector_horizon_pairs(us_basket, kr, kr_market_returns, horizon)
            )
            for horizon in (3, 5)
        }

        sector_cfg = US_SECTOR_CONFIG.get(sector, {})
        holdings_meta = (holdings_by_sector or {}).get(sector, {})
        if holdings_by_sector is not None:
            symbols = [
                item.get("티커") for item in (holdings_meta.get("미국상장상위종목", []) or [])
                if item.get("티커")
            ]
        else:
            symbols = [symbol for symbol, _ in sector_cfg.get("leaders", [])]
        if not symbols:
            symbols = [symbol for symbol, _ in sector_cfg.get("leaders", [])]

        # Per-ticker statistics remain available for debugging, but they are
        # not the primary sector-link gate.
        detail_rows = []
        for symbol in symbols:
            us = _clean_us_daily_returns((histories or {}).get(symbol))
            paired_by_horizon = {
                horizon: lead_pairs_horizon(us, kr, horizon).tail(180)
                for horizon in (1, 3, 5)
            } if len(us) and len(kr) else {
                horizon: pd.DataFrame(columns=["US", "KR", "US시각", "한국기준일"])
                for horizon in (1, 3, 5)
            }
            paired_ticker = paired_by_horizon[1]
            stats_by_horizon = {h: _lead_corr_summary(frame) for h, frame in paired_by_horizon.items()}
            one = stats_by_horizon[1]
            sample_n = one["표본"]
            train_corr = one["학습상관"]
            hold_corr = one["검증상관"]
            full_corr = None
            if sample_n >= 8 and paired_ticker["US"].std() > 0 and paired_ticker["KR"].std() > 0:
                c = paired_ticker["US"].corr(paired_ticker["KR"])
                full_corr = round(float(c), 3) if np.isfinite(c) else None
            multi_horizon_note = " · ".join(
                f"{h}일 n={stats_by_horizon[h]['표본']}, 학습={stats_by_horizon[h]['학습상관']}, "
                f"검증={stats_by_horizon[h]['검증상관']}, 방향일치={stats_by_horizon[h]['검증방향일치율']}"
                for h in (1, 3, 5)
            )

            ticker_valid = bool(
                sample_n >= 30
                and train_corr is not None and hold_corr is not None
                and train_corr >= 0.2 and hold_corr > 0
            )
            match_probe = _lead_pair_match_probe(us, kr)
            if not group:
                ticker_reason = "국내 섹터 유니버스 미구성"
            elif not len(us):
                ticker_reason = "미국 가격 이력 없음 또는 유효 수익률 0건"
            elif not len(kr):
                ticker_reason = kr_meta.get("사유", "국내 섹터 수익률 생성 불가")
            elif sample_n < 30:
                ticker_reason = f"개별 티커 상관 참고 표본 부족({sample_n}/30)"
            elif train_corr is None:
                ticker_reason = "개별 티커 학습 상관 계산 불가"
            elif train_corr < 0.2:
                ticker_reason = f"개별 티커 학습 상관 기준 미달({train_corr:.3f}<0.200)"
            elif hold_corr is None:
                ticker_reason = "개별 티커 검증 상관 계산 불가"
            elif hold_corr <= 0:
                ticker_reason = f"개별 티커 검증 상관 0 이하({hold_corr:.3f})"
            else:
                ticker_reason = "개별 티커 참고 상관 통과"

            detail_rows.append({
                "섹터": sector, "미국티커": symbol, "표본": sample_n,
                "학습표본": one["학습표본"], "검증표본": one["검증표본"],
                "학습상관": train_corr, "검증상관": hold_corr, "전체상관": full_corr,
                "검증방향일치율": one["검증방향일치율"],
                "표본_3일": stats_by_horizon[3]["표본"],
                "학습상관_3일": stats_by_horizon[3]["학습상관"],
                "검증상관_3일": stats_by_horizon[3]["검증상관"],
                "검증방향일치율_3일": stats_by_horizon[3]["검증방향일치율"],
                "표본_5일": stats_by_horizon[5]["표본"],
                "학습상관_5일": stats_by_horizon[5]["학습상관"],
                "검증상관_5일": stats_by_horizon[5]["검증상관"],
                "검증방향일치율_5일": stats_by_horizon[5]["검증방향일치율"],
                "다중기간진단": multi_horizon_note,
                "검증실패사유": ticker_reason,
                "개별티커참고검증": ticker_valid,
                "연계확인": ticker_valid,
                "검증기준": "보조 진단: 표본>=30, 학습상관>=0.20, 검증상관>0",
                "미국이력수": int(len(us)),
                "국내섹터사용종목수": kr_meta.get("사용종목수", 0),
                "국내섹터구성종목수": kr_meta.get("구성종목수", 0),
                "국내섹터이력표본수": kr_meta.get("일별표본수", 0),
                "국내섹터생성사유": kr_meta.get("사유"),
                "매칭후보진단": match_probe,
                "다중기간진단": "섹터 바스켓의 1일 후속 반응을 주 검증으로 사용; 개별 티커 상관은 참고",
                "미국종가시각": str(us.index[-1].tz_convert(KST)) if len(us) else None,
                "신규세션확인": False,
                "점수반영가능": False,
                "미반영미국수익률_%": None,
                "최근미국수익률_%": round(float(us.iloc[-1]), 3) if len(us) else None,
            })

        # Latest US basket close that has not yet been reflected in the latest
        # completed Korean sector close is the pre-market signal for the next KRX session.
        latest_stamp = us_basket.index[-1] if not us_basket.empty else None
        last_kr_close = None
        if not kr.empty:
            last_kr_day = pd.Timestamp(kr.index[-1]).normalize()
            last_kr_close = (
                last_kr_day + pd.Timedelta(hours=15, minutes=30)
            ).tz_localize(KST).tz_convert("UTC")

        kr_lag_sessions = None
        if latest_kr_date is not None and not kr.empty:
            try:
                global_day = pd.Timestamp(latest_kr_date).normalize()
                sector_day = pd.Timestamp(kr.index[-1]).normalize()
                if sector_day <= global_day:
                    kr_lag_sessions = sum(
                        1 for observed_day in all_kr_days
                        if sector_day < observed_day <= global_day
                    )
                else:
                    kr_lag_sessions = 0
            except Exception:
                kr_lag_sessions = None
        kr_data_fresh = bool(kr_lag_sessions is not None and kr_lag_sessions <= 1)

        reference_fresh = bool(
            latest_stamp is not None
            and pd.Timedelta(0) <= asof_utc - latest_stamp <= pd.Timedelta(days=4)
        )
        post_kr_close = bool(
            reference_fresh and last_kr_close is not None and latest_stamp > last_kr_close
        )
        historical_valid = bool(summary.get("연계검증") and kr_meta.get("커버리지통과", False))

        latest_us_row = us_basket.iloc[-1] if not us_basket.empty else None
        current_us_return = float(latest_us_row["US"]) if latest_us_row is not None else None
        current_us_relative = float(latest_us_row["US상대"]) if latest_us_row is not None else None
        current_holdings_metrics = _current_etf_holdings_metrics((holdings_by_sector or {}).get(sector, {}), histories)
        current_us_breadth = current_holdings_metrics.get("가중상승비율_1일_%")
        if holdings_by_sector is None and latest_us_row is not None and pd.notna(latest_us_row.get("US상승비율")):
            current_us_breadth = float(latest_us_row["US상승비율"])
        holdings_snapshot_valid = bool(
            (holdings_by_sector is None)
            or ((holdings_by_sector or {}).get(sector, {}).get("상태") == "OK"
                and (holdings_by_sector or {}).get(sector, {}).get("점수사용가능"))
        )
        current_us_strong = bool(
            holdings_snapshot_valid
            and current_us_return is not None and current_us_relative is not None and current_us_breadth is not None
            and current_us_return >= 0.5 and current_us_relative >= 0.3 and current_us_breadth >= 60.0
        )
        fresh_validated = bool(historical_valid and post_kr_close and kr_data_fresh and current_us_strong)

        latest_pair = paired.iloc[-1] if not paired.empty else None
        if latest_pair is not None:
            paired_us_strong = bool(
                latest_pair["US"] >= 0.5
                and latest_pair["US상대"] >= 0.3
            )
            paired_kr_strong = bool(
                latest_pair["KR"] > 0.0
                and latest_pair["KR상승비율"] >= 50.0
                and latest_pair["KR상대"] >= 0.2
            )
            if paired_us_strong and paired_kr_strong:
                latest_followthrough = "미국 섹터 강세 → 다음 한국 거래일 후속 강세 확인"
            elif paired_us_strong:
                latest_followthrough = "미국 섹터 강세 → 다음 한국 거래일 후속 강세 미확인"
            elif paired_kr_strong:
                latest_followthrough = "미국 강세 신호 없이 한국 섹터 독자 강세"
            else:
                latest_followthrough = "최근 매칭일 양 시장 동시 강세 미확인"
            latest_pair_kr_date = latest_pair["한국기준일"]
            latest_pair_us_return = round(float(latest_pair["US"]), 3)
            latest_pair_kr_return = round(float(latest_pair["KR"]), 3)
            latest_pair_kr_relative = round(float(latest_pair["KR상대"]), 3)
        else:
            latest_followthrough = "매칭된 한국 후속 거래일 없음"
            latest_pair_kr_date = None
            latest_pair_us_return = None
            latest_pair_kr_return = None
            latest_pair_kr_relative = None

        if not group:
            validation_reason = "국내 섹터 유니버스 미구성"
        elif not len(us_basket):
            validation_reason = us_meta.get("사유", "미국 대표기업 바스켓 데이터 없음")
        elif not len(kr):
            validation_reason = kr_meta.get("사유", "국내 섹터 수익률 생성 불가")
        elif not len(kr_market_returns):
            validation_reason = kr_market_meta.get("사유", "국내 추적 유니버스 기준선 생성 불가")
        elif not kr_meta.get("커버리지통과", False):
            validation_reason = kr_meta.get("사유", "국내 섹터 구성종목 커버리지 부족")
        else:
            validation_reason = summary.get("검증실패사유", "시차 검증 미확인")

        if not group:
            state = "국내 섹터 유니버스 미구성 · 미국 선행 데이터 참고만"
        elif historical_valid and fresh_validated:
            state = "미국 섹터 바스켓 선행성 검증 통과 · 신규 미국 종가 (다음 한국 거래일 점수 반영)"
        elif historical_valid and post_kr_close and not kr_data_fresh:
            state = "한국 섹터 가격 데이터 지연 · 신규 미국 종가 점수 반영 보류"
        elif historical_valid and post_kr_close and kr_data_fresh and not current_us_strong:
            state = "과거 선행성 검증 통과 · 최신 미국 ETF/구성종목 강세 신호 없음 (점수 미반영)"
        elif historical_valid:
            state = "미국 섹터 바스켓 선행성 검증 통과 · 신규 미반영 종가 없음 (참고)"
        elif len(us_basket) and len(kr) and not len(kr_market_returns):
            state = "국내 추적 유니버스 기준선 미확인 · 시차 검증 보류"
        elif len(us_basket) and len(kr):
            state = "미국·한국 섹터 후속 관계 미검증 (점수 제외)"
        elif len(us_basket):
            state = "미국 데이터 확보 · 국내 섹터 이력 확인 필요"
        else:
            state = "미국 섹터 바스켓 데이터 미확인"

        result.append({
            "섹터": sector,
            "미국가감점": 0.0,
            "미국연계상태": state,
            "미국시장상태": market_state["상태"],
            "미국시장설명": market_state["설명"],
            "최신미국확정종가": market_state["최신미국확정종가"],
            "미국연계검증": historical_valid,
            "미국신규세션점수반영": fresh_validated,
            "미국선행검증사유": validation_reason,
            "미국바스켓표본": summary.get("표본", 0),
            "미국바스켓학습표본": summary.get("학습표본", 0),
            "미국바스켓검증표본": summary.get("검증표본", 0),
            "미국강세신호표본": summary.get("미국강세신호표본", 0),
            "미국학습강세신호표본": summary.get("학습강세신호표본", 0),
            "미국검증강세신호표본": summary.get("검증강세신호표본", 0),
            "미국학습후속강세율_%": summary.get("학습후속강세율_%"),
            "미국학습기본강세율_%": summary.get("학습기본강세율_%"),
            "미국학습비신호후속강세율_%": summary.get("학습비신호후속강세율_%"),
            "미국학습강세개선_pp": summary.get("학습강세개선_pp"),
            "미국학습전체기준개선_pp": summary.get("학습전체기준개선_pp"),
            "미국학습신호일평균한국수익률_%": summary.get("학습신호일평균한국수익률_%"),
            "미국학습비신호일평균한국수익률_%": summary.get("학습비신호일평균한국수익률_%"),
            "미국학습평균한국수익률개선_pp": summary.get("학습평균한국수익률개선_pp"),
            "미국학습평균한국초과수익개선_pp": summary.get("학습평균한국초과수익개선_pp"),
            "미국검증후속강세율_%": summary.get("검증후속강세율_%"),
            "미국검증기본강세율_%": summary.get("검증기본강세율_%"),
            "미국검증비신호후속강세율_%": summary.get("검증비신호후속강세율_%"),
            "미국검증강세개선_pp": summary.get("검증강세개선_pp"),
            "미국검증전체기준개선_pp": summary.get("검증전체기준개선_pp"),
            "미국검증신호일평균한국수익률_%": summary.get("검증신호일평균한국수익률_%"),
            "미국검증비신호일평균한국수익률_%": summary.get("검증비신호일평균한국수익률_%"),
            "미국검증평균한국수익률개선_pp": summary.get("검증평균한국수익률개선_pp"),
            "미국검증신호일평균한국초과수익률_%": summary.get("검증신호일평균한국초과수익률_%"),
            "미국검증비신호일평균한국초과수익률_%": summary.get("검증비신호일평균한국초과수익률_%"),
            "미국검증평균한국초과수익개선_pp": summary.get("검증평균한국초과수익개선_pp"),
            "미국연계관찰등급": summary.get("연계관찰등급"),
            "미국바스켓전체상관": summary.get("전체상관"),
            "미국바스켓학습상관": summary.get("학습상관"),
            "미국바스켓검증상관": summary.get("검증상관"),
            "미국바스켓최근수익률_%": round(current_us_return, 3) if current_us_return is not None else None,
            "미국바스켓상대강도_%p": round(current_us_relative, 3) if current_us_relative is not None else None,
            "미국바스켓상승비율_%": round(current_us_breadth, 1) if current_us_breadth is not None else None,
            "미국현재강세신호": current_us_strong,
            "미국종가시각": str(latest_stamp.tz_convert(KST)) if latest_stamp is not None else None,
            "미국바스켓이력수": us_meta.get("일별표본수", 0),
            "미국바스켓사용티커수": us_meta.get("사용티커수", 0),
            "미국바스켓필요티커수": us_meta.get("필요티커수", 0),
            "국내섹터구성종목수": kr_meta.get("구성종목수", 0),
            "국내섹터사용종목수": kr_meta.get("사용종목수", 0),
            "국내섹터필요종목수": kr_meta.get("필요종목수", 0),
            "국내섹터이력표본수": kr_meta.get("일별표본수", 0),
            "국내섹터최신일": kr_meta.get("최신일"),
            "국내섹터최신성지연거래일": kr_lag_sessions,
            "국내섹터최신성확인": kr_data_fresh,
            "국내섹터생성사유": kr_meta.get("사유"),
            "최근한국후속반응": latest_followthrough,
            "최근한국후속기준일": latest_pair_kr_date,
            "최근매칭미국수익률_%": latest_pair_us_return,
            "최근매칭한국수익률_%": latest_pair_kr_return,
            "최근매칭한국유니버스대비_%p": latest_pair_kr_relative,
            "국내유니버스벤치마크사용종목수": kr_market_meta.get("사용종목수", 0),
            "국내유니버스벤치마크표본": kr_market_meta.get("일별표본수", 0),
            "국내유니버스벤치마크최신일": kr_market_meta.get("최신일"),
            "국내유니버스벤치마크생성사유": kr_market_meta.get("사유"),
            "미국대표기업": ", ".join(symbols),
            "미국프록시등급": sector_cfg.get("quality", "미분류"),
            "미국프록시설명": sector_cfg.get("note", ""),
            "미국연계관찰등급": "국내 섹터 유니버스 미구성" if not group else summary.get("연계관찰등급", "데이터 부족"),
            "미국연계점수25": None,
            "미국선행점수": None,
            "미국3일후속진단": horizon_diagnostics[3],
            "미국5일후속진단": horizon_diagnostics[5],
            "연계상세": detail_rows,
            "섹터선행검증상세": summary,
            "국내섹터진단": kr_meta,
            "미국바스켓진단": us_meta,
        })
    return result


def classify_event(title):
    t=title.lower()
    p=[x for x in POS if x in t]; n=[x for x in NEG if x in t]
    u=[x for x in UNCERTAIN if x in t]
    if (p and n) or u: return '방향 보류',0, p+n+u
    if n: return '부정 후보',-1,n
    if p: return '긍정 후보',1,p
    return '방향 미확인',0,[]


def build_event_signals(us_rows, policy_rows, asof=None):
    from email.utils import parsedate_to_datetime
    from collections import defaultdict
    now=pd.Timestamp(asof or datetime.now(KST)).tz_convert('UTC')
    events=[]; seen=set()
    for kind,rows in [('미국',us_rows),('정책',policy_rows)]:
        for r in rows:
            title=str(r.get('헤드라인') or r.get('제목') or '')
            try:
                pub=pd.Timestamp(parsedate_to_datetime(r.get('발행시각','')))
                if pub.tzinfo is None: continue
                age=(now-pub).total_seconds()/3600
                if not 0<=age<=(48 if kind=='미국' else 72): continue
            except Exception: continue
            normalized=re.sub(r'[^\w]+',' ',title.lower().rsplit(' - ',1)[0]).strip()
            if not normalized or normalized in seen: continue
            seen.add(normalized)
            clean=title.rsplit(' - ',1)[0].lower()
            sectors=[s for s,terms in SECTOR_TERMS.items() if any(k in clean for k in terms)]
            direction,sign,hits=classify_event(clean)
            # Multiple possible sectors or uncertain statements never receive an automatic directional score.
            value=sign*(2 if age<=24 else 1) if len(sectors)==1 else 0
            events.append({'구분':kind,'제목':r.get('한글제목') or title,'원문':title,'관련섹터':', '.join(sectors) or '미분류','방향':direction,'가감점':value,'경과시간':round(age,1),'근거키워드':', '.join(hits),'발행시각':str(pub.tz_convert(KST)),'링크':r.get('링크',''),'검증':'헤드라인 추정 / 원문·공식 발표 미확인'})
    # Max one strongest item per direction per sector; do not count syndicated stories repeatedly.
    grouped=defaultdict(list)
    for e in events:
        if e['가감점']: grouped[e['관련섹터']].append(e['가감점'])
    scores={s:max([0]+v)+min([0]+v) for s,v in grouped.items()}
    return sorted(events,key=lambda e:e['경과시간']),scores


def apply_integrated_ranking(rows, links, event_scores, market_risk=False, market_known=True):
    """Apply a small news adjustment to the single 100-point score; US is already a score component."""
    link_map = {row['섹터']: row for row in links}
    technical_candidates = ('🔥 발사 대기(선취매 명당)', '📈 밴드 워킹(추세 지속)')

    def finite(value):
        try:
            return value is not None and pd.notna(value) and np.isfinite(float(value))
        except (TypeError, ValueError):
            return False

    for row in rows:
        sector = row['섹터']
        base = row.get('타깃종합점수')
        news = event_scores.get(sector, 0)
        if finite(row.get('5일등락_%')) and float(row['5일등락_%']) > 12:
            news = min(0, news)
        if not finite(base):
            final_score = None
        else:
            final_score = round(float(np.clip(float(base) + float(news), 0.0, 100.0)), 1)

        stock_flow_valid = bool(row.get('수급비교가능') is True and finite(row.get('종목수급점수')))
        net_flow = row.get('수급합산강도_%')
        flow_positive = bool(stock_flow_valid and finite(net_flow) and float(net_flow) > 0)
        supply_score = row.get('수급평가점수')
        risk_too_wide = bool(row.get('손절폭경고'))
        reward_too_low = row.get('리스크상태') == '보상 여력 부족'

        row.update({
            '미국가감점': link_map.get(sector, {}).get('미국가감점', 0.0),
            '미국가감점별도반영': False,
            '뉴스정책가감점': news,
            '통합점수': final_score,
            '패턴점수': final_score,
            '위험주의': '시장 위험/신규 진입 보류 후보' if market_risk else '별도 위험 경보 없음',
        })

        current_status = row.get('상태분류', '')
        if current_status == '👀 관심 관찰(에너지 축적)' and row.get('가격패턴충족') is True and final_score is not None and final_score >= 68:
            if stock_flow_valid:
                current_status = '📈 밴드 워킹(추세 지속)' if row.get('밴드워킹') else '🔥 발사 대기(선취매 명당)'
            else:
                current_status = '⚠️ 수급 확인 대기'
            row['상태분류'] = current_status

        if current_status in technical_candidates:
            if risk_too_wide:
                row['최종우선순위'] = '⚠️ 손절폭 과다·진입 보류'
            elif reward_too_low:
                row['최종우선순위'] = '⚠️ 보상 여력 부족·진입 보류'
            elif not stock_flow_valid:
                row['최종우선순위'] = '⚠️ 수급 확인 대기'
            elif not flow_positive:
                row['최종우선순위'] = '⚠️ 수급 우위 미확인'
            else:
                row['최종우선순위'] = current_status
        else:
            row['최종우선순위'] = current_status

        if (
            current_status == '🔥 발사 대기(선취매 명당)'
            and row.get('최종우선순위') == current_status
            and row.get('거래량확인') is True
            and final_score is not None and final_score >= 70
            and flow_positive and finite(supply_score) and float(supply_score) >= 50
            and finite(row.get('섹터순환점수')) and float(row['섹터순환점수']) >= 55
            and news >= 0 and not market_risk and market_known
        ):
            row['최종우선순위'] = '👑 최우선 타깃'

        if market_risk and row.get('최종우선순위') in technical_candidates + ('👑 최우선 타깃',):
            row['최종우선순위'] = '⚠️ 시장 위험 확인 대기'
        row['_rank'] = PRIORITY_RANK.get(row.get('최종우선순위'), 6 if market_risk else 9)
    return rows


def backtest_history(item, df, cost_pct=.3, min_score=65, max_gap=5, horizons=(1,3,5,10)):
    """Price/volume-only event study using the 75-point technical score normalized to 100; no retrospective supply/news."""
    df=df.sort_index(); df=df[~df.index.duplicated(keep='last')]
    out=[]; skipped=0; opportunities=0; last_signal=-100
    for i in range(143,len(df)-max(horizons)):
        # fixed warmup window consistent with scanner; only data through signal close.
        r,_=score_kr_history(item,df.iloc[max(0,i-179):i+1],missing_investor(),'historical')
        if r.get('패턴점수') is None: continue
        if not (r.get('가격패턴충족') and r.get('기술환산점수', 0)>=min_score): continue
        if i-last_signal<max(horizons): continue  # nonoverlap per ticker
        opportunities+=1; last_signal=i
        prev=float(df['종가'].iloc[i]); entry=float(df['시가'].iloc[i+1]); gap=(entry/prev-1)*100
        entry_row=df.iloc[i+1]
        if not np.isfinite(entry) or entry<=0 or gap>max_gap or entry_row['거래량']<=0 or (gap>=29 and entry_row['고가']==entry):
            skipped+=1; continue
        row={'종목코드':item[1],'종목명':item[3],'신호일':str(df.index[i].date()),'진입일':str(df.index[i+1].date()),'기술점수_100':r.get('기술환산점수'),'진입가':entry,'갭_%':round(gap,2),'상단이격_%':r.get('상단이격_%'),'거래량배수':r.get('확인거래량배수')}
        for h in horizons:
            end=df.iloc[i+h]; end_price=float(end['종가']);
            if not np.isfinite(end_price) or end_price<=0 or end['거래량']<=0:
                row[f'{h}일순수익_%']=None; continue
            row[f'{h}일순수익_%']=round((end_price/entry-1)*100-cost_pct,4)
        out.append(row)
    return out,{'신호':opportunities,'진입제외':skipped,'거래':len(out),'일봉수':len(df)}


def summarize_backtest(rows,horizons=(1,3,5,10)):
    df=pd.DataFrame(rows); out=[]
    for h in horizons:
        s=pd.to_numeric(df.get(f'{h}일순수익_%',pd.Series(dtype=float)),errors='coerce').dropna()
        out.append({'보유일':h,'표본':len(s),'평균순수익_%':round(float(s.mean()),3) if len(s) else None,'중앙값_%':round(float(s.median()),3) if len(s) else None,'승률_%':round(float((s>0).mean()*100),2) if len(s) else None,'최악거래_%':round(float(s.min()),3) if len(s) else None})
    return out


def run_backtest(items,cost_pct=.3,min_score=65,max_gap=5):
    rows=[]; report=[]
    for item in items[:10]:
        df=completed_daily_bars(fetch_naver_ohlcv(item[1],count=520))
        if df is None or len(df)<155:
            report.append({'종목코드':item[1],'상태':'데이터 부족'}); continue
        trades,stats=backtest_history(item,df,cost_pct,min_score,max_gap)
        rows.extend(trades); report.append({'종목코드':item[1],'상태':'완료',**stats})
    return {'trades':rows,'summary':summarize_backtest(rows),'coverage':report}



# V7.2: independent supply score, separate from the existing trading-entry score.
def _flow_points(value, maximum):
    if value is None or not pd.notna(value) or not np.isfinite(value): return None
    return maximum if value>=5 else round(maximum*.8,2) if value>=2 else round(maximum*.6,2) if value>0 else 0


def _rank_supply(rows, field, target):
    values=[r[field] for r in rows if r.get(field) is not None and pd.notna(r[field])]
    for r in rows:
        x=r.get(field)
        r[target]=1+sum(y>x for y in values) if x is not None and pd.notna(x) else None


def build_supply_rankings(kr_rows, charts, rotation, meta, links):
    """Build stock/sector supply scores; US points require validated fresh post-KR closes."""
    latest = meta.get('기준일')
    cohort = set(meta.get('비교종목코드', []))
    sectors = {r['섹터']: r for r in rotation}
    usmap = {r['섹터']: r for r in links}
    stocks = []

    for row in kr_rows:
        code = str(row['종목코드'])
        bars = charts.get(code, [])
        foreign, institution = row.get('외인3일'), row.get('기관3일')
        positive_days = row.get('순매수일수')
        aligned = bool(latest and row.get('기준일') == latest and code in cohort and len(bars) >= 3)
        dates = row.get('수급일자목록')
        if not isinstance(dates, (list, tuple)) or len(dates) != 3:
            dates = [str(bar['date']) for bar in bars[-3:]] if row.get('수급기준일') == latest else []
        price_dates = [str(bar['date']) for bar in bars]
        date_to_volume = {str(bar['date']): float(bar['volume']) for bar in bars}
        positions = [price_dates.index(str(day)) if str(day) in price_dates else None for day in dates]
        contiguous = (
            len(positions) == 3 and all(pos is not None for pos in positions)
            and positions[1] == positions[0] + 1 and positions[2] == positions[1] + 1
        )
        lag = (len(price_dates) - 1 - positions[-1]) if contiguous else 999
        denominator = sum(date_to_volume.get(str(day), 0.0) for day in dates) if contiguous else 0.0
        valid = bool(
            aligned and contiguous and lag <= 1 and np.isfinite(denominator) and denominator > 0
            and pd.notna(foreign) and pd.notna(institution)
            and np.isfinite(foreign) and np.isfinite(institution)
            and row.get('수급기준일') == str(dates[-1])
            and pd.notna(positive_days) and 0 <= int(positive_days) <= 3
        )
        foreign_strength = float(foreign) / denominator * 100 if valid else None
        institution_strength = float(institution) / denominator * 100 if valid else None
        foreign_points = _flow_points(foreign_strength, 15)
        institution_points = _flow_points(institution_strength, 15)
        persistence_points = (
            (0 if foreign_strength + institution_strength <= 0 else
             10 if int(positive_days) == 3 else 7 if int(positive_days) == 2 else
             3 if int(positive_days) == 1 else 0)
            if valid else None
        )
        stock_flow_score = (
            foreign_points + institution_points + persistence_points
            if all(value is not None for value in (foreign_points, institution_points, persistence_points))
            else None
        )

        stock = {key: row.get(key) for key in (
            '섹터', '종목코드', '종목명', '수급상태', '수급기준일', '수급일자목록',
            '수급지연거래일', '수급출처', '외인1일', '기관1일', '외인3일', '기관3일',
            '외인5일', '기관5일', '외인순매수일수', '기관순매수일수', '수급응답최신일',
            '수급응답행수', '수급완전행수', '수급조회경로', '수급오류요약',
            '수급가격일자샘플', '수급응답일자샘플', '거래량배수', '당일거래량배수',
            '거래대금_억', '데이터상태'
        )}
        stock['가격기준일'] = row.get('기준일')
        if not aligned:
            for key in ('당일거래량배수', '거래량배수', '거래대금_억'):
                stock[key] = None
        stock.update({
            '외인강도_%': round(foreign_strength, 4) if foreign_strength is not None else None,
            '기관강도_%': round(institution_strength, 4) if institution_strength is not None else None,
            '외인점수': foreign_points,
            '기관점수': institution_points,
            '수급지속점수': persistence_points,
            '종목수급점수': stock_flow_score,
            '수급합산강도_%': round(foreign_strength + institution_strength, 4) if valid else None,
            '기준일': latest,
            '수급비교가능': valid,
            '수급지연거래일': lag if valid else None,
            '수급상태상세': (
                '외인·기관 동반매수' if valid and foreign_strength > 0 and institution_strength > 0 else
                '외국인 매수 우위' if valid and foreign_strength > 0 and institution_strength <= 0 else
                '기관 매수 우위' if valid and institution_strength > 0 and foreign_strength <= 0 else
                '외인·기관 동반매도' if valid and foreign_strength < 0 and institution_strength < 0 else
                '수급 혼조/중립' if valid else '수급 미확인'
            ),
        })
        stocks.append(stock)

    sector_rows = []
    for sector in sorted({row['섹터'] for row in stocks}):
        members = [row for row in stocks if row['섹터'] == sector]
        known = [row for row in members if row['수급비교가능']]
        rotation_row = sectors.get(sector, {})
        link = usmap.get(sector, {})
        local_complete = (
            len(known) >= max(2, math.ceil(len(members) * 0.6))
            and rotation_row.get('가격순환점수') is not None
            and pd.notna(rotation_row.get('가격순환점수'))
        )
        sector_foreign = float(np.mean([row['외인강도_%'] for row in known])) if local_complete else None
        sector_institution = float(np.mean([row['기관강도_%'] for row in known])) if local_complete else None
        breadth = (
            100.0 * sum(row['수급합산강도_%'] > 0 for row in known) / len(known)
            if local_complete and known else None
        )
        turnover_multiplier = rotation_row.get('점유율변화배수')
        sector_foreign_points = _flow_points(sector_foreign, 10)
        sector_institution_points = _flow_points(sector_institution, 10)
        turnover_points = (
            10 if turnover_multiplier >= 1.5 else 8 if turnover_multiplier >= 1.25
            else 5 if turnover_multiplier >= 1.1 else 2 if turnover_multiplier > 1 else 0
        ) if local_complete and pd.notna(turnover_multiplier) else None
        breadth_points = (
            5 if breadth >= 80 else 3 if breadth >= 60 else 1 if breadth >= 50 else 0
        ) if breadth is not None else None
        local_score = (
            sector_foreign_points + sector_institution_points + turnover_points + breadth_points
            if all(value is not None for value in (sector_foreign_points, sector_institution_points, turnover_points, breadth_points))
            else None
        )

        historical_valid = bool(link.get("미국연계검증", False))
        fresh_valid = bool(link.get("미국신규세션점수반영", False))
        leader_score = link.get("미국선행점수")
        us_score = (
            round(float(leader_score) * 0.25, 1)
            if historical_valid and fresh_valid and leader_score is not None and pd.notna(leader_score)
            else None
        )
        reference_return = link.get("미국바스켓최근수익률_%")
        us_score_return = reference_return if fresh_valid else None
        reference_symbols = [symbol for symbol, _ in US_SECTOR_CONFIG.get(sector, {}).get("leaders", [])]
        score_symbols = reference_symbols if us_score is not None else []
        us_state = link.get("미국연계상태", "미국 데이터 미확인")
        sector_total = local_score + us_score if local_score is not None and us_score is not None else None
        sector_rows.append({
            '섹터': sector,
            '국내섹터수급점수': local_score,
            '섹터외인점수': sector_foreign_points,
            '섹터기관점수': sector_institution_points,
            '섹터거래대금점수': turnover_points,
            '섹터매수확산점수': breadth_points,
            '섹터외인강도_%': round(sector_foreign, 3) if sector_foreign is not None else None,
            '섹터기관강도_%': round(sector_institution, 3) if sector_institution is not None else None,
            '합산순매수종목비율_%': round(breadth, 1) if breadth is not None else None,
            '거래대금점유율변화배수': turnover_multiplier,
            '순환점수': rotation_row.get('순환점수'),
            '가격순환점수': rotation_row.get('가격순환점수'),
            '순환단계': rotation_row.get('순환단계'),
            '순환매순위': rotation_row.get('순위'),
            '수급확인': f'{len(known)}/{len(members)}',
            '미국연계점수': us_score,
            '미국등락률_%': round(reference_return, 3) if reference_return is not None else None,
            '미국점수반영등락률_%': round(us_score_return, 3) if us_score_return is not None else None,
            '미국연계상태': us_state,
            '미국시장상태': link.get('미국시장상태'),
            '미국시장설명': link.get('미국시장설명'),
            '미국연계검증': historical_valid,
            '미국신규세션점수반영': fresh_valid,
            '미국티커': ', '.join(score_symbols or reference_symbols),
            '미국기준시각': link.get('미국종가시각'),
            '미국선행점수': leader_score,
            '미국바스켓최근수익률_%': link.get('미국바스켓최근수익률_%'),
            '미국바스켓상대강도_%p': link.get('미국바스켓상대강도_%p'),
            '미국바스켓상승비율_%': link.get('미국바스켓상승비율_%'),
            '미국바스켓표본': link.get('미국바스켓표본'),
            '미국강세신호표본': link.get('미국강세신호표본'),
            '미국검증강세신호표본': link.get('미국검증강세신호표본'),
            '미국검증후속강세율_%': link.get('미국검증후속강세율_%'),
            '미국검증기본강세율_%': link.get('미국검증기본강세율_%'),
            '미국검증강세개선_pp': link.get('미국검증강세개선_pp'),
            '최근한국후속반응': link.get('최근한국후속반응'),
            '최근매칭한국유니버스대비_%p': link.get('최근매칭한국유니버스대비_%p'),
            '국내유니버스벤치마크사용종목수': link.get('국내유니버스벤치마크사용종목수'),
            '미국선행검증사유': link.get('미국선행검증사유'),
            '섹터연계점수': sector_total,
            '섹터연계점수구분': (
                '시차 기준 충족' if sector_total is not None and fresh_valid
                else '잠정' if sector_total is not None else '미산정'
            ),
        })

    _rank_supply(sector_rows, '섹터연계점수', '섹터연계순위')
    _rank_supply(sector_rows, '국내섹터수급점수', '국내섹터수급순위')
    sector_map = {row['섹터']: row for row in sector_rows}

    for row in stocks:
        sector_row = sector_map[row['섹터']]
        stock_score = row['종목수급점수']
        domestic_score = sector_row['국내섹터수급점수']
        us_score = sector_row['미국연계점수']
        row.update({key: sector_row.get(key) for key in (
            '국내섹터수급점수', '미국연계점수', '미국연계상태', '미국등락률_%', '섹터순환점수출처', '섹터가격순환점수',
            '미국점수반영등락률_%', '미국티커', '미국기준시각', '미국시장상태', '미국시장설명', '미국연계검증',
            '미국신규세션점수반영', '미국선행점수', '미국바스켓최근수익률_%', '미국바스켓상대강도_%p',
            '미국바스켓상승비율_%', '미국바스켓표본', '미국강세신호표본', '미국검증강세신호표본',
            '미국검증후속강세율_%', '미국검증기본강세율_%', '미국검증강세개선_pp', '국내섹터최신성지연거래일',
            '국내섹터최신성확인', '최근한국후속반응', '미국선행검증사유', '순환매순위', '순환단계', '섹터연계순위'
        )})
        row['국내수급점수'] = stock_score + domestic_score if stock_score is not None and domestic_score is not None else None
        row['수급연계점수'] = stock_score + domestic_score + us_score if all(
            value is not None for value in (stock_score, domestic_score, us_score)
        ) else None
        available = [(stock_score, 40, '종목 수급'), (domestic_score, 35, '국내 섹터'), (us_score, 25, '검증된 신규 미국 세션')]
        available = [item for item in available if item[0] is not None and pd.notna(item[0])]
        if stock_score is not None and available:
            points = sum(item[0] for item in available)
            maximum = sum(item[1] for item in available)
            row['수급평가점수'] = round(points / maximum * 100.0, 2)
            row['수급평가범위'] = ' + '.join(item[2] for item in available)
            row['수급평가커버리지'] = f'{maximum}/100'
        else:
            row['수급평가점수'] = None
            row['수급평가범위'] = '종목 수급 미확인'
            row['수급평가커버리지'] = '0/100'
        row['수급연계구분'] = (
            '시차 기준 충족' if sector_row['미국신규세션점수반영'] else '잠정'
        ) if row['수급연계점수'] is not None else '미산정'

    for rows_to_rank, field, rank in (
        (stocks, '수급연계점수', '수급연계순위'),
        (sector_rows, '섹터연계점수', '섹터연계순위'),
    ):
        group_key = '수급연계구분' if rows_to_rank is stocks else '섹터연계점수구분'
        for group in ('시차 기준 충족', '잠정', '미산정'):
            _rank_supply([row for row in rows_to_rank if row[group_key] == group], field, rank)

    for row in stocks:
        row['섹터연계순위'] = sector_map[row['섹터']]['섹터연계순위']
    for field, rank in (
        ('외인강도_%', '외인순위'), ('기관강도_%', '기관순위'),
        ('당일거래량배수', '거래량순위'), ('국내수급점수', '국내수급순위')
    ):
        if field == '당일거래량배수':
            _rank_supply([row for row in stocks if row['종목코드'] in cohort], field, rank)
        else:
            _rank_supply(stocks, field, rank)
    return stocks, sector_rows


def attach_supply_to_targets(kr_rows, supply_stocks):
    """V8.2 score: technical 75 + stock supply 15 + sector/US 10, normalized to verified coverage."""
    supply_map = {str(row['종목코드']): row for row in supply_stocks}
    copy_fields = (
        '수급연계점수', '수급연계순위', '수급연계구분', '국내수급점수', '수급평가점수',
        '수급평가범위', '수급평가커버리지', '종목수급점수', '외인점수', '기관점수',
        '수급지속점수', '외인강도_%', '기관강도_%', '수급합산강도_%', '수급비교가능',
        '외인1일', '기관1일', '외인3일', '기관3일', '외인5일', '기관5일',
        '외인순매수일수', '기관순매수일수', '수급기준일', '수급일자목록', '수급지연거래일', '수급출처',
        '수급상태상세', '수급상태', '수급응답최신일', '수급응답행수', '수급완전행수',
        '수급조회경로', '수급오류요약', '수급가격일자샘플', '수급응답일자샘플',
        '국내섹터수급점수', '미국연계점수', '미국연계상태', '미국등락률_%',
        '미국점수반영등락률_%', '미국티커', '미국기준시각', '미국연계검증',
        '미국신규세션점수반영', '미국선행점수', '미국바스켓최근수익률_%',
        '미국바스켓상대강도_%p', '미국바스켓상승비율_%', '미국바스켓표본',
        '미국강세신호표본', '미국검증강세신호표본', '미국검증후속강세율_%',
        '미국검증기본강세율_%', '미국검증강세개선_pp', '국내섹터최신성지연거래일',
        '국내섹터최신성확인', '최근한국후속반응', '최근매칭한국유니버스대비_%p',
        '국내유니버스벤치마크사용종목수', '미국선행검증사유'
    )

    def finite(value):
        try:
            return value is not None and pd.notna(value) and np.isfinite(float(value))
        except (TypeError, ValueError):
            return False

    for row in kr_rows:
        supply = supply_map.get(str(row['종목코드']), {})
        for key in copy_fields:
            row[key] = supply.get(key, row.get(key))

        technical = row.get('기술점수75')
        if not finite(technical):
            row.update({
                '수급점수15': None, '섹터점수10': None, '섹터점수확인배점': 0, '과열감점': row.get('과열감점', 0),
                '점수커버리지_점': 0, '점수커버리지_%': 0.0,
                '점수기준범위': '산정 불가', '점수확인범위': '기술 데이터 미확인',
                '타깃수급반영범위': '기술 데이터 미확인', '타깃종합점수': None, '패턴점수': None,
            })
            continue

        penalty = int(row.get('과열감점') or 0)
        stock_flow_valid = bool(supply.get('수급비교가능') is True and finite(supply.get('종목수급점수')))
        stock_flow_40 = supply.get('종목수급점수') if stock_flow_valid else None
        stock_score_15 = round(float(stock_flow_40) / 40.0 * 15.0, 1) if stock_flow_valid else None

        domestic_sector_35 = supply.get('국내섹터수급점수')
        rotation_100 = row.get('섹터순환점수')
        if finite(domestic_sector_35):
            sector_domestic_score = float(domestic_sector_35) / 35.0 * 6.0
            sector_source = '국내 섹터 수급'
        elif finite(rotation_100):
            sector_domestic_score = float(rotation_100) / 100.0 * 6.0
            sector_source = '가격 순환 지표 대체'
        else:
            sector_domestic_score = None
            sector_source = '국내 섹터 미확인'

        us_25 = supply.get('미국연계점수')
        us_fresh_valid = bool(supply.get('미국신규세션점수반영') is True and finite(us_25))
        sector_us_score = float(us_25) / 25.0 * 4.0 if us_fresh_valid else None

        sector_parts = [value for value in (sector_domestic_score, sector_us_score) if value is not None]
        sector_score_10 = round(sum(sector_parts), 1) if sector_parts else None
        sector_available = (6.0 if sector_domestic_score is not None else 0.0) + (4.0 if sector_us_score is not None else 0.0)
        coverage_points = 75.0 + (15.0 if stock_score_15 is not None else 0.0) + sector_available
        raw_points = float(technical) + (stock_score_15 or 0.0) + (sector_score_10 or 0.0)
        final_score = round(float(np.clip(raw_points / coverage_points * 100.0 + penalty, 0.0, 100.0)), 1)

        coverage_parts = ['기술 75/75']
        if stock_score_15 is not None:
            coverage_parts.append('개별수급 15/15')
        else:
            coverage_parts.append('개별수급 미확인')
        if sector_domestic_score is not None:
            coverage_parts.append(f'{sector_source} 6/6')
        else:
            coverage_parts.append('국내 섹터 미확인')
        if sector_us_score is not None:
            coverage_parts.append('검증된 신규 미국 세션 4/4')
        else:
            coverage_parts.append('미국 신규 세션 점수 미반영')
        coverage_text = ' · '.join(coverage_parts)
        scope_text = f'{int(coverage_points)}/100점 확인 기준으로 100점 환산'
        sector_text = (
            f'{sector_source} {sector_domestic_score:.1f}/6' if sector_domestic_score is not None else '국내 섹터 미확인'
        ) + ' · ' + (
            f'미국 {sector_us_score:.1f}/4' if sector_us_score is not None else '미국 점수 미반영'
        )

        row.update({
            '수급점수15': stock_score_15,
            '섹터점수10': sector_score_10,
            '섹터점수확인배점': int(sector_available),
            '섹터점수출처': sector_source,
            '점수커버리지_점': int(coverage_points),
            '점수커버리지_%': round(coverage_points, 1),
            '점수기준범위': scope_text,
            '점수확인범위': coverage_text,
            '타깃수급반영범위': scope_text,
            '타깃종합점수': final_score,
            '패턴점수': final_score,
            '점수산출식': f'({technical:.1f}+{stock_score_15 if stock_score_15 is not None else 0:.1f}+{sector_score_10 if sector_score_10 is not None else 0:.1f})/{coverage_points:.0f}×100{penalty:+d}',
            '타깃점수상태': '전 항목 확인' if coverage_points >= 99.9 else f'부분 데이터 환산 · 확인 {int(coverage_points)}/100점',
            '개별수급점수상태': '검증 완료' if stock_score_15 is not None else '미확인·환산 제외',
            '미국신규세션점수상태': '검증된 신규 세션 반영' if sector_us_score is not None else '신규 세션 미확인 또는 시차 검증 미통과',
        })

        details = row.get('점수상세')
        if isinstance(details, list):
            for detail in details:
                title = str(detail.get('항목', ''))
                if title.startswith('⑥'):
                    detail['현재 수치'] = supply.get('수급상태상세', row.get('수급상태', '수급 미확인'))
                    detail['획득'] = f'+{stock_score_15:.1f}' if stock_score_15 is not None else '미확인 (환산 제외)'
                    detail['확인배점'] = 15 if stock_score_15 is not None else 0
                elif title.startswith('⑦'):
                    detail['현재 수치'] = sector_text
                    detail['획득'] = f'+{sector_score_10:.1f}' if sector_score_10 is not None else '미확인 (환산 제외)'
                    detail['확인배점'] = int(sector_available)
                elif title.startswith('⑧'):
                    detail['획득'] = f'{penalty}' if penalty < 0 else '0'
                    detail['확인배점'] = '감점 항목'
    return kr_rows



def build_integrated_data_quality(
    universe, kr_rows, charts_map, us_quotes, histories,
    us_sector_leaders, us_links, supply_stocks, supply_sectors,
    sector_ranking, us_news=None, kr_news=None, policy_news=None,
    news_diagnostics=None, asof=None, etf_holdings=None,
):
    """Build a read-only, end-to-end data-quality report for the current scan.

    This report does not alter ranking or score values. It distinguishes
    structural failures from expected market-data gaps/latency.
    """
    now = pd.Timestamp(asof or datetime.now(KST))
    if now.tzinfo is None:
        now = now.tz_localize(KST)
    else:
        now = now.tz_convert(KST)

    checks = []
    issues = []

    def finite(value):
        try:
            return value is not None and pd.notna(value) and np.isfinite(float(value))
        except (TypeError, ValueError, OverflowError):
            return False

    def add(category, item, actual, expected, status, detail, action=""):
        row = {
            "영역": str(category), "검사항목": str(item),
            "현재값": str(actual), "기준": str(expected),
            "판정": status, "상세": str(detail), "권장조치": str(action),
        }
        checks.append(row)
        if status in ("FAIL", "WARN"):
            issues.append(row.copy())

    # 1) Universe and mapping integrity.
    universe = list(universe or [])
    codes = [str(item[1]).zfill(6) for item in universe if len(item) >= 4]
    sectors = {str(item[0]) for item in universe if len(item) >= 4}
    duplicate_codes = sorted({code for code in codes if codes.count(code) > 1})
    expected_sectors = set(US_SECTOR_CONFIG)
    missing_sectors = sorted(expected_sectors - sectors)
    extra_sectors = sorted(sectors - expected_sectors)
    add("유니버스·매핑", "국내 종목코드 중복", len(duplicate_codes), 0,
        "FAIL" if duplicate_codes else "PASS",
        ", ".join(duplicate_codes[:10]) if duplicate_codes else "중복 종목코드 없음",
        "중복 코드를 제거하고 종목별 섹터를 하나로 확정")
    add("유니버스·매핑", "기본 19개 섹터 매핑", f"{len(expected_sectors - set(missing_sectors))}/{len(expected_sectors)}",
        f"{len(expected_sectors)}/{len(expected_sectors)}",
        "FAIL" if missing_sectors else "PASS",
        f"누락: {', '.join(missing_sectors) if missing_sectors else '없음'}; 사용자 추가 섹터: {', '.join(extra_sectors) if extra_sectors else '없음'}",
        "기본 섹터 누락 시 유니버스 CSV의 섹터명을 확인")
    add("유니버스·매핑", "미국 선행 섹터 설정", len(US_SECTOR_CONFIG), 19,
        "PASS" if len(US_SECTOR_CONFIG) == 19 else "FAIL",
        f"설정된 섹터: {len(US_SECTOR_CONFIG)}개",
        "US_SECTOR_CONFIG의 섹터 정의를 확인")
    mapped_children = [child for children in MACRO_SECTOR_GROUPS.values() for child in children]
    macro_mapping_ok = (
        len(MACRO_SECTOR_GROUPS) == 12
        and len(mapped_children) == len(set(mapped_children))
        and set(mapped_children) == set(US_SECTOR_CONFIG)
    )
    add("유니버스·매핑", "12개 대분류·19개 세부섹터 연결",
        f"{len(MACRO_SECTOR_GROUPS)}개 대분류 / {len(mapped_children)}개 세부",
        "12개 대분류에 19개 세부섹터가 중복 없이 모두 연결",
        "PASS" if macro_mapping_ok else "FAIL",
        "대분류 매핑 완전" if macro_mapping_ok else "누락·중복·미분류 세부섹터가 있음",
        "MACRO_SECTOR_GROUPS와 LEGACY_TO_MACRO를 확인")
    add("유니버스·매핑", "미국 감시 티커 중복", len(set(x[1] for x in US_WATCHLIST)), len(US_WATCHLIST),
        "PASS" if len(set(x[1] for x in US_WATCHLIST)) == len(US_WATCHLIST) else "FAIL",
        "티커 중복 없음" if len(set(x[1] for x in US_WATCHLIST)) == len(US_WATCHLIST) else "중복 티커가 존재함",
        "US_WATCHLIST에서 중복 티커 제거")

    # 1-B) Dated ETF holdings coverage and provenance.
    etf_holdings = etf_holdings or {}
    holdings_ok = [v for v in etf_holdings.values() if v.get("상태") == "OK"]
    holdings_scored = [v for v in holdings_ok if v.get("점수사용가능")]
    holdings_errors = [f"{k}: {v.get('오류') or '수집 실패'}" for k, v in etf_holdings.items() if v.get("상태") != "OK"]
    add(
        "미국 ETF 구성종목", "ETF 구성정보 수집",
        f"{len(holdings_ok)}/{len(US_SECTOR_CONFIG)}",
        f"{len(US_SECTOR_CONFIG)}/{len(US_SECTOR_CONFIG)}",
        "PASS" if len(holdings_ok) == len(US_SECTOR_CONFIG) else "WARN",
        "; ".join(holdings_errors[:6]) if holdings_errors else "ETF별 구성종목 및 원본 기준일 확보",
        "TickerInside 응답·ETF 티커·네트워크 상태 확인",
    )
    add(
        "미국 ETF 구성종목", "구성정보 점수 사용 가능",
        f"{len(holdings_scored)}/{len(US_SECTOR_CONFIG)}",
        "구성 기준일 120일 이내 및 미국 상장 종목 3개 이상",
        "PASS" if len(holdings_scored) == len(US_SECTOR_CONFIG) else "WARN",
        " · ".join(
            f"{k}: 기준일 {v.get('구성기준일')}, 경과 {v.get('자료경과일')}일, 미국상장 {v.get('미국상장보유수')}개"
            for k, v in etf_holdings.items() if not v.get("점수사용가능")
        )[:1200] or "모든 ETF 구성정보가 점수 사용 기준 충족",
        "오래된 SEC 분기공시·구성종목 부족 ETF는 참고 표시만 하고 점수 산정에서 제외",
    )

    # 2) Korean price and chart coverage.
    kr_rows = list(kr_rows or [])
    charts_map = charts_map or {}
    kr_total = len(universe)
    kr_price_ok = [r for r in kr_rows if finite(r.get("기술점수75")) and finite(r.get("현재가"))]
    chart_ok = []
    chart_missing = []
    chart_bad = []
    latest_kr_dates = []
    for row in kr_rows:
        code = str(row.get("종목코드", ""))
        bars = charts_map.get(code, []) or []
        if not bars:
            chart_missing.append(code)
            continue
        try:
            frame = pd.DataFrame(bars)
            if not {"date", "close", "volume"}.issubset(frame.columns):
                chart_bad.append(code)
                continue
            frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
            frame["volume"] = pd.to_numeric(frame["volume"], errors="coerce")
            dates = pd.to_datetime(frame["date"], errors="coerce")
            if frame.empty or dates.isna().any() or frame["close"].isna().any() or (frame["close"] <= 0).any() or frame["volume"].isna().any() or (frame["volume"] < 0).any():
                chart_bad.append(code)
                continue
            if dates.duplicated().any() or not dates.is_monotonic_increasing:
                chart_bad.append(code)
                continue
            if len(frame) < 30:
                chart_bad.append(code)
                continue
            latest_date = dates.iloc[-1].strftime("%Y-%m-%d")
            latest_kr_dates.append(latest_date)
            if str(row.get("기준일", "")) and str(row.get("기준일")) != latest_date:
                chart_bad.append(code)
                continue
            chart_ok.append(code)
        except Exception:
            chart_bad.append(code)

    add("국내 가격·차트", "기술점수 산출 종목", len(kr_price_ok), kr_total,
        "PASS" if kr_total and len(kr_price_ok) == kr_total else "WARN",
        f"전체 {kr_total}종목 중 {len(kr_price_ok)}종목의 기술점수와 현재가 확인",
        "가격 API 실패 종목은 네이버·Yahoo 대체 경로와 종목코드를 확인")
    add("국내 가격·차트", "차트 데이터 유효성", len(chart_ok), len(kr_rows),
        "PASS" if kr_rows and len(chart_ok) == len(kr_rows) else "WARN",
        f"차트 없음 {len(chart_missing)}종목 · 형식/날짜/가격 오류 {len(chart_bad)}종목",
        "차트 날짜·종가·거래량과 종목 기준일을 대조")
    for code in chart_missing:
        add("국내 가격·차트", f"차트 누락 {code}", "미수집", "30개 이상 유효 일봉", "WARN",
            "해당 종목의 차트 데이터가 비어 있음", "네이버 OHLCV 및 Yahoo 대체 경로 응답 확인")
    for code in chart_bad:
        add("국내 가격·차트", f"차트 형식/기준일 오류 {code}", "검증 실패", "날짜·종가·거래량 정상 및 기준일 일치", "WARN",
            "중복 날짜, 비정상 값, 짧은 이력 또는 종목 기준일과 차트 마지막 날짜 불일치", "원천 일봉을 다시 수집하고 기준일 정렬 확인")
    unique_kr_dates = sorted(set(latest_kr_dates))
    add("국내 가격·차트", "국내 가격 기준일 일치", len(unique_kr_dates), 1,
        "PASS" if len(unique_kr_dates) == 1 else ("WARN" if unique_kr_dates else "FAIL"),
        f"확인된 최신 기준일: {', '.join(unique_kr_dates[-5:]) if unique_kr_dates else '없음'}",
        "동일 거래일 기준의 종목만 섹터 순환·수급 비교에 사용")
    latest_kr = max((pd.Timestamp(x) for x in latest_kr_dates), default=None)
    kr_age = (now.normalize().tz_localize(None) - latest_kr).days if latest_kr is not None else None
    add("국내 가격·차트", "국내 가격 최신성", kr_age if kr_age is not None else "미확인", "7 calendar days 이하",
        "PASS" if kr_age is not None and 0 <= kr_age <= 7 else "WARN",
        f"최근 확정 일봉 {latest_kr.date() if latest_kr is not None else '없음'}",
        "휴장일을 감안해도 7일 초과면 원천 데이터 지연을 확인")

    # 3) US quotes and historical price coverage.
    us_quotes = list(us_quotes or [])
    quote_map = {str(row.get("티커")): row for row in us_quotes}
    expected_quote_symbols = {str(row[1]) for row in US_WATCHLIST}
    quote_ok = {sym for sym in expected_quote_symbols if quote_map.get(sym, {}).get("상태") == "OK"
                and finite(quote_map.get(sym, {}).get("현재가")) and float(quote_map.get(sym, {}).get("현재가")) > 0}
    quote_missing = sorted(expected_quote_symbols - quote_ok)
    add("미국 가격 데이터", "미국 감시 티커 현재가", f"{len(quote_ok)}/{len(expected_quote_symbols)}",
        f"{len(expected_quote_symbols)}/{len(expected_quote_symbols)}",
        "PASS" if len(quote_ok) == len(expected_quote_symbols) else "WARN",
        f"미확인 티커: {', '.join(quote_missing[:15]) if quote_missing else '없음'}",
        "티커별 상태·시세시각을 확인하고 실패 티커만 재조회")
    for symbol in quote_missing:
        quote_row = quote_map.get(symbol, {})
        add("미국 가격 데이터", f"현재가 누락 {symbol}", quote_row.get("상태", "응답 없음"), "상태 OK 및 양수 현재가", "WARN",
            f"티커 {symbol}의 현재가가 유효하지 않음", "해당 티커의 Yahoo 응답 상태·정규장 시각 확인")
    histories = histories or {}
    dynamic_holdings_symbols = {
        str(item.get("티커"))
        for meta in etf_holdings.values()
        for item in (meta.get("미국상장상위종목", []) or [])
        if item.get("티커")
    }
    expected_history_symbols = ({str(row[1]) for row in US_WATCHLIST if row[0] != "매크로"} | {"SPY"} | dynamic_holdings_symbols)
    history_ok = {}
    history_short = []
    history_stale = []
    for symbol in sorted(expected_history_symbols):
        series = histories.get(symbol)
        if series is None or len(series) < 6:
            history_short.append(symbol)
            continue
        try:
            idx = pd.DatetimeIndex(pd.to_datetime(series.index, errors="coerce", utc=True))
            valid = idx[~idx.isna()]
            if len(valid) < 6:
                history_short.append(symbol)
                continue
            latest_stamp = valid.max()
            age = now.tz_convert("UTC") - latest_stamp
            if age < pd.Timedelta(minutes=-5):
                history_stale.append(f"{symbol}(미래시각)")
                continue
            if age > pd.Timedelta(days=4):
                history_stale.append(f"{symbol}({age.days}일)")
                continue
            history_ok[symbol] = latest_stamp
        except Exception:
            history_short.append(symbol)
    add("미국 가격 데이터", "미국 종목·ETF 이력", f"{len(history_ok)}/{len(expected_history_symbols)}",
        f"{len(expected_history_symbols)}/{len(expected_history_symbols)}",
        "PASS" if len(history_ok) == len(expected_history_symbols) else "WARN",
        f"이력 부족 {len(history_short)}개 · 최신성 초과 {len(history_stale)}개",
        "이력 부족·지연 티커를 별도로 재수집하고 점수는 확인된 티커만 사용")
    for symbol in history_short:
        add("미국 가격 데이터", f"이력 부족 {symbol}", len(histories.get(symbol, [])) if histories.get(symbol) is not None else 0,
            "최소 6개 일간 수익률", "WARN", f"{symbol}의 1·3·5일 수익률 산출용 이력이 부족함",
            "티커·거래정지·상장일·Yahoo chart 응답 확인")
    for item in history_stale:
        add("미국 가격 데이터", f"이력 최신성 초과 {item}", "최신성 기준 초과", "최근 4일 이내 확정 종가", "WARN",
            "주말·공휴일·조기폐장 캘린더와 실제 최신 종가를 대조해야 함",
            "시장 휴장 여부를 확인하고 휴장이 아닌 경우 이력 재수집")
    if history_stale:
        add("미국 가격 데이터", "미국 이력 최신성 초과", len(history_stale), 0, "WARN",
            ", ".join(history_stale[:15]), "주말·공휴일·조기폐장 여부와 마지막 정규장 종가를 대조")

    # 4) US sector leader board and US->KR historical link validation.
    leaders = list(us_sector_leaders or [])
    leader_map = {str(row.get("섹터")): row for row in leaders}
    leader_sectors = set(leader_map)
    missing_leader_sectors = sorted(expected_sectors - leader_sectors)
    score_ready = sum(finite(row.get("미국선행점수")) for row in leaders)
    leader_data_ready = sum(int(row.get("미국대표기업확인수") or 0) >= int(row.get("미국대표기업필요수") or 3) and bool(row.get("SPY데이터확인")) for row in leaders)
    add("미국 섹터 선행", "19개 섹터 보드 생성", f"{len(leader_sectors & expected_sectors)}/19", "19/19",
        "PASS" if not missing_leader_sectors and len(leader_sectors) == 19 else ("WARN" if leader_sectors else "FAIL"),
        f"누락 섹터: {', '.join(missing_leader_sectors) if missing_leader_sectors else '없음'}",
        "US_SECTOR_CONFIG와 미국 선행 보드 생성 결과의 섹터 키를 대조")
    add("미국 섹터 선행", "미국 선행점수 산출", f"{score_ready}/{len(leaders)}", f"{len(leaders)}/{len(leaders)}",
        "PASS" if leaders and score_ready == len(leaders) else "WARN",
        f"미국 대표기업·SPY 데이터 요건 충족 {leader_data_ready}/{len(leaders)}개 섹터",
        "섹터별 대표기업 데이터 커버리지와 SPY 이력을 확인")
    for sector in sorted(expected_sectors):
        leader = leader_map.get(sector, {})
        available_n = int(leader.get("미국대표기업확인수") or 0)
        required_n = int(leader.get("미국대표기업필요수") or len(US_SECTOR_CONFIG[sector].get("leaders", [])))
        leader_status = "PASS" if finite(leader.get("미국선행점수")) else "WARN"
        coverage_weight = leader.get("미국대표기업비중커버리지_%")
        expected_text = "상위 미국상장 구성종목 중 최소 3개 가격 이력 + 해당 상위종목 비중의 60% 이상 커버 + SPY 1·3·5일 이력"
        add("미국 섹터 선행", f"ETF 구성종목 가격 {sector}", f"{available_n}/{required_n} · 비중커버리지 {coverage_weight if coverage_weight is not None else '-'}%",
            expected_text, leader_status,
            leader.get("미국선행점수산정사유", "ETF 구성종목 데이터 없음"),
            "ETF 보유기준일·미국 상장 구성종목 가격 이력·비중 커버리지를 확인")
    links = list(us_links or [])
    link_map = {str(row.get("섹터")): row for row in links}
    link_sectors = set(link_map)
    validated_sectors = sum(
        bool(link.get("미국연계검증")) for link in links
    )
    fresh_sectors = sum(
        bool(link.get("미국신규세션점수반영")) for link in links
    )
    domestic_mapped = sum(
        int(link.get("국내섹터구성종목수") or 0) > 0 for link in links
        if str(link.get("섹터")) in expected_sectors
    )
    paired_sectors = sum(
        int(link.get("미국바스켓표본") or 0) > 0 for link in links
        if str(link.get("섹터")) in expected_sectors
    )
    add("미국→한국 시차", "19개 섹터 연계 진단 행 생성", f"{len(link_sectors & expected_sectors)}/19", "19/19",
        "PASS" if expected_sectors.issubset(link_sectors) else "WARN",
        f"섹터별 진단 행 {len(link_sectors & expected_sectors)}/19 · 국내 종목 매핑 {domestic_mapped}/19 · 실제 매칭 표본 생성 {paired_sectors}/19",
        "국내 종목이 없는 섹터는 빈 행으로 명시하고, 매칭 표본이 생성된 섹터만 별도 집계")
    add("미국→한국 시차", "미국 강세 후 한국 후속 강세 검증", validated_sectors, f"최대 {len(expected_sectors)}",
        "PASS" if validated_sectors > 0 else "WARN",
        "개별 미국 종목의 상관 통과 개수가 아니라 미국 섹터 바스켓 강세일의 한국 후속 강세율과 기본 상승률을 비교",
        "표본·검증구간 신호 수·후속 강세 개선폭을 확인하고 검증 기준은 임의 완화하지 않음")

    for sector in sorted(expected_sectors):
        link = link_map.get(sector, {})
        passed = bool(link.get("미국연계검증"))
        actual = (
            f"매칭 n={link.get('미국바스켓표본', 0)} "
            f"(학습 {link.get('미국바스켓학습표본', 0)} / 검증 {link.get('미국바스켓검증표본', 0)}) · "
            f"US강세 신호={link.get('미국강세신호표본', 0)} "
            f"(학습 {link.get('미국학습강세신호표본', 0)} / 검증 {link.get('미국검증강세신호표본', 0)}) · "
            f"학습 후속={link.get('미국학습후속강세율_%')}% · "
            f"학습 기본={link.get('미국학습기본강세율_%')}% · "
            f"학습 개선(비신호 대비)={link.get('미국학습강세개선_pp')}%p · "
            f"학습 비신호 후속={link.get('미국학습비신호후속강세율_%')}% · "
            f"검증 후속={link.get('미국검증후속강세율_%')}% · "
            f"검증 전체기준={link.get('미국검증기본강세율_%')}% · "
            f"검증 비신호={link.get('미국검증비신호후속강세율_%')}% · "
            f"검증 개선(비신호 대비)={link.get('미국검증강세개선_pp')}%p · "
            f"검증 평균 KR수익률 개선={link.get('미국검증평균한국수익률개선_pp')}%p · "
            f"검증 평균 KR초과수익 개선={link.get('미국검증평균한국초과수익개선_pp')}%p · "
            f"KR 최신성 지연={link.get('국내섹터최신성지연거래일', '미확인')}거래일 · "
            f"KR 추적 유니버스 기준선={link.get('국내유니버스벤치마크사용종목수', 0)}종목"
        )
        reason = link.get("미국선행검증사유") or link.get("미국연계상태", "연계 데이터 없음")
        latest_detail = (
            f"최근 매칭일={link.get('최근한국후속기준일', '미확인')} · "
            f"US={link.get('최근매칭미국수익률_%')}% · "
            f"KR={link.get('최근매칭한국수익률_%')}% · "
            f"KR 유니버스 대비={link.get('최근매칭한국유니버스대비_%p')}%p"
        )
        add("미국→한국 섹터 바스켓", f"미국 강세 → 한국 후속 반응 {sector}",
            actual,
            "매칭 ≥60 · 학습 신호 ≥10 · 검증 신호 ≥5 · 학습 개선 >0%p · 검증 개선 ≥+5%p · 검증 신호일 평균 KR수익률 >0%",
            "PASS" if passed else "WARN",
            f"{reason} · 프록시={link.get('미국프록시등급', '미분류')} · 국내 구성종목 {link.get('국내섹터사용종목수', 0)}/{link.get('국내섹터구성종목수', 0)} · {latest_detail} · 최근 반응: {link.get('최근한국후속반응', '미확인')} · 관찰등급={link.get('미국연계관찰등급', '미확인')} · 3일진단={link.get('미국3일후속진단', {})} · 5일진단={link.get('미국5일후속진단', {})}",
            "1일 주검증: 미국 바스켓 +0.5% 이상·SPY 대비 +0.3%p 이상·미국 상승비율 60% 이상; 한국 후속 기준: 섹터 수익률 0% 초과·상승비율 50% 이상·국내 추적 유니버스 대비 +0.2%p 이상. 개선폭은 미국 강세일과 비신호일을 비교. 3·5일은 진단용이며 점수 반영에 사용하지 않음")

    # 5) Korean investor supply and sector rotation coverage.
    supply_stocks = list(supply_stocks or [])
    supply_sectors = list(supply_sectors or [])
    supply_valid = sum(row.get("수급비교가능") is True for row in supply_stocks)
    add("국내 수급", "종목별 외인·기관 수급", f"{supply_valid}/{len(supply_stocks)}",
        f"{len(supply_stocks)}/{len(supply_stocks)}",
        "PASS" if supply_stocks and supply_valid == len(supply_stocks) else "WARN",
        "각 종목의 수급 기준일·응답 최신일·가격 기준일을 비교",
        "수급 미확인 종목은 원천 응답과 날짜 정합성 진단을 확인")
    for row in supply_stocks:
        if row.get("수급비교가능") is not True:
            code = str(row.get("종목코드", ""))
            add("국내 수급", f"수급 미확인 {row.get('종목명', code)}({code})",
                row.get("수급상태", "미확인"), "외인·기관 3거래일 연속 + 가격일자 정합",
                "WARN", row.get("수급오류요약") or row.get("수급상태상세") or "수급 미확인",
                "수급 응답 최신일·가격일자 샘플·조회경로를 확인")
    sector_supply_valid = sum(finite(row.get("국내섹터수급점수")) for row in supply_sectors)
    add("국내 수급", "국내 섹터 수급 점수", f"{sector_supply_valid}/{len(supply_sectors)}",
        f"{len(supply_sectors)}/{len(supply_sectors)}",
        "PASS" if supply_sectors and sector_supply_valid == len(supply_sectors) else "WARN",
        "섹터별 최소 수급 표본과 거래대금·매수 확산 확인",
        "표본이 부족한 섹터는 미산정으로 유지하고 종목별 수급 커버리지를 확인")
    for row in supply_sectors:
        if not finite(row.get("국내섹터수급점수")):
            add("국내 수급", f"섹터 수급 미산정 {row.get('섹터', '-')}",
                row.get("수급확인", "미확인"), "섹터 최소 표본·외인·기관·거래대금 확인",
                "WARN", "섹터 구성 종목의 수급 표본 또는 가격 기준일이 부족함",
                "해당 섹터 종목 수급 커버리지와 동일 기준일 여부 확인")
    rotation_valid = sum(finite(row.get("가격순환점수")) for row in (sector_ranking or []))
    add("국내 섹터 순환", "가격 순환 지표", f"{rotation_valid}/{len(sector_ranking or [])}",
        f"{len(sector_ranking or [])}/{len(sector_ranking or [])}",
        "PASS" if sector_ranking and rotation_valid == len(sector_ranking) else "WARN",
        "동일 기준일·동일 종목 코호트·거래대금 점유율 기반",
        "동일 기준일의 국내 종목 가격·거래량 커버리지를 확인")

    # 6) Target score and risk-plan integrity.
    scored = [row for row in kr_rows if finite(row.get("기술점수75"))]
    score_range_bad = []
    coverage_bad = []
    coverage_formula_bad = []
    base_formula_bad = []
    final_score_bad = []
    formula_bad = []
    risk_bad = []
    risk_missing = 0
    risk_valid = 0
    for row in kr_rows:
        code = str(row.get("종목코드", ""))
        tech = row.get("기술점수75")
        if finite(tech) and not (0 <= float(tech) <= 75):
            score_range_bad.append(code)
        coverage = row.get("점수커버리지_점")
        if finite(tech) and (not finite(coverage) or not 75 <= float(coverage) <= 100):
            coverage_bad.append(code)
        if finite(tech) and finite(coverage):
            expected_coverage = 75.0
            if finite(row.get("수급점수15")):
                expected_coverage += 15.0
            sector_confirmed = row.get("섹터점수확인배점", 0)
            if finite(sector_confirmed):
                expected_coverage += float(sector_confirmed)
            if abs(expected_coverage - float(coverage)) > 0.01:
                coverage_formula_bad.append(code)
        final = row.get("통합점수", row.get("타깃종합점수"))
        if finite(final) and not (0 <= float(final) <= 100):
            final_score_bad.append(code)
        target_base = row.get("타깃종합점수")
        news_adjustment = row.get("뉴스정책가감점", 0)
        if finite(target_base) and finite(final):
            expected_final = float(np.clip(float(target_base) + (float(news_adjustment) if finite(news_adjustment) else 0.0), 0, 100))
            if abs(expected_final - float(final)) > 0.11:
                formula_bad.append(code)
        if finite(tech) and finite(coverage) and finite(target_base):
            raw_points = float(tech)
            if finite(row.get("수급점수15")):
                raw_points += float(row.get("수급점수15"))
            if finite(row.get("섹터점수10")):
                raw_points += float(row.get("섹터점수10"))
            penalty = float(row.get("과열감점") or 0)
            expected_base = float(np.clip(raw_points / float(coverage) * 100.0 + penalty, 0, 100))
            if abs(expected_base - float(target_base)) > 0.11:
                base_formula_bad.append(code)

        entry = row.get("기준진입가")
        stop = row.get("손절가")
        target1 = row.get("목표가")
        target2 = row.get("목표2가")
        if all(finite(x) for x in (entry, stop, target1, target2)):
            risk_valid += 1
            if not (float(stop) < float(entry) < float(target1) < float(target2)):
                risk_bad.append(code)
            else:
                calculated_rr = (float(target1) - float(entry)) / (float(entry) - float(stop))
                if finite(row.get("손익비")) and abs(calculated_rr - float(row.get("손익비"))) > 0.05:
                    risk_bad.append(code)
                if finite(row.get("손익비2")):
                    calculated_rr2 = (float(target2) - float(entry)) / (float(entry) - float(stop))
                    if abs(calculated_rr2 - float(row.get("손익비2"))) > 0.05:
                        risk_bad.append(code)
                if finite(row.get("현재가")) and abs(float(row.get("현재가")) - float(entry)) > max(2.0, float(entry) * 0.001):
                    risk_bad.append(code)
        else:
            risk_missing += 1

    add("타깃 점수", "기술점수 범위", len(score_range_bad), 0,
        "FAIL" if score_range_bad else "PASS",
        f"오류 종목: {', '.join(score_range_bad[:10]) if score_range_bad else '없음'}",
        "기술점수는 0~75 범위로 유지")
    add("타깃 점수", "확인 배점 커버리지", len(coverage_bad), 0,
        "FAIL" if coverage_bad else "PASS",
        f"커버리지 오류 종목: {', '.join(coverage_bad[:10]) if coverage_bad else '없음'}",
        "확인 배점은 75~100 범위, 미확인 항목은 분모에서 제외")
    add("타깃 점수", "확인 배점 합산식", len(coverage_formula_bad), 0,
        "FAIL" if coverage_formula_bad else "PASS",
        f"배점 합산 오류 종목: {', '.join(coverage_formula_bad[:10]) if coverage_formula_bad else '없음'}",
        "커버리지 = 기술 75 + 확인된 개별수급 15 + 확인된 섹터 배점")
    add("타깃 점수", "기본 종합점수 산식", len(base_formula_bad), 0,
        "FAIL" if base_formula_bad else "PASS",
        f"산식 불일치 종목: {', '.join(base_formula_bad[:10]) if base_formula_bad else '없음'}",
        "타깃종합점수 = clip((기술+확인 수급+확인 섹터)/커버리지×100 + 과열감점)")
    add("타깃 점수", "최종 점수 범위", len(final_score_bad), 0,
        "FAIL" if final_score_bad else "PASS",
        f"0~100 범위 초과: {', '.join(final_score_bad[:10]) if final_score_bad else '없음'}",
        "뉴스·정책 가감점 적용 후 0~100으로 제한")
    add("타깃 점수", "기본점수와 뉴스 조정 정합성", len(formula_bad), 0,
        "FAIL" if formula_bad else "PASS",
        f"불일치 종목: {', '.join(formula_bad[:10]) if formula_bad else '없음'}",
        "통합점수 = clip(타깃종합점수 + 뉴스정책가감점, 0, 100)")
    add("위험관리", "손절·목표 가격 순서 및 손익비", len(risk_bad), 0,
        "FAIL" if risk_bad else "PASS",
        f"검증 가능 {risk_valid}종목 · 미산정 {risk_missing}종목 · 오류 {len(risk_bad)}종목",
        "손절 < 기준진입가 < 목표1 < 목표2 및 손익비 재계산")
    if risk_missing:
        add("위험관리", "위험관리 데이터 커버리지", risk_valid, len(kr_rows),
            "PASS" if risk_valid == len(kr_rows) else ("WARN" if risk_valid else "FAIL"),
            f"손절·목표 시나리오 미산정 {risk_missing}종목",
            "가격·ATR·지지선 데이터 부족 종목은 위험관리 점수/진입 우선순위에서 제외")

    # 7) News collection is contextual, so absence is a warning rather than a score failure.
    us_news_count = len(us_news or [])
    kr_news_count = len(kr_news or [])
    policy_count = len(policy_news or [])
    add("뉴스·정책", "미국 뉴스 수집", us_news_count, "0건 초과",
        "PASS" if us_news_count > 0 else "WARN",
        f"{us_news_count}건 수집", "뉴스 공급원·검색 기간·중복 필터 확인")
    add("뉴스·정책", "국내 메인뉴스·정책 수집", f"{kr_news_count}/{policy_count}", "각 0건 초과",
        "PASS" if kr_news_count > 0 and policy_count > 0 else "WARN",
        f"국내 메인뉴스 {kr_news_count}건 · 정책 {policy_count}건",
        "검색 실패와 실제 기사 부재를 구분")
    for diag in list(news_diagnostics or []):
        status = str(diag.get("상태", "UNKNOWN"))
        kept = int(diag.get("최종수집") or 0)
        if status == "OK" and kept > 0:
            continue
        source_query = f"{diag.get('출처', '뉴스 공급원')} / {diag.get('검색어', '')}"
        actual = f"상태={status} · 원시={diag.get('원시항목', 0)} · 후보={diag.get('필터후후보', 0)} · 수집={kept}"
        add("뉴스·정책 공급원 진단", source_query, actual, "공급원 응답 및 유효 기사 확보",
            "WARN", diag.get("상세") or "검색 결과 없음 또는 필터 후 기사 0건",
            "요청 오류면 연결·HTTP 상태를 확인하고, 응답은 정상이나 필터 후 0건이면 검색어·제외 키워드를 점검")

    # Summaries.
    status_counts = {status: sum(row["판정"] == status for row in checks) for status in ("PASS", "WARN", "FAIL")}
    categories = []
    for category in dict.fromkeys(row["영역"] for row in checks):
        group = [row for row in checks if row["영역"] == category]
        fail_n = sum(row["판정"] == "FAIL" for row in group)
        warn_n = sum(row["판정"] == "WARN" for row in group)
        pass_n = sum(row["판정"] == "PASS" for row in group)
        category_status = "FAIL" if fail_n else ("WARN" if warn_n else "PASS")
        categories.append({
            "영역": category, "판정": category_status,
            "통과": pass_n, "주의": warn_n, "오류": fail_n,
            "검사항목": len(group),
        })
    overall = "FAIL" if status_counts["FAIL"] else ("WARN" if status_counts["WARN"] else "PASS")
    return {
        "전체판정": overall,
        "생성시각": now.strftime("%Y-%m-%d %H:%M:%S KST"),
        "요약": status_counts,
        "영역별요약": categories,
        "검사결과": checks,
        "문제목록": issues,
        "범위": {
            "국내종목": len(universe), "국내분석행": len(kr_rows),
            "미국감시티커": len(expected_quote_symbols),
            "미국이력티커": len(expected_history_symbols),
            "미국섹터": len(expected_sectors),
        },
    }


def run_cloud_scan(universe=None) -> dict:
    universe = tuple(KR_UNIVERSE if universe is None else universe)
    if not universe: raise ValueError('관심종목이 비어 있습니다')
    now_str = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S KST")

    with ThreadPoolExecutor(max_workers=8) as ex:
        fut_night = ex.submit(fetch_kospi_night_futures)
        fut_kr_main = ex.submit(fetch_kr_main_news)
        holdings_requests = [(sector, cfg["etf"][0]) for sector, cfg in US_SECTOR_CONFIG.items()]
        holdings_results = fetch_etf_holdings_batch(holdings_requests)
        holdings_by_sector = {row.get("섹터"): row for row in holdings_results}
        us_rows = list(ex.map(fetch_yahoo_quote, US_WATCHLIST))
        us_news_lists = list(ex.map(fetch_us_news, US_NEWS_QUERIES + EXTRA_US_NEWS))
        kr_policy_lists = list(ex.map(fetch_kr_policy_news, KR_POLICY_QUERIES + EXTRA_POLICY))
        kr_results = list(ex.map(analyze_kr_item, universe))
        holdings_symbols = [
            item["티커"]
            for meta in holdings_results
            for item in (meta.get("미국상장상위종목", []) or [])
            if item.get("티커")
        ]
        syms = list(dict.fromkeys(
            [sym for sec, sym, _ in US_WATCHLIST if sec != "매크로"]
            + holdings_symbols + ["SPY"]
        ))
        histories = dict(zip(syms, ex.map(fetch_us_history, syms)))
        night_row = fut_night.result()
        kr_main_rows = fut_kr_main.result()

    news_diagnostics = []
    for result_rows in [kr_main_rows] + us_news_lists + kr_policy_lists:
        news_diagnostics.extend(getattr(result_rows, "diagnostics", []))

    if night_row.get("상태") == "OK":
        us_rows = [night_row] + us_rows

    df_us = pd.DataFrame(us_rows)
    us_chg_map = df_us.set_index("티커")["등락률_%"].to_dict()
    us_price_map = df_us.set_index("티커")["현재가"].to_dict()
    corr_info = calc_nq_kospi_correlation(20)  # descriptive only, not used for ranking

    df_kr_main = pd.DataFrame(kr_main_rows)
    df_us_news = pd.DataFrame([row for sub in us_news_lists for row in sub])
    df_kr_policy = pd.DataFrame([row for sub in kr_policy_lists for row in sub])
    hot_sectors = set(df_us_news.loc[df_us_news["긴급도"] == "🔥 HOT", "섹터"].tolist()) if not df_us_news.empty else set()
    if "반도체·AI" in hot_sectors:
        hot_sectors.add("반도체")

    kr_rows = []
    charts_map = {}
    for res, chart_30d in kr_results:
        sec = res["섹터"]
        res["대분류"] = LEGACY_TO_MACRO.get(sec, "기타")
        if chart_30d:
            charts_map[res["종목코드"]] = chart_30d
        us_etf = SECTOR_TO_US_ETF.get(sec, "")
        us_etf_chg = us_chg_map.get(us_etf)
        us_fire = (us_etf_chg is not None and not pd.isna(us_etf_chg) and us_etf_chg >= 1.2)
        res["미국선행ETF"] = f"{us_etf}({us_etf_chg:+.2f}%)" if (us_etf_chg is not None and not pd.isna(us_etf_chg)) else us_etf
        res["미국불씨"] = ("ETF 강세(참고)" if us_fire else "ETF 강세 미확인") + (" · 관련 뉴스(방향 미판정)" if sec in hot_sectors else "")
        res["최종우선순위"] = (
            "👑 최우선 타깃"
            if (res.get("상태분류") == "🔥 발사 대기(선취매 명당)" and us_fire)
            else res.get("상태분류", "")
        )
        res["_rank"] = PRIORITY_RANK.get(res["최종우선순위"], 9)
        kr_rows.append(res)

    df_kr = pd.DataFrame(kr_rows)
    sector_ranking, rotation_meta = build_rotation_ranking(df_kr, charts_map, us_chg_map)
    sector_map = {r["섹터"]:r for r in sector_ranking}
    for res in kr_rows:
        info=sector_map.get(res["섹터"],{})
        sector_score=info.get("순환점수")
        price_rotation_score=info.get("가격순환점수")
        pattern=res.get("패턴점수")
        # Use the full rotation score when supply is confirmed; otherwise retain
        # the separately labeled price-only rotation score as the V8.1 6-point fallback.
        aligned=res["종목코드"] in rotation_meta.get("비교종목코드",[]) and res.get("기준일")==rotation_meta.get("기준일")
        if aligned and sector_score is not None and pd.notna(sector_score):
            res["섹터순환점수"]=sector_score
            res["섹터순환점수출처"]="수급 포함 순환점수"
        elif aligned and price_rotation_score is not None and pd.notna(price_rotation_score):
            res["섹터순환점수"]=price_rotation_score
            res["섹터순환점수출처"]="가격 순환 지표 대체 (섹터 수급 미확인)"
        else:
            res["섹터순환점수"]=None
            res["섹터순환점수출처"]="미확인"
        res["섹터가격순환점수"]=price_rotation_score if aligned else None
        res["섹터순환단계"]=info.get("순환단계","데이터 부족") if aligned else "기준일 미확인"
        res["종합정렬점수"]=round(.7*pattern+.3*sector_score,2) if aligned and pattern is not None and sector_score is not None else None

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

    nq_tag = f"NQ=F({nq_val:+.2f}%)" if pd.notna(us_chg_map.get("NQ=F")) else "NQ=F(미확인)"
    if pd.isna(us_chg_map.get("KRW=X")) or (pd.isna(us_chg_map.get("NQ=F")) and night_chg is None and pd.isna(ewy_chg)):
        idx_sig = "🟡 [시장 데이터 확인 대기] 주요 지표 조회 실패"
    elif (nq_val >= 0.7 or kr_night_val >= 0.7) and krw_val <= 0.1:
        idx_sig = f"🟢 [지수/시초가 강세] {nq_tag}{night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"
    elif (nq_val <= -0.7 or kr_night_val <= -0.7) and krw_val >= 0.2:
        idx_sig = f"🔴 [코스피 인버스 경보] {nq_tag}{night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"
    else:
        idx_sig = f"🟡 [지수 관망/섹터 선별] {nq_tag}{night_tag}{sox_tag}, 환율({krw_val:+.2f}%){vix_tag}"

    links = build_us_links(kr_rows, charts_map, histories, holdings_by_sector=holdings_by_sector)
    us_sector_leaders = build_us_sector_leaders(histories, links, holdings_by_sector=holdings_by_sector)
    us_macro_sector_leaders = build_us_macro_sector_leaders(us_sector_leaders)
    us_leader_map = {row.get('섹터'): row for row in us_sector_leaders}
    for link in links:
        leader = us_leader_map.get(link.get('섹터'), {})
        leader_score = leader.get('미국선행점수')
        link['미국선행점수'] = leader_score
        link['미국선행상태'] = leader.get('미국선행상태')
        link['미국연계점수25'] = (
            round(float(leader_score) * 0.25, 1)
            if link.get('미국연계검증') and link.get('미국신규세션점수반영')
            and leader_score is not None and pd.notna(leader_score)
            else None
        )
    session_reference_symbols = (
        {cfg.get("etf", ("", ""))[0] for cfg in US_SECTOR_CONFIG.values()}
        | {sym for sec, sym, _ in US_WATCHLIST if sec == "매크로"}
    )
    latest_us_close = max(
        (
            histories[symbol].index[-1]
            for symbol in session_reference_symbols
            if symbol in histories and histories[symbol] is not None and not histories[symbol].empty
        ),
        default=None,
    )
    us_session_status = us_market_session_status(datetime.now(KST), latest_us_close)
    supply_stocks, supply_sectors = build_supply_rankings(kr_rows, charts_map, sector_ranking, rotation_meta, links)
    attach_supply_to_targets(kr_rows, supply_stocks)
    events, event_scores = build_event_signals(df_us_news.to_dict('records'), df_kr_main.to_dict('records') + df_kr_policy.to_dict('records'))
    market_risk = (pd.notna(vix_val) and float(vix_val)>=25) or (pd.notna(us_chg_map.get('NQ=F')) and nq_val<=-1.5) or (pd.notna(us_chg_map.get('KRW=X')) and krw_val>=1)
    market_known = all(pd.notna(x) for x in (vix_val, us_chg_map.get('NQ=F'), us_chg_map.get('KRW=X')))
    apply_integrated_ranking(kr_rows, links, event_scores, market_risk, market_known)
    df_kr = (pd.DataFrame(kr_rows).sort_values(['_rank','통합점수','기술환산점수','수급평가점수','거래량배수'],ascending=[True,False,False,False,False],na_position='last').drop(columns=['_rank']).reset_index(drop=True))
    data_quality = build_integrated_data_quality(
        universe=universe,
        kr_rows=kr_rows,
        charts_map=charts_map,
        us_quotes=df_us.to_dict(orient='records'),
        histories=histories,
        us_sector_leaders=us_sector_leaders,
        us_links=links,
        supply_stocks=supply_stocks,
        supply_sectors=supply_sectors,
        sector_ranking=sector_ranking,
        us_news=df_us_news.to_dict(orient='records'),
        kr_news=df_kr_main.to_dict(orient='records'),
        policy_news=df_kr_policy.to_dict(orient='records'),
        news_diagnostics=news_diagnostics,
        asof=datetime.now(KST),
        etf_holdings=holdings_by_sector,
    )
    return {
        "version": "V8.5.0 Cloud · 12개 대분류 · ETF 실시간 구성종목 기반 미국 섹터 분석",
        "data_quality": data_quality,
        "us_market_status": us_session_status,
        "supply_stocks":supply_stocks,"supply_sectors":supply_sectors,
        "us_links": links, "us_sector_leaders": us_sector_leaders, "us_macro_sector_leaders": us_macro_sector_leaders,
        "etf_holdings": holdings_by_sector, "events": events, "event_scores":event_scores,
        "market_risk":bool(market_risk), "market_known":bool(market_known),
        "universe":list(universe),
        "updated_at": now_str,
        "coverage": {"total": len(kr_rows), "valid": sum(r.get("패턴점수") is not None for r in kr_rows), "investor": sum(r.get("수급비교가능") is True for r in kr_rows)},
        "index_signal": idx_sig,
        "correlation": corr_info,
        "sector_ranking": sector_ranking,
        "rotation_meta": rotation_meta,
        "kr_all": df_kr.to_dict(orient="records"),
        "us_quotes": df_us.to_dict(orient="records"),
        "us_news": df_us_news.to_dict(orient="records"),
        "kr_main_news": df_kr_main.to_dict(orient="records"),
        "kr_policy_news": df_kr_policy.to_dict(orient="records"),
        "news_diagnostics": news_diagnostics,
        "charts_30d": {k:v[-30:] for k,v in charts_map.items()},
    }
