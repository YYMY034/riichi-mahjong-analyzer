# -*- coding: utf-8 -*-
"""audit_open_yaku_coverage.py —— 「鸣了之后还剩什么役」全貌审计

要回答的问题
------------
用户原话：
> 副露率 0.13/局（正常 0.20~0.30），159 次机会只用了 16 次，74 次理由是
> 「副露后无役」。这个判断本身是对的……但它反过来证明：手牌从构造期就没把
> 役做进去。

r57.61 只试了「构造期做断幺九」，被离线 A/B 否决（Top1 变化率 0.35%）。
但「构造期做役」≠「构造期做断幺九」。所以这里要量清楚：
**鸣一张之后，耐副露役里到底还剩哪几条路、各占多少。**

三个口径错误（首版踩过，都会得出假数）
--------------------------------------
  ① 门清手的 `_open_hand_yaku_routes` **恒含"立直"**（L3832+ 门清兜底）
     ⇒ 混进统计会得到"84.5% 有立直"，毫无信息量。必须剔除。
  ② 副露牌的 `tiles` 必须传 **MahjongTile**，传 tuple 会在
     `is_yaochu()` 处 AttributeError ⇒ 225 次"已有副露"的机会全部算失败，
     只看得到门清手。
  ③ ★最重要的★ 问"**现在**有没有役"是错的 —— 现在门清当然有立直。
     要问"**鸣了之后**有没有役"，必须做鸣牌模拟。

模拟口径
--------
  碰：手里去掉 2 张同牌，副露 +[3 张]
  吃：手里去掉一对相邻搭子（三种可能），副露 +[3 张]
  只要**任一**鸣法留下非 dead 的役路，就算"鸣得动"。

输出
----
  A. 鸣牌后每条耐副露役的可行率（分母 = 全部 1455 次机会）
  B. 鸣牌后 dead 比例 —— 与实盘日志的「74/159 = 46.5% 无役」对账
  C. 分鸣法（吃 vs 碰）的差异
  D. 现在这个"无役"是**配牌就注定**还是**打错了**：看 potential
"""
import glob
import importlib
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
MJAI = os.path.join(ROOT, 'logs', 'mjai')

HONOR = set('ESWNPFC')
_WIND_INT = {'E': 1, 'S': 2, 'W': 3, 'N': 4}
_SUIT_MAP = {'m': 'man', 'p': 'pin', 's': 'sou'}

# 门清专役：一鸣即废，绝不该出现在"耐副露役"统计里
CLOSED_ONLY = {'立直', '平和', '一杯口', '七对子', '九莲宝灯', '国士无双'}


def tk(p):
    if p in HONOR:
        return ('honor', {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}[p])
    v = int(p[0])
    if v == 0:
        v = 5
    return (_SUIT_MAP[p[1]], v)


class _Var(object):
    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v


def to_tiles(cnt, Tile):
    out = []
    for k, c in cnt.items():
        for _ in range(c):
            out.append(Tile(k[0], k[1]))
    return out


def _name(x):
    return str(x[0] if isinstance(x, (list, tuple)) else x)


