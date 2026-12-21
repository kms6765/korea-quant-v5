import unittest
import pandas as pd
from rotation_paper import simulate
from rotation_plus import aggregate
class Test(unittest.TestCase):
 def test_next_open_and_stop(self):
    d=['2026-12-21','2026-12-22']; b={'001':pd.DataFrame([[100,110,90,100],[100,120,80,105]],index=d,columns=['open','high','low','close'])}; s={d[0]:[dict(code='001',stop=95,target=110,strategies=['A'])]}; x=simulate(s,b,d); self.assertEqual(len(x['accounts']),6); self.assertEqual(x['trades'][0]['entry'],d[1]); self.assertEqual(x['trades'][0]['reason'],'stop'); self.assertLess(x['accounts'][0]['return_pct'],0); self.assertEqual(x['accounts'][1]['return_pct'],0)
 def test_no_future(self):
    d=['2026-12-21']; x=simulate({d[0]:[dict(code='001',strategies=['B'])]}, {},d); self.assertEqual(x['trades'],[])
 def test_missing(self):
    with self.assertRaises(ValueError):simulate({'a':[dict(code='001',strategies=['B'])]}, {},['a','b'])
 def test_flow_missing(self):
    x=aggregate([], [('s','1'),('s','2')],['2026-12-21'],'2026-12-21');self.assertIsNone(x[0]['foreign_pct'])
if __name__=='__main__':unittest.main()
