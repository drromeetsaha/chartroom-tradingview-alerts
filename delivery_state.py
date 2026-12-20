"""Per-alert delivery state (20 Dec 2026). A key is reserved only when a message that carries it is about to be sent.

States: pending (reserved, send in progress), delivered (Telegram accepted, message id kept), uncertain (timeout or
unknown failure: stays reserved, never replayed, logged once for review). A definite Telegram rejection releases the
key so a retry can send. A key found 'pending' after a restart means the process died mid-send: it becomes uncertain.
State is a small JSON file in DATA_DIR (the same folder as daily_cleanup), written atomically and pruned daily.
"""
import json
import os
import threading

DATA_DIR = os.environ.get('DATA_DIR') or ('/app/data' if os.path.isdir('/app/data') else '.')
STORE = os.path.join(DATA_DIR, 'delivery_state.json')
KEEP_DAYS = 2  # entries older than this many days are dropped

_lock = threading.RLock()
_state = {}  # key -> {'state', 'day', 'message_id'?}
_loaded = False


def _save():
    try:
        os.makedirs(os.path.dirname(os.path.abspath(STORE)), exist_ok=True)
        with open(STORE + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(_state, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(STORE + '.tmp', STORE)
    except OSError as e:
        print(f"⚠️ delivery state not saved: {e}")


def _load():
    global _loaded, _state
    if _loaded:
        return
    _loaded = True
    try:
        with open(STORE, encoding='utf-8') as f:
            data = json.load(f)
        _state = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        _state = {}
    changed = False
    for key, rec in _state.items():
        if rec.get('state') == 'pending':
            rec['state'] = 'uncertain'
            changed = True
            print(f"⚠️ UNCERTAIN delivery (process stopped mid-send), review, not replayed: {key}")
    if changed:
        _save()


def reset_for_tests():
    """Forget the in-memory copy so the next call reloads from disk (simulates a restart)."""
    global _loaded, _state
    with _lock:
        _loaded = False
        _state = {}


def _prune(today):
    """today: 'YYYY-MM-DD'. Drops entries older than KEEP_DAYS."""
    from datetime import date
    try:
        t = date.fromisoformat(today)
    except ValueError:
        return False
    old = []
    for k, r in _state.items():
        try:
            if (t - date.fromisoformat(r.get('day', today))).days > KEEP_DAYS:
                old.append(k)
        except ValueError:
            old.append(k)
    for k in old:
        del _state[k]
    return bool(old)


def is_taken(key):
    with _lock:
        _load()
        return key in _state


def reserve(keys, today):
    """Atomically reserves the keys not already held; returns the list it got. Others are duplicates."""
    with _lock:
        _load()
        pruned = _prune(today)
        got = []
        for k in keys:
            if k not in _state:
                _state[k] = {'state': 'pending', 'day': today}
                got.append(k)
        if got or pruned:
            _save()
        return got


def mark_delivered(keys, message_id):
    with _lock:
        _load()
        for k in keys:
            if k in _state:
                _state[k]['state'] = 'delivered'
                _state[k]['message_id'] = message_id
        _save()


def release(keys):
    """Definite rejection by Telegram: free the keys so a retry can send."""
    with _lock:
        _load()
        for k in keys:
            _state.pop(k, None)
        _save()


def mark_uncertain(keys):
    with _lock:
        _load()
        for k in keys:
            if k in _state and _state[k].get('state') != 'uncertain':
                _state[k]['state'] = 'uncertain'
                print(f"⚠️ UNCERTAIN delivery (send did not confirm), review, not replayed: {k}")
        _save()


def is_definite_rejection(exc):
    """Telegram answered with an error code (ApiTelegramException has error_code): nothing was posted."""
    code = getattr(exc, 'error_code', None)
    return isinstance(code, int) and 400 <= code < 500  # includes 429: Telegram refused, nothing posted


def deliver(keys, send):
    """Runs send() for already-reserved keys and records the outcome. Re-raises send's error after recording."""
    try:
        sent = send()
    except Exception as e:
        if keys:
            if is_definite_rejection(e):
                release(keys)
            else:
                mark_uncertain(keys)
        raise
    if keys:
        mark_delivered(keys, getattr(sent, 'message_id', None))
    return sent
