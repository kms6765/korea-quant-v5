Korea Quant V9.7.0 — Integrated Decision Review & Paper UI

기존 V9.6.0 전체 소스 기반. 기존 100점, 진입 판정, 전략 7계좌 및 저장소 스키마 불변.
새 통합 판단 화면: 시장 상태와 국면 기준일, 미국/국내 배점, ETF/대표기업 신호, 동일일 수급, 4종 패턴 및 보류 사유를 연결한 읽기 전용 비교 화면. 양쪽 연구조건 확인은 기존 홈진입후보 및 신규 패턴 연구조건, 동일일 양의 3일 수급, 미국 일봉/분봉 기반 배점, 시장/데이터 상태 확인을 모두 요구하는 UI 분류로 신규 매매 승인/주문/점수 변경이 아니다.
모의투자: 홈 바로 다음 탭. 인증 입력을 탭 내부로 이동. 기존 QUANT_LEDGER_PASSWORD 사용. 저장소가 비어 있는 경우에만 초기화 또는 복원. 기존 계좌가 있다면 신규 계좌 생성 불필요. 새 버전에서 다시 인증 필요. 로컬 SQLite는 Cloud 재배포 시 유실 가능하므로 기존 JSON 백업 후 배포. 외부 DB 설정 유지. 실제 외부 DB, 실시간 API, Streamlit 브라우저 실행은 미검증.
배포: 내부 파일을 기존 GitHub 저장소 루트에 업로드. Secrets, ETF 이력, SQLite/JSON 백업 보존. release_manifest_v970.json 및 decision_overview.py 포함. Streamlit 재부팅, 모의투자 인증, 재스캔 및 전체 검증 ZIP(Korea_Quant_V970_Review.zip) 다운로드. 계좌 인증 후 내보내야 계좌 기록 포함.
검증: 실제 V960 Review 2026-12-11 17:10:57 KST CSV 재현 91종목, 기존 점수 일치 91/91, 패턴 관찰 3, 진입 검토 보류 88, 같은 날 수급 확인 0, 양쪽 연구조건 확인 0. 167개 pytest 통과, 기존 Pandas FutureWarning 1건. 투자 수익성 미검증.
