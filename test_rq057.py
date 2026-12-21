import unittest
from unittest.mock import patch,Mock
import pandas as pd
from rotation_plus import flow_rows,aggregate
class Test(unittest.TestCase):
 def test_integration_and_zero(self):
    r=Mock(status_code=200); r.json.return_value={'rows':[{'bizdate':'20261221','foreignerPureBuyQuant':0,'organPureBuyQuant':-2}]}
    b=pd.DataFrame({'close':[100],'volume':[10]},index=['2026-12-21']); diag=[]
    with patch('data_fetcher.http_get',return_value=r) as get:
        out=flow_rows('001','s',b,'2026-12-21',diag)
    self.assertIn('front-api/stock/domestic/integration',get.call_args_list[0].args[0]); self.assertEqual(out[0]['foreign'],0);self.assertEqual(out[0]['institution'],-200)
 def test_block(self):
    r=Mock(status_code=429); diag=[]
    with patch('data_fetcher.http_get',return_value=r) as get:
        self.assertEqual(flow_rows('001','s',pd.DataFrame(),'2026-12-21',diag),[])
    self.assertEqual(get.call_count,1);self.assertIn('429',diag[0]['attempts'][0])
 def test_coverage(self):
    rows=[dict(date='2026-12-21',code=c,sector='s',foreign=0,institution=1,turnover=100) for c in ['1','2']]
    x=aggregate(rows,[('s','1'),('s','2')],['2026-12-21'],'2026-12-21');self.assertEqual(x[0]['foreign_pct'],0);self.assertIsNone(x[1]['foreign_pct'])