def analyze(path, st, gui_cls, Tile):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        lines = [json.loads(l) for l in f if l.strip()]

    me, cnt, melds, riichi, in_k = None, Counter(), [], False, False
    bakaze, oya = 1, 0
    g = gui_cls.__new__(gui_cls)      # 复用同一个实例：只读，无状态

    for ev in lines:
        t = ev.get('type')
        if t == 'start_kyoku':
            me, cnt, melds, riichi, in_k = None, Counter(), [], False, False
            bakaze = _WIND_INT.get(str(ev.get('bakaze', 'E')).upper()[:1], 1)
            try:
                oya = int(ev.get('oya', 0))
            except Exception:
                oya = 0
            for i, th in enumerate(ev.get('tehais', [])):
                if th and all(x != '?' for x in th):
                    me = i
                    cnt = Counter(tk(x) for x in th)
                    in_k = True
                    break
            continue
        if not in_k or me is None:
            continue

        if t == 'dahai':
            actor, pai = ev.get('actor'), tk(ev.get('pai'))
            if actor == me:
                if pai and cnt.get(pai, 0) > 0:
                    cnt[pai] -= 1
                    if cnt[pai] <= 0:
                        del cnt[pai]
                continue
            if riichi or not pai:
                continue

            # ---- 我可以怎么鸣这张牌 ----
            opts = []      # [(kind, 要移除的 Counter, 副露三张)]
            if cnt.get(pai, 0) >= 2:
                _rm = Counter({pai: 2})
                opts.append(('pon', _rm, [pai, pai, pai]))
            if (actor + 1) % 4 == me and pai[0] in _SUIT_MAP.values():
                v, s = pai[1], pai[0]
                for a, b in ((v - 2, v - 1), (v - 1, v + 1), (v + 1, v + 2)):
                    if 1 <= a <= 9 and 1 <= b <= 9 and \
                            cnt.get((s, a), 0) and cnt.get((s, b), 0):
                        _rm = Counter({(s, a): 1, (s, b): 1})
                        opts.append(('chi', _rm, [pai, (s, a), (s, b)]))
            if not opts:
                continue

            st['opp'] += 1
            st['stage'][min(len(melds), 3)] += 1
            st['open_before'] += 1 if melds else 0

            # ---- 对每种鸣法做模拟，取"最好的那个" ----
            best = None       # (routes, potential, dead, kind)
            per_kind = {}
            for kind, rm, tiles3 in opts:
                _c = Counter(cnt)
                for k2, n2 in rm.items():
                    _c[k2] -= n2
                    if _c[k2] <= 0:
                        del _c[k2]
                _m = list(melds) + [{'type': kind,
                                     'tiles': [Tile(a, b) for (a, b) in tiles3]}]
                try:
                    r = g._open_hand_yaku_routes(to_tiles(_c, Tile), _m, None)
                except Exception:
                    st['err'] += 1
                    continue
                _routes = [x for x in (r.get('routes') or [])
                           if x not in CLOSED_ONLY]
                _pot = [_name(x) for x in (r.get('potential') or [])
                        if _name(x) not in CLOSED_ONLY]
                _sh = r.get('shanten')
                try:
                    _sh = int(_sh) if _sh is not None else 9
                except Exception:
                    _sh = 9
                score = (0 if _routes else 1, len(_routes), len(_pot))
                per_kind[kind] = (_routes, _pot)
                if best is None or score < best[0]:
                    best = (score, _routes, _pot, kind, _sh)
            if best is None:
                continue
            _, routes, pot, kind, _sh = best
            st['kind'][kind] += 1

            # ★按「鸣牌后向听」分层★：实盘日志那 159 次机会是引擎筛过的
            # （三向听的牌它根本不会去评估鸣不鸣），不分层就对不上 46.5%。
            _sb = st['by_sh'][min(_sh, 4)]
            _sb[0] += 1
            _sb[1] += 1 if routes else 0

            st['n_routes_sum'] += len(routes)
            for x in routes:
                st['route'][x] += 1
            for x in pot:
                st['pot'][x] += 1

            if not routes:
                st['noyaku'] += 1
                if not pot:
                    st['nothing'] += 1
            else:
                st['has_yaku'] += 1
                if routes == ['断幺九']:
                    st['only_tanyao'] += 1
                if '断幺九' not in routes:
                    st['non_tanyao'] += 1
            continue

        if t == 'tsumo':
            if ev.get('actor') == me:
                p = tk(ev.get('pai'))
                if p:
                    cnt[p] += 1
            continue
        if t in ('chi', 'pon', 'daiminkan', 'ankan'):
            if ev.get('actor') == me:
                tiles = [tk(c) for c in (ev.get('consumed') or [])]
                p = ev.get('pai')
                if p:
                    tiles.append(tk(p))
                for c in (ev.get('consumed') or []):
                    c2 = tk(c)
                    if cnt.get(c2, 0) > 0:
                        cnt[c2] -= 1
                        if cnt[c2] <= 0:
                            del cnt[c2]
                melds.append({'type': t,
                              'tiles': [Tile(a, b) for (a, b) in tiles]})
            continue
        if t == 'kakan':
            if ev.get('actor') == me:
                c2 = tk(ev.get('pai'))
                if cnt.get(c2, 0) > 0:
                    cnt[c2] -= 1
                    if cnt[c2] <= 0:
                        del cnt[c2]
            continue
        if t == 'reach':
            if ev.get('actor') == me:
                riichi = True
            continue
        if t in ('end_kyoku', 'ryukyoku', 'hora'):
            in_k = False


