import json,unittest,tempfile
from pathlib import Path
import pandas as pd
import numpy as np
from rq228 import CAP, RULES, state, stock_history, html, archive
from rotation_refresh import publish

class ObservationTest(unittest.TestCase):
    def test_states(self):
        self.assertEqual(state(-CAP,-1.1),'진한 파랑↘')
        self.assertEqual(state(1,-1),'흰색→')
        self.assertEqual(state(np.nan,1),'')
        self.assertEqual(RULES[(state(5,1),state(6,2))],'상승 재개')
        self.assertEqual(RULES[(state(-5,-2),state(-13,-3))],'과매도')

    def test_window(self):
        idx=pd.bdate_range('2024-01-01',periods=150).strftime('%Y-%m-%d')
        bars={}
        for k,v in [('A',1.01),('B',1.002)]:
            close=100*v**np.arange(150)
            bars[k]=pd.DataFrame(dict(close=close,open=close,volume=100.),index=idx)
        bars['A'].loc[idx[-6],'volume']=700
        bars['A'].loc[idx[-2],'volume']=10000
        r=pd.DataFrame(dict(date=idx,sector='S',return5=2.,daily=.4))
        meta={'A':('a','S'),'B':('b','S')}
        g=stock_history(bars,meta,r)
        a=g[g.code=='A'].set_index('date')
        self.assertEqual(a.loc[idx[-1],'amount'],5)
        self.assertEqual(a.loc[idx[-1],'wins'],24)
        self.assertTrue(pd.isna(a.loc[idx[124],'wins']))
        before=stock_history({k:v.iloc[:-2] for k,v in bars.items()},meta,r.iloc[:-2])
        pd.testing.assert_frame_equal(a.loc[:idx[-3]],before[before.code=='A'].set_index('date'))
        self.assertNotIn(idx[-1],html(r.iloc[:-2],g))

    def test_saved(self):
        root=Path(__file__).parent/'rotation_data'
        f=archive(root)
        self.assertFalse(f.duplicated(['date','code']).any())
        self.assertEqual(f.code.nunique(),91)
        self.assertEqual(f.sector.nunique(),19)
        self.assertEqual(f.date.nunique(),800)

    def test_publish(self):
        with tempfile.TemporaryDirectory() as folder:
            w=pd.DataFrame()
            w.attrs['observations']=[dict(code='000001')]
            publish(Path(folder),'2026-12-23',pd.DataFrame([dict(sector='S')]),w)
            data=json.loads((Path(folder)/'live/2026-12-23.json').read_text())
            self.assertEqual(data['observations'],w.attrs['observations'])
