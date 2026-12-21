# -*- coding: utf-8 -*-
"""audit_yaochu_lock.py —— 副露机会时，剩下的幺九到底能不能清掉

为什么必须做这一步
------------------
`audit_construct_yaku.py` 报「断幺九可行 81.5%」，但它的判据只是
`幺九张数 <= 4` —— **没检查这些幺九是不是承重**。

而 r57.61 的离线 A/B（444 局 / 5113 个决策点）证明：引擎本来就在
**63%~75%** 的决策里打幺九，可打完暗手仍剩 **2.78 张**。
⇒ 剩下的那些不是"不想打"，是**打不了**。

所以真正的问题变成：机会时点那 2.95 张幺九，有几张是
  ① 落在完整顺子 123/789 里（拆了要退向听）
  ② 组成对子 / 刻子
  ③ 有搭子（只能凑边张/坎张）
  ④ 真孤张（随手就能清）
只有 ④ 才是不花钱的。若 ④ 占多数，说明引擎就是清得太慢；
若 ①②③ 占多数，说明**断幺九这条路本身走不通**，得换别的役。

输出
----
  A. 每个机会时点幺九的形态分布（按张数计数）
  B. 「可免费清掉的幺九」张数分布
  C. 需要几次「拆结构」才能清零 → 0/1/2/3+
  D. 真正可做断幺九的机会占比（免费可控 且 总幺九<=4）
"""
import glob
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MJAI = os.path.join(ROOT, 'logs', 'mjai')

HONOR = set('ESWNPFC')
SUIT = set('mps')


def tk(p):
    return p[:2] if p and p[0].isdigit() else p


def is_yao(p):
    if p in HONOR:
        return True
    return p[0] in '19'


def is_honor(p):
    return p in HONOR


def classify(t, cnt):
    """返回 'seq' / 'trip' / 'pair' / 'taatsu' / 'float'"""
    if cnt.get(t, 0) >= 3:
        return 'trip'
    if is_honor(t):
        return 'pair' if cnt.get(t, 0) == 2 else 'float'
    v = int(t[0])
    s = t[1]
    # 完整顺子
    for off in ((0, 1, 2), (-1, 0, 1), (-2, -1, 0)):
        vals = [v + d for d in off]
        if all(1 <= x <= 9 for x in vals) and all(
                cnt.get('%d%s' % (x, s), 0) >= 1 for x in vals):
            return 'seq'
    if cnt.get(t, 0) == 2:
        return 'pair'
    for d in (-2, -1, 1, 2):
        x = v + d
        if 1 <= x <= 9 and cnt.get('%d%s' % (x, s), 0) > 0:
            return 'taatsu'
    return 'float'


def analyze(path, st):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        lines = [json.loads(l) for l in f if l.strip()]

    me, cnt, riichi, in_k = None, Counter(), False, False
    for ev in lines:
        t = ev.get('type')
        if t == 'start_kyoku':
            me, cnt, riichi, in_k = None, Counter(), False, False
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
            n_same = cnt.get(pai, 0)
            chi_ok = False
            if (actor + 1) % 4 == me and not is_honor(pai):
                v, s = int(pai[0]), pai[1]
                for a, b in ((v - 2, v - 1), (v - 1, v + 1), (v + 1, v + 2)):
                    if 1 <= a <= 9 and 1 <= b <= 9 and \
                            cnt.get('%d%s' % (a, s), 0) and cnt.get('%d%s' % (b, s), 0):
                        chi_ok = True
                        break
            if not (chi_ok or n_same >= 2):
                continue

            st['opp'] += 1
            yao = [k for k, v in cnt.items() if is_yao(k) for _ in range(v)]
            st['n_yao'] += len(yao)
            free = 0
            for y in set(yao):
                c = classify(y, cnt)
                st['shape'][c] += cnt[y]
                if c == 'float':
                    free += cnt[y]
            st['free'][free] += 1
            st['free_sum'] += free
            # 需拆结构的次数 = 非孤张的"组数"
            lock_groups = 0
            for y in set(yao):
                if classify(y, cnt) != 'float':
                    lock_groups += 1
            st['lock'][min(lock_groups, 4)] += 1
            if free == len(yao) and len(yao) <= 4:
                st['viable'] += 1
            if free == len(yao) and 1 <= len(yao) <= 2:
                st['viable_cheap'] += 1
            continue
        if t == 'tsumo':
            if ev.get('actor') == me:
                p = tk(ev.get('pai'))
                if p and p != '?':
                    cnt[p] += 1
            continue
        if t in ('chi', 'pon', 'daiminkan', 'ankan'):
            if ev.get('actor') == me:
                for c in ev.get('consumed', []):
                    c = tk(c)
                    if cnt.get(c, 0) > 0:
                        cnt[c] -= 1
                        if cnt[c] <= 0:
                            del cnt[c]
            continue
        if t == 'kakan':
            if ev.get('actor') == me:
                c = tk(ev.get('pai'))
                if cnt.get(c, 0) > 0:
                    cnt[c] -= 1
                    if cnt[c] <= 0:
                        del cnt[c]
            continue
        if t == 'reach':
            if ev.get('actor') == me:
                riichi = True
            continue
        if t in ('end_kyoku', 'ryukyoku', 'hora'):
            in_k = False


def main():
    st = {'shape': Counter(), 'free': Counter(), 'lock': Counter()}
    for k in ('opp', 'n_yao', 'free_sum', 'viable', 'viable_cheap'):
        st[k] = 0
    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    ok = 0
    for p in files:
        try:
            analyze(p, st)
            ok += 1
        except Exception as e:
            print('[warn] %s : %s' % (os.path.basename(p), e))
    n = st['opp']
    print('=' * 72)
    print('幺九承重盘点 —— %d/%d 个文件可解析，副露机会 %d 次'
          % (ok, len(files), n))
    print('=' * 72)
    if not n:
        return
    tot = sum(st['shape'].values()) or 1
    print('A. 机会时点幺九的形态（按张计，共 %d 张，均值 %.2f/次）'
          % (tot, st['n_yao'] / float(n)))
    for k, cn in (('seq', '落在完整顺子 123/789'), ('trip', '刻子'),
                  ('pair', '对子'), ('taatsu', '有搭子（边张/坎张）'),
                  ('float', '★真孤张（随手可清）')):
        v = st['shape'][k]
        print('   %-22s %6d 张  %5.1f%%' % (cn, v, 100.0 * v / tot))
    print('-' * 72)
    print('B. 「可免费清掉」的幺九张数分布（每次机会）')
    for k in sorted(st['free']):
        print('   免费可清 %d 张 : %5d 次  %5.1f%%'
              % (k, st['free'][k], 100.0 * st['free'][k] / n))
    print('   平均免费可清 : %.2f 张 / 次' % (st['free_sum'] / float(n)))
    print('-' * 72)
    print('C. 要清零必须「拆结构」的组数')
    for k in sorted(st['lock']):
        lab = '%d 组' % k if k < 4 else '4 组以上'
        print('   %-10s %5d 次  %5.1f%%'
              % (lab, st['lock'][k], 100.0 * st['lock'][k] / n))
    print('-' * 72)
    print('D. 真正可做断幺九的机会')
    print('   不拆结构即可清零（幺九<=4）: %5d 次  %5.1f%%'
          % (st['viable'], 100.0 * st['viable'] / n))
    print('   其中"零成本"（幺九<=2）    : %5d 次  %5.1f%%'
          % (st['viable_cheap'], 100.0 * st['viable_cheap'] / n))
    print('=' * 72)


if __name__ == '__main__':
    main()
