# -*- coding: utf-8 -*-
"""口径 (b) 批处理探针：离线重放每个 tsumo 决策点，拿「我算法自己的」Top1/Top3

任务规格 §4 口径 (b)：
    「对每个 tsumo 决策点用探针重放 `_smart_discard_analysis_core`，拿程序推荐
     Top1 参与对比。≈5000 次调用，需写批处理探针」

与口径 (a) 的区别：
    (a) 拿「实战切牌」当我方代理 —— 零成本，但那是人的决策，不是算法的
    (b) 本脚本 —— 真跑算法，拿到算法自己的排序，才能回答「比 akochan 强多少」

实现要点（都是踩出来的）：
  · 从 mjson 事件流重建状态：手牌/副露/全场舍牌/宝牌指示牌/自风场风/立直者
  · 座位→风位映射：pos_idx = (seat - oya) % 4，wind_order[pos_idx]；
    程序内部 'east' 恒指东家（庄家），position_map 依赖这一点
  · 排序真值取 `self._last_discard_results`（源码 8670 行落的盘，是**最终**顺序，
    含好形率分层/守门垫后/役质变分区全部后处理）。
    不要自己按 total_score 重排 —— 那会漏掉 gs_good 分区（实测会翻案）
  · root.after 换成同步执行：核心是后台线程设计，显示走 after，同步化才能拿到结果
  · 裸实例缺 turn_manager ⇒ MockTurnManager；缺的杂项属性由类级 __getattr__ 兜底
  · 每点前清 _analysis_hand_snapshot（否则命中上一点的旧快照，静默算错）
  · tiles_left 用 70 - 全场 tsumo 计数近似（只影响终盘危险度阈值）

用法：
    python offline_discard_probe.py --games <清单.txt> --out <out.json> [--procs 4]
    python offline_discard_probe.py --games <清单.txt> --limit 3 --out /tmp/t.json
"""
import argparse
import importlib.util
import io
import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
# 【r57.75】可用环境变量 MJ_PROBE_SRC 指向任意快照版本（真实日志回放对比两版决策）。
# 用 env 而不是 CLI 参数：worker 是 spawn 子进程，模块级常量随 env 一起继承，
# 不用改 job 结构。用法：MJ_PROBE_SRC=<快照.py> python offline_discard_probe.py ...
SRC = os.environ.get('MJ_PROBE_SRC') or (ROOT / '日麻记牌器增强版.py')
MJAI_DIR = ROOT / 'logs' / 'mjai'

WIND_ORDER = ['east', 'south', 'west', 'north']
WIND_NAMES = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
BAKAZE = {'E': '东', 'S': '南', 'W': '西', 'N': '北'}
HONOR = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
SUIT = {'m': 'man', 'p': 'pin', 's': 'sou'}
SUIT_BACK = {'man': 'm', 'pin': 'p', 'sou': 's'}
HONOR_BACK = {1: 'E', 2: 'S', 3: 'W', 4: 'N', 5: 'P', 6: 'F', 7: 'C'}


# ---------------------------------------------------------------- 牌面转换
_T = None          # 由 load_engine() 注入的 MahjongTile


def tok2tile(tok):
    """mjson token -> MahjongTile（'5mr' 是赤五）"""
    T = _T
    if tok is None or tok == '?':
        return None
    if tok in HONOR:
        return T('honor', HONOR[tok])
    red = tok.endswith('r')
    if red:
        tok = tok[:-1]
    suit, num = tok[-1], int(tok[0])
    return T(SUIT[suit], num, red)


def tile2tok(t):
    """MahjongTile -> mjson token（赤五按数值输出，比较时再去 r）"""
    if t.suit == 'honor':
        return HONOR_BACK.get(t.value, '?')
    return '%d%s' % (t.value, SUIT_BACK.get(t.suit, '?'))


CN_BACK = {'东': 'E', '南': 'S', '西': 'W', '北': 'N',
           '白': 'P', '发': 'F', '中': 'C'}
CN_SUIT_BACK = {'万': 'm', '筒': 'p', '条': 's'}


def cn2tok(name):
    """'南' / '7条' -> mjson token（程序显示用的是 MahjongTile.__str__）"""
    if not name:
        return None
    name = str(name).strip()
    if name in CN_BACK:
        return CN_BACK[name]
    if len(name) == 2 and name[0].isdigit() and name[1] in CN_SUIT_BACK:
        return name[0] + CN_SUIT_BACK[name[1]]
    return None


def norm(tok):
    """归一化：'5mr' -> '5m'（我方 is_red 不参与比较，比较也必须同口径）"""
    return tok[:-1] if tok and tok.endswith('r') else tok


# ---------------------------------------------------------------- 引擎装载
def load_engine():
    sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location('mj_probe', str(SRC))
    mod = importlib.util.module_from_spec(spec)
    sys.modules['mj_probe'] = mod
    spec.loader.exec_module(mod)
    mod.auto_diag = lambda *a, **k: None
    global _T
    _T = mod.MahjongTile
    G = mod.CompleteMahjongRecordEnhancedGUI

    # ★不要给类挂 __getattr__ 兜底★：源码里到处是
    #   `if hasattr(self, '_xxx_cache'): self._xxx_cache.clear()`
    # 兜底后 hasattr 恒 True，反而 None.clear() 必炸。
    # 缺的属性在 Probe.__init__ 里显式补齐。
    return mod, G


