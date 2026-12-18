import pandas as pd
import numpy as np
from rotation_research import rotation

def test_prefix_and_missing():
    dates=pd.date_range('2024-01-01',periods=60).strftime('%Y-%m-%d'); bars={k:pd.DataFrame({'close':100*np.cumprod(np.full(60,1.01))},index=dates) for k in ['a','b','c']}; idx=pd.DataFrame({'KOSPI':100.,'KOSDAQ':100.},index=dates); sec={'a':'S','b':'S','c':'T'}
    full=rotation(bars,sec,idx); short=rotation({k:v.iloc[:40] for k,v in bars.items()},sec,idx.iloc[:40]); pd.testing.assert_frame_equal(full[full.date<=dates[39]].reset_index(drop=True),short.reset_index(drop=True)); assert full[full.sector=='T'].daily.isna().all(); assert full[(full.sector=='S') & (full.date==dates[-1])].rs20.iloc[0]>0
