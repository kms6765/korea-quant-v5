"""V10 operation evidence, separate from research and trading policies."""
import hashlib
import pandas as pd
from forward_research import dump_state, CONFIGS, VERSION
from entry_review import truth

MODULE_RELEASE = 'V10.0.0'

def persistence_record(*, configured, authorized, backend=None, revision=None, state=None, message='', read_ok=False, checkpoint_ok=False, attempted=False, checked_at=None):
    # No account information may be returned for unauthenticated requests.
    if not configured: phase='비밀번호 설정 필요'
    elif not authorized: phase='인증 필요'
    elif not read_ok: phase='저장소 확인 실패'
    elif state is None: phase='미초기화' if checkpoint_ok else '저장소 확인 실패'
    elif not checkpoint_ok: phase='저장/정산 보류'
    elif '동일 스캔' in message or '이전 캐시' in message: phase='기존 기록 조회'
    else: phase='계좌 연결됨'
    visible=bool(authorized and read_ok and state is not None)
    scans=state['observations'] if visible else []
    return {'상태':message,'운영상태':phase,'비밀번호설정':bool(configured),'인증완료':bool(authorized),
            '저장소조회확인':bool(authorized and read_ok),'기록처리확인':bool(authorized and checkpoint_ok),
            '저장방식':backend if authorized and backend else None,'기록버전':revision if authorized and read_ok else None,
            '계좌초기화':(state is not None) if authorized and read_ok else None,
            '계좌수':len(state['accounts']) if visible else None,'전진관측수':len(scans) if visible else None,
            '대기수':sum(p['status']=='대기' for p in state['plans']) if visible else None,
            '보유수':sum(len(a['positions']) for a in state['accounts'].values()) if visible else None,
            '청산수':len(state['trades']) if visible else None,'마지막관측':scans[-1]['scan'] if scans else None,
            '마지막정산일':state['last_session'] if visible else None,'계좌정책':VERSION if visible else None,
            '원장SHA256':hashlib.sha256(dump_state(state)).hexdigest() if visible else None,
            '처리시도':bool(authorized and attempted),'상태확인시각':str(checked_at) if checked_at is not None else None}

def audit(data):
    stocks=data.get('kr_all',[]) or []; decisions=data.get('decision_rows',[]) or []
    fresh=data.get('us_freshness',[]) or []
    q=data.get('data_quality',{}) or {}; counts=q.get('요약',{}) or {}
    p=(data.get('persistence_status') or [{}])[0]
    def codes(rows):return [str(x.get('종목코드','')).zfill(6) for x in rows]
    def code_unique(rows):return len(set(codes(rows)))==len(rows) and '000000' not in codes(rows)
    def known(x):return x is not None and not pd.isna(x) and str(x).strip() not in ('','None','nan')
    def row(area,item,status,value,reason):return {'영역':area,'항목':item,'판정':status,'확인값':value,'근거/한계':reason}
    match=bool(stocks and decisions and code_unique(stocks) and code_unique(decisions) and set(codes(stocks))==set(codes(decisions)))
    score_match=False
    if match:
        m={c:r for c,r in zip(codes(stocks),stocks)}
        def eq(a,b):
            if not known(a) or not known(b):return not known(a) and not known(b)
            try:return abs(float(a)-float(b))<1e-8
            except (TypeError,ValueError):return False
        score_match=all(eq(m[c].get('통합점수'),r.get('기존종합점수')) for c,r in zip(codes(decisions),decisions))
    current=sum(truth(r.get('당일수급확인')) for r in decisions)
    us=sum(r.get('최신성상태')=='최신 확정 종가 확보' for r in fresh)
    state=data.get('forward_state'); auth=p.get('인증완료') is True
    ledger_ok=auth and state is not None and p.get('원장SHA256')==hashlib.sha256(dump_state(state)).hexdigest() and set(state['accounts'])==set(CONFIGS)
    return [row('데이터','원본 진단',q.get('전체판정','미확인'),f"PASS {counts.get('PASS','?')} / WARN {counts.get('WARN','?')} / FAIL {counts.get('FAIL','?')}",'기존 검사 · 수익성 검증 아님'),
            row('데이터','미국 확정 일봉/분봉','PASS' if fresh and us==len(fresh) else 'WARN' if fresh else '미확인',f'{us}/{len(fresh)}' if fresh else None,'공급원 기준 · 공식 거래소 독립 검증 아님'),
            row('데이터','동일일 수급','PASS' if decisions and current==len(decisions) else 'WARN' if decisions else '미확인',f'{current}/{len(decisions)}' if decisions else None,'전일 수급은 기존 배점 참고 · 현재 수급으로 간주 금지'),
            row('통합','종목코드 일대일 일치','PASS' if match else 'FAIL' if stocks and decisions else '미확인',f'{len(decisions)}/{len(stocks)}','스냅샷과 통합 판단 대상 대조'),
            row('통합','기존 점수 보존','PASS' if score_match else 'FAIL' if match else '미확인',len(decisions) if score_match else None,'통합점수와 통합 화면 기존종합점수 대조'),
            row('운영','저장소 상태','PASS' if p.get('운영상태') in ('계좌 연결됨','기존 기록 조회') else 'WARN',p.get('운영상태',p.get('상태','미확인')),'인증·초기화·기록 처리 구분 · 중복 조회는 새 정산 증거 아님'),
            row('운영','원장 내보내기','PASS' if ledger_ok else 'FAIL' if state is not None and '인증완료' in p else '미확인',len(state['accounts']) if ledger_ok else None,'인증된 계좌 원장의 해시 및 고정 계좌 구성 확인'),
            row('연구','미래 청산 표본','관측 중' if ledger_ok and state['trades'] else '미검증',len(state['trades']) if ledger_ok else None,'청산이 있어도 수익성 승인 아님 · 과거 재현과 분리'),
            row('연구','전체 100점 수익성','미검증',None,'과거 전체 점수/수급/뉴스 이력 부족 · 부분 연구만 가능'),
            row('운영','외부 예약 실행','미확인',None,'GitHub Actions 설정 및 실행 로그는 현재 스캔으로 확인 불가'),
            row('안전','실제 주문','미지원',None,'모의투자 전용 · 브로커 연동 없음')]
