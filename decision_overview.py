"""Read-only integration of existing scan evidence. Never changes rank, plans or orders."""
from collections import defaultdict, Counter
from entry_review import number, truth


def clean(x):
    if x is None or str(x).strip().lower() in {"", "nan", "nat", "none", "<na>"}: return None
    return str(x).strip()


def code(x):
    s=clean(x)
    return s.zfill(6) if s and s.isdigit() else s


def flag(x):
    s=clean(x)
    if s is None:return None
    if s.lower() in {"true","1","1.0","yes"}:return True
    if s.lower() in {"false","0","0.0","no"}:return False
    return None


def label(x):
    return "충족" if x is True else "미충족" if x is False else "미산정"


def build_decision_overview(stocks,patterns,sector_rows,supply_rows,regime,market_risk,market_known,quality):
    by_pattern=defaultdict(list)
    for r in patterns:
        by_pattern[code(r.get("종목코드"))].append(r)
    sectors={r.get("섹터"):r for r in sector_rows}
    supplies={code(r.get("종목코드")):r for r in supply_rows}
    result=[]
    market="위험 경보" if flag(market_risk) is True else "정상" if flag(market_known) is True and flag(market_risk) is False else "미확인"
    for r in stocks:
        c=code(r.get("종목코드")); day=clean(r.get("기준일")); f=supplies.get(c,{})
        flowday=clean(f.get("수급기준일")) or clean(r.get("수급기준일")); strength=number(f.get("합산3일_거래량대비_%"))
        aligned=bool(day and flowday==day and clean(f.get("가격기준일"))==day and strength is not None)
        supply="동일일 순매수" if aligned and strength>0 else "동일일 비양수" if aligned else "이전 수급 · 배점 참고" if day and flowday and flowday<day else "수급 미산정/기준일 불일치"
        rows=[x for x in by_pattern[c] if day and clean(x.get("가격기준일"))==day]
        complete=len(rows)==4 and len({x.get("전략") for x in rows})==4
        matched=[x for x in rows if x.get("패턴상태")=="패턴 충족"]
        passed=[x for x in matched if x.get("전략검토상태")=="연구조건 충족"]
        old=flag(r.get("홈진입후보")); us=sectors.get(r.get("섹터"),{})
        e,b=flag(us.get("ETF강세")),flag(us.get("대표기업강세"))
        signal="동시강세" if e is True and b is True else "ETF만 강세" if e is True and b is False else "대표기업만 강세" if b is True and e is False else "둘 다 미충족" if e is False and b is False else "일부/전체 미산정"
        known_us=number(r.get("미국섹터배점12")) is not None and r.get("미국배점품질")=="일봉/분봉 기반"
        blockers=[]
        if quality!="PASS" and quality!="WARN":blockers.append("데이터 진단 오류/미확인")
        if market!="정상":blockers.append("시장 "+market)
        if not aligned or strength<=0:blockers.append(supply)
        if not known_us:blockers.append("미국 최신 일봉/분봉 배점 미확인")
        if not complete:blockers.append("패턴 평가 4종 미확인")
        if old is not True:blockers.append("기존 진입: "+(clean(r.get("진입검토상태")) or "미산정"))
        if not passed:blockers.append("신규 패턴 연구조건 미충족/미확인")
        status="양쪽 연구조건 확인" if not blockers else "패턴 관찰" if matched else "기존 조건 별도 확인" if old is True else "진입 검토 보류"
        result.append({"종목코드":c,"종목명":r.get("종목명"),"섹터":r.get("섹터"),"가격기준일":day,"수급기준일":flowday,"시장국면":regime.get("시장국면"),"국면판정기준일":regime.get("판정기준일"),"시장상태":market,"미국신호":signal,"ETF강세":label(e),"대표기업강세":label(b),"미국배점품질":r.get("미국배점품질"),"미국섹터배점12":number(r.get("미국섹터배점12")),"국내섹터배점8":number(r.get("국내섹터배점8")),"미반영연구점수":number(us.get("미반영연구점수")),"수급상태":supply,"당일수급확인":aligned,"당일3일수급강도_%":strength if aligned else None,"기술점수60":number(r.get("기술점수60")),"기존종합점수":number(r.get("통합점수")),"기존진입조건통과":old,"기존진입검토":r.get("진입검토상태"),"기존진입사유":r.get("진입검토사유"),"패턴평가수":len(rows),"충족패턴":" · ".join(str(x["전략"]) for x in matched) or ("없음" if complete else "미산정"),"충족패턴수":len(matched),"신규연구조건수":len(passed),"패턴위험사유":" / ".join(str(x.get("전략"))+": "+str(x.get("전략검토사유") or "미확인") for x in matched),"통합검토상태":status,"통합보류사유":" · ".join(dict.fromkeys(blockers)) or "양쪽 연구 기준 확인 · 매수 승인 아님","실제배점반영":False,"자동매매":False})
    count=Counter(r["통합검토상태"] for r in result)
    return {"decision_rows":result,"decision_summary":[{"상태":k,"종목수":count[k]} for k in ("양쪽 연구조건 확인","패턴 관찰","기존 조건 별도 확인","진입 검토 보류")],"decision_status":"읽기 전용 통합 표시 · 기존 점수/모의계좌/진입판정 불변 · 별도 매매 승인 없음"}
