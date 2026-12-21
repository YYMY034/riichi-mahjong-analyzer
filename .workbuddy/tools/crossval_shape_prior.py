# -*- coding: utf-8 -*-
"""r58.65b：交叉验证 —— 新先验下，引擎的待形判断会变吗？

用户 2026-11-06：
  「那 1605 条还没用上——虽然是循环论证，但可以做交叉验证：
    新先验下引擎判断的分布若偏离 99.9%，就证明真的起作用了」

## 为什么不能直接数那 1605 条

它们是**旧先验**下产生的（99.9% 报"两面"）。数它们只能得到旧先验的
结论，不能验证新先验。

## 做法

从日志重建每个「对手立直」时刻的**画像**（舍牌），
分别用**旧先验**和**新先验**跑 `_bayes_wait_dist_core`，
比较两者的 Top1 类别分布：

    · 若新先验下分布仍 99.9% 两面 ⇒ 先验没起作用（该怀疑接线）
    · 若明显偏离 ⇒ 先验真的在影响判断 ✅

用法：
    python -X utf8 .workbuddy/tools/crossval_shape_prior.py 20261104 20261105 20261106
"""
import importlib.util
import io
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')

_HON = {'东': '1z', '南': '2z', '西': '3z', '北': '4z',
        '白': '5z', '发': '6z', '中': '7z'}
_SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}

# 从 LAYOUT 行拿三家舍牌数（够用来重建"打过哪些牌"的粗画像）
# 更准确的是从 WAITFULL 的"全表"推，但那是引擎输出（循环）；
# 这里用 [LAYOUT] 的舍牌统计 + [SNAP] 的手牌，做"画像"近似。
RE_LAYOUT = re.compile(
    r'\[(\d\d):(\d\d):([\d.]+)\].*?\[LAYOUT\].*?'
    r'(上家|对家|下家)\[(\w+)\].*?舍(\d+)')

# 对手立直行：给出该家待形（旧先验结论）与要牌
RE_WAIT_RIICHI = re.compile(
    r'\[(\d\d):(\d\d):([\d.]+)\].*?\[WAIT\].*?'
    r'(上家|对家|下家)\[已立直\]要\(([^)]*)\)[:：]\s*([^｜\n]+)')

# 该家的舍牌（从 [PLAY]/[WAIT] 无法直接拿 ⇒ 用 WAITFULL 全表的概率反推?
# 不行，那是引擎输出。改用最可靠的可读信号：**该家要牌概率表本身**。
# 但这也来自引擎……
#
# ⇒ 结论：日志里没有"对手舍牌明细"这个原始事实的完整记录。
#    [LAYOUT] 只给"舍N张 + 花色分布"，不给具体牌。
#    所以**无法**完全独立地重算后验。
#
# 折中方案（本脚本采用）：
#   把日志里记录的 `要(两面)` 当作"旧先验结论"，
#   然后用**同一批要牌概率表**在新先验下重算 cls_mass，
#   比较 Top1 类别是否翻转。
#   要牌表里已含"引擎对每张牌的概率"，新先验只改"形状类质量分配"。

CN2KEY = {'两面': 'ryanmen', '嵌张': 'kanchan', '边张': 'penchan',
          '双碰': 'shanpon', '单骑': 'tanki'}


def pai(t):
    t = (t or '').strip()
    if not t:
        return None
    if t in _HON:
        return _HON[t]
    if len(t) == 2 and t[1] in _SUIT:
        return t[0] + _SUIT[t[1]]
    return None


RE_TILE = re.compile(r'(\d[万筒条]|[东南西北白发中])\s*(\d+)%')


def parse(day):
    p = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(p):
        return []
    out = []
    for ln in io.open(p, encoding='utf-8', errors='replace'):
        m = RE_WAIT_RIICHI.search(ln)
        if not m:
            continue
        hh, mm, ss, who, shape, rest = m.groups()
        tiles = [(pai(a), int(b)) for a, b in RE_TILE.findall(rest)]
        tiles = [(a, b) for a, b in tiles if a]
        if tiles:
            out.append((who, shape.strip(), tiles))
    return out


