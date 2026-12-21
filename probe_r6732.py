import importlib.util
import inspect
import os
import subprocess
import sys

os.environ['ZSMJ_AUTO_ROOM_BY_MODE'] = ''
os.environ.pop('ZSMJ_AUTO_ROOM_BY_MODE', None)
os.environ.pop('ZSMJ_AUTO_ROOM', None)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_guiV', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


class Nil(object):
    def __getattr__(self, n):
        if n.startswith('__'):
            raise AttributeError(n)
        return Nil()

    def __call__(self, *a, **k):
        return Nil()

    def __iter__(self):
        return iter([])

    def __len__(self):
        return 0

    def __bool__(self):
        return False

    def __getitem__(self, i):
        return Nil()


def _noop(self, *a, **k):
    return None


saved = []
logs = []
diags = []
mod.auto_config_save = lambda **kw: saved.append(dict(kw))
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
_start_profile = mod.get_room_profile()


class Rec(object):
    def __init__(self):
        self.calls = []

    def config(self, **kw):
        self.calls.append(kw)


class FakeIC(object):
    def __init__(self):
        self.calls = []

    def set_room_mode(self, mode):
        self.calls.append(mode)
        return True


class FakeOverlay(object):
    def __init__(self):
        self.calls = []

    def is_visible(self):
        return True

    def set_room_mode(self, mode):
        self.calls.append(mode)


class ProbeGUI(GUI0):
    def __getattr__(self, n):
        if n.startswith('__'):
            raise AttributeError(n)
        return Nil()


ProbeGUI._update_work_log = lambda self, m, *a, **k: logs.append(str(m))


def mk():
    o = ProbeGUI.__new__(ProbeGUI)
    o.majsoul_interceptor = FakeIC()
    o.mini_overlay = FakeOverlay()
    return o


def snap(o):
    return (mod.get_room_profile(), len(saved), len(o.majsoul_interceptor.calls),
            len(o.mini_overlay.calls),
            sum(1 for x in logs if '匹配成功 —— 正在进入对局' not in x), len(diags))


def match(o, mode, typ='match_start'):
    o._process_majsoul_data({'type': typ, 'match_mode_id': mode} if mode is not ... else {'type': typ})


print('[A] 常量与开关')
check('A1 房间号→档位映射', getattr(mod, 'ROOM_PROFILE_BY_MODE', None) == {8: 'gold', 5: 'silver', 2: 'bronze'},
      getattr(mod, 'ROOM_PROFILE_BY_MODE', None))
check('A2 自动切档默认开', getattr(mod, 'AUTO_ROOM_BY_MODE', None) is True, getattr(mod, 'AUTO_ROOM_BY_MODE', None))
check('A4 按分数切档（r58.93）仍是关', getattr(mod, 'AUTO_ROOM_SWITCH', None) is False)
env3 = dict(os.environ)
env3['ZSMJ_AUTO_ROOM_BY_MODE'] = '0'
env3['PYTHONDONTWRITEBYTECODE'] = '1'
code3 = ('import importlib.util, os, sys' + chr(10) +
         's = importlib.util.spec_from_file_location("m4", sys.argv[1])' + chr(10) +
         'm = importlib.util.module_from_spec(s)' + chr(10) +
         'sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[1])))' + chr(10) +
         's.loader.exec_module(m)' + chr(10) +
         'print("@@" + repr(getattr(m, "AUTO_ROOM_BY_MODE", None)))')
r3 = subprocess.run([sys.executable, '-c', code3, SRC], capture_output=True, env=env3, cwd=ROOT, timeout=600)
out3 = [l for l in r3.stdout.decode('utf-8', 'replace').split(chr(10)) if l.startswith('@@')]
check('A3 ZSMJ_AUTO_ROOM_BY_MODE=0 ⇒ 常量 False', (out3[-1][2:].strip() if out3 else 'ERR') == 'False',
      out3[-1][2:].strip() if out3 else r3.stderr.decode('utf-8', 'replace')[-200:])

print()
print('[B] 匹配成功自动切档（真 _process_majsoul_data 入口）')
mod.apply_room_profile('silver')
o = mk()
saved.clear()
logs.clear()
diags.clear()
s0 = snap(o)
match(o, 8)
check('B1a 银档匹配进金间(8) ⇒ 切到金间档', mod.get_room_profile() == 'gold', mod.get_room_profile())
check('B1b 写盘 room_mode=gold', saved == [{'room_mode': 'gold'}], saved)
check('B1c 拦截器匹配流程同步 gold', o.majsoul_interceptor.calls == ['gold'], o.majsoul_interceptor.calls)
check('B1d 浮窗按钮同步 gold', o.mini_overlay.calls == ['gold'], o.mini_overlay.calls)
check('B1e 工作日志含档位切换行与跟房间说明',
      any('房间档位[银间→金间]' in x for x in logs) and any('匹配进【金间】' in x and 'match_mode_id=8' in x for x in logs),
      [x[:40] for x in logs])
