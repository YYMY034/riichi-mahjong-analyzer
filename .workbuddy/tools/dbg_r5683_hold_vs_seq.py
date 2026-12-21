# -*- coding: utf-8 -*-
"""r56.83 决定性验证：榜单前列是"他握着的牌"还是"他要的牌"？

用户直觉（原话）：
  "前两位貌似是他们有的，他们要的是不是很大概率出现在第3位
   —— 那个 9% 的比较低概率的位置，而不是 20% 这种。"

这个假设有明确的机制含义，可以直接算：
  日麻待牌分两类，**对"他是否持有该牌"的要求正好相反**：
    · 双碰 / 单骑  ⇒ 他**必须持有**这张（2 张 / 1 张作雀头）
    · 两面 / 嵌张 / 边张 ⇒ 他**不持有**这张（横在顺子两侧）
  所以"榜前列是他有的牌" ⟺ 榜前列的 post 质量主要来自 shanpon+tanki。

做法：把 `_bayes_wait_dist_core` 的 post 按形状类**分解**
（逐类单独跑一遍 core，再按该类的后验质量加权 —— 与混合模型的
 P(k∈W)=Σ_c P(c)·P(k∈W|c) 数学等价），然后看：
  A. 榜首 3 张里，hold 类（双碰+单骑）贡献占比多少
  B. 顺子类贡献占比多少
  C. 两类各自"最可能命中的那张"排在第几位
"""
import os
import sys
import importlib.util
import collections

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)

spec = importlib.util.spec_from_file_location(
    'zsmj_src', os.path.join(ROOT, '日麻记牌器增强版.py'))
