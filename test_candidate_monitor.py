import pandas as pd
import pytest
from candidate_monitor import index_frame,preview
from io import BytesIO
from zipfile import ZipFile

def test_index_seed():
    p=index_frame(); assert len(p)==800 and str(p.index[-1].date())=='2026-12-14'

def test_duplicate_index():
    b=BytesIO()
    with ZipFile(b,'w') as z:z.writestr('indices.csv','Date,market,Close\n2026-12-14,KOSPI,1\n2026-12-14,KOSPI,1\n2026-12-14,KOSDAQ,1\n')
    with pytest.raises(ValueError):index_frame(b.getvalue())

def test_naive_timestamp_rejected():
    with pytest.raises(ValueError):preview({'updated_at':'2026-12-15 08:45:00'},index_frame())
