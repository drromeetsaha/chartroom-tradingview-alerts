"""20 Dec: Chartink/TradingView delivery state. Rows are reserved only when really sent; dry runs reserve nothing; a definite
Telegram rejection frees the row; a timeout keeps it reserved (never replayed) and survives a restart; truncated rows stay free.
Made-up keys and token, Telegram mocked, no network. Each 'restart' is a fresh child process sharing one DATA_DIR."""
import os, subprocess, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHILD = r'''
import sys, types, datetime, threading, json
from unittest.mock import MagicMock
sys.path.insert(0, sys.argv[1])
scenario = sys.argv[2]
class Flask:
    def __init__(self, *a): pass
    def route(self, *a, **k): return lambda f: f
req = MagicMock(method="POST", headers={}, args={})
req.get_data.return_value = ""
req.form.to_dict.return_value = {}
tb = types.ModuleType("telebot"); tb.TeleBot = lambda token: MagicMock()
fl = types.ModuleType("flask"); fl.Flask = Flask; fl.request = req
tz = types.ModuleType("pytz"); tz.timezone = lambda name: datetime.timezone.utc
sys.modules.update(telebot=tb, flask=fl, pytz=tz)
import tradingview_bot as T
T.CHARTINK_KEY = "ck"
T.ONCE_PER_DAY = {"hammer"}
T.MAX_PER_POST = 3
T.time.sleep = lambda s: None
sent = []
class Rejected(Exception):
    error_code = 400
mode = {"fail": None}
def send_message(chat, text, **kw):
    if mode["fail"] == "reject": raise Rejected("Bad Request: chat not found")
    if mode["fail"] == "timeout": raise TimeoutError("read timed out")
    sent.append(text)
    return MagicMock(message_id=100 + len(sent))
T.bot.send_message = send_message
def post(data, dry=False):
    req.args = {"dry": "1"} if dry else {}
    req.get_json.return_value = data
    return T.receive_chartink("ck")
def hammer(*syms):
    return {"value1": "Hammer", "value2": ", ".join(f"{s} - 10" for s in syms), "value3": "@ 7:01 pm"}
def tv(msg, **extra):
    req.args = {}
    req.get_json.return_value = dict(message=msg, **extra)
    return T.receive_alert()

if scenario == "dry_then_live":
    r = post(hammer("AAA"), dry=True); assert r[0]["status"] == "dry" and not sent
    assert post(hammer("AAA"))[0]["status"] == "success" and len(sent) == 1
    assert post(hammer("AAA"))[0]["message"] == "duplicate skipped" and len(sent) == 1
elif scenario == "truncation":
    assert post(hammer("A", "B", "C", "D", "E"))[0]["status"] == "success"
    assert "+2 more" in sent[0] and "D" not in sent[0].split("+2")[0]
    assert post(hammer("A", "B", "C", "D", "E"))[0]["status"] == "success"  # D, E were never sent: still free
    assert len(sent) == 2 and "D" in sent[1] and "E" in sent[1] and "A" not in sent[1].replace("Hammer", "")
elif scenario == "failed_then_retry":
    mode["fail"] = "reject"
    assert post(hammer("AAA"))[1] == 500 and not sent
    mode["fail"] = None
    assert post(hammer("AAA"))[0]["status"] == "success" and len(sent) == 1  # released, so the retry sends
elif scenario == "timeout_first":
    mode["fail"] = "timeout"
    assert post(hammer("AAA"))[1] == 500
    mode["fail"] = None
    assert post(hammer("AAA"))[0]["message"] == "duplicate skipped" and not sent  # uncertain: never auto-replayed
    state = json.load(open(T.delivery_state.STORE))
    assert [r["state"] for r in state.values()] == ["uncertain"], state
elif scenario == "timeout_after_restart":
    assert post(hammer("AAA"))[0]["message"] == "duplicate skipped" and not sent  # survived the restart
elif scenario == "delivered_after_restart":
    assert post(hammer("AAA"))[0]["message"] == "duplicate skipped" and not sent
    state = json.load(open(T.delivery_state.STORE))
    assert list(state.values())[0]["message_id"] == 101, state
elif scenario == "concurrent":
    results = []
    def go(): results.append(post(hammer("AAA"))[0].get("message"))
    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(sent) == 1, sent
    assert results.count("Alert posted") == 1, results
elif scenario == "tv_event_id":
    assert tv("BAJAJ_AUTO alert", event_id="e1")[0]["status"] == "success" and len(sent) == 1
    assert tv("BAJAJ_AUTO alert", event_id="e1")[0]["message"] == "duplicate skipped" and len(sent) == 1
    assert tv("BAJAJ_AUTO alert", event_id="e2")[0]["status"] == "success" and len(sent) == 2
    assert tv("no id")[0]["status"] == "success" and tv("no id")[0]["status"] == "success" and len(sent) == 4  # no id: as before
    assert tv("NIFTY BUY now", event_id="n1")[0]["status"] == "success" and tv("NIFTY BUY now", event_id="n1")[0]["message"] == "duplicate skipped"
    mode["fail"] = "reject"
    assert tv("x", event_id="e3")[1] == 500
    mode["fail"] = None
    assert tv("x", event_id="e3")[0]["status"] == "success"
else:
    raise SystemExit("unknown scenario " + scenario)
print("ok " + scenario)
'''


def run(scenario, data_dir):
    r = subprocess.run([sys.executable, "-I", "-B", "-c", CHILD, REPO, scenario],
                       env=dict(os.environ, BOT_TOKEN="123456789:" + "A" * 35, DATA_DIR=data_dir, REQUIRE_KEY="", NIFTY_HINT=""),
                       cwd=data_dir, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and ("ok " + scenario) in r.stdout, (scenario, (r.stdout + r.stderr)[-4000:])


for scenario in ("dry_then_live", "truncation", "failed_then_retry", "concurrent", "tv_event_id"):
    with tempfile.TemporaryDirectory() as tmp:
        run(scenario, tmp)
with tempfile.TemporaryDirectory() as tmp:  # timeout, then a restart: still reserved
    run("timeout_first", tmp)
    run("timeout_after_restart", tmp)
with tempfile.TemporaryDirectory() as tmp:  # delivered, then a restart: message id kept, no second post
    run("dry_then_live", tmp)
    run("delivered_after_restart", tmp)
print("delivery state tests passed")
