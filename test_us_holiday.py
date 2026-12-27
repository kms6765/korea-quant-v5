import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import pandas as pd
import us_holiday as u

def clock(day):
    return pd.Timestamp('2026-12-'+day+' 07:30',tz='Asia/Seoul')

def fixture():
    idx=pd.DatetimeIndex(u.xc.get_calendar('XNYS').schedule.loc['2026-09-01':'2026-12-24','close'])
    syms={s for cfg in u.US_SECTOR_CONFIG.values() for s,_ in cfg['leaders']}|{'SPY'}
    return {s:pd.Series(.2,index=idx) for s in syms}

class Storage:
    raw=None
    def check(self):pass
    def req(self,method,path):
        return SimpleNamespace(status_code=200 if self.raw else 404,content=self.raw)
    def put(self,path,raw,mime):
        assert path=='us-only/v1/2026-12-24.json'
        assert not self.raw
        self.raw=raw
        return raw,True

class TestHoliday(unittest.TestCase):
    def test_routes(self):
        for day in ['25','26','27']:
            self.assertTrue(u.route('scan',clock(day),''))
            self.assertEqual(u.fmt(u.expected_us_close(clock(day))),'2026-12-25 03:00 KST')
        for day in ['24','28']:
            self.assertFalse(u.route('scan',clock(day),''))
            self.assertTrue(u.route('us',clock(day),''))
        for mode in ['check','compact']:
            self.assertFalse(u.route(mode,clock('25'),''))
    def test_replay_and_duplicate(self):
        r=Storage()
        a=u.publish(r,clock('25'),{},lambda t,c:u.calculate(fixture(),t))
        self.assertEqual(len(a['rows']),19)
        b=u.publish(r,clock('27'),{},lambda t,c:self.fail('duplicate'))
        self.assertEqual(a,b)
    def test_stale(self):
        h=fixture()
        h['SPY']=h['SPY'].iloc[:-1]
        with self.assertRaisesRegex(ValueError,'SPY missing'):
            u.calculate(h,clock('25'))
    def test_incomplete(self):
        r=Storage()
        with self.assertRaisesRegex(ValueError,'Incomplete US sectors'):
            u.publish(r,clock('25'),{},lambda t,c:u.calculate({'SPY':fixture()['SPY']},t))
        self.assertIsNone(r.raw)
    def test_workflow(self):
        import os,textwrap
        src=(Path(__file__).parent/'.github/workflows/quant-checkpoint.yml').read_text()
        code=textwrap.dedent(src.split("python - <<'PY'\n")[1].split('\n          PY')[0])
        with patch.dict(os.environ,QUANT_RUN_MODE='us'),patch('us_holiday.main') as us,patch('scheduled_checkpoint.main') as kr,patch('ledger_store.open_store') as store:
            exec(code,{})
            us.assert_called_once()
            kr.assert_not_called()
            store.assert_not_called()
