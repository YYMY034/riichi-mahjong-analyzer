# -*- coding: utf-8 -*-
"""夜巡自愈工具:DPI 感知 + 真实鼠标输入,让雀魂机器人无人值守恢复打牌。

用法:
  python -X utf8 -I .workbuddy/tools/night_click.py status
  python -X utf8 -I .workbuddy/tools/night_click.py ensure
"""
import ctypes
import ctypes.wintypes as wt
import glob
import io
import os
import subprocess
import sys
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
user32 = ctypes.windll.user32


def _dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        user32.SetProcessDPIAware()


def all_windows():
    out = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(h, l):
        p = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(p))
        cls = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(h, cls, 128)
        r = wt.RECT()
        user32.GetWindowRect(h, ctypes.byref(r))
        vis = user32.IsWindowVisible(h)
        t = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(h, t, 256)
        out.append((h, p.value, cls.value, (r.left, r.top, r.right, r.bottom),
                    vis, t.value))
        return True
    user32.EnumWindows(cb, 0)
    return out


def find_gui_pid():
    cands = [(p, h, t) for h, p, c, r, v, t in all_windows()
             if '日麻记牌器' in t and v]
    for pid, h, title in cands:
        if '增强版' in title:
            return pid, h, title
    return (cands[0] if cands else (None, None, None))


def launch_main():
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    subprocess.Popen([sys.executable, os.path.join(root, '日麻记牌器增强版.py')],
                     cwd=root)
    print('主程序已拉起,等待窗口…')


def wait_main_window(timeout=50):
    for _ in range(timeout * 2):
        pid, h, title = find_gui_pid()
        if pid:
            return pid, h, title
        time.sleep(0.5)
    return None, None, None


def overlay_hwnd(pid):
    for h, p, cls, r, v, t in all_windows():
        if p != pid or not v or cls != 'TkTopLevel':
            continue
        w, hh = r[2] - r[0], r[3] - r[1]
        # Tk 逻辑 360x580 ⇒ 物理 ×DPI(1.5 ⇒ 540x870);过滤器放宽覆盖两空间
        if (300 < w < 700 and 500 < hh < 1000) and w != 1524:
            return h, r
    return None, None


def chromium_alive():
    k32 = ctypes.windll.kernel32

    class PE(ctypes.Structure):
        _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD),
                    ('th32ProcessID', wt.DWORD),
                    ('th32DefaultHeapID', ctypes.POINTER(ctypes.c_ulong)),
                    ('th32ModuleID', wt.DWORD), ('cntThreads', wt.DWORD),
                    ('th32ParentProcessID', wt.DWORD),
                    ('pcPriClassBase', ctypes.c_long),
                    ('dwFlags', wt.DWORD), ('szExeFile', ctypes.c_wchar * 260)]

    snap = k32.CreateToolhelp32Snapshot(2, 0)
    e = PE()
    e.dwSize = ctypes.sizeof(PE)
    found = False
    if k32.Process32FirstW(snap, ctypes.byref(e)):
        while True:
            if e.szExeFile.lower() in ('chromium.exe', 'chrome.exe'):
                found = True
                break
            if not k32.Process32NextW(snap, ctypes.byref(e)):
                break
    k32.CloseHandle(snap)
    return found


def click(hwnd_or_xy):
    if isinstance(hwnd_or_xy, tuple):
        x, y = hwnd_or_xy
    else:
        r = wt.RECT()
        user32.GetWindowRect(hwnd_or_xy, ctypes.byref(r))
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(0x0004, 0, 0, 0, 0)


def foreground(hwnd):
    try:
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.25)
    except Exception:
        pass


def enum_children(h):
    out = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(c, l):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(c, cls, 64)
        r = wt.RECT()
        user32.GetWindowRect(c, ctypes.byref(r))
        out.append((c, cls.value, (r.left, r.top, r.right, r.bottom)))
        return True
    user32.EnumChildWindows(h, cb, 0)
    return out


def toolbar_candidates(main_h):
    """主窗口顶条里『按钮尺寸』的控件(TkChild/tk.Button 都收)。"""
    wr = wt.RECT()
    user32.GetWindowRect(main_h, ctypes.byref(wr))
    _ytop = wr.top
    _ylim = wr.top + max(150, int((wr.bottom - wr.top) * 0.12))
    out = []
    for c, cls, r in enum_children(main_h):
        w, hh = r[2] - r[0], r[3] - r[1]
        if cls in ('Button', 'TkChild') and _ytop <= r[1] < _ylim                 and 35 <= w <= 180 and 22 <= hh <= 60:
            out.append((c, r))
    out.sort(key=lambda cr: cr[1][0])
    return out


