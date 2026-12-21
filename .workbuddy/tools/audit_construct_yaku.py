# -*- coding: utf-8 -*-
"""audit_construct_yaku.py —— 构造期役能力盘点

目的：回答一个问题 —— 在**副露机会**那一刻，这手牌到底能不能做出
      「副露后仍成立」的役？

立场：立直/平和/一杯口/七对子 都是**门清专役**，一鸣即废。
      ⇒ 副露要成立，必须有「耐副露役」：断幺九 / 役牌 / 三色 / 一气 /
        混一色 / 对对和 / 混老头。
      其中实务上能主动做的只有 **断幺九** 和 **役牌** 两条。

输出：
  A. 副露机会总数、可副露而未副露数
  B. 机会时点「手里幺九张数」分布（断幺九可行性）
  C. 机会时点「是否握有役牌对子」占比（役牌可行性）
  D. 「耐副露役完全无路」的占比 —— 这是构造期的锅，不是裁决的锅
"""
import os
import sys
import json
import glob
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MJAI = os.path.join(ROOT, 'logs', 'mjai')

HONORS = set('ESWN PFC'.replace(' ', ''))
YAKUHAI_ALL = set('PFC')          # 三元牌，任何场况都是役牌
WINDS = set('ESWN')


def norm(p):
    """赤5 -> 普通5；其余原样。"""
    return p[:2] if p and p[0].isdigit() else p


def is_yaochu(p):
    p = norm(p)
    if not p or p == '?':
        return False
    head = p[0]
    if head in HONORS:
        return True
    try:
        v = int(head)
    except ValueError:
        return False
    return v in (1, 9)


def is_honor(p):
    p = norm(p)
    return bool(p) and p[0] in HONORS


def suit_of(p):
    p = norm(p)
    return p[1] if len(p) > 1 else p


def shanten_quick(cnt):
    """极简向听估计（只用数量守恒，够做可行性判断，不做精确立直判定）。"""
    total = sum(cnt.values())
    if total < 13:
        return 9
    # 复用项目口径太重，这里只给「面子潜力」粗估
    sets_ = 0
    partial = 0
    for s in ('m', 'p', 's'):
        vals = sorted(int(k[0]) for k in cnt if suit_of(k) == s)
        vc = Counter(vals)
        i = 1
        while i <= 7:
            if vc.get(i, 0) and vc.get(i + 1, 0) and vc.get(i + 2, 0):
                sets_ += 1
                vc[i] -= 1
                vc[i + 1] -= 1
                vc[i + 2] -= 1
            else:
                i += 1
                continue
        for i in range(1, 9):
            while vc.get(i, 0) >= 3:
                sets_ += 1
                vc[i] -= 3
        for i in range(1, 8):
            if vc.get(i, 0) and vc.get(i + 1, 0) and partial < 4 - sets_:
                partial += 1
                vc[i] -= 1
                vc[i + 1] -= 1
        for i in range(1, 9):
            if vc.get(i, 0) >= 2 and partial < 4 - sets_:
                partial += 1
    hc = Counter()
    for k, v in cnt.items():
        if is_honor(k):
            hc[k] += v
    for k, v in hc.items():
        if v >= 3 and sets_ < 4:
            sets_ += 1
        elif v >= 2 and partial < 4 - sets_:
            partial += 1
    pair = any(v >= 2 for v in cnt.values())
    return 8 - 2 * sets_ - partial - (1 if pair else 0)


