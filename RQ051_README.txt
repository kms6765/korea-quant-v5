RQ051: 기존 RQ049/050 설치 후 적용. 기존 manifest 및 계좌/스케줄 수정 없음.
루트 rotation_refresh.py, rotation_view.py, RQ051_README.txt 업로드.
rotation_data/universe.json 업로드. .github/workflows/rotation-refresh.yml 업로드 (기존 폴더).
Actions > Korea Quant - rotation refresh > Run workflow. ROTATION_OK 및 git push 확인.
성공 후 Settings > Secrets and variables > Actions > Variables: ROTATION_AUTOMATION_ENABLED=true.
평일 18:30 KST 예약, GitHub 지연 가능. 휴일/중복 실행은 직전 완료일 기준 중복 저장 방지.
GitHub contents write 권한/브랜치 보호 및 외부 데이터 접속 필요. 실패하면 기존 화면 유지.
새 snapshot은 rotation_data/live/YYYY-MM-DD.json. 최신 60거래일 가격 기반 섹터 기록과 당일 관찰 후보만 저장.
누락 날짜의 섹터 수익률은 이후 수집 데이터로 재구성되며 당시 관찰 신호는 생성하지 않음.
기존 백테스트는 고정. 수급/모의투자 미연결. 현재 구성 91종목 고정. 최근 145일 가격 부족 종목은 관찰 제외.