class MockTurnManager(object):
    def __init__(self, my_wind):
        self.wind_names = dict(WIND_NAMES)
        self.wind_order = list(WIND_ORDER)
        self.player_wind = my_wind
        self.position_map = {
            '东': {'self': 'east', 'next': 'south', 'opposite': 'west', 'prev': 'north'},
            '南': {'self': 'south', 'next': 'west', 'opposite': 'north', 'prev': 'east'},
            '西': {'self': 'west', 'next': 'north', 'opposite': 'east', 'prev': 'south'},
            '北': {'self': 'north', 'next': 'east', 'opposite': 'south', 'prev': 'west'},
        }
        self.current_turn = self.get_my_position()

    def get_my_position(self):
        return self.position_map[self.player_wind]['self']

    def get_relative_positions(self):
        return self.position_map[self.player_wind]


class Probe(object):
    """一个进程一个实例，跨决策点复用（省掉 1.4MB 源码的重复导入）"""

    def __init__(self):
        import tkinter as tk
        self.mod, self.G = load_engine()
        self.T = self.mod.MahjongTile
        self.tk = tk
        g = self.G.__new__(self.G)
        self.g = g
        g.root = tk.Tk()
        g.root.withdraw()

        def _sync_after(ms, func=None, *a, **kw):
            if func is not None:
                try:
                    func(*a, **kw)
                except Exception:
                    pass
                return 0
            return None

        g.root.after = _sync_after
        g.analysis_text = tk.Text(g.root)
        g.rec_text = tk.Text(g.root)
        g.rec_highlight_lbl = tk.Label(g.root)
        g.work_log_text = tk.StringVar()
        g._stop_analysis_loading = lambda: None
        g._update_work_log = lambda msg: None
        g._stop_meld_flash = lambda: None
        g._start_mini_meld_flash = lambda *a, **k: None
        g.is_sanma = False
        g.mini_overlay = None
        g._is_my_turn = True
        g._analysis_thread = None
        g._analysis_loading_active = False
        g.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}
        # 核心函数开头会 clear 这四个缓存（裸实例没有 __init__）
        g._shanten_cache = {}
        g._one_step_cache = {}
        g._win_tiles_cache = {}
        g._advance_count_cache = {}

        # ---- 副露读牌权重扫参（PROBE_MRW / PROBE_MRW_RIICHI）----
        # 对手副露修正后 `_meld_profiles` 首次非空 ⇒ 这套读牌子系统在评测里
        # 第一次被激活，权重（5.0/4.0）从未被验证过。
        _mrw = os.environ.get('PROBE_MRW', '').strip()
        if _mrw:
            try:
                self.mod.MELD_READ_W = float(_mrw)
            except ValueError:
                pass
        _mrwr = os.environ.get('PROBE_MRW_RIICHI', '').strip()
        if _mrwr:
            try:
                self.mod.MELD_READ_W_RIICHI = float(_mrwr)
            except ValueError:
                pass

        # ---- 绝对进张守护权重扫参（PROBE_UKW_SCALE / PROBE_UKW）----
        # 对手副露修正后牌池变小 ⇒ `_uk_gap` 系统性缩小 ⇒ 守护欠罚。
        # 这里覆盖模块常量，用于扫参找新标定值。
        #   PROBE_UKW_SCALE=1.5      → 2.2/1.0 同乘 1.5
        #   PROBE_UKW=3.3,1.5        → 显式指定 (近听, 两向听)
        _uks = os.environ.get('PROBE_UKW_SCALE', '').strip()
        _ukv = os.environ.get('PROBE_UKW', '').strip()
        if _uks:
            try:
                k = float(_uks)
                self.mod.UKEIRE_ABS_W_NEAR = 2.2 * k
                self.mod.UKEIRE_ABS_W_FAR = 1.0 * k
            except ValueError:
                pass
        elif _ukv:
            try:
                a, b = _ukv.split(',')
                self.mod.UKEIRE_ABS_W_NEAR = float(a)
                self.mod.UKEIRE_ABS_W_FAR = float(b)
            except ValueError:
                pass

        # ---- 「别家每副露 1 组 ⇒ 防守权重 +X」扫参（PROBE_WSM）----
        # 背景（2026-10-26 归因）：`diag_early_regress.py` 已证明 1-6 巡的
        # regret 位移**不是整体平移**（未换牌的 2184 点 Δ 恒为 0），而是
        # 303 个「换了 Top1」的点里 60.7% 变差。`diag_field_diff.py` 逐项
        # 拆开后，翻转点上最大的一项位移是 `defense_term`，而它同时受
        # 三条通道影响：
        #   ① `other_meld_count * W_SAFETY_PER_MELD` 抬高 w_safety
        #      （3 向听+ 档基础 1.0 ⇒ 1 组副露就 ×2.5，反向堆在早期）
        #   ② `safety_score` 因 all_known_counter 变准而重算
        #   ③ `meld_read_score * MELD_READ_W`（已单独扫过：只值 −0.003）
        # 本开关单独扫 ①，其余不动。
        _wsm = os.environ.get('PROBE_WSM', '').strip()
        if _wsm:
            try:
                self.mod.W_SAFETY_PER_MELD = float(_wsm)
            except ValueError:
                pass

        # ---- 早期「副露读牌巡目成熟度」门控（PROBE_DEFGATE）----
        # 主程序侧的真开关是 EARLY_DEF_BLIND_MELD：True 时按 tiles_left 算
        # 成熟度（55→0, 40→1），成熟度 0 = 安全度用"看不见副露"的口径、
        # 副露读牌完全不生效。默认 False ⇒ 线上零变化。
        _dg = os.environ.get('PROBE_DEFGATE', '').strip()
        if _dg in ('1', 'on', 'yes'):
            self.mod.EARLY_DEF_BLIND_MELD = True
        elif _dg in ('0', 'off', 'no'):
            self.mod.EARLY_DEF_BLIND_MELD = False
        _dtl = os.environ.get('PROBE_DEFTL', '').strip()
        if _dtl:
            # 软斜坡上界（tiles_left >= 此值 ⇒ 完全缩放）
            try:
                self.mod.EARLY_DEF_TL_HI = float(_dtl)
            except ValueError:
                pass
        _dtl2 = os.environ.get('PROBE_DEFTLLO', '').strip()
        if _dtl2:
            try:
                self.mod.EARLY_DEF_TL_LO = float(_dtl2)
            except ValueError:
                pass

        # ---- MC 口径开关（PROBE_MC）----
        # ★这是「离线 ≡ 在线」的命门★
        # `_smart_discard_analysis_core` 在线上跑在**后台线程**里，所以
        # L6482 的 `self._mc_get_tables()` 会真正计算蒙特卡洛暗手采样表；
        # 探针在**主线程**跑同一个方法，`_mc_get_tables` 命中
        # L10548 的分支：`主线程 and not force` ⇒ 直接 return None。
        # 于是探针的危险度整层回落到**启发式**，与线上 MC 口径不同源。
        # 这不是 bug，是设计（主线程不许卡 UI）。探针必须显式 force。
        mc = os.environ.get('PROBE_MC', '').strip()
        if mc == 'force':
            _orig_tables = self.G._mc_get_tables

            def _forced(self_g, budget=None, n_per_opp=None, force=False):
                # ★必须复刻线上"同键命中缓存"的语义★
                # 线上一次分析里 `_mc_get_tables` 会被调用 3~5 次（L6482/
                # L8516/L8693/...），只有第一次真算，其余同键直接命中。
                # 若这里无条件 force=True，每次调用都重算 3×220 样本 ——
                # 单点从 0.2s 涨到 3s+，24 局就跑了 8 分钟还没完。
                cache = getattr(self_g, '_mc_cache', None)
                try:
                    key = self_g._mc_state_key()
                except Exception:
                    key = None
                if cache and key is not None and cache.get('key') == key:
                    return cache
                return _orig_tables(self_g, budget, n_per_opp, True)
            self.G._mc_get_tables = _forced
            # 预算只做"整套放弃"的安全阀（L10655：超 budget*2.5 就 tables={}
            # 全体回落启发式）。探针 4 进程并发，单进程速度只有线上 1/3，
            # 用线上 1.2s 会在中途把表整套丢掉 ⇒ 一半点走 MC、一半走启发式，
            # 比不测更糟。这里把阀值放宽，保证每个点都拿到完整 MC 表。
            self.G._MC_BUDGET_S = 60.0
        elif mc == 'off':
            # 对照组：彻底摘掉 MC（等价于探针历史行为）
            self.G._mc_get_tables = lambda self_g, *a, **k: None

        # ---- 防守项的「副露输入」回退开关（PROBE_DEFREV）----
        # ★这是"因果"实验，不是"缩放"实验★
        # 缩放 defense_term 的**输出**在数学上无法还原旧口径：
        #   旧值 = −safety_old · w_safety_old，新值 = −safety_new · (w+1.5m) + meld·5，
        #   要还原每一点需要的缩放比例各不相同（有的点甚至要负值），
        #   所以 EARLY_DEF_SCALE 扫 0.5 / 0 都只回收了 0.004。
        # 正确做法是**只回退输入**：让防守侧看不见对手副露
        #   （`_read_opponent_profile` / `_evaluate_safety` 都读 `player_melds`），
        # 而 `_get_known_used_counter` 的进张修正**照旧生效** ——
        # 这样才能回答"到底是进张口径变了，还是防守项被激活了"。
        if os.environ.get('PROBE_DEFREV', '').strip() in ('1', 'on', 'yes'):
            def _hide_opp_melds(self_g):
                """临时把别家副露清空，返回恢复函数"""
                saved = self_g.player_melds
                try:
                    mp = self_g.turn_manager.get_my_position()
                except Exception:
                    mp = None
                self_g.player_melds = {p: (v if p == mp else [])
                                       for p, v in saved.items()}

                def _restore():
                    self_g.player_melds = saved
                return _restore

            _orig_ads = self.G._assess_defense_state

            def _ads(self_g, hand, shanten):
                _r = _hide_opp_melds(self_g)
                try:
                    return _orig_ads(self_g, hand, shanten)
                finally:
                    _r()
            self.G._assess_defense_state = _ads

            _orig_es = self.G._evaluate_safety

            def _es(self_g, tile, discarded_counter):
                _r = _hide_opp_melds(self_g)
                try:
                    return _orig_es(self_g, tile, discarded_counter)
                finally:
                    _r()
            self.G._evaluate_safety = _es

        # ---- A/B 消融开关（PROBE_ABLATE）----
        # 用途：把某个后处理分区整个摘掉，重跑同一批决策点，看分层指标怎么变。
        # 这是「对比数据到底对算法有没有用」的判据：能一键 A/B，才有用。
        ab = os.environ.get('PROBE_ABLATE', '').strip()
        if ab == 'guard_off':
            # 摘掉「危险牌不许夺冠」稳定分区（r56.2 起的分区，只调次序不改分）
            self.G._apply_danger_guard = staticmethod(lambda *a, **k: 0)
        elif ab == 'endgame_loose':
            # 只放开终盘收紧（tiles_left<=12 时阈值压到 6 那条）
            _orig = self.G._apply_danger_guard

            def _loose(results, riichi_now, fold_sort, base_shanten,
                       tiles_left=0):
                return _orig(results, riichi_now, fold_sort, base_shanten,
                             tiles_left=0)
            self.G._apply_danger_guard = staticmethod(_loose)

    def new_kyoku(self):
        """模拟线上 `new_round` 的跨表状态清理。

        线上每开一局会调 `_mc_deb_reset()`（L10810），清掉 MC 名次去抖的
        全部记忆（`_mc_rank_cur/_mc_hold/_mc_promoted/_mc_top1_streak`）。
        探针在一个进程里连跑 400+ 局，不重置就是**上一局的 Top1 记忆把这一
        局的牌钉死**（源码注释原话）。同一个半庄内不清，跨 kyoku 才清。
        """
        g = self.g
        try:
            g._mc_deb_reset()
        except Exception:
            pass
        g._mc_cache = None

    # ------------------------------------------------------------ 状态注入
    def set_state(self, st):
        g, T = self.g, self.T
        pos = st['my_pos']
        g.turn_manager = MockTurnManager(WIND_NAMES[pos])
        g.player_hands = {p: [] for p in WIND_ORDER}
        g.player_hands[pos] = [T(t.suit, t.value, t.is_red) for t in st['hand']]
        g.player_melds = {p: [] for p in WIND_ORDER}
        # ★对手副露必须重建★（2026-10-26 定位）
        # 原来只填自家，其余恒空 ⇒ 三个后果全都偏：
        #   ① `_get_known_used_counter`(L15491) 靠 `player_melds[对手]`
        #      扣"别家碰杠明牌"，空 ⇒ 进张枚数虚高（对手碰掉的牌被当成
        #      还没出现，还在牌池里）；
        #   ② `_mc_state_key`(L10515) 的 melds 项恒为"每家 0 副露" ⇒
        #      MC 采样种子与线上不同源；
        #   ③ 读牌/危险度把"已 1 副露"的对手当门清。
        # 实测样例：mjai_20261021_09213_g02 东1局，P0 碰了 P2 的「南」，
        # 探针只把「南」从河里 pop 掉就再也不管了。
        for p, v in (st.get('melds_by_pos') or {}).items():
            g.player_melds[p] = [dict(m, tiles=list(m.get('tiles') or []))
                                 for m in v]
        g.player_melds[pos] = st['melds']
        # A/B 开关：关掉对手副露（回到 2026-10-26 之前的错误口径），
        # 用来隔离「副露修正」这一个变量对指标的影响。
        if os.environ.get('PROBE_OPPMELD', '').strip() == 'off':
            for p in WIND_ORDER:
                if p != pos:
                    g.player_melds[p] = []
        g.public_discards = {p: [] for p in WIND_ORDER}
        for p, ds in st['discards'].items():
            g.public_discards[p] = list(ds)
        g.round_wind_var = self.tk.StringVar(value=st['round_wind'])
        g.player_wind_var = self.tk.StringVar(value=WIND_NAMES[pos])
        g.is_dealer_var = self.tk.BooleanVar(value=st['is_dealer'])
        g.current_dora_indicators = [T(t.suit, t.value) for t in st['dora']]
        g.riichi_players = set(st['riichi'])
        g.tiles_left = st['tiles_left']
        g.player_scores = dict(st.get('scores') or {})
        g._kyuushu_available = False
        g._kyuushu_seen = False
        g._kyuushu_stamp = 0.0
        g._last_hand_snapshot = None
        g._last_discard_results = None
        g._last_can_win = None
        # ★线上真正显示/自动打出的是 top_recommend[0]（经过 _has_no_advance
        #   过滤后的 filtered_results），不是 _last_discard_results[0]★
        g._current_best_discard = None
        # ★必须清掉：否则核心函数认为快照已设，跳过重建，静默沿用上一点的手牌★
        if hasattr(g, '_analysis_hand_snapshot'):
            try:
                delattr(g, '_analysis_hand_snapshot')
            except Exception:
                pass

    def analyse(self):
        self.g._smart_discard_analysis_core()
        rows = self.g._last_discard_results or []
        # 【r57.61c】把「每个阶段结束后 Top1 是谁」原样带出来
        # （`_last_toptrace` 由主程序 L10682 存好，形如
        #   [('排序','5万'), ('好形率分区','3筒'), ...]）
        # 用途：能直接点名**是哪一层**把高番候选换掉的，不用再猜。
        self.last_trace = list(getattr(self.g, '_last_toptrace', None) or [])
        can_win = bool(getattr(self.g, '_last_can_win', False))
        # 显示口径（与线上日志/自动注入同一来源）
        shown = cn2tok(getattr(self.g, '_current_best_discard', None))
        out = []
        for r in rows:
            t = r.get('tile')
            if t is None:
                continue
            out.append({
                'pai': tile2tok(t),
                'score': r.get('total_score'),
                'shanten_change': r.get('shanten_change'),
                'danger': r.get('danger_score'),
                # 2026-10-26：合成后的评分项（用于逐项归因，见 diag_field_diff）
                'defense': r.get('defense_term'),
                'meld_read': r.get('meld_read'),
                'meld_read_score': r.get('meld_read_score'),
                'dead_shape': r.get('dead_shape_pen'),
                'abs_guard': r.get('ukeire_abs_guard'),
                'read_guard': r.get('read_guard'),
                'wait_hit': r.get('wait_hit'),
                'w_safety': r.get('w_safety'),
                'other_meld': r.get('other_meld_count'),
                'safety': r.get('safety_score'),
                'noyaku': r.get('noyaku_guard'),
                'route_kill': r.get('route_kill_guard'),
                'new_ukeire': r.get('new_ukeire'),
                # 【r57.34】打点通道诊断字段：回答"为什么胡不出大番"
                'big_yaku': r.get('big_yaku'),
                'big_yaku_routes': r.get('big_yaku_routes'),
                'han_est': r.get('han_est'),
                'han_parts': r.get('han_parts'),
                'good_shape_rate': r.get('good_shape_rate'),
                'yaku_impact': r.get('yaku_impact'),
                # 【r57.61c】全量 phi 原始特征向量（38 项）。
                # ★必须在这里转出来★ —— 下游 `my_phi` 是从 `out` 里取的，
                # 首版忘了加这一行 ⇒ `my_phi` 全是 `{}`，归因静默失效
                # （v1 拿 TERM_KEYS 的 20 项凑，就得出过"EV 是元凶"的假结论）。
                'phi': r.get('phi'),
                # 【r57.11】自建 EV 旁路字段（供全量回归与消融台观察）
                # 键名必须与 TERM_KEYS 对齐：TERM_KEYS 用 'ev_ev'（与主程序
                # results 字典同口径），若这里只发 'ev' 而 TERM_KEYS 问
                # 'ev_ev'，my_terms 里 ev 恒 None（2026-10-26 踩过）。
                # 'ev' 保留作别名，兼容旧读取脚本。
                'ev_ev': r.get('ev_ev'),
                'ev': r.get('ev_ev'),
                'ev_win': r.get('ev_win'),
                'ev_lose': r.get('ev_lose'),
                'ev_pts': r.get('ev_pts'),
                'ev_p_win': r.get('ev_p_win'),
            })
        # ---- 【r57.53 实验开关】逐候选待牌和率（PROBE_WAITCAND=1 才跑）----
        # 为什么放在探针里：用户口径是"别老听 4567 中张，要听幺九/字牌"。
        # 生产 37 项 phi 里**没有**"待牌和率"这一项（good_shape 算的是搭子形
        # 率，不是实际待牌的和率），所以待牌牌种在排序里等于不存在。
        # 先不改生产代码：把每个候选打完后的待牌和率记下来，离线模拟
        # "同一听牌档内按待牌和率重排"，再交 akochan/Mortal 判官定优劣。
        # 默认关闭 ⇒ 不开这个开关时产物与既有基线逐位一致。
        if os.environ.get('PROBE_WAITCAND', '').strip() == '1':
            from collections import Counter as _Ctr
            _wmap = {}
            try:
                g = self.g
                pos = g.turn_manager.get_my_position()
                hand = list(g.player_hands.get(pos) or [])
                if len(hand) == 14:
                    known = _Ctr()
                    for _p, _ts in (g.public_discards or {}).items():
                        for _t in _ts:
                            known[_t] += 1
                    for _p, _ms in (g.player_melds or {}).items():
                        for _m in _ms:
                            for _t in (_m.get('tiles') or []):
                                known[_t] += 1
                    for _i in (getattr(g, 'current_dora_indicators', None) or []):
                        known[_i] += 1
                    my_river = list(g.public_discards.get(pos) or [])
                    for r in rows:
                        t = r.get('tile')
                        if t is None:
                            continue
                        sim = list(hand)
                        for _i2, _t2 in enumerate(sim):
                            if (_t2.suit, _t2.value) == (t.suit, t.value):
                                sim.pop(_i2)
                                break
                        if len(sim) != 13:
                            continue
                        w = g._find_winning_tiles(sim)
                        rate = (float(g._akagi_agari_rate(
                            list(w), known_ct=known, my_river=my_river))
                            if w else 0.0)
                        _wmap[tile2tok(t)] = rate
            except Exception:
                _wmap = {}
            for o in out:
                o['wrate'] = _wmap.get(o['pai'])

        if shown:
            # 把显示值提到第一位，其余保持 results 的相对次序
            head = [r for r in out if r['pai'] == shown]
            rest = [r for r in out if r['pai'] != shown]
            out = head + rest
        return out, can_win


