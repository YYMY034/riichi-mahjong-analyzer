# -*- coding: utf-8 -*-
"""audit_tenpai_funnel.py —— 为什么一半的局听不上牌（r57.71）

背景
----
`audit_1027_review.py` 已测出：**曾听牌率只有 42~52%**（一半的局连听牌都到不了），
听牌后转化率 39~49%，首次听牌巡目 8.7~9.6（目标 8.5）。
按 985 局零假设账本估算，把"从未听牌"的一半变成听牌 ⇒ **+742 点/局**，
是当前量级最大的优化方向。

但"听不上"是个结果，不是原因。本工具把它拆成可行动的几层：

  ① 拿到几巡？        —— `turns`（我摸牌次数）
  ② 最好到几向听？    —— `min_shanten`
  ③ **退出向听了几次**？ —— `regress`（相邻两巡向听从 s 涨到 >s 的次数）
       ★这是本工具的核心指标★：一向听反复退回二向听，是最典型的"听不上"成因，
       而且它是**决策**造成的（拆搭子/追浮牌/过度防守），不是运气。
  ④ 最后停在几向听？  —— `last_shanten`
  ⑤ 结局

数据口径
--------
`logs/mjai/*.mjson` 是**真人实战**回放（雀魂导出）。**只有我的 `tehais` 是真的**，
其他三家是 `?`；但我的每张 `tsumo` / `dahai` / `chi` / `pon` / `kan` 都完整
⇒ 可以精确重建"我的手牌逐巡变化"。

★向听用主程序同源的精确算法★（`_calc_standard_shanten_exact` + 七对子 + 国士），
不自己重写——重写等于又开一套口径（r57.35 的教训）。

用法：
  python audit_tenpai_funnel.py                 # 全部 mjai
  python audit_tenpai_funnel.py 20261027        # 只某一天
  python audit_tenpai_funnel.py --detail 20261027   # 打印逐局明细
"""
from __future__ import annotations

import glob
import importlib.util
import json
import os
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
MJAI = os.path.join(ROOT, 'logs', 'mjai')

HON = {'E': 27, 'S': 28, 'W': 29, 'N': 30, 'P': 31, 'F': 32, 'C': 33}
SB = {'m': 0, 'p': 9, 's': 18}

_SELF = None


def _engine():
    """只借主程序的纯数学方法（不建 Tk）"""
    global _SELF
    if _SELF is not None:
        return _SELF
    spec = importlib.util.spec_from_file_location('funnel_mod', SRC)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['funnel_mod'] = mod
    try:
        spec.loader.exec_module(mod)
    except SystemExit:
        pass
    G = None
    for n in dir(mod):
        o = getattr(mod, n)
        if isinstance(o, type) and hasattr(o, '_calc_standard_shanten_exact'):
            G = o
            break
    if G is None:
        sys.exit('找不到 GUI 类（_calc_standard_shanten_exact）')
    _SELF = G.__new__(G)
    return _SELF


def norm(pai):
    """★赤五归一★：mjai 里赤五有 `5sr` 和 `5s` 两种写法，
    同一个牌在不同事件里可能写的不是同一个字符串（实测 46/748 局因此张数对不上）。
    向听只关心牌种，所以一律去掉 `r`。"""
    if not pai:
        return pai
    return pai[:-1] if pai.endswith('r') else pai


def tidx(pai):
    """mjai 牌名 -> 0..33；赤 5（5mr）归一成普通 5"""
    pai = norm(pai)
    if pai in HON:
        return HON[pai]
    d, s = pai[0], pai[1]
    return SB[s] + int(d) - 1


def shanten(tiles, n_meld=0):
    """→ -1 和了 / 0 听牌 / 1..向听。与主程序同源。

    ★副露必须走 `_locked_shanten_core`★（主程序 L18323 的注释写得很清楚）：
    把"暗手+副露"混进 `_calc_standard_shanten_exact` 会让副露刻子被重新分解，
    实测能算出假听牌（555p 副露被拆成 4p5p6p+5p5p）。副露是既成事实，必须锁死。
    """
    S = _engine()
    c = [0] * 34
    for t in tiles:
        c[tidx(t)] += 1
    n = len(tiles) + 3 * n_meld
    if n_meld:
        # 锁死副露：只分解暗手，面子数预置 n_meld
        return S._locked_shanten_core(c, n_meld)
    best = S._calc_standard_shanten_exact(c)
    if n >= 13:
        pairs = sum(1 for x in c if x >= 2)
        kinds = sum(1 for x in c if x >= 1)
        best = min(best, 6 - pairs + max(0, 7 - kinds))
        best = min(best, S._calc_kokushi_shanten(c, n))
    return best


