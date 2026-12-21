import unittest
import pandas as pd
from rotation_dashboard import build
class Test(unittest.TestCase):
 def test_missing(self):
    s,c=build(pd.DataFrame([dict(sector='s',phase='주도',daily=6,return5=2,momentum=1)]),{})
    self.assertEqual(s.iloc[0]['수급'],'미확보');self.assertTrue(c.empty)
 def test_candidate(self):
    _,c=build(pd.DataFrame(),{'candidates':[{'전략기준가':100,'전략손절가':95,'전략저항목표':110,'weight':.05,'flow':False,'us':None}]})
    self.assertAlmostEqual(c.iloc[0]['비용반영 손익비'],.0967/.0533);self.assertEqual(c.iloc[0]['수급'],'미충족')
 def test_zero(self):
    s,_=build(pd.DataFrame([dict(sector='s',phase='주도',daily=0,return5=0,momentum=0)]),{'flows':[dict(sector='s',period=5,foreign_pct=0,institution_pct=1,coverage=1)]})
    self.assertEqual(s.iloc[0]['수급'],'동반 순매수 아님')
