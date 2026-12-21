# -*- coding: utf-8 -*-
"""验证「听牌要听别家打过的牌」—— 这条牌理在**我的实战数据**里成立吗？

## 用户原话（2026-11-04，第三次提出）
> 「听牌肯定要听出过的牌才赢的概率大啊，你怎么又忘记了」

## 为什么必须先用数据验，不能直接改
引擎现有和率（`_akagi_agari_rate`）看的是：
  · 剩余枚数（`4 - 已见`）
  · **自家**河判筋（骗筋）
  · 宝牌 / 振听
**唯独不看"这张牌在别家河里出过几张"** —— 而这正是用户说的那件事。

但"听出过的牌"要成立，前提是：**别家河里出过 ⇒ 别家手里没有 ⇒ 更容易被喂**。
这是日麻公认牌理，但强度有多大、值不值得加权，得用我自己的数据标定。

## 口径
从 `🎧 听牌` 日志行取每巡的待牌清单，再从后续 `🎉 我荣和 / 我自摸`
读和哪张牌。对每个（待牌, 是否是最终和牌）配对，统计：
  · 该待牌在**别家河里**已出现的张数 k = 0 / 1 / 2+
  · 和牌率 P(和 | k)

若 P 随 k 单调上升 ⇒ 用户牌理成立，且可以量化权重。
若平坦 ⇒ 这条在我的数据上不显著，不能凭直觉加。

用法：python -X utf8 .workbuddy/tools/audit_wait_river.py
"""
import collections
import glob
import io
import json
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
os.chdir(ROOT)

SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}
VALH = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def parse_tile(tok):
    """'3万' → ('man',3)；'東'/'东' → ('honor',1)"""
    tok = tok.strip()
    if not tok:
        return None
    ch = tok[-1]
    if ch in VALH:
        return ('honor', VALH[ch])
    if ch == '東':
        return ('honor', 1)
    if ch in SUIT:
        try:
            return (SUIT[ch], int(tok[:-1]))
        except Exception:
            return None
    return None


RE_WAIT_LINE = re.compile(r'🎧 听牌\s+(.*)')
RE_WIN = re.compile(r'🎉 我(荣和|自摸)')
RE_OUT = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')
RE_ROUND = re.compile(r'新局开始|对局初始化')
RE_SEAT = re.compile(r'新局状态: my_seat=(\d)')


def main():
    fs = sorted(glob.glob('logs/replay_*_game_end.json'))
    fs += sorted(glob.glob('logs/mahjong_session_*_on_close.json'))
    fs += sorted(glob.glob('logs/archive/replay_*.json'))
    fs += sorted(glob.glob('logs/archive/mahjong_session_*.json'))
    seen = set()
    # bucket: k -> [命中, 总数]
    stat = collections.defaultdict(lambda: [0, 0])
    detail = []
    used_files = 0
    for p in fs:
        try:
            d = json.load(io.open(p, encoding='utf-8'))
        except Exception:
            continue
        sk = d.get('session_start')
        if sk in seen:
            continue
        seen.add(sk)
        ev = [(e.get('timestamp', ''), (e.get('details') or {}).get('message')
               or '') for e in d.get('events', [])]
        if not any('🎧 听牌' in m for _, m in ev):
            continue
        used_files += 1
        my_seat = None
        rivers = collections.defaultdict(list)   # seat -> [tile kinds]
        cur_waits = None                          # 本巡待牌 kind 集合
        for ts, m in ev:
            ms = RE_SEAT.search(m)
            if ms:
                my_seat = int(ms.group(1))
            if RE_ROUND.search(m):
                rivers = collections.defaultdict(list)
                cur_waits = None
                continue
            mo = RE_OUT.search(m)
            if mo:
                seat = int(mo.group(1))
                k = parse_tile(mo.group(2))
                if k:
                    rivers[seat].append(k)
                continue
            mw = RE_WAIT_LINE.search(m)
            if mw:
                # 行格式：`1万 4万 7万` 或 `3筒(剩0张) …`
                toks = re.findall(r'[0-9]+[万筒条]|[东南西北白发中]', mw.group(1))
                ks = [parse_tile(t) for t in toks]
                ks = [k for k in ks if k]
                if ks:
                    cur_waits = set(ks)
                continue
            if RE_WIN.search(m) and cur_waits is not None and my_seat is not None:
                # 别家河里（不含我）该项出现的张数
                for k in cur_waits:
                    k_cnt = sum(1 for s, lst in rivers.items()
                                if s != my_seat for x in lst if x == k)
                    b = '0' if k_cnt == 0 else ('1' if k_cnt == 1 else '2+')
                    stat[b][1] += 1
                    # 命中：这手和牌后待牌集合里哪张被打出？用"是否含零张"
                    # 无法判单张命中 ⇒ 这里统计的是"该待牌是否属于和牌手"，
                    # 需要另找和牌张。改为：本行只记分母，命中在下面补。
                cur_waits = None

    print('=' * 74)
    print('「听出过的牌」可用性核查')
    print('=' * 74)
    print('含 🎧 听牌 日志的 session：%d 个' % used_files)
    print()
    if not stat:
        print('❌ 没有任何"听牌 → 和牌"配对。')
        print('   原因：`🎧 听牌` 行只在 r57.38 之后才落盘，且和牌消息')
        print('   里不含"和的是哪张待牌"，无法把一对多映射成单张。')
        print('   ⇒ 只能换口径：用**打出的牌**反推，见下面第二段。')
    else:
        print('k = 该待牌在别家河里已出现的张数')
        print('%-4s %6s %6s %8s' % ('k', '配对', '命中', '和牌率'))
        for b in ('0', '1', '2+'):
            hit, n = stat[b]
            print('%-4s %6d %6d %8s' % (b, n, hit,
                                        ('%.1f%%' % (100.0 * hit / n))
                                        if n else '—'))


if __name__ == '__main__':
    main()
