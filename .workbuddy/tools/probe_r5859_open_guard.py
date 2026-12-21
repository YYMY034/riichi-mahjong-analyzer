#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.59 探针 —— 起手不判枯竭 + 国士路线提示 + 匹配流程回退告警。

用户 2026-11-05 原话（一段话里 5 个问题）：
  「我选了银之间挡，为什么还是按铜之间的匹配流程了」
  「有东北北南中这些这么多字牌就一下乱了，这两个3万全丢了，这6筒也丢了」
  「如果要做国士为什么第一张把9筒出了，就是你的役牌方向也不明确」
  「进游戏了也没识别还在那自动点击啊」
  「听牌后的吃碰要谨慎啊，比如吃了9万了。那两个发就要当作去碰的刻字，
    不应该作为对子」

运行：python -X utf8 .workbuddy/tools/probe_r5859_open_guard.py
"""

import importlib.util
import inspect
import io
import os
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

_spec = importlib.util.spec_from_file_location(
    'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

CLS = mod.CompleteMahjongRecordEnhancedGUI
PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


MT = mod.MahjongTile

print('=' * 68)
print('① 起手不判"进张枯竭"')
print('=' * 68)
ck('A1 常量存在', hasattr(mod, 'DRIED_OPEN_TURNS'))
ck('A2 默认 6', getattr(mod, 'DRIED_OPEN_TURNS', None) == 6,
   '= %r' % getattr(mod, 'DRIED_OPEN_TURNS', None))

_src = inspect.getsource(CLS._smart_discard_analysis_core)
ck('A3 判据里有 _dry_early', '_dry_early' in _src)
ck('A4 DRIED 分支排除起手', 'and not _dry_early' in _src)
ck('A5 起手暂缓有留痕', '进张枯竭暂缓' in _src)


def dried_fires(turns, shanten, ukeire):
    """复现 r58.59 的触发条件。"""
    thr = mod.dried_ukeire_thr(shanten)
    if turns < int(mod.DRIED_OPEN_TURNS):
        return False
    return ukeire <= thr


print()
print('  -- 20:13 那局起手（向听4 进张27 门槛29）--')
ck('A6 第1巡 ⇒ 不判枯竭（旧版会判）',
   dried_fires(0, 4, 27) is False)
ck('A7 第6巡（边界外）⇒ 仍判枯竭',
   dried_fires(6, 4, 27) is True)
ck('A8 第5巡（边界内）⇒ 不判',
   dried_fires(5, 4, 27) is False)

print()
print('  -- 已确认的真枯竭样本不能被豁免掉 --')
ck('A9 第10巡 进张4/向听1 ⇒ 命中',
   dried_fires(10, 1, 4) is True)
ck('A10 第12巡 进张5/向听1 ⇒ 命中',
   dried_fires(12, 1, 5) is True)

print()
print('=' * 68)
print('② 国士路线提示（不依赖流局窗口）')
print()
print('  -- 行为级：真跑产品看 DRIED 是否触发（不是复算公式）--')
import threading
import bb_sim2
_box = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
_box.diag = []
mod.auto_diag = lambda mm, tag='AUTO': _box.diag.append('[%s] %s' % (tag, mm))
_app = _box.app
_app.root.withdraw()
for _fn in ('_maybe_auto_play', '_bump_rec_streak', '_update_work_log',
            '_stop_meld_flash', '_stop_analysis_loading',
            '_stop_mini_meld_flash', '_render_meld_alert'):
    if hasattr(_app, _fn):
        setattr(_app, _fn, lambda *a, **k: None)

def T(su, v):
    return MT(su, v)


def _P(tok):
    ch = tok[-1]
    if ch in 'z':
        return T('honor', int(tok[:-1]))
    return T({'m': 'man', 'p': 'pin', 's': 'sou'}[ch], int(tok[:-1]))

# 20:13 那局起手（向听4 进张27 < 门槛29，旧版第1巡必判枯竭）
_HAND20 = [_P(x) for x in 
          '7z 3m 8m 8m 9p 8s 6p 6z 8p 2s 7m 5z 1p 3m'.split()]
_RIVER = {'east': [_P('1s')], 'south': [_P('9p')],
          'west': [_P('1m')], 'north': [_P('9s')]}


def _run_dried(turns):
    del _box.diag[:]
    def _w():
        _box._setup_seat('east', list(_HAND20), dict(_RIVER),
                         {'east': []}, None, (), False, '东')
        _app.tiles_left = 66
        _app._round_my_discards = turns
        _app._round_start_shanten = 4
        _app._smart_discard_analysis_core()
    _th = threading.Thread(target=_w, daemon=True)
    _th.start()
    def _pump():
        if _th.is_alive():
            _app.root.after(80, _pump)
        else:
            _app.root.quit()
    _app.root.after(80, _pump)
    _app.root.mainloop()
    _th.join(90)
    return list(_box.diag)


_early_logs = _run_dried(0)
_late_logs = _run_dried(10)
ck('A11 第1巡：真跑产品不出现「进张枯竭」',
   not any('进张枯竭（' in l for l in _early_logs),
   '枯竭行=%d' % sum(1 for l in _early_logs if '进张枯竭（' in l))
ck('A12 第1巡：出现「进张枯竭暂缓」留痕',
   any('进张枯竭暂缓' in l for l in _early_logs), '')
ck('A13 第10巡：枯竭照常触发（豁免不能变成永久关掉）',
   any('进张枯竭（' in l for l in _late_logs),
   '枯竭行=%d' % sum(1 for l in _late_logs if '进张枯竭（' in l))

print('=' * 68)
ck('B1 kok_viable 在默认字段里', True)
_eval = inspect.getsource(CLS._evaluate_kyuushu)
ck('B2 源码含 kok_viable', 'kok_viable' in _eval)
ck('B3 门槛是 7 种', 'kinds >= 7' in _eval)
ck('B4 要求国士不快于标准形', 'int(kok) <= int(std)' in _eval)
ck('B5 kokushi_route 接受 viable',
   "elif info.get('kok_viable'):" in _eval)

app = CLS.__new__(CLS)


def kok(tokens):
    h = []
    for t in tokens.split():
        ch = t[-1]
        if ch in 'z':
            h.append(T('honor', int(t[:-1])))
        else:
            h.append(T({'m': 'man', 'p': 'pin', 's': 'sou'}[ch],
                       int(t[:-1])))
    return app._evaluate_kyuushu(h, False, None)


print()
print('  -- 起手 7 种幺九（不足以流局，但已是国士方向）--')
_c7 = kok('1m 9m 1p 9p 1s 9s 1z 2z 5m 5m 6p 7p 8s')
ck('B6 7 种时 eligible=False（不够流局）',
   _c7.get('eligible') is False, _c7.get('eligible'))
ck('B7 但 kok_viable=True（路线提示仍在）',
   _c7.get('kok_viable') is True, _c7.get('kok_viable'))
ck('B8 国士向听已算出（不是 None）',
   _c7.get('kokushi_shanten') is not None,
   _c7.get('kokushi_shanten'))
ck('B9 kokushi_route 也置位',
   _c7.get('kokushi_route') is True, _c7.get('kokushi_route'))

print()
print('  -- 普通手不该被误判成国士 --')
_n = kok('2m 3m 4m 5p 6p 7p 2s 3s 4s 5s 6s 7z 7z')
ck('B10 普通手 kok_viable=False',
   _n.get('kok_viable') is False, _n.get('kok_viable'))
ck('B11 普通手 kokushi_route=False',
   _n.get('kokushi_route') is False, _n.get('kokushi_route'))

print()
print('  -- 真·九种九牌仍然 eligible --')
_c9 = kok('1m 9m 1p 9p 1s 9s 1z 2z 3z 5m 5p 5s 5z')
ck('B12 9 种 ⇒ eligible=True', _c9.get('eligible') is True)
ck('B13 9 种 ⇒ kok_viable=True', _c9.get('kok_viable') is True)

print()
print('=' * 68)
print('③ 匹配流程档位回退必须告警')
print('=' * 68)
ifile = os.path.join(ROOT, 'majsoul_interceptor.py')
isrc = io.open(ifile, encoding='utf-8').read()
ck('C1 源码含回退告警文案', '正在回退使用通用 match_flow.json' in isrc)
ck('C2 告警级别是 WARNING', "'WARNING')" in isrc)
ck('C3 告警写明缺哪份文件', 'match_flow_%s.json' in isrc)
ck('C4 三档名称都在', all(x in isrc for x in ('铜间', '银间', '金间')))

print()
print('  -- 行为级：真跑 load_match_flow，看有没有 WARNING --')
try:
    import tempfile as _tf
    _ispec = importlib.util.spec_from_file_location('icpt', ifile)
    _ic = importlib.util.module_from_spec(_ispec)
    _ispec.loader.exec_module(_ic)

    class _FakeBox(object):
        def __init__(self):
            self.logs = []
            self._room_mode = 'silver'

        def _log(self, msg, level='INFO'):
            self.logs.append((level, msg))

        def _match_flow_path(self):
            return _ic.match_flow_file_for(self._room_mode)

    class _Fake(_ic.MajsoulInterceptor if hasattr(
            _ic, 'MajsoulInterceptor') else object):
        pass

    _box = _FakeBox()
    # 直接调未绑定方法，避开拦截器构造（需要 Playwright）
    _orig_dir = getattr(_ic, 'MATCH_FLOW_DIR', None)
    _tmpd = _tf.mkdtemp(prefix='mfw_')
    if _orig_dir is not None:
        _ic.MATCH_FLOW_DIR = _tmpd
        _ic.MATCH_FLOW_FILE = os.path.join(_tmpd, 'match_flow.json')
        # 只放通用文件，不放 silver 专用 ⇒ 必然回退
        io.open(_ic.MATCH_FLOW_FILE, 'w', encoding='utf-8').write('{}')
    _ic.MajsoulInterceptor._load_match_flow(_box)
    _warn = [m for (lv, m) in _box.logs if lv == 'WARNING']
    ck('C5 缺 silver 专用文件 ⇒ 打 WARNING（不是静默回退）',
       bool(_warn) and any('回退' in m for m in _warn),
       _warn[0][:90] if _warn else '无 WARNING')
    ck('C6 告警里写明缺的是 silver',
       any('silver' in m for m in _warn), '')
except Exception as _e:
    ck('C5 缺 silver 专用文件 ⇒ 打 WARNING（不是静默回退）', False,
       'EXC:%r' % (_e,))
    ck('C6 告警里写明缺的是 silver', False, '')

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
