import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
LOG_DIR = os.path.join(ROOT, 'logs')
TITLE_KEY = '日麻记牌器'
IDLE_CLOSE_MIN = float(os.environ.get('ZSMJ_WATCH_IDLE_MIN', '20'))
WM_CLOSE = 0x0010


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


def close_window(hwnd):
    user32 = ctypes.windll.user32
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def today_log():
    day = time.strftime('%Y%m%d')
    return os.path.join(LOG_DIR, 'auto_debug_%s.log' % day)


def main():
    now = time.time()
    wins = windows()
    log = today_log()
    res = {
        'ts': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'window_count': len(wins),
        'log': log,
        'log_exists': os.path.isfile(log),
        'idle_close_min': IDLE_CLOSE_MIN,
    }
    if os.path.isfile(log):
        mt = os.path.getmtime(log)
        res['log_age_min'] = round((now - mt) / 60.0, 1)
        try:
            with open(log, 'rb') as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - 4 * 1024 * 1024))
                data = f.read().decode('utf-8', 'ignore')
            lines = [x for x in data.splitlines() if x.strip()]
            res['tail'] = lines[-5:]
            recent = []
            last_play = ''
            counts = {'game_start': 0, 'game_end': 0, 'play': 0,
                      'error': 0, 'warning': 0, 'reconnect': 0}
            for line in lines:
                if len(line) >= 10 and line[0] == '[' and ':' in line[1:9]:
                    recent.append(line[:9])
                if '对局初始化' in line:
                    counts['game_start'] += 1
                if '对局结束' in line:
                    counts['game_end'] += 1
                if '[PLAY] 注入出牌' in line:
                    counts['play'] += 1
                    if len(line) >= 9:
                        last_play = line[:9]
                if 'ERROR' in line or 'Traceback' in line:
                    counts['error'] += 1
                if 'WARNING' in line:
                    counts['warning'] += 1
                if any(k in line for k in ('掉线', '重连', '连接关闭', '网络异常', '连接失败')):
                    counts['reconnect'] += 1
            res['last_line_ts'] = recent[-1] if recent else ''
            res['last_play_ts'] = last_play
            res['counts'] = counts
        except Exception as e:
            res['tail_error'] = str(e)
    if not wins:
        res['status'] = 'not_running'
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if not res['log_exists']:
        res['status'] = 'no_log'
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if res.get('log_age_min', 0) <= IDLE_CLOSE_MIN:
        res['status'] = 'healthy'
        print(json.dumps(res, ensure_ascii=False))
        return 0
    res['status'] = 'stale'
    for w in wins:
        close_window(w['hwnd'])
    time.sleep(15)
    left = windows()
    if left:
        for w in left:
            try:
                subprocess.run(['taskkill', '/PID', str(w['pid']), '/T', '/F'],
                               capture_output=True, timeout=15)
            except Exception:
                pass
        time.sleep(3)
        left = windows()
    res['after_close_windows'] = len(left)
    res['status'] = 'stale_closed' if not left else 'stale_close_failed'
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