def main():
    mod = importlib.import_module('日麻记牌器增强版')
    gui_cls = mod.CompleteMahjongRecordEnhancedGUI
    Tile = mod.MahjongTile

    st = {'stage': Counter(), 'route': Counter(), 'pot': Counter(),
          'kind': Counter(), 'by_sh': {}}
    for _i in range(5):
        st['by_sh'][_i] = [0, 0]      # [总数, 有役数]
    for k in ('opp', 'open_before', 'has_yaku', 'noyaku', 'nothing',
              'only_tanyao', 'non_tanyao', 'n_routes_sum', 'err'):
        st[k] = 0

    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    ok = 0
    for p in files:
        try:
            analyze(p, st, gui_cls, Tile)
            ok += 1
        except Exception as e:
            print('[warn] %s : %s' % (os.path.basename(p), e))

    n = st['opp']
    print('=' * 74)
    print('「鸣了之后还剩什么役」—— %d/%d 文件，副露机会 %d 次'
          % (ok, len(files), n))
    print('=' * 74)
    if not n:
        return
    print('口径：引擎自身 `_open_hand_yaku_routes` + **鸣牌模拟**（同源，不复刻）')
    print('  compute 失败 %d 次；机会时已副露 %d 次（%.1f%%）'
          % (st['err'], st['open_before'],
             100.0 * st['open_before'] / n))
    print('-' * 74)
    print('A. 鸣牌后可行的耐副露役（一手可有多条，分母 %d）' % n)
    for k, v in st['route'].most_common():
        print('   %-12s %6d 次  %5.1f%%' % (k, v, 100.0 * v / n))
    print('   —— 平均 %.2f 条/次' % (st['n_routes_sum'] / float(n)))
    print('-' * 74)
    print('B. 鸣牌后「差一步」potential（分母 %d）' % n)
    for k, v in st['pot'].most_common(12):
        print('   %-14s %6d 次  %5.1f%%' % (k[:14], v, 100.0 * v / n))
    print('-' * 74)
    print('C. ★关键对账★')
    print('   鸣了有役（routes 非空）        : %5d  %5.1f%%'
          % (st['has_yaku'], 100.0 * st['has_yaku'] / n))
    print('   鸣了无役（routes 空）          : %5d  %5.1f%%   ← 实盘日志 74/159 = 46.5%%'
          % (st['noyaku'], 100.0 * st['noyaku'] / n))
    print('     其中 potential 也空（真死手）: %5d  %5.1f%%'
          % (st['nothing'], 100.0 * st['nothing'] / n))
    print('   可做的役里断幺九是唯一         : %5d  %5.1f%%'
          % (st['only_tanyao'], 100.0 * st['only_tanyao'] / n))
    print('   有役且不靠断幺九               : %5d  %5.1f%%'
          % (st['non_tanyao'], 100.0 * st['non_tanyao'] / n))
    print('-' * 74)
    print('C2. ★按「鸣牌后向听」分层（对账实盘 74/159 = 46.5%）★')
    print('   鸣后向听  机会数   有役    无役率')
    for _i in range(5):
        _t, _y = st['by_sh'][_i]
        if not _t:
            continue
        _lab = '%d 向听' % _i if _i < 4 else '4+ 向听'
        print('   %-10s %6d  %6d  %5.1f%%'
              % (_lab, _t, _y, 100.0 * (_t - _y) / _t))
    print('   ⇒ 引擎只在「鸣了有用」（向听 <=1）时才评估鸣不鸣，')
    print('     那一层的无役率才是实盘日志里 46.5% 的同口径数字。')
    print('-' * 74)
    print('D. 取到的"最好鸣法"分布 / 机会时副露进度')
    for k, v in st['kind'].most_common():
        print('   最佳为 %-4s : %5d 次  %5.1f%%' % (k, v, 100.0 * v / n))
    for k in sorted(st['stage']):
        print('   已副露 %d 组 : %5d 次  %5.1f%%'
              % (k, st['stage'][k], 100.0 * st['stage'][k] / n))
    print('=' * 74)


if __name__ == '__main__':
    main()
