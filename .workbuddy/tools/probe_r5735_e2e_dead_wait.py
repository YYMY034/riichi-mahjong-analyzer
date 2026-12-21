# -*- coding: utf-8 -*-
"""【r57.35 端到端】报告文字层验证 —— 用户看到的到底是"剩0张"还是"能摸2张"。

## 为什么还要这个探针（单元环不够）

`probe_r5735_live_tiles.py` 只证明了 `_get_known_used_counter(include_mine=True)`
算出 1筒 = 4。**"函数返回值对" ≠ "报告里那个字变了"** —— 项目里反复踩过
"字段存在/值对，但不真参与计算/不真显示"的坑（MEMORY 探针纪律⑤）。
真正的验收标准是用户眼睛看到的那一行字：
    改前：`1筒(活张2)`
    改后：`1筒(剩0张)`

## 夹具 = 用户实锤那一手（14:23:09）

    暗手   1123p 123s   （7 张，含 1筒 ×2）
    副露   789m / 789s   （6 张，均不含 1筒）
    合计 13 张 ⇒ 听 1筒 / 4筒（2p3p 两面）
    牌河   1筒 ×2（玩家3 14:21:07、玩家1 14:21:14）
    指示牌 3p（**不是** 1筒 —— 用户猜"在宝牌指示器上"，实测不在）

    ⇒ 4 张 1筒 全见 ⇒ 雀魂面板「剩 0 张」

用法：python probe_r5735_e2e_dead_wait.py [源码路径]
"""

import importlib.util
import os
import re
import sys
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_e2e5735', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['mj_e2e5735'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None      # 隔离铁律：不污染实盘日志

G = MOD.CompleteMahjongRecordEnhancedGUI
MT = MOD.MahjongTile

PASS = FAIL = 0
FAILS = []


def chk(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  [PASS] %s' % name)
    else:
        FAIL += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, detail))


# ────────── Tk 组件替身（不建真 GUI：真 Tk 在 CI/无显示环境会炸） ──────────
class FakeText(object):
    def __init__(self):
        self.buf = []

    def config(self, **kw):
        pass

    configure = config

    def delete(self, *a, **kw):
        del self.buf[:]

    def insert(self, idx, txt, *tags):
        self.buf.append(str(txt))

    def tag_config(self, *a, **kw):
        pass

    def see(self, *a, **kw):
        pass

    def get(self, *a, **kw):
        return ''.join(self.buf)


class FakeLabel(object):
    def config(self, **kw):
        pass

    configure = config


class FakeRoot(object):
    def after(self, ms, fn=None, *a, **kw):
        if callable(fn):
            try:
                fn(*a, **kw)
            except Exception:
                pass
        return 'after-id'

    after_cancel = lambda self, *a, **kw: None
    after_idle = lambda self, fn=None, *a, **kw: (
        fn(*a, **kw) if callable(fn) else None)
    winfo_exists = lambda self, *a, **kw: 1


class FakeVar(object):
    def __init__(self, v=None):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}


def parse(s):
    out = []
    for tok in s.split():
        out += [MT(_SUIT[tok[-1]], int(c)) for c in tok[:-1]]
    return out


