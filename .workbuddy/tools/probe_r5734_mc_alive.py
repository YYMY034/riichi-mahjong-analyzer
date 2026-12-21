# -*- coding: utf-8 -*-
"""【r57.34 诊断】MC 采样表为什么是空的。

实盘日志 `[MC] MC表 0家 耗时0.00s（空表=回落启发式）` 423/427 次 ——
蒙特卡洛在真实对局里等于**没在工作**。本探针把原因二分：

  H1「主线程闸门」—— `_mc_get_tables` 在 main thread 且无缓存 ⇒ 直接
      返回 None，一次采样都不做（源码 11358）。
  H2「采样构造失败」—— 后台线程路径下 `_mc_construct_tenpai_hand` 或
      `_find_winning_tiles` 全程返回 None ⇒ tables 真的是空 dict。

判法：
  · `force=True`（绕过主线程闸门）仍得到 0 家 ⇒ H2 成立
  · `force=True` 拿到 3 家 ⇒ H1 成立（生产路径根本没进到采样）

用法：python probe_r5734_mc_alive.py [源码路径]
"""

import importlib.util
import os
import sys
import time
import tkinter as tk
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_mc_probe', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['mj_mc_probe'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None      # 隔离铁律

G = MOD.CompleteMahjongRecordEnhancedGUI
MT = MOD.MahjongTile

PASS = FAIL = 0


def chk(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        print('  [FAIL] %s   %s' % (name, detail))


class MockTM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

    def get_my_position(self):
        return 'east'

    def get_relative_positions(self):
        return {'self': 'east', 'next': 'south', 'opposite': 'west', 'prev': 'north'}


_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


def build():
    """造一个真实中盘态：4 家各 12~13 张牌河，我手牌 13 张。"""
    g = G.__new__(G)
    g.turn_manager = MockTM()
    g.root = tk.Tk()
    g.root.withdraw()
    # 我：13 张一向听
    myhand = parse('123m 456m 78m 23p 45p 6s 9s')
    g.player_hands = {'east': myhand, 'south': [], 'west': [], 'north': []}
    g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    # 别家牌河：真实感的散牌
    g.public_discards = {
        'east': parse('1z 9p'),
        'south': parse('1m 4z 7p 2s 8m 3z 6p 9s 5z 1p 7s 4m'),
        'west': parse('9m 2z 5p 1s 8p 4z 3m 7z 2p 6z 9s 4p'),
        'north': parse('2m 6z 8s 3p 5m 7p 1z 4s 9p 2s 6m 8z'),
    }
    g.riichi_players = set()
    g.current_dora_indicators = parse('3s')
    g.is_sanma = False
    g.mini_overlay = None
    g._mc_cache = None
    g.tiles_left = 60
    # ★夹具前提★：`_read_opponent_profile` 会读 `_opp_tsumogiri`（__init__ 里
    # 初始化为 {}）。裸实例缺它 ⇒ profile 全部抛 AttributeError ⇒ `_mc_get_tables`
    # 里 `except: continue` 三家全跳过 ⇒ tables={} ⇒ **假阳性"H2 采样链断了"**。
    # 第一次跑就踩到这个：探针必须先把夹具的语义前提补齐，否则测的是夹具。
    g._opp_tsumogiri = {}
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='东')
    g.is_dealer_var = tk.BooleanVar(value=False)
    return g


g = build()

print('=' * 74)
print(' MC 采样表存活探针')
print('=' * 74)
print('  常量：_MC_BUDGET_S=%.1f  _MC_N_PER_OPP=%d  _MC_MIN_N=%d'
      % (G._MC_BUDGET_S, G._MC_N_PER_OPP, G._MC_MIN_N))

# --- 1. 主线程默认调用（复刻生产路径的闸门）---
t0 = time.time()
d_main = g._mc_get_tables()
print('\n[1] 主线程默认调用（force=False）')
print('    返回 = %r   耗时 %.3fs' % (
    None if d_main is None else ('键命中，tables=%d家' % len(d_main.get('tables') or {})),
    time.time() - t0))
chk('H1 判据：主线程 force=False 返回 None（闸门生效）',
    d_main is None,
    '实际返回 %r' % (d_main,))

