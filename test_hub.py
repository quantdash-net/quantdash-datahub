import unittest, hub, sqlite3
from unittest.mock import Mock
from types import SimpleNamespace
from datetime import date


class Test(unittest.TestCase):
    def test_resume(self):
        c = sqlite3.connect(":memory:")
        hub.init(c)
        q = Mock()
        d = hub.pd.DataFrame([next(hub.samples())[3:]], columns=hub.cols)
        q.klines.get.return_value = d
        args = (
            c,
            q,
            ["600519.SH"],
            SimpleNamespace(
                period="1d", adjust="none", refresh=False, batch=1, pause=0
            ),
            hub.ZoneInfo("Asia/Shanghai"),
            date(2025, 3, 3),
            date(2025, 3, 3),
        )
        self.assertFalse(hub.sync(*args))
        hub.sync(*args)
        q.klines.get.assert_called_once()
        with self.assertRaises(ValueError):
            hub.ingest(c, "x", "1d", "none", d.assign(low=200), 0, 10**14, "x")
