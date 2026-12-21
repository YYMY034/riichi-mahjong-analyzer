# -*- coding: utf-8 -*-
"""【r56.92】4万点炮修复探针：显示与罚分必须同源

实盘（2026-10-24 20:28:38）：浮窗写"对家要: 4万7%·3万7%·3筒7%"
（三张同分并列，保位重排把 4万 顶到 Top1），而罚分端 4万 掉出 Top3
⇒ wait_hit=0，4万 以 -14.22 分拿 Top1 打出去点炮。

修复：计算搬到 `_opponent_wait_top_list()`，显示（ranking_text）与
罚分（top_hits）都消费它 ⇒ 一处算两处用，物理上不可能再分裂。

A 组 同源一致性：显示文本里的牌集合 == top_hits 的牌集合
B 组 保位重排：_mc_promoted 抬上去的牌，两边都必须认
C 组 危险度保底：榜单含它但 _danger_against=0 ⇒ danger_score >= 7
D 组 源码结构

夹具纪律：`cls.__new__` 真实实例；隔离 auto_diag；
`_danger_against` 用可控桩（它吃 MC 表，实盘难以复现）；
argv[1] 支持变异；源码只读一次。
"""
import importlib.util
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')
_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
for _p in (ROOT, _SRC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

spec = importlib.util.spec_from_file_location('zsmj_cur_r5692', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['zsmj_cur_r5692'] = CUR
spec.loader.exec_module(CUR)
CUR.auto_diag = lambda *a, **k: None

import tkinter as tk
from mahjong_analyzer_complete import MahjongTile as MT

PASS = [0]
FAIL = [0]


def ck(name, cond, extra=''):
    if cond:
        PASS[0] += 1
        print('PASS  %s' % name)
    else:
        FAIL[0] += 1
        print('FAIL  %s   %s' % (name, extra))


def parse(s):
    out = []
    for tok in s.split():
        suit = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}[tok[-1]]
        for c in tok[:-1]:
            out.append(MT(suit, int(c)))
    return out


class _TM:
    wind_names = {0: '东', 1: '南', 2: '西', 3: '北'}

    def get_my_position(self):
        return 3

    def get_relative_positions(self):
        # 我=3 ⇒ 上家 prev=2, 对家 opposite=1, 下家 next=0
        return {'self': 3, 'next': 0, 'opposite': 1, 'prev': 2}

    def set_player_wind(self, w):
        pass

    def set_dealer_status(self, d):
        pass


def mkinst(danger_fn):
    """danger_fn(pos, tile) -> 0~10"""
    g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(
        CUR.CompleteMahjongRecordEnhancedGUI)
    g.turn_manager = _TM()
    g.player_hands = {0: [], 1: [], 2: [], 3: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    # 每家 6 张河（n_discard>=4 才不被降噪过滤）
    g.public_discards = {
        0: parse('1m 2m 3m 1p 2p 3p'),
        1: parse('4m 5m 6m 4p 5p 6p'),
        2: parse('7m 8m 9m 7p 8p 9p'),
        3: parse('1s 2s 3s 1z 2z 3z'),
    }
    g.riichi_players = set()
    g.tiles_left = 40
    g.game_scores = [25000] * 4
    g.is_sanma = False
    g.current_dora_indicators = []
    g._mc_cache = None            # 无 MC 表 ⇒ threshold=6
    g._mc_hold = {}
    g._mc_promoted = {}
    g._craft_target = None
    g._my_zhenting = False
    g._auto_play_enabled = False
    g._auto_epoch = 3
    g._auto_replay_epoch = 4
    g._server_operations = {'types': [1]}
    g._server_operations_ts = 123.0
    g._server_tingpais = []
    g._get_field_status = lambda: {'tiles_left': 40}
    g._riichi_perm_ok = lambda: True
    g._get_my_abs_seat_num = lambda: 3
    g._max_danger_of_tile = lambda t: ('', '', 0)
    g._riichi_declare_wait_rank = lambda t: (99, '', '', False, 0)
    g._update_work_log = lambda *a, **k: None
    g.root = tk.Tk()
    g.root.withdraw()
    g.round_wind_var = tk.StringVar(value='东')
    g.player_wind_var = tk.StringVar(value='北')
    _orig_after = g.root.after

    def _safe_after(ms, func=None, *a):
        if func is not None:
            try:
                func(*a)
            except Exception:
                pass
            return 0
        return _orig_after(ms)

    g.root.after = _safe_after
    # stub：_danger_against(tile, prof, known_ct)
    g._danger_against = lambda t, prof, kc: danger_fn(t)
    g._bayes_wait_dist = lambda prof: ({}, {})
    return g


# ================= A 组：同源一致性 =================
print('===== A. 显示 == 罚分（同源）=====')

# 场景：4万/3万/3筒 三张并列 10 分（复刻实盘"三张 7% 并列"）
TIED = {('man', 4): 10, ('man', 3): 10, ('pin', 3): 10}


def _d_tied(t):
    return TIED.get((t.suit, t.value), 0)


gA = mkinst(_d_tied)
txt = gA._opponent_wait_ranking_text()
hits = gA._opponent_wait_top_hits()
print('  显示 =', repr(txt))
print('  罚分 =', {str(k): v for k, v in hits.items()})

# 从显示文本提取牌名
import re
names = set()
for m in re.finditer(r'(\d)([万筒条])', txt):
    names.add(({'万': 'man', '筒': 'pin', '条': 'sou'}[m.group(2)],
               int(m.group(1))))
for m in re.finditer(r'(东|南|西|北|白|发|中)', txt):
    names.add(('honor', {'东': 1, '南': 2, '西': 3, '北': 4,
                        '白': 5, '发': 6, '中': 7}[m.group(1)]))
hit_set = set((t.suit, t.value) for t in hits)
ck('A1 显示牌集 == 罚分牌集',
   names and names == hit_set,
   '显示=%r 罚分=%r' % (sorted(names), sorted(hit_set)))
ck('A2 4万 进罚分（实盘 bug 的核心断言）',
   ('man', 4) in hit_set,
   'hits=%r' % (sorted(hit_set),))
ck('A3 4万 wait_hit 应为 8 分档（rank=0）',
   hits.get(MT('man', 4)) is not None
   and hits[MT('man', 4)][0] in (0, 1, 2),
   repr(hits.get(MT('man', 4))))

# ================= B 组：保位重排必须两边都认 =================
print('===== B. 保位重排（_mc_promoted）=====')
# 只有 4万/3万/3筒 三张 >= 6；把 4万 标为"保位"（对家=pos 1）
# 危险度：3万=10, 3筒=9, 4万=6（最低）⇒ 不重排时 4万 是第 3；
# 重排后 4万 提到第 1。显示与罚分都必须认这个新名次。
TIED2 = {('man', 3): 10, ('pin', 3): 9, ('man', 4): 6}


def _d_tied2(t):
    return TIED2.get((t.suit, t.value), 0)


gB = mkinst(_d_tied2)
gB._mc_promoted = {1: {('man', 4)}}
txtB = gB._opponent_wait_ranking_text()
hitsB = gB._opponent_wait_top_hits()
print('  显示 =', repr(txtB))
print('  罚分 =', {str(k): v for k, v in hitsB.items()})
_r4 = hitsB.get(MT('man', 4))
ck('B1 保位牌 4万 进罚分', _r4 is not None, repr(_r4))
ck('B2 保位牌 4万 罚分名次=0（被提到 Top1）',
   _r4 is not None and _r4[0] == 0, repr(_r4))
ck('B3 显示里 4万 排在对家第一位',
   '对家要: 4万' in txtB, repr(txtB))

# ================= C 组：危险度保底 =================
print('===== C. 榜单 Top3 强制抬进危险度 =====')


def _run_core(g):
    g.player_hands[3] = parse('467m 678p 11124677s')
    g.current_dora_indicators = [MT('pin', 1)]
    g._last_discard_results = None
    try:
        g._smart_discard_analysis_core()
    except Exception as e:
        print('  core ERR', type(e).__name__, e)
    for _ in range(5):
        try:
            g.root.update()
        except Exception:
            pass
    return g._last_discard_results or []


# 4万 在榜单里（10 分并列），但 _danger_against 说 0（复刻"打牌风险≠自摸概率"）
gC = mkinst(_d_tied)
resC = _run_core(gC)
r4 = None
for r in resC:
    if (r['tile'].suit, r['tile'].value) == ('man', 4):
        r4 = r
        break
ck('C1 榜单含 4万 ⇒ danger_score 抬到 >=7',
   r4 is not None and r4.get('danger_score', 0) >= 7,
   'danger=%r' % (r4.get('danger_score') if r4 else None))
ck('C2 4万 带 wait_hit（进重罚档，>=5 分）',
   r4 is not None and r4.get('wait_hit', 0) >= 5,
   'wait_hit=%r（Top1=8 / Top2-3=5，按它在最靠前那家的名次）'
   % (r4.get('wait_hit') if r4 else None))
ck('C3 4万 total 含 8 分罚分（对比无榜单时的 -14.22）',
   r4 is not None and r4.get('total_score', 0) > 0,
   'total=%r' % (r4.get('total_score') if r4 else None))
if r4 is not None:
    print('  4万 total=%.2f danger=%s wait_hit=%s'
          % (r4.get('total_score'), r4.get('danger_score'),
             r4.get('wait_hit')))

# C4 不在榜单的牌不许抬档（区分度：防止"对所有牌都抬 7"的死守门）
gC2 = mkinst(lambda t: 0)
resC2 = _run_core(gC2)
_bad = [r for r in resC2 if r.get('danger_score', 0) >= 7]
ck('C4 榜单空 ⇒ 无牌被抬档（无差别抬档 = 死守门）',
   not _bad, '被抬牌=%r' % ([str(r['tile']) for r in _bad],))

# ================= D 组：源码结构 =================
print('===== D. 源码结构 =====')
src_text = io.open(SRC, encoding='utf-8').read()
ck('D1 _opponent_wait_top_list 已定义',
   'def _opponent_wait_top_list(' in src_text)
ck('D2 ranking_text 调用 top_list（同源）',
   'top_map = self._opponent_wait_top_list(' in src_text)
ck('D3 top_hits 调用 top_list（同源）',
   src_text.count('self._opponent_wait_top_list(') >= 2)
ck('D4 top_hits 不再自己算 _danger_against',
   '_danger_against' not in
   src_text.split('def _opponent_wait_top_hits')[1].split('def ')[0])
ck('D5 危险度保底段存在（行为断言，见 C1；此处只钉"取最大值"语义）',
   'if danger_score < _wl_d:' in src_text
   and 'danger_score = _wl_d' in src_text)

print()
print('===== 结果：%d PASS / %d FAIL =====' % (PASS[0], FAIL[0]))
sys.exit(1 if FAIL[0] else 0)