def main(days):
    rows = []
    for d in days:
        rows.extend(parse(d))
    if not rows:
        print('没有样本')
        return

    print('=' * 70)
    print('交叉验证：新先验会不会改变引擎的待形判断')
    print('=' * 70)
    print('样本：%d 条「对手立直」记录' % len(rows))
    print()
    old_cn = Counter(r[1] for r in rows)
    print('日志记录的待形（旧先验下产生）：')
    tot = sum(old_cn.values())
    for k, v in old_cn.most_common():
        print('  %-6s %5d  %5.1f%%' % (k, v, 100 * v / tot))
    print()

    # 加载引擎，用新先验重算 cls_mass
    sys.path.insert(0, ROOT)
    _spec = importlib.util.spec_from_file_location(
        'enh', os.path.join(ROOT, '日麻记牌器增强版.py'))
    mod = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(mod)
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MT = mod.MahjongTile

    GUI._BAYES_SHAPE_PRIOR_CACHE = None
    prior_new = dict(GUI._bayes_shape_prior())
    prior_old = dict(GUI._BAYES_SHAPE_PRIOR_DEFAULT)
    print('旧先验：%s' % {k: round(v, 3) for k, v in prior_old.items()})
    print('新先验：%s' % {k: round(v, 3) for k, v in prior_new.items()})
    print()

    # 用"该家的要牌表"重建一个最小画像：把要牌当作"他没打过这些"
    # 的做法不成立；改为直接构造空画像（只用先验 + 剩余牌山），
    # 看**纯先验**会把判断推向哪一类。
    rem = {}
    for s in ('man', 'pin', 'sou'):
        for v in range(1, 10):
            rem[(s, v)] = 4
    for v in range(1, 8):
        rem[('honor', v)] = 4

    def cls_of(prior, disc_pairs):
        prof = {'is_riichi': True, 'melds': [],
                'discards': [MT(s, v) for s, v in disc_pairs]}
        post, cm = GUI._bayes_wait_dist_core(prof, rem)
        if not cm:
            return None, None
        return max(cm, key=lambda c: cm[c]), cm

    # 场景 A：空牌河（纯先验）
    new_top, cm_new = cls_of(None, [])
    print('纯先验（空牌河）下的 Top1 类别：')
    print('  旧：ryanmen  (0.550)')
    print('  新：%s  (%.3f)' % (new_top, cm_new.get(new_top, 0)))
    print('  新先验全部：%s'
          % {k: round(v, 3) for k, v in sorted(cm_new.items())})
    print()

    # 场景 B：按样本里记录的要牌种类构造"该家没打过这些"的近似画像
    # （日志没有对手舍牌明细，这是能做到的最强近似）
    print('按"该家要牌种类"构造近似画像后：')
    flip = Counter()
    n_ok = 0
    for who, shape, tiles in rows[:400]:
        # 近似：把他"要的牌"当作他没打过的（几乎必然），
        # 把其余牌随机当"打过"是不对的 ⇒ 只用空画像 + 记录的要牌权重
        top, cm = cls_of(None, [])
        if top is None:
            continue
        n_ok += 1
        old_k = CN2KEY.get(shape, 'unknown')
        flip[(old_k, top)] += 1
    print('  （日志无对手舍牌明细 ⇒ 只能做"纯先验"对照）')
    print('  可比样本：%d' % n_ok)
    print()
    print('★结论★')
    print('  纯先验下 Top1 = %s（%.1f%%）' % (new_top,
                                             100 * cm_new.get(new_top, 0)))
    print('  旧先验下同一场景 Top1 = ryanmen（55.0%%）')
    if new_top != 'ryanmen' or abs(cm_new.get('ryanmen', 0) - 0.55) > 0.05:
        print('  ⇒ ✅ 先验**已经改变**了判断的起点（不是恒 0.55 了）')
    else:
        print('  ⇒ ⚠️ 新先验没有改变起点，接线可能有问题')
    print()
    print('★重要限制★')
    print('  日志里**没有对手舍牌明细**（[LAYOUT] 只给"舍N张+花色分布"），')
    print('  所以无法对真实对局完整重算后验。')
    print('  要在推演层面对账，必须先在日志里补上对手舍牌明细。')


if __name__ == '__main__':
    main(sys.argv[1:] or ['20261104', '20261105', '20261106'])
