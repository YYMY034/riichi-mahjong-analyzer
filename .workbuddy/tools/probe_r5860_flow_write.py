#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.60 探针 —— 匹配流程「按档位分文件」的死锁修复。

用户 2026-11-05：「那之前那份就是没让你改之前的银之间的匹配流程呢」

根因（r58.52 引入的缺陷）：
  `match_flow_file_for(mode)` 对**读写共用**一套回退逻辑 —— 文件不存在就
  回退通用文件。于是银间第一次保存时 `match_flow_silver.json` 还不存在
  ⇒ 回退 ⇒ 写进通用文件 ⇒ 专用文件**永远建不出来**。

  实锤（`logs/工作日志_20261105_205153.txt`，三次都在银间）：
    [20:22:32] 匹配流程已保存到 match_flow.json（档位=silver）
    [20:36:08] 匹配流程已保存到 match_flow.json（档位=silver）
    [20:51:46] 匹配流程已保存到 match_flow.json（档位=silver）

运行：python -X utf8 .workbuddy/tools/probe_r5860_flow_write.py
"""

import importlib.util
import io
import json
import os
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))

_spec = importlib.util.spec_from_file_location(
    'ic', os.path.join(ROOT, 'majsoul_interceptor.py'))
ic = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ic)

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


print('=' * 68)
print('A. 读 / 写 路径必须分离')
print('=' * 68)
ck('A1 match_flow_write_path 存在', hasattr(ic, 'match_flow_write_path'))
ck('A2 _match_flow_write_path 方法存在',
   hasattr(ic.MajsoulInterceptor, '_match_flow_write_path'))

for mode, fn in (('bronze', 'bronze'), ('silver', 'silver'),
                 ('gold', 'gold')):
    w = os.path.basename(ic.match_flow_write_path(mode))
    ck('A3 写 %s ⇒ match_flow_%s.json' % (mode, fn),
       w == 'match_flow_%s.json' % fn, w)

ck('A4 写 None ⇒ 通用文件',
   os.path.basename(ic.match_flow_write_path(None)) == 'match_flow.json')
ck('A5 写 非法值 ⇒ 通用文件',
   os.path.basename(ic.match_flow_write_path('xyz')) == 'match_flow.json')

print()
print('=' * 68)
print('B. 死锁已解除（写不回退）')
print('=' * 68)
# 银间专用文件现在存在（本轮已恢复），所以读也指它
_sv = os.path.basename(ic.match_flow_file_for('silver'))
ck('B1 银间读 = 专用文件（已恢复）',
   _sv == 'match_flow_silver.json', _sv)
ck('B2 铜间读 = 通用（未录过，回退合理）',
   os.path.basename(ic.match_flow_file_for('bronze')) == 'match_flow.json')
ck('B3 金间读 = 通用（未录过，回退合理）',
   os.path.basename(ic.match_flow_file_for('gold')) == 'match_flow.json')

print()
print('  -- 关键：写路径不受"文件是否存在"影响 --')
ck('B4 写 silver 不因文件存在与否而变',
   os.path.basename(ic.match_flow_write_path('silver'))
   == 'match_flow_silver.json', '')
ck('B5 写 bronze 同样直接指专用文件（哪怕还没录）',
   os.path.basename(ic.match_flow_write_path('bronze'))
   == 'match_flow_bronze.json', '')

print()
print('=' * 68)
print('C. 保存代码真的用了 write_path')
print('=' * 68)
isrc = io.open(os.path.join(ROOT, 'majsoul_interceptor.py'),
               encoding='utf-8').read()
ck('C1 保存处调 _match_flow_write_path',
   '_mf_path = self._match_flow_write_path()' in isrc)
_save_seg = isrc[isrc.find('def _save_match_flow'):
                isrc.find('def _load_match_flow')]
ck('C2 保存段内不再用 _match_flow_path',
   '_match_flow_path()' not in _save_seg)
ck('C3 读段仍用 _match_flow_path（带回退）',
   '_mf_path = self._match_flow_path()' in
   isrc[isrc.find('def _load_match_flow'):
        isrc.find('def match_flow_info')])

print()
print('=' * 68)
print('D. 银间流程文件内容（16:03 那套成功坐标）')
print('=' * 68)
sp = os.path.join(ROOT, 'match_flow_silver.json')
ck('D1 文件存在', os.path.exists(sp))
if os.path.exists(sp):
    d = json.load(io.open(sp, encoding='utf-8'))
    lb = d.get('lobby') or {}
    cl = lb.get('clicks') or []
    ck('D2 lobby 有 4 点', len(cl) == 4, len(cl))
    # 【r58.60 补】settle 点数会随重录变化（02:29 录 13 点、23:05 重录 11 点），
    # 断言不能绑死数量 —— 只校验"结构完整 + 点数在合理区间"。
    _ns = len((d.get('settle') or {}).get('clicks') or [])
    ck('D3 settle 结构完整（3~20 点）', 3 <= _ns <= 20, _ns)
    ck('D3b settle 每点都有 rx/ry/cw/ch',
       all(all(k in c for k in ('rx', 'ry', 'cw', 'ch'))
           for c in ((d.get('settle') or {}).get('clicks') or [])), '')
    if len(cl) == 4:
        px = [(round(c['rx'] * 1656), round(c['ry'] * 932)) for c in cl]
        expect = [(1430, 164), (1247, 267), (1252, 356), (1250, 363)]
        ck('D4 坐标等于 16:03 日志那套', px == expect, px)
        ck('D5 y 坐标与通用文件一致（同一批按钮，只是窗口 x 偏移）',
           [p[1] for p in px] == [164, 267, 356, 363],
           [p[1] for p in px])

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
