"""8 Dec: URL keys are compared in constant time; non-ASCII must give 404, not a crash. Made-up keys, libraries stubbed."""
import os, subprocess, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHILD = r'''
import sys, types, datetime
from unittest.mock import MagicMock
sys.path.insert(0, sys.argv[1])
class Flask:
    def __init__(self, *a): pass
    def route(self, *a, **k): return lambda f: f
req = MagicMock(method="GET", headers={}, args={})
req.get_data.return_value = ""
tb = types.ModuleType("telebot"); tb.TeleBot = lambda token: MagicMock()
fl = types.ModuleType("flask"); fl.Flask = Flask; fl.request = req
tz = types.ModuleType("pytz"); tz.timezone = lambda name: datetime.timezone.utc
sys.modules.update(telebot=tb, flask=fl, pytz=tz)
import tradingview_bot as T
T.WEBHOOK_KEY, T.CHARTINK_KEY = "good-key", "other-key"
for view, key in ((T.receive_alert, "good-key"), (T.receive_chartink, "other-key")):
    assert view(key)[1] == 200
    for bad in ("wrong", "", "kéy", "कुंजी", "\ud800"):
        assert view(bad)[1] == 404, ascii(bad)
assert T.receive_alert()[1] == 200  # keyless address unchanged
print("key test passed")
'''
with tempfile.TemporaryDirectory() as tmp:
    r = subprocess.run([sys.executable, "-I", "-B", "-c", CHILD, REPO], env=dict(os.environ, BOT_TOKEN="123456789:" + "A" * 35, DATA_DIR=tmp, REQUIRE_KEY=""),
                       cwd=tmp, capture_output=True, text=True, timeout=60)
assert r.returncode == 0 and "key test passed" in r.stdout, (r.stdout + r.stderr)[-4000:]
print("key test passed")