# ---------------------------------------------------------------- 事件流重放
def replay_game(path, seat=None):
    """产出该局所有「我的 tsumo」决策点快照（含 trigger idx，与 engine_review 同口径）"""
    events = []
    with io.open(str(path), encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    if seat is None:
        seat = _detect_seat(events)

    # engine_review 的 trigger 口径：我的 tsumo + 对手 dahai/kakan
    triggers = [e for e in events
                if e.get('actor') is not None and
                ((e['actor'] == seat and e['type'] == 'tsumo') or
                 (e['actor'] != seat and e['type'] in ('dahai', 'kakan')))]
    trig_idx = {}
    for i, e in enumerate(triggers):
        trig_idx.setdefault(id(e), i)

    st = None
    points = []
    tsumo_seen = 0
    for e in events:
        t = e.get('type')
        if t == 'start_kyoku':
            oya = e.get('oya', 0)
            pos_idx = (seat - oya) % 4
            st = {
                'oya': oya,
                'my_pos': WIND_ORDER[pos_idx],
                'round_wind': BAKAZE.get(e.get('bakaze', 'E'), '东'),
                'is_dealer': (seat == oya),
                'hand': [], 'melds': [],
                'melds_by_pos': {p: [] for p in WIND_ORDER},
                'discards': {p: [] for p in WIND_ORDER},
                'dora': [], 'riichi': set(),
                'scores': {WIND_ORDER[(i - oya) % 4]: s
                           for i, s in enumerate(e.get('scores') or [])},
                'kyoku': e.get('kyoku'), 'honba': e.get('honba', 0),
                'junme': 0,
            }
            teh = (e.get('tehais') or [])
            if seat < len(teh):
                st['hand'] = [tok2tile(x) for x in teh[seat] if x != '?']
            dm = e.get('dora_marker')
            if dm:
                st['dora'] = [tok2tile(dm)]
            tsumo_seen = 0
            continue
        if st is None:
            continue

        actor = e.get('actor')
        if t == 'tsumo':
            tsumo_seen += 1
            if actor == seat:
                pai = e.get('pai')
                t2 = tok2tile(pai) if pai and pai != '?' else None
                if t2 is not None:
                    st['hand'].append(t2)
                st['junme'] += 1
                # 决策点：此刻手牌 = 14 张（或副露后对应张数）
                snap = {
                    'hand': list(st['hand']),
                    'melds': [dict(m) for m in st['melds']],
                    'melds_by_pos': {p: [dict(m, tiles=list(m['tiles']))
                                         for m in v]
                                     for p, v in st['melds_by_pos'].items()},
                    'discards': {p: list(v) for p, v in st['discards'].items()},
                    'dora': list(st['dora']),
                    'riichi': set(st['riichi']),
                    'my_pos': st['my_pos'],
                    'round_wind': st['round_wind'],
                    'is_dealer': st['is_dealer'],
                    'tiles_left': max(0, 70 - tsumo_seen),
                    'scores': dict(st['scores']),
                    'kyoku': st['kyoku'], 'honba': st['honba'],
                    'junme': st['junme'],
                    'trigger_pai': pai,
                    'idx': trig_idx.get(id(e)),
                    'actual': None,
                }
                points.append(snap)
        elif t == 'dahai':
            pos = WIND_ORDER[(actor - st['oya']) % 4]
            pai = e.get('pai')
            pt = tok2tile(pai) if pai and pai != '?' else None
            if actor == seat:
                if pt is not None:
                    try:
                        st['hand'].remove(pt)
                    except ValueError:
                        for x in st['hand']:
                            if x.suit == pt.suit and x.value == pt.value:
                                st['hand'].remove(x)
                                break
                if pt is not None:
                    st['discards'][pos].append(pt)
                # 回填：该 tsumo 决策点的实战切牌 = 其后我的第一条 dahai
                for p in reversed(points):
                    if p.get('actual') is None:
                        p['actual'] = pai
                        break
            else:
                if pt is not None:
                    st['discards'][pos].append(pt)
        elif t == 'chi':
            pos = WIND_ORDER[(actor - st['oya']) % 4]
            tiles = [tok2tile(c) for c in (e.get('consumed') or [])]
            tiles.append(tok2tile(e.get('pai')))
            tiles = [x for x in tiles if x]
            if actor == seat:
                for c in (e.get('consumed') or []):
                    ct = tok2tile(c)
                    if ct is not None:
                        _rm(st['hand'], ct)
                st['melds'].append({'tiles': tiles,
                                    'type': 'chi', 'is_ankan': False})
            else:
                src = WIND_ORDER[(e.get('target', 0) - st['oya']) % 4]
                if st['discards'][src]:
                    st['discards'][src].pop()
                # ★对手副露也必须记★ 否则 `_get_known_used_counter` 少扣
                # 这些牌（进张虚高）、`_mc_state_key` 副露项恒空、读牌把
                # 他家当成 0 副露。见 set_state 里 player_melds 的注释。
                st['melds_by_pos'][pos].append({'tiles': tiles,
                                                'type': 'chi', 'is_ankan': False})
        elif t in ('pon', 'daiminkan'):
            pos = WIND_ORDER[(actor - st['oya']) % 4]
            pai = e.get('pai')
            pt = tok2tile(pai) if pai else None
            n = 3 if t == 'pon' else 4
            meld = {'tiles': [pt] * n,
                    'type': 'pon' if t == 'pon' else 'kan',
                    'is_ankan': False}
            if actor == seat:
                need = 2 if t == 'pon' else 3
                for _ in range(need):
                    if pt is not None:
                        _rm(st['hand'], pt)
                st['melds'].append(meld)
            else:
                src = WIND_ORDER[(e.get('target', 0) - st['oya']) % 4]
                if st['discards'][src]:
                    st['discards'][src].pop()
                st['melds_by_pos'][pos].append(meld)
        elif t == 'ankan':
            pos = WIND_ORDER[(actor - st['oya']) % 4]
            ct = [tok2tile(c) for c in (e.get('consumed') or [])]
            ct = [c for c in ct if c]
            if actor == seat:
                for c in ct:
                    _rm(st['hand'], c)
                st['melds'].append({'tiles': ct, 'type': 'kan',
                                    'is_ankan': True})
            else:
                # 暗杠的牌面对所有人公开（雀魂会广播），算已见
                st['melds_by_pos'][pos].append({'tiles': ct, 'type': 'kan',
                                                'is_ankan': True})
        elif t == 'kakan':
            pos = WIND_ORDER[(actor - st['oya']) % 4]
            pt = tok2tile(e.get('pai'))
            target_list = st['melds'] if actor == seat else st['melds_by_pos'][pos]
            if actor == seat and pt is not None:
                _rm(st['hand'], pt)
            if pt is not None:
                for m in target_list:
                    if m['type'] == 'pon' and m['tiles'] and \
                            m['tiles'][0].suit == pt.suit and \
                            m['tiles'][0].value == pt.value:
                        m['tiles'].append(pt)
                        m['type'] = 'kan'
                        break
        elif t == 'reach':
            st['riichi'].add(WIND_ORDER[(actor - st['oya']) % 4])
        elif t == 'dora':
            dm = e.get('dora_marker')
            if dm:
                st['dora'].append(tok2tile(dm))
    return seat, points


def _rm(hand, tile):
    for i, x in enumerate(hand):
        if x.suit == tile.suit and x.value == tile.value:
            hand.pop(i)
            return True
    return False


def _detect_seat(events):
    for e in events:
        if e.get('type') == 'start_kyoku':
            best_seat, best_vis = 0, -1
            for pid, t in enumerate(e.get('tehais') or []):
                vis = sum(1 for x in t if x != '?')
                if vis > best_vis:
                    best_vis, best_seat = vis, pid
            return best_seat
    return 3


# ---------------------------------------------------------------- 主流程
_PROBE = None


# `my_terms` 的字段顺序（落盘紧凑，读取时按这个顺序解包）
TERM_KEYS = [
    'score',            # total_score（合成后总分）
    'defense',          # defense_term：-safety*w_safety [+ meld_read_score*W]
    'w_safety',         # 防守权重（受 other_meld_count 加成）
    'safety',           # safety_score（_evaluate_safety：10 - max(逐对手危险度)）
    'danger',           # danger_score（仅立直路径直接进分）
    'meld_read_score',  # 副露读牌（已按副露组数打折 0.4/0.6）
    'read_guard',       # 读牌反哺
    'wait_hit',         # 排行榜同口径重罚
    'dead_shape',       # 死形构件惩罚
    'abs_guard',        # 绝对进张守护
    'noyaku',           # 无役守门
    'route_kill',       # 最后役路守护
'shanten_change',   # 向听变化（×50）
'new_ukeire',       # 打后进张
'other_meld',       # 别家副露总组数
# 【r57.11】自建 EV 旁路字段（仅观察，不进总分）
'ev_ev',            # 期望净收益（千点）
'ev_win',           # 进攻EV（和率×打点）
'ev_lose',          # 放铳EV（Σ 听牌率×点炮率×点数）
'ev_pts',           # 打点估计（番→点标准表）
'ev_p_win',         # 我方和率锚（%）
]


def _init():
    global _PROBE
    _PROBE = Probe()


def _work(name):
    """跑一局，返回 (局名, [记录], 错误)"""
    try:
        f = MJAI_DIR / (name + '.mjson')
        if not f.exists():
            return name, [], 'missing'
        seat, points = replay_game(f)
        recs = []
        _last_kyoku = object()
        for p in points:
            if len(p['hand']) < 2:
                continue
            # 跨 kyoku 才重置（同局内保留跨表记忆，与线上一致）
            if p['kyoku'] != _last_kyoku:
                _PROBE.new_kyoku()
                _last_kyoku = p['kyoku']
            _PROBE.set_state(p)
            rows, can_win = _PROBE.analyse()
            if not rows:
                recs.append({'idx': p['idx'], 'kyoku': p['kyoku'], 'junme': p['junme'],
                             'trigger_pai': p['trigger_pai'], 'actual': p['actual'],
                             'can_win': can_win, 'empty': True,
                             'my_top1': None, 'my_top3': [], 'n': 0})
                continue
            recs.append({
                'idx': p['idx'], 'kyoku': p['kyoku'], 'junme': p['junme'],
                'trigger_pai': p['trigger_pai'], 'actual': p['actual'],
                'can_win': can_win, 'empty': False,
                # 【r57.73】落下"别家立直"上下文 —— 之前只在快照里备好、
                # set_state 也读了，但**没进产物** ⇒ 无法回答
                # "被立直后我打的是不是危险牌"。这一栏就是为了这个。
                'opp_riichi': sorted(p.get('riichi') or []),
                'n_opp_riichi': len(p.get('riichi') or []),
                'tiles_left': p.get('tiles_left'),
                'my_top1': rows[0]['pai'],
                'my_top3': [r['pai'] for r in rows[:3]],
                'my_rank': [r['pai'] for r in rows],
                'my_score_top1': rows[0]['score'],
                # 全序分数（供"近失是不是真·平分"诊断：rank1 与 rank2 的
                # 分差决定了 Top1 一致率的下限 —— 若多数近失分差 <1 分，
                # 那 Top1 一致率本身就是个噪声指标，不该拿它判探针真伪）
                'my_scores': [[r['pai'], r['score']] for r in rows],
                # 【r57.53】逐候选待牌和率（PROBE_WAITCAND=1 时才有；默认省键）
                **({'my_wrate': {r['pai']: r.get('wrate') for r in rows}}
                   if rows and 'wrate' in rows[0] else {}),
                # 2026-10-26：逐候选评分项快照（供"同一批点上逐项做差"归因）。
                # 字段顺序固定，见 TERM_KEYS；缺项记 None。
                # 动机：1-6 巡退化已排除 new_ukeire/meld_read/w_safety 三个权重，
                # 必须看**每一项**在翻转点上的位移才能定位，不能继续猜。
                'my_terms': {r['pai']: [r.get(k) for k in TERM_KEYS]
                             for r in rows},
                # 【r57.61c】逐候选番数/大番分（`han_est` 不在 TERM_KEYS 里，
                # 只存了 Top1 与全局最高两个标量 ⇒ 无法定位"更高番的是哪张"，
                # 也就无法做逐项归因。`audit_fan_gap.py` 需要这张表。）
                # 纯探查字段，不参与任何决策。
                'my_han': {r['pai']: r.get('han_est') for r in rows},
                'my_big': {r['pai']: r.get('big_yaku') for r in rows},
                # 【r57.61c】★全量 phi★（PROBE_PHI=1 才存，默认省键）
                # 动机：TERM_KEYS 只有 20 项，而 phi 有 38 项 —— 拿 20 项做
                # 「谁在帮 Top1」的归因会得出"EV 旁路字段是元凶"这种假结论
                # （EV 根本不进总分）。**归因必须建立在完整打分面上。**
                **({'my_phi': {r['pai']: dict(r.get('phi') or {}) for r in rows}}
                   if os.environ.get('PROBE_PHI', '').strip() == '1' else {}),
                # 【r57.61c】分阶段 Top1 轨迹（PROBE_TRACE=1 才存）
                # 回答"是哪一层把高番候选换掉的"——不用再靠猜。
                **({'toptrace': list(getattr(_PROBE, 'last_trace', None) or [])}
                   if os.environ.get('PROBE_TRACE', '').strip() == '1' else {}),
                'n': len(rows),
                'hand': ''.join(sorted(tile2tok(t) for t in p['hand'])),
                # 【r57.34】打点通道诊断：Top1 的打点分 vs 全体候选里最高打点分
                # ★这是回答"为什么胡不出大番"的核心量★
                #   big_gap = 全体最高 big_yaku − Top1 的 big_yaku
                #   >0 就意味着：**存在一个打点更高的选择，引擎没选它**
                #   han_gap 同理（番数潜力）
                'top1_big': rows[0].get('big_yaku'),
                'top1_han': rows[0].get('han_est'),
                'top1_routes': rows[0].get('big_yaku_routes'),
                'best_big': max([r.get('big_yaku') or 0 for r in rows]),
                'best_han': max([r.get('han_est') or 0 for r in rows]),
                'best_big_pai': max(
                    rows, key=lambda r: (r.get('big_yaku') or 0)).get('pai'),
                'big_gap': round((max([r.get('big_yaku') or 0 for r in rows])
                                  - (rows[0].get('big_yaku') or 0)), 2),
                'han_gap': round((max([r.get('han_est') or 0 for r in rows])
                                  - (rows[0].get('han_est') or 0)), 2),
            })
        return name, recs, None
    except Exception as ex:
        return name, [], '%s: %s' % (type(ex).__name__, ex) + '\n' + traceback.format_exc()[:1200]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--games', required=True, help='清单文件（每行一个局名）')
    ap.add_argument('--out', required=True)
    ap.add_argument('--procs', type=int, default=4)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--resume', action='store_true', help='跳过 out 里已有且非空的局')
    args = ap.parse_args()

    names = [x.strip() for x in io.open(args.games, encoding='utf-8') if x.strip()]
    if args.limit:
        names = names[:args.limit]

    out = {}
    if args.resume and os.path.exists(args.out):
        try:
            out = json.load(io.open(args.out, encoding='utf-8'))
        except Exception:
            out = {}
    todo = [n for n in names if not (args.resume and out.get(n))]
    print('[plan] %d 局，待跑 %d，并发 %d' % (len(names), len(todo), args.procs), flush=True)

    t0 = time.time()
    done = 0
    if args.procs <= 1:
        _init()
        it = map(_work, todo)
        for name, recs, err in it:
            done += 1
            _store(out, name, recs, err, done, len(todo), t0)
            if done % 5 == 0:
                _save(out, args.out)
    else:
        from multiprocessing import Pool
        with Pool(args.procs, initializer=_init) as pool:
            for name, recs, err in pool.imap_unordered(_work, todo, chunksize=1):
                done += 1
                _store(out, name, recs, err, done, len(todo), t0)
                if done % 5 == 0:
                    _save(out, args.out)
    _save(out, args.out)

    npts = sum(len([r for r in v if not r.get('empty')]) for v in out.values())
    nerr = sum(1 for v in out.values() if v and v[0].get('_error'))
    print('\n[sum] %d 局 / 有效决策点 %d / 失败局 %d -> %s'
          % (len(out), npts, nerr, args.out))


def _store(out, name, recs, err, done, total, t0):
    if err:
        out[name] = [{'_error': err}]
        print('  [%d/%d] %-28s ERR %s' % (done, total, name, err.splitlines()[0][:110]),
              flush=True)
    else:
        out[name] = recs
        print('  [%d/%d] %-28s %2d 点  %.0fs'
              % (done, total, name, len(recs), time.time() - t0), flush=True)


def _save(out, path):
    tmp = str(path) + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(tmp, path)


if __name__ == '__main__':
    main()
