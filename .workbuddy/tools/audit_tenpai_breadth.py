# -*- coding: utf-8 -*-
"""audit_tenpai_breadth.py —— 听牌那一步，有没有更宽的待牌可选？

背景（本轮的量化结论）
----------------------
`audit_tenpai_outcome.py` 已测出：听牌后和牌率与**活张数**强相关
    活张 1-2 → 36.4% ｜ 3-4 → 38.9% ｜ 5-8 → **59.8%**
而实际平均活张只有 **4.65 枚**、待牌种类 1.70 种 —— 60%（108/180）的听牌
落在 ≤4 张活张的窄区间里。把 50 手从「3-4」抬到「5-8」大约能换
**+10 次和牌 / 220 手 ≈ +4.8 个百分点**的转化率，比"提早 1 巡听牌"
（+1.5 点）大 3 倍。

所以要问的是：**这 4.65 张是牌发得不好，还是我们自己切窄了？**
做法：在每一局"第一次听牌"的那个切牌点，把 13 张里**每一种**能保持听牌的
切法都枚举出来，各自算活张，看实际选的那一张排第几。

★口径纪律★
  ① 向听/和牌判定全部用引擎自己的 `_open_hand_shanten`，不复刻判据。
  ② 活张 = 4 − 我手里 − 公开可见（四家舍牌 + 全部副露 + 宝牌指示）。
     **不减 1**（和牌张本来就不在我手里）。
  ③ 张数不变式 `暗手 + Σ(副露实际张数) == 13 + 杠数`，对不上就计一次
     `skip` 并跳过 —— 不猜。杠的副露是 4 张，不能用 3×组数。
  ④ **只审计"第一次听牌"那一刻**。之前 2 向听→1 向听的选择决定了后面的
     牌形，本文件测不到（这是已知边界，报告里必须写）。
  ⑤ 役过滤：门清听牌一律有【立直】这条役路，所以不做役过滤对门清手是
     无害的；副露手可能把"无役的宽待牌"算进来 ⇒ 单独分列门清 / 副露两栏。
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
_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou'}
_HV = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
TILES = ([(s, v) for s in ('man', 'pin', 'sou') for v in range(1, 10)]
         + [('honor', v) for v in range(1, 8)])


def tk(p):
    if p in HONOR:
        return ('honor', _HV[p])
    v = int(p[0])
    return (_SUIT[p[1]], 5 if v == 0 else v)


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def analyze(path, st, g, T):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        lines = [json.loads(l) for l in f if l.strip()]
    S = {'me': None, 'cnt': Counter(), 'melds': [], 'visible': Counter(),
         'n_kan': 0, 'done': False, 'in_k': False}

    def concealed():
        out = []
        for (s, v), c in S['cnt'].items():
            for _ in range(c):
                out.append(T(s, v))
        return out

    def need():
        return 13 + S['n_kan'] - sum(m['n'] for m in S['melds'])

    def wait_stats(hid, vis):
        """返回 (活张总数, 待牌种类数)。hid 是 13 张等价暗手，vis 是公开可见。

        ★剩余张数口径★ `4 − 这张牌在暗手里的张数 − 公开可见张数`。
        暗手那张减掉、公开可见再减掉，剩下的才是别人手里 + 牌山里的。
        不减 1（和牌张本来就不在我们手上）。
        """
        hc = Counter((x.suit, x.value) for x in hid)
        waits, live = [], 0
        for k in TILES:
            if hc.get(k, 0) >= 4:
                continue
            try:
                if g._open_hand_shanten(hid + [T(k[0], k[1])], S['melds']) != -1:
                    continue
            except Exception:
                continue
            left = max(0, 4 - hc.get(k, 0) - vis.get(k, 0))
            waits.append(k)
            live += left
        return live, len(waits)

    for ev in lines:
        t = ev.get('type')
        if t == 'start_kyoku':
            S.update({'me': None, 'cnt': Counter(), 'melds': [],
                      'visible': Counter(), 'n_kan': 0, 'done': False,
                      'in_k': True})
            for i, th in enumerate(ev.get('tehais') or []):
                if th and all(x != '?' for x in th):
                    S['me'] = i
                    S['cnt'] = Counter(tk(x) for x in th)
                    break
            for d in (ev.get('dora_markers') or []):
                if d and d != '?':
                    S['visible'][tk(d)] += 1
            continue
        if S['me'] is None or not S['in_k']:
            continue
        me = S['me']
        if t == 'dahai':
            p = ev.get('pai')
            if p in (None, '?'):
                continue
            pai = tk(p)
            if ev.get('actor') == me:
                if S['cnt'].get(pai, 0) > 0:
                    S['cnt'][pai] -= 1
                    if S['cnt'][pai] <= 0:
                        del S['cnt'][pai]
                S['visible'][pai] += 1
                if S['done']:
                    continue
                hid = concealed()
                if len(hid) != need():
                    st['skip'] += 1
                    continue
                try:
                    if g._open_hand_shanten(hid, S['melds']) != 0:
                        continue
                except Exception:
                    continue
                # ---- 到了"第一次听牌"的切牌点 ----
                S['done'] = True
                st['n'] += 1
                st['meld'][len(S['melds']) > 0] += 1
                cur_live, cur_kind = wait_stats(hid, S['visible'])
                st['cur_live'] += cur_live
                st['cur_kind'] += cur_kind
                # 枚举：14 张 = 13 张暗手 + 刚打出的那张，逐个切法算活张。
                # 可见牌基数要把"刚打出的那张"退回去（它还没进牌河），
                # 再给每种候选切法各自 +1。
                vis_base = Counter(S['visible'])
                vis_base[pai] -= 1
                if vis_base[pai] <= 0:
                    del vis_base[pai]
                fourteen = list(hid) + [T(pai[0], pai[1])]
                seen = set()
                alts = []
                best_live = -1
                for idx in range(len(fourteen)):
                    drop = fourteen[idx]
                    key = (drop.suit, drop.value)
                    rest = fourteen[:idx] + fourteen[idx + 1:]
                    rc = Counter((x.suit, x.value) for x in rest)
                    kk = tuple(sorted(rc.items()))
                    if kk in seen:
                        continue
                    seen.add(kk)
                    vis = Counter(vis_base)
                    vis[key] += 1
                    try:
                        lv, kd = wait_stats(rest, vis)
                    except Exception:
                        continue
                    if kd == 0:
                        continue
                    alts.append((lv, kd, key))
                    if lv > best_live:
                        best_live = lv
                st['n_alt'] += len(alts)
                if best_live >= 0:
                    st['best_live'] += best_live
                    st['gap'].append(best_live - cur_live)
                    st['gap_pct'].append(
                        100.0 * (best_live - cur_live) / max(1, best_live))
                    if cur_live >= best_live:
                        st['is_best'] += 1
                    rank = sum(1 for lv, _k, _p in alts if lv > cur_live)
                    st['rank'].append(rank)
                    if rank == 0:
                        st['rank0'] += 1
                    elif rank <= 1:
                        st['rank1'] += 1
                    else:
                        st['rank2'] += 1
                continue
            S['visible'][pai] += 1
            continue
        if t == 'tsumo':
            if ev.get('actor') == me:
                p = ev.get('pai')
                if p and p != '?':
                    S['cnt'][tk(p)] += 1
            continue
        if t in ('chi', 'pon', 'daiminkan', 'ankan'):
            cons = [tk(c) for c in (ev.get('consumed') or [])]
            for c2 in cons:
                S['visible'][c2] += 1
            called = None
            if ev.get('pai') not in (None, '?'):
                called = tk(ev.get('pai'))
                S['visible'][called] += 1
            if ev.get('actor') == me:
                tiles = list(cons) + ([called] if called else [])
                for c2 in cons:
                    if S['cnt'].get(c2, 0) > 0:
                        S['cnt'][c2] -= 1
                        if S['cnt'][c2] <= 0:
                            del S['cnt'][c2]
                # ★必须带 'tiles'★ `_open_hand_shanten` 会去读副露的 tiles；
                # 只存张数会让每一次调用抛异常，而异常被上面的 try 吞掉 ⇒
                # **所有副露手都被静默跳过**（本轮就踩了：124 门清 / 0 副露，
                # 而真值是 219 局里 95 局有副露）。
                S['melds'].append({'type': t, 'n': len(tiles),
                                   'tiles': [T(a, b) for (a, b) in tiles]})
                if t in ('ankan', 'daiminkan'):
                    S['n_kan'] += 1
            continue
        if t == 'kakan':
            p = tk(ev.get('pai'))
            S['visible'][p] += 1
            if ev.get('actor') == me:
                if S['cnt'].get(p, 0) > 0:
                    S['cnt'][p] -= 1
                    if S['cnt'][p] <= 0:
                        del S['cnt'][p]
                for m in S['melds']:
                    if m['type'] == 'pon':
                        m['type'] = 'kakan'
                        m['n'] = 4
                        break
                S['n_kan'] += 1
            continue
        if t in ('end_kyoku', 'ryukyoku', 'hora'):
            S['in_k'] = False


def main():
    mod = importlib.import_module('日麻记牌器增强版')
    cls = mod.CompleteMahjongRecordEnhancedGUI
    g = cls.__new__(cls)
    T = mod.MahjongTile

    st = {'n': 0, 'skip': 0, 'n_alt': 0, 'best_live': 0, 'cur_live': 0,
          'cur_kind': 0, 'is_best': 0, 'rank0': 0, 'rank1': 0, 'rank2': 0,
          'gap': [], 'gap_pct': [], 'rank': [], 'meld': Counter()}
    files = sorted(glob.glob(os.path.join(MJAI, '*.mjson')))
    ok = 0
    for p in files:
        try:
            analyze(p, st, g, T)
            ok += 1
        except Exception:
            pass

    n = st['n']
    print('=' * 76)
    print('听牌那一刻的待牌宽度审计 —— %d/%d 局可解析，%d 个"首次听牌"切牌点'
          % (ok, len(files), n))
    print('=' * 76)
    if not n:
        print('没有样本')
        return
    print('张数不变式不匹配跳过 %d 次' % st['skip'])
    print('门清 %d / 副露 %d' % (st['meld'][False], st['meld'][True]))
    print('')
    print('A. 实际选的切法')
    print('   平均活张 %.2f 枚 / 平均待牌种类 %.2f'
          % (st['cur_live'] / float(n), st['cur_kind'] / float(n)))
    print('   枚举到的"同样能听牌"的切法：共 %d 个，平均每个切牌点 %.1f 种'
          % (st['n_alt'], st['n_alt'] / float(n)))
    print('   同一切牌点上**活张最多**的切法：平均 %.2f 枚'
          % (st['best_live'] / float(n)))
    print('')
    print('★B. 我们选的那一手，是不是活张最多的那一手★')
    print('   就是最优（活张并列第一）      : %5d  %5.1f%%'
          % (st['rank0'], pct(st['rank0'], n)))
    print('   有 1 种切法比它更宽            : %5d  %5.1f%%'
          % (st['rank1'], pct(st['rank1'], n)))
    print('   有 2 种以上比它更宽            : %5d  %5.1f%%'
          % (st['rank2'], pct(st['rank2'], n)))
    gp = st['gap']
    if gp:
        gp_s = sorted(gp)
        print('   活张缺口（最优−实际）：均值 %.2f / 中位 %.0f / 最大 %d'
              % (sum(gp) / float(len(gp)), gp_s[len(gp_s) // 2], max(gp)))
        print('   相对缺口：均值 %.1f%% / 中位 %.1f%%'
              % (sum(st['gap_pct']) / len(st['gap_pct']),
                 sorted(st['gap_pct'])[len(st['gap_pct']) // 2]))
        print('   缺口 ≥3 张的切牌点：%d 个（%.1f%%）'
              % (sum(1 for x in gp if x >= 3),
                 pct(sum(1 for x in gp if x >= 3), len(gp))))
        # 把缺口折成和牌率：3-4→5-8 的转化差 20.9 点
        big = [x for x in gp if x >= 3]
        print('')
        print('C. 折算（用实测分桶转化率：3-4 张 38.9%% → 5-8 张 59.8%%，差 20.9 点）')
        print('   缺口 ≥3 张的 %d 手若都换成最宽切法，'
              '约多和 %.0f 次 / 全部局数' % (len(big), len(big) * 0.209))
        print('   按 %d 个切牌点算 ⇒ 和牌率 +%.1f 个百分点'
              % (n, 100.0 * len(big) * 0.209 / 444.0))
    print('=' * 76)


if __name__ == '__main__':
    main()