MOD = importlib.util.module_from_spec(spec)
sys.modules['zsmj_src'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None

GUI = MOD.CompleteMahjongRecordEnhancedGUI
Tile = MOD.MahjongTile

SCN = {'man': '万', 'pin': '筒', 'sou': '条'}
HON = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
HOLD_CLS = ('shanpon', 'tanki')          # 要求他持有该牌
SEQ_CLS = ('ryanmen', 'kanchan', 'penchan')   # 不要求持有


def nm(k):
    s, v = k
    return HON.get(v, '?') if s == 'honor' else '%d%s' % (v, SCN[s])


def make_rem(seen):
    rem = {}
    for s in ('man', 'pin', 'sou'):
        for v in range(1, 10):
            rem[(s, v)] = 4 - seen.get((s, v), 0)
    for v in range(1, 8):
        rem[('honor', v)] = 4 - seen.get(('honor', v), 0)
    return rem


def prof_of(pond):
    disc = [Tile(s, v) for s, v in pond]
    return {
        'pos': 'south', 'discards': disc, 'n_discard': len(disc),
        'early': disc[:3], 'safe_tiles': set(disc),
        'suit_ratio': {'man': 0, 'pin': 0, 'sou': 0},
        'meld_suits': set(), 'meld_count': 0,
        'meld_types': collections.Counter(),
        'meld_tiles': [], 'meld_honor': False, 'meld_yaochu': False,
        'meld_chow_turn': -1, 'meld_early': False,
        'is_riichi': True, 'riichi_after': 0,
    }


class OnlyCls(object):
    """把形状先验限制成只剩一个类 ⇒ core 输出的 post 即该类条件分布。"""
    _BAYES_SHAPE_PRIOR = ()
    _BAYES_E_W = GUI._BAYES_E_W

    @staticmethod
    def _all_tile_kinds():
        return GUI._all_tile_kinds()


def decompose(prof, rem):
    """返回 {cls: (mass, {kind: p_cond})}；p_cond 是该类内条件份额。"""
    out = {}
    for c, w0 in GUI._BAYES_SHAPE_PRIOR:
        OnlyCls._BAYES_SHAPE_PRIOR = ((c, w0),)
        post, cm = GUI._bayes_wait_dist_core(prof, rem)
        mass = cm.get(c, 0.0)
        if mass > 0 and post:
            # 单类时 post 已归一 ⇒ 乘 mass 还原成混合模型里的贡献
            out[c] = (mass, {k: v * mass for k, v in post.items()})
        else:
            out[c] = (0.0, {})
    OnlyCls._BAYES_SHAPE_PRIOR = ()
    return out


def run(title, pond, seen, top=6):
    rem = make_rem(seen)
    prof = prof_of(pond)
    full, cm = GUI._bayes_wait_dist_core(prof, rem)
    if not full:
        print('\n%s ⇒ 无结果' % title)
        return
    dec = decompose(prof, rem)
    contrib = collections.defaultdict(lambda: collections.defaultdict(float))
    for c, (_m, pk) in dec.items():
        for k, v in pk.items():
            contrib[k][c] += v
    rows = sorted(full.items(), key=lambda kv: -kv[1])
    print('\n' + '=' * 76)
    print(title)
    print('  形状后验: %s' % ' '.join(
        '%s=%.2f' % (k, v) for k, v in sorted(cm.items(), key=lambda kv: -kv[1])))
    print('  %-4s %7s %7s %7s   %s'
          % ('牌', 'post', '持有类', '顺子类', '主导'))
    top3_hold = top3_seq = 0.0
    for i, (k, p) in enumerate(rows[:top]):
        h = sum(contrib[k].get(c, 0.0) for c in HOLD_CLS)
        s = sum(contrib[k].get(c, 0.0) for c in SEQ_CLS)
        lead = '持有(他手里有)' if h > s else '顺子(他手里没有)'
        print('  %-4s %7.4f %7.4f %7.4f   %s'
              % (nm(k), p, h, s, lead))
        if i < 3:
            top3_hold += h
            top3_seq += s
    tot3 = top3_hold + top3_seq
    if tot3 > 0:
        print('  ▶ 榜首3张的贡献构成：持有类 %.0f%% / 顺子类 %.0f%%'
              % (100 * top3_hold / tot3, 100 * top3_seq / tot3))
    # 两类各自的 argmax 名次
    rk = {k: i + 1 for i, (k, _) in enumerate(rows)}
    for tag, cs in (('持有类', HOLD_CLS), ('顺子类', SEQ_CLS)):
        best, bp = None, -1
        for k in rk:
            v = sum(contrib[k].get(c, 0.0) for c in cs)
            if v > bp:
                best, bp = k, v
        if best is not None and bp > 0:
            print('  %s最可能: %s（占该类总质量 %.0f%%）→ 综合榜单第 %d 位'
                  % (tag, nm(best), 100 * bp / max(1e-9, sum(
                      sum(contrib[k2].get(c, 0.0) for c in cs)
                      for k2 in rk)), rk[best]))


def main():
    cases = [
        ('A 早巡立直，牌河 5 张（最典型）',
         [('man', 1), ('pin', 9), ('honor', 1), ('sou', 4), ('honor', 4)],
         {(('man', 1)): 1, (('pin', 9)): 1, (('honor', 1)): 1,
          (('sou', 4)): 1, (('honor', 4)): 1}),
        ('B 牌河中张密集（两面被筋否掉，只剩双碰/单骑路）',
         [('man', 3), ('man', 4), ('pin', 4), ('pin', 5), ('sou', 6)],
         {(('man', 3)): 1, (('man', 4)): 1, (('pin', 4)): 1,
          (('pin', 5)): 1, (('sou', 6)): 1}),
        ('C 字牌被清光（双碰/单骑无路可走）',
         [('honor', 1), ('honor', 1), ('honor', 5), ('honor', 5),
          ('honor', 6), ('honor', 6)],
         {(('honor', 1)): 2, (('honor', 5)): 2, (('honor', 6)): 2}),
    ]
    for t, pond, seen in cases:
        # 归一 seen 的键（上面的字面量写法有冗余括号）
        seen = {(k[0], k[1]): v for k, v in seen.items()}
        run(t, pond, seen)


if __name__ == '__main__':
    main()