check('B1f 十个策略常量整组换成金间值',
      mod.FOLD_RIICHI_WALL_MAX == 15 and mod.KINGDOM_NOMI_FIRST_WALL_MIN == 18
      and mod.KINGDOM_BAD_SHAPE_MIN_WAITS == 2 and mod.SILVER_MODE is False,
      (mod.FOLD_RIICHI_WALL_MAX, mod.KINGDOM_NOMI_FIRST_WALL_MIN))
check('B1g 诊断行 tag=ROOM', any(t == 'ROOM' and '匹配进【金间】' in m for t, m in diags), diags[-1:] )
check('B1h 自动切档不记手动优先', getattr(o, '_room_manual_pair', None) is None, getattr(o, '_room_manual_pair', None))
s1 = snap(o)
match(o, 8)
check('B2 档位已一致 ⇒ 不动（不写盘/不重载流程）', snap(o) == s1, (snap(o), s1))
match(o, 5)
check('B3a 金档匹配进银间(5) ⇒ 切回银间档', mod.get_room_profile() == 'silver' and o.mini_overlay.calls[-1:] == ['silver'],
      mod.get_room_profile())
check('B3b 常量回到银间值', mod.FOLD_RIICHI_WALL_MAX == 10 and mod.KINGDOM_NOMI_FIRST_WALL_MIN == 12
      and mod.SILVER_MODE is True, (mod.FOLD_RIICHI_WALL_MAX, mod.KINGDOM_NOMI_FIRST_WALL_MIN))
match(o, 2)
check('B4 匹配进铜间(2) ⇒ 铜间档', mod.get_room_profile() == 'bronze' and mod.FOLD_RIICHI_WALL_MAX == 8
      and mod.KINGDOM_OPP_BIGMELD_GUARD is True and saved[-1:] == [{'room_mode': 'bronze'}],
      (mod.get_room_profile(), mod.FOLD_RIICHI_WALL_MAX, saved[-1:]))
s2 = snap(o)
for bad in (3, 0, None, 'x', ...):
    try:
        match(o, bad)
        ok = True
    except Exception as ex:
        ok = False
        print('   exc', repr(ex))
    check('B5 未知房间号 %r ⇒ 不切不崩' % (bad,), ok and snap(o) == s2 and mod.get_room_profile() == 'bronze', snap(o))
check('B5b 最后房间号只记整数', getattr(o, '_last_match_mode', None) == 0, getattr(o, '_last_match_mode', None))
match(o, '8')
check('B5c 房间号为数字字符串也能切', mod.get_room_profile() == 'gold', mod.get_room_profile())

print()
print('[C] 手动切档优先')
ov = mod.MajsoulMiniOverlay.__new__(mod.MajsoulMiniOverlay)
ov.callbacks = {'on_room_toggle': o._on_room_mode_toggle}
ov._room_btn = Rec()
o._on_room_mode_toggle('gold')
mod.MajsoulMiniOverlay._on_room_toggle_click(ov)
mod.MajsoulMiniOverlay._on_room_toggle_click(ov)
check('C1a 浮窗按钮连点两次 金→铜→银（真浮窗方法）', mod.get_room_profile() == 'silver'
      and len(ov._room_btn.calls) == 2 and ov._room_btn.calls[-1].get('text') == '🀄银间',
      (mod.get_room_profile(), ov._room_btn.calls[-1:]))
check('C1b 手动选择记成「该房间用这个档」', getattr(o, '_room_manual_pair', None) == (8, 'silver'),
      getattr(o, '_room_manual_pair', None))
s3 = snap(o)
match(o, 8)
check('C2 金间里手动选了银档 ⇒ 再匹配进金间不顶回', mod.get_room_profile() == 'silver' and snap(o) == s3, snap(o))
match(o, 5)
check('C3 匹配进银间：档位本就是银 ⇒ 不动', mod.get_room_profile() == 'silver' and snap(o) == s3, snap(o))
mod.MajsoulMiniOverlay._on_room_toggle_click(ov)
check('C4a 银间里手动选金档', mod.get_room_profile() == 'gold' and getattr(o, '_room_manual_pair', None) == (5, 'gold'),
      (mod.get_room_profile(), getattr(o, '_room_manual_pair', None)))
s4 = snap(o)
match(o, 5)
check('C4b ⇒ 再匹配进银间不顶回', mod.get_room_profile() == 'gold' and snap(o) == s4, snap(o))
match(o, 2)
check('C5a 换到铜间(2) ⇒ 自动切铜间档，手动优先记录清掉', mod.get_room_profile() == 'bronze'
      and getattr(o, '_room_manual_pair', None) is None,
      (mod.get_room_profile(), getattr(o, '_room_manual_pair', None)))
