# -*- coding: utf-8 -*-
"""r56.83 诊断：榜单排名的真实驱动力是什么？

用户观察："前两位貌似是他们有的（手里已经拿着的），他们要的反而在
第3位那个 9% 的低概率位置，而不是 20% 那种。"

要验证两件事：
  A. 榜单分数是不是**几乎完全由"剩余张数"决定**（而不是由"读牌信号"）？
     ⇒ 若是，则"他自己握着的牌"天然排前面（他握着的牌我们看不见，
        剩余张数最满）—— 这正是用户的直觉。
  B. 贝叶斯 post[k] 里，双碰/单骑这两类（**都要求他持有该牌**）占了多大
     的排名权重？占比越大，"榜单前列 = 他手里有的"就越成立。

做法：构造若干真实感的画像，直接调 `_bayes_wait_dist_core` / 危险度链，
把 34 张牌连同「剩余张数 / 双碰贡献 / 顺子贡献 / 最终分数」一起打出来。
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

SUIT_CN = {'man': '万', 'pin': '筒', 'sou': '条'}
HON = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}


def nm(k):
    s, v = k
    return HON.get(v, '?') if s == 'honor' else '%d%s' % (v, SUIT_CN[s])


def make_rem(seen):
    """seen: {(suit,value): 已见张数} → rem（我以外剩余）"""
    rem = {}
    for s in ('man', 'pin', 'sou'):
        for v in range(1, 10):
            rem[(s, v)] = 4 - seen.get((s, v), 0)
    for v in range(1, 8):
        rem[('honor', v)] = 4 - seen.get(('honor', v), 0)
    return rem


def prof_of(pond):
    """pond: [(suit,value)] 他的牌河（按时间序）"""
    disc = [Tile(s, v) for s, v in pond]
    safe = set(disc)
    return {
        'pos': 'south', 'discards': disc, 'n_discard': len(disc),
        'early': disc[:3], 'safe_tiles': safe,
        'suit_ratio': {'man': 0, 'pin': 0, 'sou': 0},
        'meld_suits': set(), 'meld_count': 0, 'meld_types': collections.Counter(),
        'meld_tiles': [], 'meld_honor': False, 'meld_yaochu': False,
        'meld_chow_turn': -1, 'meld_early': False,
        'is_riichi': True, 'riichi_after': 0,
    }


def report(title, pond, seen, top=10):
    rem = make_rem(seen)
    prof = prof_of(pond)
    post, cm = GUI._bayes_wait_dist_core(prof, rem)
    print('\n' + '=' * 74)
    print(title)
    print('  牌河: %s' % (' '.join(nm(k) for k in pond) or '(空)'))
    print('  形状后验: %s' % ' '.join(
        '%s=%.2f' % (k, v) for k, v in sorted(cm.items(), key=lambda kv: -kv[1])))
    if not post:
        print('  (无结果)')
        return
    rows = []
    for k, p in post.items():
        n = rem.get(k, 0)
        rows.append((p, k, n))
    rows.sort(key=lambda r: -r[0])
    print('  %-4s %8s %6s %6s  %s'
          % ('牌', 'post', 'x1.7%', '剩余张', '说明'))
    for p, k, n in rows[:top]:
        flag = ''
        if n >= 3:
            flag = '★剩余满(他可能握着)'
        elif n == 0:
            flag = '(已绝)'
        print('  %-4s %8.4f %5.1f%% %6d  %s'
              % (nm(k), p, p * GUI._BAYES_E_W * 100, n, flag))
    # 排名与剩余张数的相关性
    n_all = len(rows)
    top10 = rows[:10]
    avg_rem_top = sum(r[2] for r in top10) / 10.0
    avg_rem_all = sum(r[2] for r in rows) / float(n_all)
    # ★★这里踩过一个测量坑★★ 初版用 `sorted(rows, key=-rem)` 直接取名次算
    # Spearman，得到 ρ=1.000 —— 那是**假象**：`rows` 已按 post 降序排好，
    # 而 post 与 rem 高度相关，Python 的 sorted 是稳定的 ⇒ 并列 rem 会沿用
    # post 的顺序 ⇒ ρ 被结构性抬高到 1.0，测不到任何东西。
    # 正确做法：**并列取平均秩**（rem 大量并列，不取平均秩就等于拿枚举顺序
    # 当数据）。
    def _avg_ranks(vals):
        """vals: list of (key, value)，返回 {key: 平均秩(1-based)}。"""
        order = sorted(vals, key=lambda kv: -kv[1])
        out, i = {}, 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and order[j + 1][1] == order[i][1]:
                j += 1
            avg = (i + j) / 2.0 + 1.0
            for t in range(i, j + 1):
                out[order[t][0]] = avg
            i = j + 1
        return out

    rk_p = _avg_ranks([(r[1], r[0]) for r in rows])
    rk_n = _avg_ranks([(r[1], float(r[2])) for r in rows])
    d2 = sum((rk_p[k] - rk_n[k]) ** 2 for k in rk_p)
    rho = 1 - 6.0 * d2 / (n_all * (n_all ** 2 - 1))
    # 并列比例：剩余张数完全相同的牌占多少（ρ 的解释要带上它）
    nuniq = len(set(r[2] for r in rows))
    print('  Top10 平均剩余张 %.2f  vs  全体 %.2f' % (avg_rem_top, avg_rem_all))
    print('  剩余张数只有 %d 个不同取值 / 34 张 ⇒ Spearman ρ = %.3f（并列取平均秩）'
          % (nuniq, rho))


def main():
    # 场景1：典型立直者牌河（打过 1万/9筒/东/4条/北），没有任何一种牌"绝"
    pond = [('man', 1), ('pin', 9), ('honor', 1), ('sou', 4), ('honor', 4)]
    seen = {(s, v): 1 for s, v in pond}
    report('场景1 立直者，5 张牌河、各类牌都还有量', pond, seen)

    # 场景2：某几张牌已被打光（剩余 0/1），看它是否会被排到后面
    seen2 = dict(seen)
    seen2[('sou', 7)] = 4       # 7条 全见
    seen2[('man', 5)] = 3       # 5万 只剩 1
    report('场景2 同上，但 7条已绝、5万只剩1（他就算听也荣不到）',
           pond, seen2)

    # 场景3：牌河把两面全废掉（打过 2万/3万/5万/6万），只剩双碰/单骑路
    pond3 = [('man', 2), ('man', 3), ('man', 5), ('man', 6)]
    seen3 = {(s, v): 1 for s, v in pond3}
    report('场景3 牌河打光万子中张（两面/嵌张全被筋否掉）', pond3, seen3)

    # 场景4：字牌只剩 1 张（他打过 2 张）
    pond4 = [('honor', 5), ('honor', 5), ('man', 1)]
    seen4 = {('honor', 5): 2, ('man', 1): 1}
    report('场景4 他打过两张白（白只剩 1 张）', pond4, seen4)


if __name__ == '__main__':
    main()