def build():
    """复刻 14:23:09 那一手：暗手 7 张 + 副露 2 组 = 13 张（听 1筒/4筒）"""
    from wind_analyzer import MahjongTurnManager
    # 不建真 Tk root：分析核只往 rec_text/analysis_text 写文本，替身足够，
    # 且无显示环境下 tk.Tk() 会直接抛 TclError（MEMORY 纪律⑦的反面教训）。
    g = G.__new__(G)
    g.root = FakeRoot()
    g.turn_manager = MahjongTurnManager()
    g.turn_manager.set_player_wind('东')
    pos = g.turn_manager.get_my_position()
    g.round_wind_var = FakeVar('东')
    g.player_wind_var = FakeVar('东')
    g.is_dealer_var = FakeVar(False)
    g.is_sanma = False
    g._noyaku_cache = {}
    g.round_wind = '东'
    g.player_wind = '东'
    g.my_seat = pos
    g.is_dealer = False
    g.tiles_left = 40
    g.riichi_players = set()
    g.current_dora_indicators = parse('3p')
    g.discard_pool = []
    g._last_drawn_tile = None
    g._last_drawn_code = ''
    g._kuikae_ban = None
    g._auto_epoch = 0
    g._server_operations = None
    g._server_operations_tile = None
    g._analysis_loading_active = False
    g.mini_overlay = None
    g.rec_text = FakeText()
    g.analysis_text = FakeText()
    g.rec_highlight_lbl = FakeLabel()
    g._auto_play_enabled = False
    g._current_best_discard = None
    g._last_can_win = False
    g._last_discard_results = None
    g._opp_tsumogiri = {}
    g._mc_cache = None

    hands = {p: [] for p in ('east', 'south', 'west', 'north')}
    melds = {p: [] for p in ('east', 'south', 'west', 'north')}
    hands[pos] = parse('1123p 123s')          # 含 1筒 ×2
    melds[pos] = [
        {'tiles': parse('789m'), 'type': 'chi'},
        {'tiles': parse('789s'), 'type': 'chi'},
    ]
    g.player_hands = hands
    g.player_melds = melds
    # 牌河：1筒 出现 2 次（别家各一次；我方牌河只有 4z，避免自己振听干扰）
    g.public_discards = {p: [] for p in ('east', 'south', 'west', 'north')}
    g.public_discards[pos] = parse('4z')
    _opp = [p for p in ('east', 'south', 'west', 'north') if p != pos]
    g.public_discards[_opp[0]] = parse('1p 5m 9s')
    g.public_discards[_opp[1]] = parse('1p 2s 7z')
    g.public_discards[_opp[2]] = parse('3m 6p')
    g._analysis_hand_snapshot = tuple(
        sorted((t.suit, t.value) for t in hands[pos]))
    g._last_base_shanten = None
    try:
        g._mc_get_tables(force=True)
    except Exception as _e:
        print('  [mc] 建表跳过 %r' % (_e,))
    return g


print('=' * 76)
print(' r57.35 端到端：报告文字是否真的写"剩0张"')
print('=' * 76)

txt = ''
g = None
try:
    g = build()
    g._smart_discard_analysis_core()
    txt = g.rec_text.get() or ''
except Exception as e:
    import traceback
    traceback.print_exc()
    chk('E2E0 分析核可跑', False, '%r' % (e,))

# 【2026-11-01 阈值 200→120】这是**冒烟断言**（"分析核跑了、产出了文字"），
# 不是行为契约。裁决理由的文案长短会随结论变化：本夹具原来是
#   「📌 碰不改变向听…| ✅ 碰后可做【纯全带幺九】…| ❌ 碰要拆顺子…」
# r57.90 修正全带误报后，结论变成
#   「❌ 不推荐：副露后无役，唯一役路【纯全带幺九】被打断，和不了牌」
# —— 决策没变（都是 ❌不推荐），只是理由更准、更短（177 字）。
# 真正的行为断言是下面的 E2E1/E2E2/E2E3（"剩0张"文案），别把长度当契约。
chk('E2E0 分析核可跑且产出报告文字', len(txt) > 120, 'len=%d' % len(txt))

print('\n--- 报告里与待牌有关的行 ---')
_got = []
for ln in txt.split('\n'):
    if ('听' in ln or '待牌' in ln or '活张' in ln or '剩0张' in ln
            or '1筒' in ln or '4筒' in ln):
        _got.append(ln)
        print('   | ' + ln)
if not _got:
    print('   (无)')

print('\n--- 断言 ---')

chk('E2E1 报告对 1筒 标"剩0张"（与雀魂听牌面板同一用词）',
    re.search(r'1筒[^\n]{0,14}剩0张', txt) is not None,
    '未找到 "1筒…剩0张"')

chk('E2E2 报告不再出现"1筒…活张2"（旧口径的错值）',
    re.search(r'1筒[^\n]{0,14}活张2', txt) is None,
    '仍出现活张2')

chk('E2E3 4筒 未被误标"剩0张"（另一门待牌仍有活张）',
    re.search(r'4筒[^\n]{0,14}剩0张', txt) is None,
    '4筒被误判死')

print('\n' + '=' * 76)
print(' 合计 %d PASS / %d FAIL' % (PASS, FAIL))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 76)
sys.exit(0 if FAIL == 0 else 1)