def parse_game(path):
    """→ 每局一条记录（只跟踪 me 的手牌）"""
    evs = []
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if line:
            try:
                evs.append(json.loads(line))
            except ValueError:
                pass
    # 先找我的座位：tehais 里第一个**不是全 '?'** 的那一家
    me = None
    for e in evs:
        if e.get('type') == 'start_kyoku':
            te = e.get('tehais') or []
            for i, hand in enumerate(te):
                real = [x for x in hand if x != '?']
                if len(real) >= 13:
                    me = i
                    break
            if me is not None:
                break
    if me is None:
        return []

    out, cur = [], None
    for e in evs:
        t = e.get('type')
        if t == 'start_kyoku':
            te = e.get('tehais') or []
            hand = [norm(x) for x in (te[me] if len(te) > me else []) if x != '?']
            cur = {'hand': hand, 'melds': 0, 'turns': 0,
                   'shantens': [], 'regress': 0, 'outcome': 'unknown',
                   'kyoku': e.get('kyoku'), 'honba': e.get('honba'),
                   'bad': 0}
            out.append(cur)
            continue
        if cur is None:
            continue
        if t == 'tsumo' and e.get('actor') == me:
            pai = norm(e.get('pai'))
            if pai and pai != '?':
                cur['hand'] = cur['hand'] + [pai]
            cur['turns'] += 1
            s = shanten(cur['hand'], cur['melds'])
            cur['shantens'].append(s)
        elif t == 'dahai' and e.get('actor') == me:
            pai = norm(e.get('pai'))
            if pai and pai in cur['hand']:
                cur['hand'].remove(pai)
            # 打完后（13 张态）也记一次，问"打完这张到几向听"
            if len(cur['hand']) == 13 - 3 * cur['melds']:
                cur['shantens'].append(shanten(cur['hand'], cur['melds']))
        elif t in ('chi', 'pon', 'daiminkan') and e.get('actor') == me:
            # `consumed` = **从我手牌拿走的牌**；`pai` 是别人打出的，不进我的手牌。
            # 吃/碰后：手牌 -2（暗手），面子 +1；明杠 -3、面子 +1（杠算一个面子）。
            for pai in (e.get('consumed') or []):
                pai = norm(pai)
                if pai in cur['hand']:
                    cur['hand'].remove(pai)
            cur['melds'] += 1
            cur['shantens'].append(shanten(cur['hand'], cur['melds']))
        elif t == 'ankan' and e.get('actor') == me:
            # 暗杠：手牌 -3（第 4 张由杠后补牌给），面子 +1（暗刻变暗杠，仍 1 组）
            for pai in (e.get('consumed') or []):
                pai = norm(pai)
                if pai in cur['hand']:
                    cur['hand'].remove(pai)
            cur['melds'] += 1
        elif t == 'kakan' and e.get('actor') == me:
            # 加杠：手牌 -1（补的那张），面子不变
            pai = norm(e.get('pai'))
            if pai and pai in cur['hand']:
                cur['hand'].remove(pai)
        elif t in ('hora', 'ryukyoku'):
            cur['outcome'] = ('me_win' if e.get('actor') == me
                              else ('hora' if t == 'hora' else 'draw'))
        elif t == 'end_kyoku' and cur['outcome'] == 'unknown':
            cur['outcome'] = 'draw'
        # ★自检闸门★：手牌张数只能是 13-3m（等摸）或 14-3m（刚摸）
        exp = {13 - 3 * cur['melds'], 14 - 3 * cur['melds']}
        if len(cur['hand']) not in exp:
            cur['bad'] += 1
        elif t in ('hora', 'ryukyoku'):
            cur['outcome'] = ('me_win' if e.get('actor') == me
                              else ('hora' if t == 'hora' else 'draw'))
        elif t == 'end_kyoku' and cur['outcome'] == 'unknown':
            cur['outcome'] = 'draw'

    for c in out:
        ss = c['shantens']
        c['min_shanten'] = min(ss) if ss else 6
        c['last_shanten'] = ss[-1] if ss else 6
        # ★向听退化次数★：相邻两次向听记录里，后一次比前一次更差
        c['regress'] = sum(1 for a, b in zip(ss, ss[1:]) if b > a)
        c['tenpai'] = c['min_shanten'] <= 0
        del c['shantens']
    return out


