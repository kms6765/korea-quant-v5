Korea Quant V9.4.0 — Persistent Paper Ledger

1. 기존 7개 V930 고정 전략과 100점 순위, 실제 주문 없음 유지.
   V930 결과에서 돌파 후보가 바뀌었더라도 전진 계좌 정책은 최초 V920 선정값으로 고정.
2. 압축을 풀어 저장소 루트에 올립니다. 기존 Secrets/ETF 이력 및 기존 .gitignore 내용을 보존하세요.
   requirements.txt는 이전 버전과 동일합니다.
3. Streamlit Secrets에 아래 설정을 추가합니다(예시 값 대신 직접 만든 강한 비밀번호 사용).
   QUANT_LEDGER_PASSWORD = "직접 설정한 강한 비밀번호"
   앱 사이드바에 비밀번호 입력 후 전진 검증 탭에서 새 계좌를 시작하거나 기존 V930 JSON을 빈 저장소에 복원합니다.
   이미 저장된 계좌는 복원/시작 버튼으로 덮어쓸 수 없습니다.
   이후 신규 스캔마다 자동 기록·가상 정산합니다. 같은 스캔은 중복 저장하지 않습니다.
   기본 SQLite는 서버의 .quant_state/forward.sqlite3에 저장됩니다. 앱 세션 변경과 동일 디스크 재시작에는 유지되나 Streamlit Cloud 재배포·서버 교체 후 보존은 보장하지 않습니다. JSON 백업은 유지하세요.
4. 외부 영구 저장(선택): 전용 Supabase 프로젝트를 만들고 SQL Editor에서 supabase_setup.sql 실행.
   Streamlit Secrets에 프로젝트 URL 및 서버 전용 secret key(또는 legacy service_role JWT)를 추가합니다.
   QUANT_SUPABASE_URL = "https://<project>.supabase.co"
   QUANT_SUPABASE_KEY = "<서버 전용 키>"
   QUANT_LEDGER_PASSWORD = "<직접 설정한 강한 비밀번호>"
   기존 로컬 JSON이 있다면 외부 저장소를 처음 연결한 후 빈 저장소에 복원합니다. 자동 마이그레이션 없음.
   외부 연결 실패 시 로컬로 조용히 전환하지 않습니다. 비밀키는 GitHub 소스/채팅/CSV에 올리지 마세요.
   전용 프로젝트 및 앱 접근 제한 권장. 계좌는 사용자별 분리되지 않는 단일 공유 연구 장부입니다.
5. 외부 예약 스캔(선택): scheduler_workflow.yml.example 내용을 GitHub 저장소의 .github/workflows/quant-checkpoint.yml에 저장하고 Actions Secrets에 URL/키를 각각 등록합니다.
   앱에서 외부 계좌 초기화 후 Actions에서 수동 실행하여 연결 테스트. 이후 예정 KST 평일 07:30, 16:15, 18:30에 실행 요청합니다.
   예약 실행 시각은 GitHub 지연/비활성화, API 실패 등에 따라 보장되지 않습니다. 개장 이후 도착한 스캔은 해당 개장의 소급 계획을 만들지 않습니다.
   기본 91개 유니버스만 스케줄러에 사용합니다. 앱에서 사용자 CSV로 추가한 종목이 있으면 자동 실행과 유니버스를 일치시키도록 별도 설정 필요.
   GitHub Actions를 실제 설정하지 않으면 자동 예약 실행되지 않습니다.
6. 기존 전진 기록과 함께 종목 점수, ETF 구성 관측을 스캔별로 저장합니다. 수급/뉴스는 실제 관측만 저장하고 과거를 역산하지 않습니다.
   현재 구현은 JSON 장부 1개에 revision CAS를 적용하는 초기 저장 구조이며 100MB 제한이 있습니다. 장기 운영에서는 관측별 분리 테이블 및 백업 정책 필요.
7. V940 Review ZIP에는 persistence_status_v940.csv가 추가됩니다. 초기화 및 인증한 상태에서 forward_ledger_v940.json, forward_* CSV가 포함됩니다.
   JSON 백업에 계좌·연구 기록이 들어 있으므로 공개 저장소에 올리지 마세요.
8. 실제 외부 연결 및 Actions, Streamlit 브라우저, 미래 수익성 미검증. 외부 REST는 모의 응답 테스트만 진행.
