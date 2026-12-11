Korea Quant V9.4.1 — Deployment Integrity Hotfix

원인: 이름이 V940인 업로드 검증 ZIP의 manifest 및 모든 버전 지정 CSV가 V930이었고 persistence_status가 없었음. 실제 배포 파일 혼용/캐시 여부는 확인 불가.
1. 압축 해제 후 V9.4.1 폴더 안의 파일을 저장소 루트에 한 번의 commit으로 업로드. release_contract.py, release_manifest_v941.json, app.py, export_bundle.py, v5_cloud_scanner.py, ledger_store.py 모두 포함. requirements.txt도 유지.
2. 기존 .gitignore, ETF 이력 CSV, Streamlit Secrets, 모의계좌 DB 보존. 기존 로컬 모의계좌가 있다면 재배포 전에 백업. V930의 고정 전략과 저장소 KEY/스키마는 변경하지 않음. README_V9.4.0.txt의 저장 설정 계속 사용.
3. Streamlit 앱 Manage app → Reboot app, 앱 상단 V9.4.1 확인, 시세·점수 재스캔. 오류에 파일명이 표시되면 해당 파일을 새 ZIP의 파일로 덮어쓰고 재부팅. 직접 소스를 수정하면 릴리스 명세와 불일치하므로 이 배포용 ZIP의 파일을 그대로 사용.
4. 데이터 상태 · 전체 검증 ZIP에서 배포 일치 확인 및 저장 상태 확인. 저장소 비밀번호는 기존 Secrets에 QUANT_LEDGER_PASSWORD로 설정. 계좌가 없을 때만 전진 검증 탭에서 초기화. 인증하지 않아도 persistence_status_v941.csv 포함, 계좌 상세 데이터는 인증 후만 포함.
5. 새 Korea_Quant_V941_Review.zip 내 manifest.txt version=V9.4.1, release_info.json, persistence_status_v941.csv 확인. 기존 데이터에 새 버전을 덧씌우지 않음.
6. 검사: 배포 소스 해시(개행 정규화), 로드된 핵심 모듈 릴리스, 스캔 릴리스 및 캐시 키, ZIP 필수 파일/버전/스캔 시각. 이전 모듈을 잘못 사용하면 신규 기록 및 정상 ZIP 다운로드를 차단. 앱 자체가 구버전이면 이 검사기가 실행되지 않으므로 화면 버전도 반드시 확인.
7. 외부 Supabase/Actions 실제 연결 및 Streamlit Cloud 브라우저 미검증. V9.5.0 배점 연구는 저장 기능 실제 배포 검증 뒤 진행. 기존 투자 성과, 가격 데이터, 점수 산식 변경 없음.