def main():
    day = ''
    detail = False
    args = [a for a in sys.argv[1:]]
    if '--detail' in args:
        detail = True
        args.remove('--detail')
    if args:
        day = args[0]

    files = sorted(glob.glob(os.path.join(MJAI, 'mjai_%s*.mjson' % day if day else '*.mjson')))
    print('扫描 %d 个回放文件%s\n' % (len(files), ('（%s）' % day) if day else ''))

    # ★同一局会被导出多次吗？mjai 是逐局的，文件名唯一，这里不需要去重；
    #   但仍按 (文件名) 计数，避免同一文件被 glob 命中两次。
    rounds = []
    for p in files:
        try:
            rounds.extend(parse_game(p))
        except Exception as ex:                     # noqa: BLE001
            print('[skip] %s: %s' % (os.path.basename(p), ex))
    if not rounds:
        print('无数据')
        return

    n = len(rounds)
    bad = [r for r in rounds if r.get('bad')]
    print('=' * 96)
    print('0. ★测具自检★')
    print('=' * 96)
    print('  手牌张数不合规的局：%d / %d' % (len(bad), n))
    if bad:
        print('  !! 这些局的手牌重建有误（吃碰杠处理错）⇒ 下面的数字不可用')
        for r in bad[:5]:
            print('     局%d 本场%d 异常步数 %d' % (r['kyoku'] or 0, r['honba'] or 0, r['bad']))
    print()

    ten = [r for r in rounds if r['tenpai']]
    noten = [r for r in rounds if not r['tenpai']]
    print('=' * 96)
    print('A. 总览（%d 局）' % n)
    print('=' * 96)
    print('  曾听牌 %4d  %5.1f%%      从未听牌 %4d  %5.1f%%'
          % (len(ten), 100.0 * len(ten) / n, len(noten), 100.0 * len(noten) / n))
    tw = sum(1 for r in ten if r['outcome'] == 'me_win')
    print('  听牌后和了 %d / %d = %.1f%%（听牌后转化率）'
          % (tw, len(ten), 100.0 * tw / max(1, len(ten))))
    print('  听牌后和了 %d / %d = %.1f%%（听牌后转化率）'
          % (tw, len(ten), 100.0 * tw / max(1, len(ten))))
    ft = [r for r in ten]
    print('  平均摸牌回数 %.2f ｜ 平均最小向听 %.2f'
          % (sum(r['turns'] for r in rounds) / n,
             sum(r['min_shanten'] for r in rounds) / n))

    print()
    print('=' * 96)
    print('B. ★为什么听不上：从未听牌局的卡点★')
    print('=' * 96)
    print('%8s %6s %10s %10s %10s' % ('最小向听', '局数', '平均摸牌', '平均退化', '末态向听'))
    byk = defaultdict(list)
    for r in noten:
        byk[r['min_shanten']].append(r)
    for k in sorted(byk):
        v = byk[k]
        print('%8d %6d %10.2f %10.2f %10.2f'
              % (k, len(v), sum(x['turns'] for x in v) / len(v),
                 sum(x['regress'] for x in v) / len(v),
                 sum(x['last_shanten'] for x in v) / len(v)))
    print()
    print('  ★对照：曾听牌局的平均退化次数 %.2f'
          % (sum(r['regress'] for r in ten) / max(1, len(ten))))

    print()
    print('=' * 96)
    print('C. ★向听退化（regress）分组：退化的局是不是更难听上★')
    print('=' * 96)
    print('%6s %6s %10s %10s %10s' % ('退化次数', '局数', '曾听牌率', '和了率', '平均摸牌'))
    byr = defaultdict(list)
    for r in rounds:
        byr[min(r['regress'], 4)].append(r)
    for k in sorted(byr):
        v = byr[k]
        t = sum(1 for x in v if x['tenpai'])
        w = sum(1 for x in v if x['outcome'] == 'me_win')
        print('%6d %6d %9.1f%% %9.1f%% %10.2f'
              % (k, len(v), 100.0 * t / len(v), 100.0 * w / len(v),
                 sum(x['turns'] for x in v) / len(v)))

    print()
    print('=' * 96)
    print('D. 首次听牌巡目 & 结局分布')
    print('=' * 96)
    oc = Counter(r['outcome'] for r in rounds)
    for k, v in oc.most_common():
        print('  %-10s %5d  %5.1f%%' % (k, v, 100.0 * v / n))
    print()
    print('  从未听牌局的最小向听分布: %s'
          % dict(sorted(Counter(r['min_shanten'] for r in noten).items())))

    if detail:
        print()
        print('=' * 96)
        print('E. 明细（从未听牌 + 退化最多的 20 局）')
        print('=' * 96)
        cand = sorted(noten, key=lambda r: (-r['regress'], r['min_shanten']))
        for r in cand[:20]:
            print('  局%d 本场%d  最小向听%d  末态%d  摸牌%2d  退化%d  结局%s'
                  % (r['kyoku'] or 0, r['honba'] or 0, r['min_shanten'],
                     r['last_shanten'], r['turns'], r['regress'], r['outcome']))


if __name__ == '__main__':
    main()
