#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.66 探针 —— 守门重分区必须"组内择最安全"。

用户 2026-11-06：「你看看最近几把日志打的怎么样，我觉得我自己出的那些是对的，
算法有些小问题」

## 实锤（11:54:50）

```
候选危险度全表(阈值6)：3万:9 5万:8 4万:8 白:7 4条:7 3条:6 2万:6 7筒:3 1筒:2 8筒:2 9筒:0
保向听组全是危险牌(白/4条/3条)但牌山还剩 30 张
⇒ 维持向听优先｜保向听危险度 6 / 退向听最安全 0 / 否决门槛 7

[TOPTRACE] 排序 白 → 危险守门 1筒 → 守门重分区 白
[FINAL] 最终出牌 白｜危险 7（本巡最低 0）
```

保向听组 {白:7, 4条:7, 3条:6}，**组内最安全是 3条(危6)**，
旧代码恢复原序 ⇒ 打 白(危7)。"维持向听优先"只兑现了向听，没兑现安全。

运行：python -X utf8 .workbuddy/tools/probe_r5866_guard_repartition.py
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

GUI = mod.CompleteMahjongRecordEnhancedGUI

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


_src = inspect.getsource(GUI._smart_discard_analysis_core)

print('=' * 68)
print('A. 重分区时组内按危险度排序')
print('=' * 68)
ck('A1 源码有 "组内按危险度升序"', '组内按危险度升序' in _src)
ck('A2 用了 sorted(_keep2, ...)', 'sorted(_keep2' in _src)
ck('A3 用了 sorted(_drop2, ...)', 'sorted(_drop2' in _src)


def repart(keep, drop, riichi):
    """直接执行产品源码里的真实代码块。

    定位方式：在 `_src` 里找到 **紧跟着 _trace_mark('守门重分区')**
    的那一段 `if riichi_now: ... else: ...`（源码里有 5 处
    `if riichi_now:`，只有这一处带 `results[:] = _keep2 + _drop2`）。
    """
    _anchor = "_trace_mark('守门重分区')"
    _j = _src.find(_anchor)
    assert _j > 0, "probe: 找不到 守门重分区 埋点"
    # 往前找到这一段的起点（第一个缩进层级对上的 if riichi_now:）
    _head = _src[:_j]
    _k = _head.rfind("if riichi_now:")
    assert _k > 0, "probe: 找不到 if riichi_now:"
    _line_start = _head.rfind(chr(10), 0, _k) + 1
    _block = _src[_line_start:_j]
    # 去掉注释行，并把整块去掉公共缩进
    _raw = [_l for _l in _block.split(chr(10))
            if not _l.strip().startswith("#") and _l.strip()]
    _ind = len(_raw[0]) - len(_raw[0].lstrip())
    _code = chr(10).join(
        (_l[_ind:] if len(_l) >= _ind else _l.lstrip()) for _l in _raw)
    class _S(object):
        @staticmethod
        def _danger_of_result(r, _rn=None):
            return int((r or {}).get("danger_score", 0) or 0)

    _fn = {
        "_keep2": list(keep),
        "_drop2": list(drop),
        "riichi_now": riichi,
        "results": [],
        "self": _S(),
        "float": float,
        "sorted": sorted,
    }
    # ★必须把 _fn 当 globals 且同时当 locals★
    # 只传 locals 时，lambda 里的 self 不在闭包作用域 ⇒ NameError
    exec(_code, _fn, _fn)
    return _fn["results"]

print()
print('  -- 11:54:50 那手的真实数据 --')
KEEP = [
    {'tile': '白', 'danger_score': 7, 'total_score': 16},
    {'tile': '4条', 'danger_score': 7, 'total_score': 5},
    {'tile': '3条', 'danger_score': 6, 'total_score': 0},
]
DROP = [
    {'tile': '9筒', 'danger_score': 0, 'total_score': -20},
    {'tile': '1筒', 'danger_score': 2, 'total_score': -10},
]
_r_old = KEEP + DROP
_r_new = repart(KEEP, DROP, True)
print('    旧顺序 Top1 = %s（危%d）' % (_r_old[0]['tile'],
                                      _r_old[0]['danger_score']))
print('    新顺序 Top1 = %s（危%d）' % (_r_new[0]['tile'],
                                      _r_new[0]['danger_score']))
ck('A4 有立直：Top1 变成组内最安全的 3条',
   _r_new[0]['tile'] == '3条' and _r_new[0]['danger_score'] == 6,
   _r_new[0]['tile'])
ck('A5 保向听组整体仍排在退向听组之前',
   [r['tile'] for r in _r_new].index('3条')
   < [r['tile'] for r in _r_new].index('9筒'),
   [r['tile'] for r in _r_new])
ck('A6 组内危险度单调不减',
   [r['danger_score'] for r in _r_new[:3]] == sorted(
       r['danger_score'] for r in _r_new[:3]),
   [r['danger_score'] for r in _r_new[:3]])

print()
print('  -- 无立直时必须保持原序（防止用噪声打乱牌效）--')
_r_plain = repart(KEEP, DROP, False)
ck('A7 无立直：顺序与旧版逐字一致',
   [r['tile'] for r in _r_plain] == [r['tile'] for r in _r_old],
   [r['tile'] for r in _r_plain])

print()
print('=' * 68)
print('B. 收窄条件在源码里')
print('=' * 68)
ck('B1 有 `if riichi_now:` 分支', 'if riichi_now:' in _src)
ck('B2 无立直时走 `_keep2 + _drop2`（原序）',
   'results[:] = _keep2 + _drop2' in _src)
ck('B3 注释写明了为什么要收窄（无立直危险度是噪声）',
   '低危噪音' in _src or '噪声' in _src)

print()
print('=' * 68)
print('B2. 第二段（else 分支）也要组内排序')
print('=' * 68)
# 源码里有**两处** results[:] = sorted(...)+sorted(...)：
#   第一处在 `_all_dead and _dead_ids` 分支内（缩进 32）
#   第二处在 `else:` 分支内（缩进 24）
# 探针只验第一处时，变异体改第二处会 SURVIVED。
_two = _src.count('sorted(_keep2, key=lambda r: (')
ck('B2a 源码里两个分支都有组内排序', _two == 2, _two)
ck('B2b 两处都带 riichi_now 收窄',
   _src.count('if riichi_now:' + chr(10)) >= 2, '')
ck('B2c 两处都有回退到原序的 else',
   _src.count('results[:] = _keep2 + _drop2') >= 2,
   _src.count('results[:] = _keep2 + _drop2'))

print()
print('=' * 68)
print('C. 不能破坏"保向听优先"本身')
print('=' * 68)
# 组内排序只在组内，绝不把 drop2 的牌插到 keep2 前面
_bad = [r for r in _r_new if r in DROP]
_first_drop = min(i for i, r in enumerate(_r_new) if r in DROP)
ck('C1 退向听组全部在保向听组之后',
   _first_drop >= len(KEEP), 'first_drop_idx=%d' % _first_drop)

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
