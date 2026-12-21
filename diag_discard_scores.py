#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐维度打分转储：用于定位 _count_ukeire 语义修复后回归的场景。

做法：不改源文件，运行时把 _smart_discard_analysis_core 的源码抽出来，
在三个锚点插入 _DBG 转储（pre-sort / post-sort / top_recommend），
再把补丁后的函数 exec 到一个临时命名空间并调用。

用法：
  python diag_discard_scores.py 3 6 19     # 只打这三个场景
  python diag_discard_scores.py all
"""

import importlib
import inspect
import os
import sys
import textwrap
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = HERE  # 本脚本已移到项目根目录
sys.path.insert(0, ROOT)

import tkinter as tk  # noqa: E402
from collections import Counter  # noqa: E402

mod = importlib.import_module('日麻记牌器增强版')
MahjongTile = mod.MahjongTile

import test_all_scenarios as T  # noqa: E402

gui_class = None
for _n in dir(mod):
    _o = getattr(mod, _n)
    if isinstance(_o, type) and hasattr(_o, '_smart_discard_analysis_core'):
        gui_class = _o
        break

# ---- 抽取测试脚本的实例装配段（与正式测试完全一致） ----
src = open(os.path.join(ROOT, 'test_all_scenarios.py'), encoding='utf-8').read()
a = src.rindex('\n', 0, src.index('instance = gui_class.__new__(gui_class)')) + 1
b = src.index('print("✅ 实例创建成功')
setup_code = textwrap.dedent(src[a:b])

env = {
    'gui_class': gui_class, 'tk': tk, 'Counter': Counter,
    'MahjongTile': MahjongTile, 'importlib': importlib,
}
exec(compile(setup_code, 'setup', 'exec'), env)
instance = env['instance']

# ================= 打补丁：插入转储点 =================
DBG = {}
mod.__dict__['_DBG'] = DBG

core_src = textwrap.dedent(inspect.getsource(gui_class._smart_discard_analysis_core))


def insert_before(src, stripped_line, payload):
    """在首个 strip() == stripped_line 的行之前插入 payload（缩进对齐该行）。"""
    lines = src.split('\n')
    hits = [i for i, ln in enumerate(lines) if ln.strip() == stripped_line]
    assert len(hits) == 1, f'anchor 命中 {len(hits)} 次: {stripped_line!r}'
    i = hits[0]
    indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
    lines.insert(i, indent + payload)
    return '\n'.join(lines)


core_src = insert_before(core_src, '# 按综合评分排序（分数最低=最建议出）',
                         "_DBG.setdefault('pre', []).append([dict(r) for r in results])")
core_src = insert_before(core_src, 'def _has_no_advance(r):',
                         "_DBG.setdefault('post', []).append([dict(r) for r in results])")
core_src = insert_before(core_src, '# 生成分析报告',
                         "_DBG.setdefault('top', []).append([dict(r) for r in top_recommend])")

ns = {}
exec(compile(core_src, '<patched-core>', 'exec'), mod.__dict__, ns)
patched_core = ns['_smart_discard_analysis_core']

# ================= 逐场景运行 =================
which = sys.argv[1:] or ['all']
want_all = 'all' in which
want = set(int(x) for x in which if x.isdigit())

FIELDS = [
    ('shanten_change', 4, 'shant'), ('base_ukeire', 6, 'baseU'), ('new_ukeire', 6, 'newU'),
    ('ukeire_change', 6, 'dU'), ('gs_good', 5, 'gsG'), ('good_shape_rate', 6, 'gsR'),
    ('compound', 6, 'cmpo'), ('five_block', 6, 'five'), ('kana_score', 6, 'kana'),
    ('improvement', 6, 'impr'), ('yaku_impact', 6, 'yaku'), ('type_value', 6, 'type'),
    ('float_value', 6, 'flot'), ('safety_score', 6, 'safe'), ('pair_struct', 6, 'pair'),
    ('dora_value', 6, 'dora'), ('dora_route', 6, 'drte'), ('ren4_break_penalty', 6, 'ren4'),
    ('shuntsu_break_penalty', 6, 'shun'), ('triplet_break_penalty', 6, 'trpl'),
    ('pon_listen_protect', 6, 'ponL'), ('bloat_redundant_bonus', 6, 'bloa'),
    ('kana_ankan_protect', 6, 'kank'), ('advance_count', 6, 'adv'),
    ('block_eff', 6, 'bEff'), ('block_quality_eff', 6, 'bQal'),
    ('early_suit_focus', 6, 'eSui'), ('early_float_potential', 6, 'eFlt'),
    ('early_danger_push', 6, 'eDng'), ('total_score', 8, 'SCORE'),
]

for idx, sc in enumerate(T.SCENARIOS, 1):
    if not want_all and idx not in want:
        continue
    name = sc['name']
    hand = [MahjongTile(s, v) for s, v in sc['hand']]
    answer = MahjongTile(*sc['answer'])

    instance.player_hands['east'] = hand
    instance.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    instance.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    instance.current_dora_indicators = [MahjongTile(*sc['dora_indicator'])]
    instance.riichi_players = set()
    for c in ('_shanten_cache', '_one_step_cache', '_win_tiles_cache',
              '_advance_count_cache', '_exact_shanten_cache'):
        if hasattr(instance, c):
            setattr(instance, c, {})
    if 'melds' in sc:
        instance.player_melds['east'] = [{
            'tiles': [MahjongTile(x, y) for x, y in m['tiles']],
            'type': m['type'], 'is_ankan': False
        } for m in sc['melds']]

    DBG.clear()
    patched_core(instance)

    pre = DBG['pre'][-1]
    top = DBG['top'][-1]
    sh = instance._calculate_shanten_exact(hand)

    print('=' * 130)
    print(f'{name}   正解={answer}   向听={sh}   dora指示牌={sc["dora_indicator"]}')
    print('-' * 130)
    head = '出牌      ' + ''.join(f'{lbl:>{w}}' for _, w, lbl in FIELDS)
    print(head)
    for r in sorted(pre, key=lambda x: x['total_score']):
        mark = '★' if r['tile'] == answer else ' '
        row = f'{mark}{str(r["tile"]):<9}'
        for k, w, _l in FIELDS:
            v = r.get(k, 0)
            row += f'{v:>{w}.2f}' if isinstance(v, float) else f'{v:>{w}}'
        print(row)
    print(f'  → 推荐 Top2 = {[str(r["tile"]) for r in top]}')
    print()
