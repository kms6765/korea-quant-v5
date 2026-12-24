import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import rotation_paper_refresh as paper
from rotation_refresh import session,checked_indices

class PaperFix(unittest.TestCase):
    def setUp(self):
        self.day,self.cal=session(pd.Timestamp('2026-12-24 08:54',tz='Asia/Seoul'))
        self.assertEqual(self.day,'2026-12-23')
        self.days=self.cal.sessions_in_range('2026-10-01',self.day).strftime('%Y-%m-%d')
        self.s=pd.Series(100.,index=self.days)
        self.s.iloc[-1]=105.
        self.alt=pd.DataFrame({'종가':self.s.values*100},index=pd.to_datetime(self.days))
        self.gap=self.s.copy()
        self.gap.iloc[-2]=float('nan')

    def run_paper(self,root,alt):
        (root/'plus').mkdir()
        for d in self.days[-3:]:
            (root/'plus'/(d+'.json')).write_text('{"candidates":[]}')
        (root/'universe.json').write_text('[]')
        with patch.object(paper,'ROOT',root),patch.object(paper,'session',return_value=(self.day,self.cal)),patch.object(paper,'index',side_effect=[self.s,self.gap]),patch('rotation_refresh.fetch_naver_ohlcv',return_value=alt):
            paper.main()

    def test_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.run_paper(root,self.alt)
            data=json.loads((root/'paper'/'2026-12-23.json').read_text())
            self.assertAlmostEqual(data['benchmark_pct'],5)
            self.assertEqual([x['date'] for x in data['equity'][:3]],list(self.days[-3:]))
            self.assertEqual(len(data['accounts']),6)

    def test_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaisesRegex(ValueError,'KOSDAQ 2026-12-22'):
                self.run_paper(root,None)
            self.assertFalse((root/'paper').exists())

    def test_no_future_scale(self):
        with patch('rotation_refresh.fetch_naver_ohlcv',return_value=self.alt):
            with self.assertRaisesRegex(ValueError,'KOSPI 2026-12-22'):
                checked_indices(self.gap.tail(3).to_frame('KOSPI'),self.days[-3:],self.day,paper=True)
