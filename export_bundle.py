"""Single-scan, reproducible diagnostics export (no network)."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import pandas as pd
from score_policy import FIELDS

FLOW_COLS=('흐름미국추세점수','흐름추세상태','흐름미국5일상대_%p','흐름한국5일상대_%p','흐름격차Z','흐름미반영점수','흐름누적선택기간','흐름누적검증통과','흐름지연선택기간','흐름지연검증통과','흐름누적통과구간','흐름지연통과구간','흐름배점반영')

def lead_rows(links):
    rows=[]
    for info in links:
        base={'섹터':info.get('섹터'),**{k:info.get(k) for k in ('시차검증통과','시차유효일','시차신호상태','시차장기표본수','시차선행점수','시차잠정점수','시차관찰점수','ETF구성상태','ETF가중표본수',*FLOW_COLS,*FIELDS)}}
        rows.append({**base,'유형':'요약'})
        for r in info.get('시차일별검증',[]):
            for part in ('학습','검증'):
                rows.append({**base,'유형':'정확시차','시차':r['시차'],'구간':part,**r[part]})
        for key,label in (('시차누적검증','누적반응'),('시차워크포워드','워크포워드'),('흐름검증상세','흐름연구')):
            rows.extend({**base,'유형':label,**r} for r in info.get(key,[]))
    return rows

def build_zip(data):
    snapshot=pd.DataFrame(data.get('kr_all',[])).drop(columns=['점수상세'],errors='ignore')
    snapshot['스캔시각']=data.get('updated_at')
    quality=data.get('data_quality',{})
    frames={'quant_snapshot.csv':snapshot,'lead_lag_all_v865.csv':pd.DataFrame(lead_rows(data.get('us_links',[]))),
            'korea_quant_v865_issues.csv':pd.DataFrame(quality.get('문제목록',[]),columns=['영역','검사항목','현재값','기준','판정','상세','권장조치']) if not quality.get('문제목록') else pd.DataFrame(quality['문제목록']),
            'korea_quant_v865_all_checks.csv':pd.DataFrame(quality.get('검사결과',[])),
            'score_comparison_v865.csv':snapshot.reindex(columns=['섹터','종목코드','종목명','기준일','미국확정종가시각','미국종가잠정','미국추세배점5','미국확산배점3','미국시차배점2','미국미반영예약2','미국섹터배점12','기존미국배점12','기존통합점수','통합점수','신규기존점수차','기존최종우선순위','최종우선순위','점수커버리지_점','기존점수커버리지','미국흐름상태','위험주의'])}
    out=BytesIO()
    with ZipFile(out,'w',ZIP_DEFLATED) as z:
        for name,frame in frames.items(): z.writestr(name,frame.to_csv(index=False).encode('utf-8-sig'))
        z.writestr('manifest.txt',f"version=V8.6.5\nscan={data.get('updated_at')}\nExperimental flow ranking; no profit validation.\n")
    return out.getvalue()
