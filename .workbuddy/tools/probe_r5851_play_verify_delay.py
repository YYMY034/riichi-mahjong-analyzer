# -*- coding: utf-8 -*-
"""r58.51 探针：出牌落地校验不许过早误判"未落地"。

## 实锤（2026-11-05 12:30:42，铜之间新局第一巡，我是庄家）

```
12:30:41  推荐: 中
12:30:42  自动出牌：中 已注入（seq=65456）
12:30:42  ✅ 服务器已受理操作请求（seq=65456）
12:30:43  🔁 自动出牌未落地，重发一次：中（seq=65457）   ← 误判
12:30:44  ✅ 服务器已受理操作请求（seq=65457）
12:30:44  🃏 玩家3出牌: 中                              ← 其实第一帧就生效了
```

注入到 `ActionDiscardTile` 回来用了 **2 秒**，而校验只等 **1.6 秒**
⇒ 判"未落地" ⇒ 重发。重发有风险：服务器若接受两次，可能打出第二张牌。
用户看到的是"超时 / 程序发疯"。

## 本探针验什么

  A 校验等待时间 >= 2500ms（覆盖实测 2 秒 + 余量）
  B 只排**一次**校验（`_verify_auto_play` 自己会重发并再排，不许重复排）
  C 无 UI 定时器时（探针/无头）不崩
  D 源码：不再有 1600ms 的旧值
  E 落地判据本身没被削弱（epoch 变 / 舍牌区 +1 仍判已生效）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5851_play_verify_delay.py
"""
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
G = mod.CompleteMahjongRecordEnhancedGUI

src = open(SRC, encoding='utf-8').read()
_i = src.find('def _schedule_auto_play_verify')
_j = src.find('def _verify_auto_play')
# 取函数体：从 def 到下一个同缩进 def
_lines = src[_i:].split('\n')
_body = []
for _l in _lines:
    if _body and (_l.startswith('    def ') or _l.startswith('def ')):
        break
    _body.append(_l)
_body = '\n'.join(_body)

print('[A] 等待时间足够（实测 2 秒才落地）')
_m = re.search(r'self\.root\.after\((\d+),\s*lambda', _body)
chk('A1 找得到 root.after(ms, ...)', _m is not None, _body[:120])
_wait = int(_m.group(1)) if _m else 0
chk('A2 等待 >= 2500ms', _wait >= 2500, '%dms' % _wait)
chk('A3 不再是旧的 1600ms', _wait != 1600, '%dms' % _wait)

print('[B] 只排一次校验')
chk('B1 函数体内只有一个 root.after',
    _body.count('self.root.after(') == 1,
    '出现 %d 次' % _body.count('self.root.after('))
chk('B2 没有 for 循环批量排（会连发多帧）',
    'for _ms in' not in _body)

print('[C] 无 UI 定时器不崩')
chk('C1 有 try/except 包住 root.after', 'except Exception' in _body)

print('[D] 落地判据未被削弱')
_vi = src.find('def _verify_auto_play')
_vline = src[_vi:_vi + 6000]
chk('D1 epoch 变化仍判已生效',
    "getattr(self, '_auto_epoch', 0) != epoch" in _vline)
chk('D2 舍牌区 +1 仍判已生效',
    '_my_discard_count() > n_discards' in _vline)
chk('D3 仍会重发（`_auto_play_retried_epoch` 守卫在）',
    '_auto_play_retried_epoch' in _vline)

print('[E] 真调用：假 root 记录排程毫秒数')
class _Root(object):
    def __init__(self):
        self.calls = []

    def after(self, ms, fn):
        self.calls.append(ms)


_g = G.__new__(G)
_g.root = _Root()
_g.majsoul_interceptor = None
_g._auto_play_enabled = True
_g._schedule_auto_play_verify(1, '中', 999, 1, False, False, 0)
chk('E1 真实调用只排 1 次', len(_g.root.calls) == 1, _g.root.calls)
chk('E2 排的是 >=2500ms', bool(_g.root.calls) and _g.root.calls[0] >= 2500,
    _g.root.calls)

print('[F] 没有 UI 定时器时也不抛')
class _Bad(object):
    def after(self, *a, **k):
        raise RuntimeError('no tk')


_g2 = G.__new__(G)
_g2.root = _Bad()
_g2.majsoul_interceptor = None
_g2._auto_play_enabled = False
try:
    _g2._schedule_auto_play_verify(1, '中', 999, 1, False, False, 0)
    _ok = True
except Exception as _e:
    _ok = False
    print('     异常:', _e)
chk('F1 无定时器时静默（不抛）', _ok is True)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
