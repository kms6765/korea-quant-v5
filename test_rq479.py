import unittest
import pandas as pd
from rq479 import sequence
class Wave(unittest.TestCase):
 def setUp(self):
  self.f=pd.DataFrame(-2.,index=range(8),columns=list('abcdefghijklmnopqrs'))
  self.f.iloc[0,:4]=-1.
  self.a=self.f*0
  self.a.iloc[1,0]=1.
  self.a.iloc[2,0]=1.1
  self.a.iloc[3,1]=2.
  self.a.iloc[4,[0,2]]=3.
 def test_order(self):
  z=sequence(self.f,self.a)
  self.assertEqual(z[1]['waves'],[])
  self.assertEqual([v['sectors'] for v in z[4]['waves']],[['a'],['b'],['c']])
  self.assertEqual(z[4]['fresh'],['a','c'])
  self.assertNotIn('start',z[6])
 def test_past(self):
  for i in range(1,9):
   self.assertEqual(sequence(self.f[:i],self.a[:i])[i-1],sequence(self.f,self.a)[i-1])
 def test_gap(self):
  self.f.iloc[3,3]=float('nan')
  self.assertNotIn('start',sequence(self.f,self.a)[4])
 def test_pool(self):
  self.f.iloc[1,0]=0
  self.assertEqual(sequence(self.f,self.a)[2]['waves'],[])