match(o, 8)
check('C5b 回金间(8) ⇒ 自动切金间档（不再被旧的手动记录挡住）', mod.get_room_profile() == 'gold', mod.get_room_profile())

print()
print('[D] 开关')
mod.AUTO_ROOM_BY_MODE = False
s5 = snap(o)
match(o, 5)
check('D1 关掉开关 ⇒ 不切，房间号照记', mod.get_room_profile() == 'gold' and snap(o) == s5
      and getattr(o, '_last_match_mode', None) == 5, (mod.get_room_profile(), getattr(o, '_last_match_mode', None)))
mod.AUTO_ROOM_BY_MODE = True
match(o, 5)
check('D2 开回 ⇒ 恢复自动切', mod.get_room_profile() == 'silver', mod.get_room_profile())

print()
print('[E] 接线与边界')
src = inspect.getsource(GUI0._process_majsoul_data)
i_if = src.find("if msg_type in ('matchgame_result', 'match_start'):")
i_call = src.find('self._sync_room_profile_to_match(game_data')
i_next = src.find("if msg_type in ('new_round', 'deal', 'discard', 'meld', 'gang',")
i_ret = src.find('return', i_if)
check('E1 调用点在 match_start 分支内、return 之前', 0 <= i_if < i_call < i_ret < i_next, (i_if, i_call, i_ret, i_next))
s6 = snap(o)
match(o, 8, typ='matchgame_result')
match(o, 8, typ='op_result')
o._process_majsoul_data(None)
check('E2 非匹配成功事件不触发', snap(o) == s6, (snap(o), s6))
mod.apply_room_profile('silver')
n0 = len(saved)
check('E3a 手动切档仍返回 True 且写盘', o._on_room_mode_toggle('gold') is True and saved[n0:] == [{'room_mode': 'gold'}])
check('E3b 非法档位返回 False 且不改', o._on_room_mode_toggle('platinum') is False and mod.get_room_profile() == 'gold')
sig = inspect.signature(GUI0._on_room_mode_toggle)
check('E4 manual 参数默认 True（浮窗单参回调照旧）', sig.parameters.get('manual') is not None
      and sig.parameters['manual'].default is True, sig)
check('E5 覆盖回调仍是单参调用形态', 'on_room_toggle' in ov.callbacks and callable(ov.callbacks['on_room_toggle']))

print()
print('[F] 全 GUI 冒烟：🖥️浮窗 按钮真路径 + 回调方法齐全')
try:
    import tkinter as _tk
    _app = mod.CompleteMahjongRecordEnhancedGUI()
    _tk_ok = True
except Exception as _ex:
    _tk_ok = False
    print('SKIP 无法建 GUI:', repr(_ex)[:150])
if _tk_ok:
    try:
        _names = ('_start_majsoul_capture', '_stop_majsoul_capture', '_launch_majsoul_with_debug',
                  '_refresh_hand_from_majsoul', '_trigger_reanalyze_from_overlay',
                  '_on_auto_play_toggle', '_on_auto_match_toggle', '_on_room_mode_toggle',
                  '_on_record_match_flow', '_stop_record_match_flow')
        check('F1 浮窗回调表里的主程序方法全部存在', all(hasattr(_app, n) for n in _names),
              [n for n in _names if not hasattr(_app, n)])
        _app.majsoul_interceptor = None
        _app._update_work_log = lambda m, *a, **k: None
        _app._sync_current_to_overlay = lambda *a, **k: None
        _app._toggle_mini_overlay()
        _app.root.update()
        _ov = _app.mini_overlay
        check('F2 点「🖥️浮窗」真的建出浮窗并可见', _ov is not None and _ov.is_visible()
              and _ov.window.winfo_ismapped() == 1,
              ( _ov is not None, _ov.is_visible() if _ov else None,
                _ov.window.winfo_ismapped() if _ov else None))
        _app._toggle_mini_overlay()
        _app.root.update()
        check('F3 再点一次 ⇒ 隐藏', _ov.is_visible() is False and _ov.window.winfo_ismapped() == 0)
        _app._toggle_mini_overlay()
        _app.root.update()
        check('F4 第三次 ⇒ 再显示', _ov.is_visible() and _ov.window.winfo_ismapped() == 1)
        check('F5 浮窗档位按钮文字与当前档位一致',
              _ov._room_btn.cget('text') == mod.MajsoulMiniOverlay._ROOM_BTN_TEXT.get(
                  mod.get_room_profile(), '🀄银间'), _ov._room_btn.cget('text'))
    finally:
        _app.root.destroy()
    check('F6 构建/销毁全链路无异常', True)

mod.apply_room_profile(_start_profile)
print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
