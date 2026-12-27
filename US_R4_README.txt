US R4  |  korea-quant-v5-main (7).zip 전용

1. GitHub 저장소의 app.py가 있는 최상단에 app.py, us_holiday.py, test_us_holiday.py, release_manifest_v1000.json을 반영하세요.
2. .github/workflows/quant-checkpoint.yml도 같은 경로에 교체하세요. 숨김 폴더가 빠지면 us 옵션이 나오지 않습니다. 가능하면 다섯 파일을 한 커밋으로 반영하세요. 기존 저장소를 지우거나 ZIP 자체를 올릴 필요가 없습니다.
3. 기본 브랜치 반영 후 Actions → Korea Quant - automatic paper checkpoint → Run workflow → mode에서 us 선택 → Run workflow.
4. US_ONLY_OK 또는 US_ONLY_EXISTS 뒤의 미국 거래일을 확인하세요. 2026-12-27 한국 시각 기준 최신은 미국 12월 24일, 한국 12월 25일 03시입니다. 실행 시점의 최근 미국 종가를 가져오므로 이후 거래일에는 기준이 달라집니다. 과거 날짜 지정 수집은 지원하지 않습니다.
5. 앱이 새 코드로 재시작되면 기존 모의계좌 인증 후 홈 → 저장 결과 갱신을 선택하세요. 미국 전용 자료가 통합본보다 최신이거나 같은 날짜 통합 배점이 불완전할 때 미국 산업 최신 흐름이 별도로 표시됩니다. 통합 스캔이 최신이고 배점이 모두 있으면 별도 표는 숨깁니다.
6. 한국 휴장일 scan은 미국 전용으로 전환됩니다. 평일 기존 예약을 유지하고 토요일 한국시간 07시 30분에도 미국 자료를 확인합니다. 자동화는 기존 QUANT_AUTOMATION_ENABLED 값이 true여야 합니다. check는 점검만 합니다. 한국 개장일의 scan은 기존대로 모의계좌 정산을 포함하므로 미국만 필요할 때는 us를 선택하세요.
7. 기존 비공개 quant-research-private 버킷의 us-only/v1/미국거래일.json 경로에 종목별 일간 수익률과 섹터 요약을 별도로 보관합니다. 기존 저장본이나 계좌를 덮어쓰지 않습니다. 기존 Supabase 인증 정보와 해당 경로에 대한 읽기·쓰기 권한이 필요합니다.
8. SPY 또는 섹터별 필수 데이터가 부족하면 불완전한 표를 게시하지 않습니다. 기존 시세 모듈의 재조회 후에도 실패하면 SPY missing 또는 Incomplete US sectors 확인 후 us로 다시 실행하세요. 그 외 오류는 인증과 버킷 접근 권한을 확인하세요. 비밀번호나 키를 공유하지 마세요.
9. 미국 8점은 추세·확산 전용입니다. 기존 한미 시차 포함 12점, 국내 종목 점수, 모의계좌 및 RQ328은 기존 통합·순환매 처리 절차를 유지합니다.
