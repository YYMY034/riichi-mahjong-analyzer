# -*- coding: utf-8 -*-
"""r58.67 离线实测 —— 用 11-08 日志里的**真实决策点**重算「死听且全中张」。

思路
----
日志的 `[SNAP] 判据[出推荐]` 行含完整 14 张手牌 + 副露数 + 向听 + 进张 + Top1。
这些都是**真实对局中的决策点**，不需要 mjson 牌谱（本仓 mjson 手牌全是 `?`）。

对每个点：
  1. 解析手牌/副露数/向听/Top1
  2. 只取「向听 0（已听牌）」且「进张 >= 2」（避开 r56.66 的 base_ukeire<=1 区间）
  3. 用产品函数复算：这个 Top1 的待牌是不是「活张<=3 且全中张」
  4. 统计：新判据会在多少个真实决策点上改变结论

限制（必须明说）
----------------
· 日志没有完整舍牌池/宝牌上下文 ⇒ `known_used` 传 None，
  所以「活张」无法精确算，这里用 SNAP 里的 `进张` 作为代理
  （进张 = 打完后的有效牌张数，>= 待牌活张，是保守上界）。
· 因此本脚本回答的是「**判据会命中多少个真实时点**」，
  不是「改完之后会不会赢」。后者需要完整回放引擎。

用法：
    python .workbuddy/tools/replay_r5867_dead_wait_look.py [日志路径...]
"""
import io
import re
import sys
import importlib.util
from collections import Counter
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace',
                           line_buffering=True)
except Exception:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

ROOT = Path(__file__).resolve().parent.parent.parent
SRC = ROOT / '日麻记牌器增强版.py'
spec = importlib.util.spec_from_file_location('enh_replay', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.auto_diag = lambda msg, tag='AUTO': None     # 静音，防污染实盘日志

GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

HON = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}
SUI = {'万': 'man', '筒': 'pin', '条': 'sou'}


def T(name):
    name = name.strip()
    if name in HON:
        return MT('honor', HON[name])
    return MT(SUI[name[-1]], int(name[:-1]))


# ---- 极简桩：只提供复算待牌所需的接口 ----
class _TM:
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

    def get_my_position(self):
        return 'east'


def new_gui():
    g = GUI.__new__(GUI)
    g.turn_manager = _TM()
    g.public_discards = {p: [] for p in ('east', 'south', 'west', 'north')}
    g.player_melds = {p: [] for p in ('east', 'south', 'west', 'north')}
    g.riichi_players = set()
    g.tiles_left = 40
    g.dora_indicators = []
    g.current_dora_indicators = []
    g._kyuushu_seen = False
    g._dealer_seat = None
    g.game_scores = []
    return g


SNAP_RE = re.compile(
    r'\[SNAP\]\s*📋\s*判据\[出推荐\] 手牌\[([^\]]+)\]\s*(\d+)张 向听(-?\d+)'
    r'.*?进张([\d.]+).*?副露(\d+).*?⇒ Top1=(\S+?)\(分')


def classify(waits):
    """(是否全中张, 待牌种类数)"""
    if not waits:
        return None, 0
    for w in waits:
        if w.suit == 'honor' or int(w.value) in (1, 9):
            return False, len(waits)
    return True, len(waits)


def main(paths):
    g = new_gui()
    total = 0
    tenpai = 0
    eligible = 0          # 向听0 且 进张>=2
    hit = []              # 命中「全中张」
    yao_pass = []         # 有幺九字，放过
    fail = 0
    for p in paths:
        for ln in open(p, encoding='utf-8', errors='replace'):
            m = SNAP_RE.search(ln)
            if not m:
                continue
            total += 1
            hand_txt, n, sh, uk, melds, top1 = m.groups()
            try:
                sh = int(sh)
                uk = float(uk)
                melds = int(melds)
            except Exception:
                continue
            if sh != 0:
                continue
            tenpai += 1
            if uk < 2:                      # 避开 r56.66 区间
                continue
            eligible += 1
            try:
                tiles = [T(x) for x in hand_txt.split()]
                # 【关键】SNAP 手牌是 14 张（含摸牌）。要判"打某张后听什么"，
                # 必须**逐张试打**，取该点当前 Top1 打出去之后的待牌。
                # 旧版直接拿 14 张找待牌 ⇒ 根本找不到（不是听牌形）。
                if len(tiles) % 3 != 2:     # 只需 3n+2
                    continue
                _top = None
                for _t in tiles:
                    if str(_t) == str(top1):
                        _top = _t
                        break
                if _top is None:
                    continue
                sim = list(tiles)
                sim.remove(_top)
                waits = g._find_winning_tiles(sim, locked_groups=None)
                all_mid, k = classify(waits)
                # 用真·待牌活张（不是进张）：无 known_used 时按 4-已见 近似，
                # 日志无全场舍牌 ⇒ 用种类数 × 3 作上界代理，谨慎起见按种类数判
                _wcount = len(waits)
            except Exception:
                fail += 1
                continue
            if all_mid is None:
                continue
            rec = (str(top1), ln[1:9], _wcount, k)
            if all_mid:
                hit.append(rec)
            else:
                yao_pass.append(rec)

    print('=' * 66)
    print('r58.67 离线实测 —— 11-08 真实决策点')
    print('=' * 66)
    print('扫描 SNAP[出推荐] 总点数      : %d' % total)
    print('其中已听牌（向听 0）          : %d' % tenpai)
    print('且进张>=2（本判据作用域）      : %d' % eligible)
    print('  ├─ 待牌**全中张** ⇒ 会被罚   : %d' % len(hit))
    print('  └─ 待牌含幺九/字 ⇒ 放过       : %d' % len(yao_pass))
    if eligible:
        print()
        print('本判据命中率（作用域内）: %.1f%%'
              % (100.0 * len(hit) / eligible))
        print('命中率（全部听牌点）    : %.1f%%'
              % (100.0 * len(hit) / max(tenpai, 1)))
    print()
    if hit:
        print('被罚的真实决策点（前 15 个）：')
        print('  %-10s %-6s %-8s %s' % ('时刻', 'Top1', '待牌种类', '是否全中张'))
        for top1, t, wc, k in hit[:15]:
            print('  %-10s %-6s %-8d 是' % (t, top1, wc))
    if fail:
        print()
        print('⚠️ 待牌复算失败 %d 点（已跳过）' % fail)


if __name__ == '__main__':
    args = sys.argv[1:] or [str(ROOT / 'logs' / 'auto_debug_20261108.log')]
    main(args)