# --- 2. 绕过闸门强制算 ---
g._mc_cache = None
t0 = time.time()
d_force = g._mc_get_tables(force=True)
el = time.time() - t0
tb = (d_force or {}).get('tables') or {}
print('\n[2] force=True（绕过主线程闸门，真做采样）')
print('    返回 tables=%d家  耗时 %.2fs' % (len(tb), el))
for pos, tab in tb.items():
    print('      %-6s n=%s 听牌率=%.1f%% 待牌%d种 t_rate=%.2f'
          % (pos, tab.get('n'), 100 * tab.get('tenpai_rate', 0),
             len(tab.get('p_ron') or {}), tab.get('t_rate', 0)))

chk('H2 判据：force=True 能产出 >=1 家 MC 表（采样构造本身可用）',
    len(tb) >= 1,
    'tables=%d家（若为 0 则采样构造链断了，不是闸门问题）' % len(tb))
chk('三家对手都有表（4 人麻将，我=东家）', len(tb) == 3,
    '实际 %d 家：%s' % (len(tb), list(tb)))

if tb:
    _any = any((t.get('p_ron') or {}) for t in tb.values())
    chk('p_ron 非空（危险度才有输入）', _any)
    _tr = [t.get('tenpai_rate', 0) for t in tb.values()]
    chk('tenpai_rate 在 (0,1] 内（构造式采样必听）',
          all(0 < x <= 1.0 for x in _tr), '实际 %s' % _tr)

# --- 3. 缓存复用 ---
# ★注意★：缓存命中要求 `force=False`（源码 `and not force`）。首版这里传了
# force=True 去测缓存 ⇒ 必然重算 0.07s ⇒ 假红。测缓存必须走 force=False。
t0 = time.time()
d2 = g._mc_get_tables()
el2 = time.time() - t0
print('\n[3] 同状态 force=False：%.4fs（键相同 ⇒ 应命中缓存）' % el2)
chk('同状态第二次调用命中缓存（<0.02s 且 tables 非空）',
    el2 < 0.02 and len((d2 or {}).get('tables') or {}) == 3,
    '实际 %.4fs / tables=%r' % (el2, None if d2 is None
                                else len(d2.get('tables') or {})))

# --- 4. 跳过原因可见性（r57.34 新增诊断） ---
print('\n[4] 诊断字段：skips=%r  pool_n=%r'
      % ((d_force or {}).get('skips'), (d_force or {}).get('pool_n')))
chk('r57.34 起 data 带 skips/pool_n（空表能说清原因）',
    'skips' in (d_force or {}) and 'pool_n' in (d_force or {}))

# --- 5. 副露家被跳过的边界（need<4 ⇒ k_meld>=4 必须跳过，且要留痕） ---
g2 = build()
g2._mc_cache = None
g2.player_melds['south'] = [
    {'tiles': parse('123m'), 'type': 'chi', 'is_ankan': False},
    {'tiles': parse('456m'), 'type': 'chi', 'is_ankan': False},
    {'tiles': parse('789p'), 'type': 'chi', 'is_ankan': False},
    {'tiles': parse('111s'), 'type': 'pon', 'is_ankan': False},
]
d3 = g2._mc_get_tables(force=True)
sk = (d3 or {}).get('skips') or []
print('\n[5] 四副露的南家：skips=%r  tables=%d家'
      % (sk, len((d3 or {}).get('tables') or {})))
chk('四副露家被跳过（need=1<4）且 skips 留痕',
    any(str(x).startswith('sout') for x in sk),
    'skips=%r' % (sk,))

print('\n合计 %d PASS / %d FAIL' % (PASS, FAIL))
print('=' * 74)
print(' 结论：')
if len(tb) >= 1 and d_main is None:
    print('  ★H1 成立 —— MC 采样器本身是好的，但生产调用路径拿不到表。')
    print('    最可能是 `_mc_get_tables` 的「主线程不做重计算」闸门把整条通道')
    print('    掐断了（日志 423/427 次 `0家 耗时0.00s` 与 None 返回完全吻合）。')
elif len(tb) == 0:
    print('  ★H2 成立 —— 即使绕过闸门也造不出表，采样构造链断了。')
else:
    print('  ★两个假设都不成立，需要另找原因。')

sys.exit(0 if FAIL == 0 else 1)
