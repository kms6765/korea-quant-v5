Korea Quant V8.7.0 — ETF Strategy Research

배포: 이 폴더 내부 파일을 GitHub 저장소 루트에 업로드. requirements.txt도 교체. 기존 Secrets, 사용자가 입력한 etf_holdings_history.csv 및 etf_observations.csv는 보존. Streamlit 재배포/전체 재스캔. ETF 연구 탭과 기존 홈/차트/타깃/수급/뉴스/검증 탭 유지.

ETF 연구: 기존 19개 섹터 매핑 유지, 범위/대용 ETF 표시. ETF 및 SPY의 같은 최신 미국 거래일 연속 1/3/5/10/20일 복리 수익률 차이, 기존 5점 추세 산식과 동등 비교. 최신 마감시세 보완 경로는 현시점 관찰 전용. 현재 종목 100점, 기존 위험/진입/손절/목표가 변경 없음. 구성 확산 3점은 최근 7일 내 기준일, 명시적 미국 거래소, 전체 ETF의 60% 이상, 가격 비중 80% 이상, 3개 이상 종목의 각 1/3/5일 연속 가격 필요. 관측 당시 구성 비중으로 계산한 연구 지표이며 과거 수익률/편입 이력으로 사용 금지. 최대 18개 명시적 미국 상장 추가 종목 가격 조회; 이 추가 가격은 기존 바스켓/시장 위험/종목 배점에 전달하지 않음. ETF 거래량 배수는 직전 20거래일 평균 대비 최신 일봉 거래량, 순유입이 아님. 거래량 불확실 시 미산정.

자동 수집: iShares(SOXX/ITA/IYZ), First Trust(CARZ/CIBR/GRID), Global X(BOTZ/LIT/AIQ 공개 표), SPDR(XBI/XTL/XLI/XLY/XLF/XLE/XLB 공식 일별 XLSX URL 패턴) 우선, Yahoo quoteSummary topHoldings 대체 요청. NLR/ARKX/TAN은 Yahoo 대체 경로만. 실제 HTTP 성공은 미검증. 공개 표/상위 구성 일부와 완전한 구성 구분; 기준일/거래소 미확인 시 빈값 유지. ETF 해외 종목은 미국 티커로 임의 매핑 금지. 16개 공식 우선 경로 중 일부 URL은 공급자 형식 패턴으로 구성했으며 실제 성공을 보장하지 않음. 공개 페이지 확인 자료: https://www.ishares.com/us/products/239705/ishares-semiconductor-etf-soxx , https://www.ishares.com/us/products/239523/IYZ , https://www.ftportfolios.com/Retail/Etf/EtfHoldings.aspx?Ticker=GRID , https://www.globalxetfs.com/funds/aiq , https://www.ssga.com/us/en/individual/etfs/state-street-financial-select-sector-spdr-etf-xlf .

관측 이력: etf_observations.csv 로컬 누적(또는 ETF_OBSERVATION_PATH 환경변수). 기준일과 실제 관측 시각 분리; 구성 전체 스냅샷 중복 제거. Cloud 로컬 파일은 영구 보존을 보장하지 않으므로 매 스캔 전체 ZIP 내 etf_archive_v870.csv를 백업. 복원하려면 파일명을 etf_observations.csv로 변경하여 배포 폴더에 넣거나 영구 저장 경로 지정. 기존 etf_holdings_history.csv는 별도 검증된 공개 시점 이력 양식이며 자동 관측 자료로 덮어쓰지 않음.

과거 비교: 실제 거래소 일정, 동일 한국 거래일 및 미국 직전 예정 정규장 종가. ETF/대표기업/SPY/국내 섹터/국내 추적 유니버스 공통 데이터만 사용. 최신 관측용 마감시세 보완은 과거 비교 제외. 동일 신호(미국 절대수익률>0, SPY 상대수익률>0), 시간순 70/30 분할, 검증에서 신호/비신호 각각 최소 20개. 한국 종가 대 종가 초과수익(추적 유니버스 대비), 체결 수익률 아님. 현재 유니버스 생존편향, 글로벌 ETF 한국 구성/범위 혼합, 다중검정 및 사전 분석 이력 한계. 진정한 독립 미래 검증 및 실거래 백테스트 필요. ETF 점수 배점 미반영.

출력: 기존 8개 통합 검증 파일 + etf_research_v870.csv, etf_comparison_v870.csv, etf_pairs_v870.csv, etf_holdings_v870.csv, etf_collection_v870.csv, etf_archive_v870.csv. 실패/누락 시 연구탭 및 통합 진단에 사유 표시. 자동수집 실패가 기존 타깃 스캔을 차단하지 않도록 처리.

검증: 96 pytest 통과(기존 85 + 신규 11), 합성 19섹터/91종목 테스트 포함. 실제 Streamlit 브라우저, 외부 공급자 응답, 투자수익 검증 미실시. 사용자가 올린 V8.6.11 스냅샷은 91/91 미국배점 존재(모두 마감시세 보완), 평균 1.87032967. 과거 일봉 원본 미제공이므로 실제 신규 ETF 성과를 재현하지 않음.
