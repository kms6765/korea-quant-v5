import unittest
from unittest.mock import patch
import pandas as pd
import numpy as np
from rotation_refresh import checked_indices
from rotation_research import rotation

class Coverage(unittest.TestCase):
    def setUp(self):
        self.ds=pd.bdate_range('2026-05-01',periods=160).strftime('%Y-%m-%d')
        self.idx=pd.DataFrame(dict(KOSPI=3000.+np.arange(160),KOSDAQ=800.),index=self.ds)
    def check(self,x):
        return checked_indices(x,self.ds,self.ds[-1])
    @patch('rotation_refresh.fetch_naver_ohlcv')
    def test_old_gap(self,get):
        x=self.idx.copy()
        x.iloc[-86,0]=np.nan
        bars={k:pd.DataFrame({'close':np.arange(160)+10.},index=self.ds) for k in 'ab'}
        def result(i):
            return rotation(bars,dict(a='S',b='S'),i).tail(60)
        pd.testing.assert_frame_equal(result(self.check(x)),result(self.idx))
        get.assert_not_called()
    @patch('rotation_refresh.fetch_naver_ohlcv')
    def test_same_day_recovery(self,get):
        x=self.idx.copy()
        x.iloc[-5,0]=np.nan
        for factor in (1,100):
            get.return_value=pd.DataFrame({'종가':self.idx.KOSPI.values*factor},index=pd.to_datetime(self.ds))
            pd.testing.assert_frame_equal(self.check(x),self.idx)
        get.return_value.iloc[-2,0]*=2
        with self.assertRaisesRegex(ValueError,'KOSPI '+self.ds[-5]):
            self.check(x)
    @patch('rotation_refresh.fetch_naver_ohlcv',return_value=None)
    def test_no_fabrication(self,get):
        x=self.idx.copy()
        x.iloc[-27,1]=0
        self.assertTrue(pd.isna(self.check(x).iloc[-27,1]))
        for n in (26,1):
            y=x.copy()
            y.iloc[-n,1]=np.nan
            with self.assertRaisesRegex(ValueError,'KOSDAQ '+self.ds[-n]):
                self.check(y)
