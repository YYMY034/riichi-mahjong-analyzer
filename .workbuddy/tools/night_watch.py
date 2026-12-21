import argparse
import ctypes
import glob
import json
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
LOG_DIR = os.path.join(ROOT, 'logs')
TITLE_KEY = '日麻记牌器'
WM_CLOSE = 0x0010
FLAP_KINDS = [
    ('disconnect_suspect', ('疑似断线',)),
    ('ws_silent_heartbeat', ('重连心跳',)),
    ('msg_freeze', ('牌局消息冻结',)),
    ('ako_rebuild', ('断线重建',)),
    ('reconnect_fail', ('重连失败', '重连风暴', '无法重连', '连接失败', '重连超时')),
]
TS_RE = re.compile(r'^\[(\d\d):(\d\d):(\d\d)')


def windows():
    user32 = ctypes.windll.user32
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value
            if TITLE_KEY in title:
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                out.append({'hwnd': int(hwnd), 'pid': int(pid.value), 'title': title})
        return True

    user32.EnumWindows(cb, 0)
    return out


def main_procs():
    try:
        import psutil
    except Exception:
        return []
    out = []
    for p in psutil.process_iter(['pid', 'name', 'cmdline', 'create_time']):
        try:
            nm = (p.info.get('name') or '').lower()
            if 'python' not in nm:
                continue
            cl = ' '.join(p.info.get('cmdline') or [])
            if '日麻记牌器增强版.py' in cl and 'night_watch' not in cl:
                out.append({'pid': int(p.info['pid']),
                            'start': datetime.fromtimestamp(p.info['create_time']).strftime('%Y-%m-%d %H:%M:%S')})
        except Exception:
            pass
    return out


def classify_flap(line):
    for kind, kws in FLAP_KINDS:
        for kw in kws:
            if kw in line:
                return kind
    return None


def scan_logs(now, minutes=60):
    today = datetime.fromtimestamp(now)
    files = []
    for off in (0, 1):
        day = datetime.fromtimestamp(now - off * 86400).strftime('%Y%m%d')
        fp = os.path.join(LOG_DIR, 'auto_debug_%s.log' % day)
        if os.path.isfile(fp):
            files.append((day, fp))
    events = []
    seen = set()
    for day, fp in files:
        base = datetime.strptime(day, '%Y%m%d')
        try:
            size = os.path.getsize(fp)
            with open(fp, 'rb') as f:
                f.seek(max(0, size - 12 * 1024 * 1024))
                data = f.read().decode('utf-8', 'ignore')
        except Exception:
            continue
        for line in data.splitlines():
            m = TS_RE.match(line)
            if not m:
                continue
            hh, mm, ss = int(m.group(1)), int(m.group(2)), int(m.group(3))
            try:
                ts = time.mktime((base.year, base.month, base.day, hh, mm, ss, 0, 0, -1))
            except Exception:
                continue
            if ts > now + 300:
                ts -= 86400
            key = (int(ts), line[:60])
            if key in seen:
                continue
            seen.add(key)
            events.append((ts, line))
    events.sort(key=lambda x: x[0])
    w60 = [e for e in events if now - 3600 <= e[0] <= now + 120]
    w15 = [e for e in events if now - 900 <= e[0] <= now + 120]
    kind60 = {}
    kind15 = {}
    for ts, line in w60:
        k = classify_flap(line)
        if k:
            kind60[k] = kind60.get(k, 0) + 1
    for ts, line in w15:
        k = classify_flap(line)
        if k:
            kind15[k] = kind15.get(k, 0) + 1
    plays = [e for e in w60 if '注入出牌' in e[1]]
    matches = [e for e in w60 if '匹配成功' in e[1]]
    ends = [e for e in w60 if ('对局结束' in e[1] or '游戏结束' in e[1] or '终局点数' in e[1])]
    alive = [e for e in w60 if '[ALIVE]' in e[1]]
    last_play = max([e[0] for e in plays], default=None)
    last_line = events[-1][0] if events else None
    return {
        'events_n': len(w60),
        'plays': len(plays),
        'matches': len(matches),
        'game_ends': len(ends),
        'alive_lines': len(alive),
        'flap_60m': sum(kind60.values()),
        'flap_by_kind_60m': kind60,
        'flap_15m': sum(kind15.values()),
        'flap_by_kind_15m': kind15,
        'last_play_age_min': round((now - last_play) / 60.0, 1) if last_play else None,
        'last_line_age_min': round((now - last_line) / 60.0, 1) if last_line else None,
    }


def close_main(wins, procs):
    user32 = ctypes.windll.user32
    for w in wins:
        try:
            user32.PostMessageW(w['hwnd'], WM_CLOSE, 0, 0)
        except Exception:
            pass
    t0 = time.time()
    while time.time() - t0 < 15:
        time.sleep(1)
        if not main_procs() and not windows():
            break
    if main_procs() or windows():
        for p in procs:
            try:
                subprocess.run(['taskkill', '/PID', str(p['pid']), '/T', '/F'],
                               capture_output=True, timeout=15)
            except Exception:
                pass
        time.sleep(3)
    return not main_procs() and not windows()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--close-if-flap', action='store_true')
    ap.add_argument('--flap-60m', type=int, default=10)
    ap.add_argument('--flap-15m', type=int, default=5)
    ap.add_argument('--lookback-min', type=int, default=60)
    args = ap.parse_args()
    now = time.time()
    procs = main_procs()
    wins = windows()
    today = time.strftime('%Y%m%d')
    fp = os.path.join(LOG_DIR, 'auto_debug_%s.log' % today)
    log_age = round((now - os.path.getmtime(fp)) / 60.0, 1) if os.path.isfile(fp) else None
    last_mtime = max([os.path.getmtime(p) for p in glob.glob(os.path.join(LOG_DIR, 'auto_debug_*.log'))], default=None)
    last_age = round((now - last_mtime) / 60.0, 1) if last_mtime else None
    scan = scan_logs(now, args.lookback_min)
    res = {
        'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'process_running': bool(procs),
        'pids': [p['pid'] for p in procs],
        'proc_start': procs[0]['start'] if procs else '',
        'window_count': len(wins),
        'auto_debug_file': os.path.basename(fp),
        'log_age_min': log_age,
        'last_log_age_min': last_age,
        'thresholds': {'flap_60m': args.flap_60m, 'flap_15m': args.flap_15m},
        'scan': scan,
        'action': 'none',
    }
    if not procs and not wins:
        res['status'] = 'not_running'
    elif scan['flap_60m'] >= args.flap_60m or scan['flap_15m'] >= args.flap_15m:
        res['status'] = 'flapping'
        if args.close_if_flap:
            ok = close_main(wins, procs)
            res['action'] = 'closed' if ok else 'close_failed'
            res['status'] = 'flap_closed' if ok else 'flap_close_failed'
    elif last_age is not None and last_age > 5.0:
        res['status'] = 'log_stale'
    elif scan['last_play_age_min'] is not None and scan['last_play_age_min'] <= 25.0:
        res['status'] = 'healthy_playing'
    else:
        res['status'] = 'idle_or_waiting'
    out = json.dumps(res, ensure_ascii=False)
    print(out)
    try:
        with open(os.path.join(LOG_DIR, 'night_watch_%s.log' % today), 'a', encoding='utf-8') as f:
            f.write(out + '\n')
    except Exception:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
