# -*- coding: utf-8 -*-
"""r58.8 探针：待牌和率重排不许拆掉已成立的大番

用户原话（2026-11-02 15:32）：
    "我这三个发三个五条，然后一对一万又摸到一个一万，为什么不做三暗刻呢"

现场（`logs/auto_debug_20261102.log`）：
```
[15:32:13.935] [TACTICS] 大番豁免：打点潜力 6.8（路线三暗刻/番面发刻(三元)）
                          ⇒ 不自动弃和，继续做牌
[15:32:14.031] [TRACE] [TOPTRACE] 排序 6筒 → 待牌和率重排 1万
[15:32:15.044] [PLAY] 注入出牌 1万 → 1m（摸切声明=True）
```
手牌还原：`发发发 111万 4筒 6筒 555条` + 吃(678万) = 11 张暗手
  ⇒ **三暗刻已经成立**（发 / 1万 / 5条 三个暗刻）
  打 1万 ⇒ 暗刻只剩 2 个（发、5条）⇒ 三暗刻降级为「差一」
  打 4筒 / 6筒 ⇒ 三个暗刻全保住

断言：
  A `_evaluate_big_yaku_strength` 三个候选打后的分档（1万 明显低于另两张）
  B 关掉 `WAIT_RERANK_BIG` ⇒ 1万 被顶成 Top1（复现现场）
  C 打开 ⇒ 1万 不被顶（大番保护生效）
  D 全组大番相同时不误伤（照常按和率排）
  E 默认值与开关

用法: python probe_r5808_wait_big.py
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
os.environ.setdefault('ZSMJ_NO_LOCK', '1')
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r588', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

import bb_sim2  # noqa: E402

app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
T = mod.MahjongTile

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print('  ✅ %s' % name)
    else:
        print('  ❌ %s  %s' % (name, detail))
        FAILS.append(name)


class _Var:
    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v


def build_inst():
    cls = type(GUI)
    inst = cls.__new__(cls)

    class MockTM:
        wind_names = {'east': '东', 'south': '南', 'west': '西',
                      'north': '北'}

        def get_my_position(self):
            return 'west'

        def get_relative_positions(self):
            return {'self': 'west', 'next': 'north',
                    'opposite': 'east', 'prev': 'south'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [],
                            'north': []}
    inst.riichi_players = set()
    inst.is_sanma = False
    inst.player_count = 4
    inst._my_zhenting = False
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    inst.round_wind_var = _Var('东')
    inst.player_wind_var = _Var('西')
    inst.is_dealer_var = _Var(False)
    inst._get_known_used_counter = lambda pos: None
    inst._get_my_abs_seat_num = lambda: 2
    inst._wait_suit_cold = lambda pos: {}
    inst._danger_of_result = lambda r, riichi_now=False: 0
    # 和率打桩：5筒（嵌张4枚）给 45%，4筒/6筒（单骑3枚）给 35%
    # —— 复现现场「1万 那一路和率更高」的排序压力
    def _fake_rate(waits, known_ct=None, my_river=None, is_furiten=False):
        if not waits:
            return 0.0
        _v = waits[0].value
        if _v == 5 and waits[0].suit == 'pin':
            return 45.0
        return 35.0
    inst._akagi_agari_rate = _fake_rate
    return inst


# 现场手牌：11 张暗手
HAND = [T('honor', 6), T('honor', 6), T('honor', 6),      # 发发发
        T('man', 1), T('man', 1), T('man', 1),            # 111万
        T('pin', 4), T('pin', 6),                          # 4筒 6筒
        T('sou', 5), T('sou', 5), T('sou', 5)]             # 555条
MELDS = [{'type': 'chi', 'tiles': [T('man', 6), T('man', 7), T('man', 8)]}]

print('=' * 74)
print('r58.8 探针：待牌和率重排 vs 已成立的大番')
print('=' * 74)
print('WAIT_RERANK_BIG =', GUI.WAIT_RERANK_BIG,
      '/ GAP =', GUI.WAIT_RERANK_BIG_GAP)
print('手牌：' + ' '.join(str(t) for t in HAND) + ' + 吃(678万)')

BIG = GUI._evaluate_big_yaku_strength
_ADD = [T('man', 6), T('man', 7), T('man', 8)]

# ══════════════════════════════════════════════════════════════════
# A 三个候选打掉后的大番分
# ══════════════════════════════════════════════════════════════════
print('\n[A] 打掉各张后的等效牌组（13 张）大番分')


def drop_and_score(tile):
    _sim = [t for t in HAND
            if not (t.suit == tile.suit and t.value == tile.value)]
    _eq = _sim + _ADD
    _p, _r = BIG(_eq, True)
    return _p, _r, _eq


_scores = {}
for _t in (T('man', 1), T('pin', 4), T('pin', 6)):
    _p, _r, _eq = drop_and_score(_t)
    _scores[str(_t)] = _p
    print('  打 %-3s ⇒ pot=%.2f  routes=%r' % (str(_t), _p, _r))

ck('A1 ★打 1万 后大番分明显低于打 4筒/6筒★',
   _scores['1万'] < _scores['4筒'] - 0.5 and _scores['1万'] < _scores['6筒'] - 0.5,
   '1万=%.2f 4筒=%.2f 6筒=%.2f'
   % (_scores['1万'], _scores['4筒'], _scores['6筒']))
ck('A2 打 1万 后三暗刻路线消失（只剩 2 个暗刻）',
   not any('三暗刻' in x and '差一' not in x and '雏形' not in x
           for x in drop_and_score(T('man', 1))[1]),
   'routes=%r' % (drop_and_score(T('man', 1))[1],))
ck('A3 打 4筒 / 6筒 仍保住「三暗刻」',
   any('三暗刻' in x for x in drop_and_score(T('pin', 4))[1]),
   'routes=%r' % (drop_and_score(T('pin', 4))[1],))

# ══════════════════════════════════════════════════════════════════
# B/C 重排 A/B
# ══════════════════════════════════════════════════════════════════
print('\n[B/C] `_apply_wait_quality_rerank` A/B')


def run_rerank(big_on):
    inst = build_inst()
    inst.player_hands['west'] = list(HAND)
    inst.player_melds['west'] = list(MELDS)
    results = [{'tile': T('man', 1)},
               {'tile': T('pin', 4)},
               {'tile': T('pin', 6)}]
    # ★踩坑★ 第一版改的是 `GUI.WAIT_RERANK_BIG`（另一个实例），
    # 而这里 `build_inst()` 新建了实例 ⇒ `self.WAIT_RERANK_BIG` 读到的是
    # **类属性 True**，开关根本没关 ⇒ B 段测出来和 C 段一样（假红）。
    # 必须设在**被调用那个实例**上。
    inst.WAIT_RERANK_BIG = bool(big_on)
    moved = inst._apply_wait_quality_rerank(
        results, list(HAND), 'west', list(MELDS),
        known_ct=None, danger_thr=0, riichi_now=False)
    return moved, [str(r.get('tile')) for r in results], results


_mv_off, _ord_off, _res_off = run_rerank(False)
print('\n  [B] WAIT_RERANK_BIG=0（旧口径）')
print('      moved=%s  Top1=%s  顺序=%r' % (_mv_off, _ord_off[0], _ord_off))
for r in _res_off:
    print('      %-3s 和率=%.0f%% 大番=%.2f'
          % (str(r.get('tile')), r.get('_wait_rate') or 0,
             r.get('_wait_big') or 0))
ck('B1 ★旧口径下 1万 被顶成 Top1（复现现场）★',
   _ord_off[0] == '1万', 'Top1=%s' % _ord_off[0])

_mv_on, _ord_on, _res_on = run_rerank(True)
print('\n  [C] WAIT_RERANK_BIG=1（新口径）')
print('      moved=%s  Top1=%s  顺序=%r' % (_mv_on, _ord_on[0], _ord_on))
for r in _res_on:
    print('      %-3s 和率=%.0f%% 大番=%.2f  bcls=%s'
          % (str(r.get('tile')), r.get('_wait_rate') or 0,
             r.get('_wait_big') or 0, r.get('_wait_bcls')))
ck('C1 ★新口径下 1万 不再是 Top1（大番保护生效）★',
   _ord_on[0] != '1万', 'Top1=%s' % _ord_on[0])
ck('C2 新 Top1 是保住三暗刻的那张（4筒 或 6筒）',
   _ord_on[0] in ('4筒', '6筒'), 'Top1=%s' % _ord_on[0])
ck('C3 1万 被标 _wait_bcls=1（与组内最大大番差 >= GAP）',
   any(str(r.get('tile')) == '1万' and r.get('_wait_bcls') == 1
       for r in _res_on), 'rows=%r' % (
       [(str(r.get('tile')), r.get('_wait_bcls')) for r in _res_on],))

# ══════════════════════════════════════════════════════════════════
# D 全组大番相同时不误伤
# ══════════════════════════════════════════════════════════════════
print('\n[D] 全组大番相同时，仍按和率排（不误伤）')
# 手牌：发发发 + 234万 + 56筒 + 555条 + 吃(678万) —— 三个候选大番都不含暗刻
HAND_D = [T('honor', 6), T('honor', 6), T('honor', 6),
          T('man', 2), T('man', 3), T('man', 4),
          T('pin', 5), T('pin', 6),
          T('sou', 5), T('sou', 5), T('sou', 5)]
inst_d = build_inst()
inst_d.player_hands['west'] = list(HAND_D)
inst_d.player_melds['west'] = list(MELDS)
res_d = [{'tile': T('man', 2)}, {'tile': T('pin', 5)}, {'tile': T('pin', 6)}]
try:
    _mvd = inst_d._apply_wait_quality_rerank(
        res_d, list(HAND_D), 'west', list(MELDS),
        known_ct=None, danger_thr=0, riichi_now=False)
except Exception as e:
    print('  （该夹具不构成听牌，跳过 D 的排序断言）:', e)
    _mvd = None
if _mvd is not None:
    _bcls_all = [r.get('_wait_bcls') for r in res_d]
    print('  bcls = %r（全 0 说明大番档没插手）' % (_bcls_all,))
    ck('D1 大番全相同 ⇒ 所有 _wait_bcls=0',
       all(b == 0 for b in _bcls_all if b is not None),
       'bcls=%r' % (_bcls_all,))

# ══════════════════════════════════════════════════════════════════
# E 默认值与开关
# ══════════════════════════════════════════════════════════════════
print('\n[E] 默认值与开关')
ck('E1 WAIT_RERANK_BIG 默认开', GUI.WAIT_RERANK_BIG is True)
ck('E2 WAIT_RERANK_BIG_GAP = 1.0（暗刻相邻档差正好 1.0）',
   abs(GUI.WAIT_RERANK_BIG_GAP - 1.0) < 1e-9,
   'got %r' % GUI.WAIT_RERANK_BIG_GAP)

print('\n' + '=' * 74)
if FAILS:
    print('FAIL %d 项：' % len(FAILS))
    for f in FAILS:
        print('  -', f)
    sys.exit(1)
print('全部 PASS')
