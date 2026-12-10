# -*- coding: utf-8 -*-
"""
Korea Quant V8.6.0 — Universe & Configuration Module
19개 섹터 매핑, 국내 91종목, 미국 88티커, 뉴스 검색어, 우선순위 상수, CSV 확장 파서.
종목을 추가·제외할 때는 이 파일만 수정하면 됩니다.
"""
import io
import re
from datetime import timedelta, timezone

import pandas as pd

KST = timezone(timedelta(hours=9))

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Referer": "https://m.stock.naver.com/",
}

US_SECTOR_CONFIG = {
    "반도체": {"etf": ("SOXX", "미국 반도체 ETF"), "leaders": [("NVDA", "엔비디아"), ("MU", "마이크론"), ("AMD", "AMD"), ("LRCX", "램리서치")], "quality": "직접", "note": "미국 반도체 대형주·장비주(램리서치) 바스켓"},
    "로봇": {"etf": ("BOTZ", "글로벌 로봇·AI ETF"), "leaders": [("TER", "테라다인"), ("ISRG", "인튜이티브 서지컬"), ("ROK", "로크웰 오토메이션")], "quality": "혼합", "note": "글로벌 ETF와 미국 협동로봇·산업자동화 3사 바스켓"},
    "보안": {"etf": ("CIBR", "사이버보안 ETF"), "leaders": [("PANW", "팔로알토 네트웍스"), ("CRWD", "크라우드스트라이크"), ("FTNT", "포티넷")], "quality": "직접", "note": "미국 사이버보안 대표 3사 바스켓"},
    "자동차": {"etf": ("CARZ", "글로벌 자동차 ETF"), "leaders": [("TSLA", "테슬라"), ("GM", "제너럴 모터스"), ("F", "포드")], "quality": "직접", "note": "미국 완성차·전기차 대표 3사 바스켓"},
    "바이오": {"etf": ("XBI", "미국 바이오 ETF"), "leaders": [("LLY", "일라이 릴리"), ("REGN", "리제네론"), ("AMGN", "암젠")], "quality": "혼합", "note": "바이오텍 ETF와 미국 대형 바이오·제약 3사 바스켓"},
    "원전·SMR": {"etf": ("NLR", "우라늄·원전 글로벌 ETF"), "leaders": [("CEG", "컨스텔레이션 에너지"), ("BWXT", "BWX 테크놀로지"), ("SMR", "뉴스케일 파워"), ("VST", "비스트라")], "quality": "직접", "note": "우라늄 광산주(CCJ) 제외, SMR 설계·원전 부품·원전 발전 4사 바스켓(NLR ETF는 참고용)"},
    "전력기기·전력망": {"etf": ("GRID", "스마트그리드 글로벌 ETF"), "leaders": [("ETN", "이튼"), ("PWR", "퀀타 서비스"), ("GEV", "GE 버노바"), ("HUBB", "허벨")], "quality": "직접", "note": "북미 송배전·변압기·전력망 시공 핵심 4사 바스켓(GRID ETF는 참고용)"},
    "방산": {"etf": ("ITA", "미국 항공우주·방산 ETF"), "leaders": [("LMT", "록히드마틴"), ("RTX", "RTX"), ("NOC", "노스럽 그러먼")], "quality": "직접", "note": "미국 대형 방산 3사 바스켓"},
    "우주항공·위성": {"etf": ("ARKX", "우주탐사·항공우주 ETF"), "leaders": [("RKLB", "로켓랩"), ("ASTS", "AST 스페이스모바일"), ("IRDM", "이리듐")], "quality": "혼합", "note": "발사체·위성통신 미국 대표 3사 바스켓"},
    "조선·해양플랜트": {"etf": ("XLI", "미국 산업재 ETF"), "leaders": [("HII", "헌팅턴 잉걸스"), ("GD", "제너럴 다이내믹스"), ("TDW", "타이드워터")], "quality": "간접", "note": "미국 상선 비교군 제한으로 해군 조선·해양지원선 3사 간접 참고"},
    "금융·보험": {"etf": ("XLF", "미국 금융 섹터 ETF"), "leaders": [("JPM", "JP모건"), ("GS", "골드만삭스"), ("BAC", "뱅크오브아메리카")], "quality": "혼합", "note": "미국 대형 은행·IB 3사 바스켓"},
    "통신서비스": {"etf": ("IYZ", "미국 통신서비스 ETF"), "leaders": [("TMUS", "T-모바일"), ("VZ", "버라이즌"), ("T", "AT&T")], "quality": "직접", "note": "미국 통신 3사 바스켓"},
    "네트워크·광통신": {"etf": ("XTL", "미국 통신장비 ETF"), "leaders": [("ANET", "아리스타 네트웍스"), ("CIEN", "시에나"), ("COHR", "코히런트")], "quality": "직접", "note": "AI 네트워크 장비·광통신·광트랜시버 3사 바스켓"},
    "화장품": {"etf": ("XLY", "미국 경기소비재 ETF"), "leaders": [("ELF", "엘프뷰티"), ("ULTA", "울타뷰티"), ("COTY", "코티")], "quality": "간접", "note": "중국 노이즈(EL) 제외, 북미 뷰티 성장·유통 3사 바스켓"},
    "2차전지·ESS": {"etf": ("LIT", "리튬·배터리 글로벌 ETF"), "leaders": [("ALB", "앨버말"), ("FLNC", "플루언스 에너지"), ("QS", "퀀텀스케이프")], "quality": "혼합", "note": "리튬·ESS·차세대 배터리 미국 3사 바스켓(LIT ETF는 참고용)"},
    "AI·데이터센터": {"etf": ("AIQ", "AI·기술 ETF"), "leaders": [("MSFT", "마이크로소프트"), ("ORCL", "오라클"), ("VRT", "버티브"), ("EQIX", "에퀴닉스")], "quality": "직접", "note": "하이퍼스케일러·데이터센터 리츠·냉각전력 인프라 4사 바스켓"},
    "태양광·신재생": {"etf": ("TAN", "미국 태양광 ETF"), "leaders": [("FSLR", "퍼스트솔라"), ("ENPH", "인페이즈 에너지"), ("NXT", "넥스트파워")], "quality": "혼합", "note": "태양광 제조·인버터·트래커 대표 3사 바스켓"},
    "에너지·정유": {"etf": ("XLE", "미국 에너지 섹터 ETF"), "leaders": [("XOM", "엑슨모빌"), ("CVX", "셰브론"), ("SLB", "슐럼버거")], "quality": "직접", "note": "원유·정유·에너지 서비스 3사 바스켓"},
    "소재·금속": {"etf": ("XLB", "미국 소재 섹터 ETF"), "leaders": [("FCX", "프리포트맥모란"), ("NUE", "뉴코"), ("AA", "알코아")], "quality": "혼합", "note": "구리·철강·알루미늄 대표 3사 바스켓"},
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
    ("전력기기·전력망", "001440", ".KS", "대한전선"),
    ("전력기기·전력망", "033100", ".KQ", "제룡전기"),
    ("원전·SMR", "034020", ".KS", "두산에너빌리티"),
    ("원전·SMR", "000720", ".KS", "현대건설"),
    ("원전·SMR", "052690", ".KS", "한전기술"),
    ("원전·SMR", "051600", ".KS", "한전KPS"),
    ("원전·SMR", "083650", ".KQ", "비에이치아이"),
    ("원전·SMR", "032820", ".KQ", "우리기술"),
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
    ("네트워크·광통신", "138080", ".KQ", "오이솔루션"),
    ("네트워크·광통신", "050890", ".KQ", "솔리드"),
    ("네트워크·광통신", "218410", ".KQ", "RFHIC"),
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
    ("AI·데이터센터", "007660", ".KS", "이수페타시스"),
    ("AI·데이터센터", "009150", ".KS", "삼성전기"),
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
