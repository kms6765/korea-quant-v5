import unittest
from pathlib import Path
import pandas as pd
import numpy as np
from rq100 import heat,annotate,CLOSED
class Research(unittest.TestCase):
 def test_heat(self):
    v=pd.DataFrame(1.,index=range(60),columns=range(19))
    def calc():
        return heat(v.rename_axis('date').reset_index().melt('date',var_name='sector',value_name='return5'))
    self.assertEqual(calc().iloc[-1,1],100)
    v.iloc[0,:3]=np.nan
    self.assertTrue(pd.isna(calc().iloc[-1,1]))
 def test_peers(self):
    b={k:pd.DataFrame({'close':[100.]*26+[v,1.]}) for k,v in zip('abc',[95,110,120])}
    signals=pd.DataFrame([{'종목코드':'a','신호일':26}])
    v=annotate(signals,b,dict.fromkeys(b,'S')).iloc[0]
    self.assertAlmostEqual(v['동료 5일(%)'],15)
    self.assertEqual(v['동료 상승률(%)'],100)
    self.assertEqual(v['조정 전 순위'],'1/3')
    self.assertEqual(v['초기 눌림'],'해당 없음')
    b['b'].loc[25,'close']=np.nan
    self.assertTrue(pd.isna(annotate(signals,b,dict.fromkeys(b,'S')).iloc[0]['동료 5일(%)']))
 def test_results(self):
    p=Path(__file__).parent/'rotation_data'
    r=pd.read_csv(p/'rq100_rotation.csv')
    self.assertFalse(r.date.isin(CLOSED).any())
    self.assertFalse(r.duplicated(['date','sector']).any())
    h=pd.read_csv(p/'rq100_hold.csv')
    self.assertEqual(h[h.구간=='검증'].청산수.tolist(),[29,11,10,10])