def click_main_button_by_index(pid, main_h, idx):
    """顶条按钮尺寸控件按 x 排序后点第 idx 颗,调用方负责验证结果。"""
    foreground(main_h)
    btns = toolbar_candidates(main_h)
    if idx >= len(btns):
        print('顶条按钮尺寸控件只有 %d 个,要第 %d 个' % (len(btns), idx))
        return False
    c, r = btns[idx]
    print('点击顶条控件 idx=%d rect=%s' % (idx, (r[0], r[1], r[2], r[3])))
    click(c)
    return True


def overlay_launch_btn(ov_h):
    """浮窗里 🚀启动网页版 = ctrl 行(3~5 颗按钮那行)里宽 70-110px 的那颗。"""
    rows = {}
    for c, cls, r in enum_children(ov_h):
        if cls != 'Button':
            continue
        rows.setdefault(r[1], []).append((c, r))
    for y in sorted(rows):
        row = rows[y]
        if 3 <= len(row) <= 5:
            widest = max(row, key=lambda cr: cr[1][2] - cr[1][0])
            w = widest[1][2] - widest[1][0]
            if 70 <= w <= 200:
                return widest
    return None


def newest_log():
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    logs = glob.glob(os.path.join(root, 'logs', 'auto_debug_*.log'))
    return max(logs, key=os.path.getmtime) if logs else None


def recent_log_fresh(sec=60):
    lg = newest_log()
    return bool(lg) and (time.time() - os.path.getmtime(lg)) < sec


def has_interceptor_error():
    lg = newest_log()
    if not lg:
        return True
    try:
        with open(lg, encoding='utf-8', errors='replace') as f:
            tail = f.readlines()[-40:]
    except Exception:
        return True
    import re as _re
    now = time.time()
    for x in tail:
        if '没有拦截器' not in x:
            continue
        m = _re.match(r'^\[(\d\d):(\d\d):(\d\d)', x)
        if not m:
            continue
        t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        cur = now % 86400
        if cur - t < 90 or (cur - t) > 85000:
            return True
    return False


def status():
    pid, h, title = find_gui_pid()
    print('GUI pid=%s title=%s' % (pid, (title or '')[:30]))
    if pid:
        ov, _ = overlay_hwnd(pid)
        print('浮窗:', '开' if ov else '关')
        print('浏览器(chromium):', '在' if chromium_alive() else '无')
        print('日志60s内活跃:', recent_log_fresh(60))
        print('拦截器错误:', '有(没有拦截器)' if has_interceptor_error() else '无')


def ensure():
    pid, h, title = find_gui_pid()
    if not pid:
        print('[1] 主程序不在 → 拉起')
        launch_main()
        pid, h, title = wait_main_window()
        if not pid:
            print('!! 主窗口 50s 未出现,放弃')
            return 1
        time.sleep(8)
    print('[1] 主程序 pid=%s ✓' % pid)
    ov, orr = overlay_hwnd(pid)
    if not ov:
        print('[2] 浮窗未开 → 逐个试点顶条按钮尺寸控件,验证浮窗出现')
        foreground(h)
        _cands = toolbar_candidates(h)
        for _i in range(1, min(5, len(_cands))):
            click_main_button_by_index(pid, h, _i)
            time.sleep(1.6)
            ov, orr = overlay_hwnd(pid)
            if ov:
                print('   浮窗已开(idx=%d) ✓' % _i)
                break
            foreground(h)
            user32.keybd_event(0x1B, 0, 0, 0)
            user32.keybd_event(0x1B, 0, 2, 0)
            time.sleep(0.6)
    if ov:
        print('[2] 浮窗已开 rect=%s ✓' % (orr,))
    else:
        print('[2] 浮窗仍未开(不阻塞,继续试启动网页版)')
    if not chromium_alive():
        if ov:
            print('[3] 浏览器未起 → 点浮窗「🚀启动网页版」')
            foreground(ov)
            tgt = overlay_launch_btn(ov)
            if tgt:
                print('   点击按钮 rect=%s' % (tgt[1],))
                click(tgt[0])
            else:
                print('   !! 没定位到启动按钮')
        else:
            print('[3] 浏览器未起且浮窗打不开 ⇒ 无法点启动')
        for _ in range(16):
            time.sleep(2.5)
            if chromium_alive():
                break
        print('[3] 浏览器:', '已起 ✓' if chromium_alive() else '仍未起 ✗')
    else:
        print('[3] 浏览器已在 ✓')
    time.sleep(6)
    ok = (not has_interceptor_error()) and recent_log_fresh(90)
    print('[4] 拦截器/日志:', '正常 ✓' if ok else '仍有问题(看 auto_debug 尾部)')
    status()
    return 0 if ok else 1


if __name__ == '__main__':
    _dpi_aware()
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if cmd == 'ensure':
        sys.exit(ensure())
    else:
        status()
