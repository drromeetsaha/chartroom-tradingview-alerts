"""29 Nov: the bot token must never reach a log line, a traceback or the webhook's answer. Made-up token, libraries stubbed."""
import os, subprocess, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAKE = "123456789:" + "A" * 35
CHILD = r'''
import sys, types, threading, logging, datetime, time
from unittest.mock import MagicMock
sys.path.insert(0, sys.argv[1])
tok = sys.argv[2]
err = "Max retries exceeded with url: /bot" + tok + "/sendMessage"
def down(*a, **k): raise ConnectionError(err)
class Flask:
    def __init__(self, *a): pass
    def route(self, *a, **k): return lambda f: f
req = MagicMock(method="POST", headers={}, args={})
req.get_data.return_value = "hello"
req.get_json.return_value = None
req.form.to_dict.return_value = {}
tb = types.ModuleType("telebot"); tb.TeleBot = lambda token: MagicMock(send_message=down)
fl = types.ModuleType("flask"); fl.Flask = Flask; fl.request = req
tz = types.ModuleType("pytz"); tz.timezone = lambda name: datetime.timezone.utc
sys.modules.update(telebot=tb, flask=fl, pytz=tz)
time.sleep = lambda s: None
import tradingview_bot as T
body, code = T.receive_alert()
assert code == 500 and tok not in body["message"] and "bot<token>" in body["message"], code
req.get_data.side_effect = down
body, code = T.receive_alert()
assert code == 400 and tok not in body["message"] and "bot<token>" in body["message"], code
T.CHARTINK_KEY = "k"
req.get_json.return_value = {"value1": "Scan", "value2": "ABC - 1"}
req.get_json.side_effect = None
body, code = T.receive_chartink("k")
assert code == 500 and tok not in body["message"] and "bot<token>" in body["message"], code
logging.getLogger("x").error(err)
t = threading.Thread(target=down); t.start(); t.join()
print("answers masked")
down()
'''
with tempfile.TemporaryDirectory() as tmp:
    r = subprocess.run([sys.executable, "-I", "-c", CHILD, REPO, FAKE], env=dict(os.environ, BOT_TOKEN=FAKE, DATA_DIR=tmp), cwd=tmp,
                       capture_output=True, text=True, timeout=60)
out = r.stdout + r.stderr
assert FAKE not in out and "A" * 35 not in out, "token printed"
assert "answers masked" in r.stdout and "bot<token>" in r.stdout, out[-2000:]
assert r.returncode == 1 and "Exception in thread" in r.stderr and r.stderr.count("bot<token>") >= 3, out[-2000:]
print("hide token test passed")