def analyze_file(path, stats):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        lines = [json.loads(l) for l in f if l.strip()]

    me = None
    hand = Counter()
    melds = []
    riichi = False
    in_kyoku = False

    def flush_kyoku():
        pass

    for ev in lines:
        t = ev.get('type')
        if t == 'start_kyoku':
            hand = Counter()
            melds = []
            riichi = False
            in_kyoku = False
            me = None
            for i, th in enumerate(ev.get('tehais', [])):
                if th and all(x != '?' for x in th):
                    me = i
                    hand = Counter(norm(x) for x in th)
                    in_kyoku = True
                    break
            continue
        if not in_kyoku or me is None:
            continue

        if t == 'dahai':
            actor = ev.get('actor')
            pai = norm(ev.get('pai'))
            if actor != me:
                # ── 我方副露机会判定 ──
                if riichi or pai in (None, '?'):
                    continue
                n_same = hand.get(pai, 0)
                # chi 只能由下家吃
                chi_ok = False
                if (actor + 1) % 4 == me and not is_honor(pai):
                    v = int(pai[0])
                    s = pai[1]
                    for a, b in ((v - 2, v - 1), (v - 1, v + 1), (v + 1, v + 2)):
                        if 1 <= a <= 9 and 1 <= b <= 9:
                            if hand.get('%d%s' % (a, s), 0) and hand.get('%d%s' % (b, s), 0):
                                chi_ok = True
                                break
                pon_ok = n_same >= 2
                if not (chi_ok or pon_ok):
                    continue

                stats['opp'] += 1
                yao = sum(v for k, v in hand.items() if is_yaochu(k))
                stats['yao'][yao] += 1
                stats['yao_sum'] += yao

                # 役牌对子（三元牌 / 场风东 / 自风按东起、保守只算东+三元）
                has_yakuhai_pair = any(
                    is_honor(k) and v >= 2 and (k in YAKUHAI_ALL or k == 'E')
                    for k, v in hand.items()
                )
                has_yakuhai_triplet = any(
                    is_honor(k) and v >= 3 and (k in YAKUHAI_ALL or k == 'E')
                    for k, v in hand.items()
                )
                if has_yakuhai_pair:
                    stats['yakuhai_pair'] += 1

                # 混一色潜力：单一花色 >= 9
                sc = Counter(suit_of(k) for k in hand for _ in range(hand[k]) if not is_honor(k))
                maxsuit = max(sc.values()) if sc else 0
                honitsu_pot = maxsuit >= 9
                if honitsu_pot:
                    stats['honitsu'] += 1

                # 断幺九可行性：幺九 <= 4 且没有必须保留的役牌刻子
                tanyao_ok = (yao <= 4) and not has_yakuhai_triplet
                if tanyao_ok:
                    stats['tanyao_ok'] += 1

                # 耐副露役完全无路
                if not tanyao_ok and not has_yakuhai_pair and not honitsu_pot:
                    stats['no_surviving_yaku'] += 1

                stats['pon_opp'] += 1 if pon_ok else 0
                stats['chi_opp'] += 1 if chi_ok else 0

            else:
                if pai in (None, '?'):
                    continue
                if hand.get(pai, 0) > 0:
                    hand[pai] -= 1
                    if hand[pai] <= 0:
                        del hand[pai]
                # 手切后手上是 13-3m
            continue

        if t == 'tsumo':
            if ev.get('actor') == me:
                p = norm(ev.get('pai'))
                if p and p != '?':
                    hand[p] += 1
            continue

        if t in ('chi', 'pon', 'daiminkan'):
            if ev.get('actor') == me:
                pai = norm(ev.get('pai'))
                for c in ev.get('consumed', []):
                    c = norm(c)
                    if hand.get(c, 0) > 0:
                        hand[c] -= 1
                        if hand[c] <= 0:
                            del hand[c]
                melds.append((t, pai))
            continue

        if t == 'ankan':
            if ev.get('actor') == me:
                for c in ev.get('consumed', []):
                    c = norm(c)
                    if hand.get(c, 0) > 0:
                        hand[c] -= 1
                        if hand[c] <= 0:
                            del hand[c]
                melds.append(('ankan', None))
            continue

        if t == 'kakan':
            if ev.get('actor') == me:
                c = norm(ev.get('pai'))
                if hand.get(c, 0) > 0:
                    hand[c] -= 1
                    if hand[c] <= 0:
                        del hand[c]
            continue

        if t == 'reach':
            if ev.get('actor') == me:
                riichi = True
            continue

        if t in ('end_kyoku', 'ryukyoku', 'hora'):
            in_kyoku = False
            continue


def main():
    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    stats = Counter()
    stats['yao'] = Counter()
    ok = 0
    for p in files:
        try:
            analyze_file(p, stats)
            ok += 1
        except Exception as e:
            print('[warn] %s : %s' % (os.path.basename(p), e))
    print('=' * 68)
    print('构造期役能力盘点 —— 文件 %d/%d 可解析' % (ok, len(files)))
    print('=' * 68)
    opp = stats['opp']
    if not opp:
        print('无数据')
        return
    print('副露机会总数            : %d' % opp)
    print('  其中可碰              : %d' % stats['pon_opp'])
    print('  其中可吃（下家位）    : %d' % stats['chi_opp'])
    print('-' * 68)
    print('机会时点「手里幺九张数」分布：')
    for k in sorted(stats['yao']):
        n = stats['yao'][k]
        print('  幺九=%-2d : %5d 次  %5.1f%%' % (k, n, 100.0 * n / opp))
    print('  平均幺九张数          : %.2f' % (stats['yao_sum'] / float(opp)))
    print('-' * 68)
    print('断幺九可行（幺九<=4、无役牌刻子）: %5d  %5.1f%%'
          % (stats['tanyao_ok'], 100.0 * stats['tanyao_ok'] / float(opp)))
    print('握有役牌对子                     : %5d  %5.1f%%'
          % (stats['yakuhai_pair'], 100.0 * stats['yakuhai_pair'] / float(opp)))
    print('混一色潜力（单花色>=9）          : %5d  %5.1f%%'
          % (stats['honitsu'], 100.0 * stats['honitsu'] / float(opp)))
    print('★耐副露役完全无路                : %5d  %5.1f%%'
          % (stats['no_surviving_yaku'],
             100.0 * stats['no_surviving_yaku'] / float(opp)))
    print('=' * 68)


if __name__ == '__main__':
    main()
