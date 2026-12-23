from pathlib import Path
import pandas as pd
import unittest
from rotation_refresh import session

class RefreshTime(unittest.TestCase):
    def test_schedule(self):
        text=(Path(__file__).parent/'.github/workflows/rotation-plus.yml').read_text()
        self.assertIn("cron: '0 8 * * 1-5'",text)
        self.assertNotIn("cron: '0 10 * * 1-5'",text)

    def test_session(self):
        for stamp,expected in [('2026-12-23 16:59:59+09:00','2026-12-22'),
                               ('2026-12-23 17:00+09:00','2026-12-23'),
                               ('2026-12-23 08:00Z','2026-12-23'),
                               ('2026-12-26 17:00+09:00','2026-12-24')]:
            with self.subTest(stamp=stamp):
                self.assertEqual(session(pd.Timestamp(stamp))[0],expected)
