# -*- coding: utf-8 -*-
"""量化「被立直 + 二向听 ⇒ 全弃」这一条金间条款：频率 + 代价。

v2 重写（v1 有局分组与放铳归属的口径错误，见文末"踩坑"）。

问题
────
用户 2026-10-30 确认手感："被立直后明明还能做牌，程序却直接交枪"。

代码事实（`日麻记牌器增强版.py`）
  · L16572 `if not _def_big_han and (shanten >= 2
                                    or (shanten >= 1 and not has_value))`
    ⇒ 被立直 + 向听>=2 ⇒ `folding=True`
  · L9462 `shanten_weight = 8.0 if fold_mode else 50.0`
    ⇒ 弃和把"保向听"的惩罚从 50 压到 8 ⇒ 安全牌直接压过做牌
  ⇒ 这就是"交枪"：不只是不进攻，而是**主动把保向听的激励抽掉**。

金间口径"二向听不强制弃和" ⇒ 该条款**只在无立直路实现**（r57.76），
被立直路未实现。

本脚本回答
──────────
① 频率：这类决策点有多频繁（用户手感是否成立）
② 观察性对比：交枪局 vs 未交枪局 的和了率 / 放铳率
   —— **只是观察性对比，不是因果**。反事实需要仿真。

★守恒量闸门（r57.71 教训）★
  ① 手牌张数 n 必须满足 n % 3 ∈ {1,2} 且 n <= 14（副露 k 组 ⇒ n = 13|14 − 3k）
  ② 解析出的牌数必须等于声明的 n
  ③ 只有 13/14 张（门清）才做向听判定（副露局需补副露牌，本脚本不猜）
  任何一条不满足 ⇒ 该局判脏，剔除并计数（**不静默吞掉**）。

★v1 的两个口径错误（已修，留档）★
  ① 张数闸门写成 `not in (13,14)` ⇒ 副露局（10/11 张）全被判脏，
     27% 的局被掏掉。
  ② 局结束时把 `riichi_opp` 清空后再分类 ⇒ "被立直"标志丢失，
     非交枪组被误算。v2 改为**局内累计**字段，只在 `新局开始` 处重置。

用法
────
  python audit_riichi_2shanten.py
  python audit_riichi_2shanten.py -n 200
  python audit_riichi_2shanten.py --verbose   # 打印抽样局
"""
import argparse
import glob
import json
import os
import re
import sys
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8')

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG_DIR = os.path.join(ROOT, 'logs')
sys.path.insert(0, HERE)

_SUIT = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}

RE_HAND = re.compile(r'🀄 手牌更新: (\d+)张 ([0-9mpsz ]+)')
RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_OPP_RIICHI = re.compile(r'🎯 \[雀魂\] (.)家宣告立直')
RE_MY_RIICHI = re.compile(r'📌 \[雀魂\] 我已立直')
RE_ME_AGARI = re.compile(r'🎉 我(荣和|自摸)')
RE_OTHER_RON = re.compile(r'🎉 玩家(\d+)荣和')
RE_OTHER_TSUMO = re.compile(r'🎉 玩家(\d+)自摸')
RE_NEWROUND = re.compile(r'新局开始')


def parse_hand(s):
    out = []
    for grp in s.split():
        if not grp or not grp[-1].isalpha():
            continue
        suit = _SUIT.get(grp[-1])
        if suit is None:
            continue
        for ch in grp[:-1]:
            if ch.isdigit():
                out.append((suit, int(ch)))
    return out


