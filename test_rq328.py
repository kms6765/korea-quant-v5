import unittest
from pathlib import Path
import pandas as pd
import numpy as np
from rq328 import rank_rows,features,capture,track
from rq228 import archive
import exchange_calendars as xc

class Test328(unittest.TestCase):
    def test_ranks(self):
        x=pd.DataFrame(dict(date=['d']*4,sector=['s']*4,pattern=['과매도']*4,
                            pre60=[10,0,0,None],gap20=[10,1,1,0],dropAmt=[0,5,5,6]))
        y=rank_rows(x)
        self.assertEqual(y.peerRank[:3].tolist(),[3,1,1])
        self.assertTrue(pd.isna(y.peerRank.iloc[3]))
        self.assertTrue(pd.isna(rank_rows(x.iloc[:1]).peerRank.iloc[0]))
        self.assertTrue(rank_rows(x.assign(pattern='')).relative.isna().all())
        self.assertEqual(rank_rows(x.assign(pattern='상승 재개')).peerRank.iloc[0],1)

    def test_frozen(self):
        cal=xc.get_calendar('XKRX')
        dates=cal.sessions_in_range('2026-10-01','2026-12-21').strftime('%Y-%m-%d')
        day='2026-12-03'
        rows=pd.DataFrame(dict(code=['a','b','c'],sector=['S']*3,pattern=['초기 반등']*3,peerRank=[1,1,3]))
        clean={k:pd.DataFrame(dict(open=100.,close=100.+10*i),index=dates) for i,k in enumerate(rows.code)}
        def rec(d,hour):
            return capture(d,rows,clean,cal,pd.Timestamp(hour,tz='Asia/Seoul'))
        self.assertFalse(rec(day,'2026-12-04 09:01')['signals'])
        self.assertFalse(rec(day,'2026-12-03 16:59')['signals'])
        one=rec(day,'2026-12-03 17:00')
        self.assertEqual(len(one['signals']),1)
        nxt='2026-12-09'
        two=rec(nxt,'2026-12-10 12:00')
        data={day:one,nxt:two}
        self.assertTrue(track(data,day).status.eq('대기').all())
        r=track(data,nxt)
        self.assertEqual(r.end.iloc[1],'2026-12-08')
        self.assertAlmostEqual(r.net.iloc[1],4.67)
        self.assertAlmostEqual(r.excess.iloc[1],-5)
        del two['quotes']['2026-12-04']
        self.assertEqual(track(data,nxt).status.iloc[1],'가격 누락')

    def test_saved(self):
        root=Path(__file__).parent/'rotation_data'
        a=archive(root)
        x=a.query("date=='2026-12-03' and code=='018670'").iloc[0]
        self.assertEqual(x.peerRank,1)
        self.assertEqual(x.relative,100)
        self.assertEqual(x.pattern,'상승 재개')
        self.assertTrue(a[a.date>'2026-12-14'].corr60.isna().all())

    def test_history(self):
        dates=pd.bdate_range('2024-01-01',periods=80).strftime('%Y-%m-%d')
        clean={'a':pd.DataFrame(dict(close=np.arange(100.,180.),volume=1.),index=dates)}
        idx=pd.DataFrame(dict(KOSPI=clean['a'].close),index=dates)
        rot=pd.DataFrame(dict(daily=1.,sector='s',date=dates))
        x=features(clean,[('s','a','.KS','A')],idx,rot)
        self.assertAlmostEqual(x.gap20.iloc[-1],100*(179/159-1))
        self.assertAlmostEqual(x.pre60.iloc[-1],100*(174/114-1))
        self.assertAlmostEqual(x.corr60.iloc[-1],1,places=6)
        self.assertTrue(x.peerRank.isna().all())
        clean['a'].iloc[-1,0]=800
        y=features(clean,[('s','a','.KS','A')],idx,rot)
        pd.testing.assert_frame_equal(x.iloc[:-1],y.iloc[:-1])
        self.assertTrue(pd.isna(y.gap20.iloc[-1]))