def new_round():
    return {
        'hand': None, 'hand_n': 0,
        'opp_riichi': False,      # 本局**曾经**被立直（局内不清空）
        'my_riichi': False,
        'fold_points': 0,
        'me_agari': False, 'me_deal': False,
        'deal_after_fold': 0, 'deal_before_fold': 0,
        'last_disc_seat': None,
        'ok': True,
        'end': '',
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-n', type=int, default=200)
    ap.add_argument('--verbose', action='store_true')
    a = ap.parse_args()

    files = sorted(glob.glob(os.path.join(LOG_DIR, 'replay_*_game_end.json')))[-a.n:]
    if not files:
        print('没有回放文件')
        return 1

    import bb_sim2
    mod = bb_sim2.load_mod(None)
    MT = mod.MahjongTile
    GUI = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI).app
    shanten_fn = GUI._calculate_precise_shanten

    n_file_used = 0
    rounds = 0
    dirty = 0
    fold_pts_total = 0
    agg = {'交枪局': Counter(), '被立直未交枪': Counter(),
           '全程无立直': Counter()}
    sh_all = Counter()
    sh_fold = Counter()
    verbose_done = 0

    for p in files:
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        my = d.get('my_seat_no')
        if my is None:
            continue                       # 旧格式无座位号 ⇒ 无法归属
        n_file_used += 1
        cur = new_round()
        state = {'seen': False}

        def flush(cc, st):
            nonlocal rounds, dirty, fold_pts_total, verbose_done
            if not st['seen'] and cc['hand'] is None and not cc['end']:
                return
            rounds += 1
            if not cc['ok']:
                dirty += 1
                return
            if cc['fold_points'] > 0:
                k = '交枪局'
                fold_pts_total += cc['fold_points']
                agg[k]['和了' if cc['me_agari'] else '没和'] += 1
                if cc['me_deal']:
                    agg[k]['放铳'] += 1
                if cc['deal_after_fold']:
                    agg[k]['弃后放铳'] += 1
                if cc['deal_before_fold']:
                    agg[k]['弃前放铳'] += 1
                if a.verbose and verbose_done < 3:
                    verbose_done += 1
                    print('  [抽样] 交枪局 fold_pts=%d end=%r 和了=%s 放铳=%s'
                          % (cc['fold_points'], cc['end'],
                             cc['me_agari'], cc['me_deal']))
            elif cc['opp_riichi'] or cc['my_riichi']:
                k = '被立直未交枪'
                agg[k]['和了' if cc['me_agari'] else '没和'] += 1
                if cc['me_deal']:
                    agg[k]['放铳'] += 1
            else:
                k = '全程无立直'
                agg[k]['和了' if cc['me_agari'] else '没和'] += 1
                if cc['me_deal']:
                    agg[k]['放铳'] += 1

        for e in d['events']:
            m = (e.get('details') or {}).get('message', '') or ''
            if RE_NEWROUND.search(m):
                flush(cur, state)
                cur = new_round()
                state['seen'] = True
                continue
            mo = RE_OPP_RIICHI.search(m)
            if mo:
                cur['opp_riichi'] = True
                continue
            if RE_MY_RIICHI.search(m):
                cur['my_riichi'] = True
                continue
            if RE_ME_AGARI.search(m):
                cur['me_agari'] = True
                cur['end'] = 'my_agari'
                cur['ended'] = True
                continue
            mr = RE_OTHER_RON.search(m)
            if mr:
                if cur['last_disc_seat'] == my:
                    cur['me_deal'] = True
                    if cur['fold_points'] > 0:
                        cur['deal_after_fold'] += 1
                    else:
                        cur['deal_before_fold'] += 1
                if not cur['end']:
                    cur['end'] = 'other_ron'
                cur['ended'] = True
                continue
            if RE_OTHER_TSUMO.search(m):
                if not cur['end']:
                    cur['end'] = 'other_tsumo'
                cur['ended'] = True
                continue
            mh = RE_HAND.search(m)
            if mh:
                n = int(mh.group(1))
                tiles = parse_hand(mh.group(2))
                if not (1 <= n <= 14 and n % 3 in (1, 2)):
                    cur['ok'] = False
                if len(tiles) != n:
                    cur['ok'] = False
                cur['hand'] = tiles
                cur['hand_n'] = n
                continue
            md = RE_DISCARD.search(m)
            if md:
                seat = int(md.group(1))
                cur['last_disc_seat'] = seat
                if (seat == my and cur['hand'] and cur['opp_riichi']
                        and not cur['my_riichi'] and cur['hand_n'] in (13, 14)):
                    ht = [MT(s, v) for (s, v) in cur['hand']]
                    if len(ht) == cur['hand_n']:
                        try:
                            if len(ht) == 13:
                                sh = shanten_fn(ht)
                            else:
                                sh = min(shanten_fn(ht[:i] + ht[i + 1:])
                                         for i in range(len(ht)))
                        except Exception:
                            cur['ok'] = False
                            continue
                        if isinstance(sh, int):
                            sh_all[sh] += 1
                            if sh >= 2:
                                cur['fold_points'] += 1
                                sh_fold[sh] += 1
                continue

        flush(cur, state)

    print('=' * 78)
    print('「被立直 + 二向听 ⇒ 交枪」实测（真实回放事件流，非仿真）')
    print('=' * 78)
    print('回放文件 %d 份 → **有座位号可用 %d 份**（其余旧格式不可归属）'
          % (len(files), n_file_used))
    print('小局 %d，脏局 %d（张数/解析异常，已剔除）' % (rounds, dirty))
    print()
    print('【① 频率：用户手感成不成立】')
    print('  被立直时我方打牌的向听分布：%s' % dict(sorted(sh_all.items())))
    print('  其中 向听>=2 的决策点：%d 次，分布 %s'
          % (sum(sh_fold.values()), dict(sorted(sh_fold.items()))))
    n_fold_round = agg['交枪局']['和了'] + agg['交枪局']['没和']
    print('  涉及小局：%d / %d = %.1f%%'
          % (n_fold_round, rounds or 1,
             100.0 * n_fold_round / (rounds or 1)))
    print()
    print('【② 观察性对比（不是因果，只读方向）】')
    print('  %-14s %6s %8s %8s' % ('分组', '局数', '和了率', '放铳率'))
    for k in ('交枪局', '被立直未交枪', '全程无立直'):
        c = agg[k]
        n = c['和了'] + c['没和']
        if not n:
            continue
        extra = ''
        if k == '交枪局':
            extra = '  [弃后放铳 %d / 弃前放铳 %d]' % (
                c.get('弃后放铳', 0), c.get('弃前放铳', 0))
        print('  %-14s %6d %7.1f%% %7.1f%%%s'
              % (k, n, 100.0 * c['和了'] / n, 100.0 * c['放铳'] / n, extra))
    print()
    print('★必须这样读★')
    print('  · 交枪局的和了率必然偏低——这是**选择性**：向听越远越容易交枪，')
    print('    不是"交枪导致不和"。所以不能拿这个差当成"放开就能多和"。')
    print('  · 真正有信息的是**弃后放铳**：已经全弃了还放铳，说明这张"安全牌"')
    print('    根本不安（对手读牌/筋牌误判）。这部分才是可改的。')
    print('  · 「放开二向听对攻」的收益只能靠 bb_versus 配对仿真估，')
    print('    而本项目 MDE ~2800 点/局 ⇒ 只能看**放铳率变化**，看不了点数。')
    print('=' * 78)
    return 0


if __name__ == '__main__':
    sys.exit(main())
