# -*- coding: utf-8 -*-
"""【r57.34 诊断】我方和牌挡位与役种构成 —— 回答"为什么胡不出大番"。

数据来源：`logs/mahjong_session_*_on_close.json` 的 `system_log`，
形如 `🎉 我荣和 1番30符：役牌·中1（本地推断）`。
★这是唯一带**番数+符数+役种名**的权威档案★：
  · auto_debug 只有「推荐=X」，没有和牌结果；
  · replay JSON 的 hules 只有 seat 和 delta，没番数；
  · mjai 的 hora 事件不带 yaku 字段。
去重：多份 session 快照会重复，按 message 的 timestamp 全局去重。
"""
import glob
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 真实格式（2026-10-27 实测）：
#   '🎉 我自摸 1番30符：断幺九1（本地推断）（1100点）'
#   '🎉 我自摸 3番20符：立直1 + 门前清自摸和1 + 平和1（本地推断）（3900点）'
#   '🎉 我荣和 4番30符：一气通贯1 + 宝牌3（本地推断）（11700点）'
# ★坑：冒号是全角 `：`，不是 ASCII `:`；「（本地推断）」与「（N点）」都是全角括号★
MSG_PAT = re.compile(
    r'(我荣和|我自摸)\s*(\d+)番(\d+)符\s*[：:]\s*(.*?)(?:（本地推断）)?(?:（(\d+)点）)?\s*$')
# 满贯以上有的版本不写番数
BIG_PAT = re.compile(
    r'(我荣和|我自摸)\s*(满贯|跳满|倍满|三倍满|累计役满|役满)'
    r'\s*[：:]?\s*(.*?)(?:（本地推断）)?(?:（(\d+)点）)?\s*$')


def score_of(han, fu, is_dealer, is_tsumo, honba=0, riichi=0):
    """日麻点数（简版，够做档位统计）"""
    if han >= 13:
        base = 8000
    elif han >= 11:
        base = 6000
    elif han >= 8:
        base = 4000
    elif han >= 6:
        base = 3000
    elif han >= 5:
        base = 2000
    else:
        base = fu * (2 ** (han + 2))
        base = min(base, 2000)
    if is_tsumo:
        pay = base * 2 if is_dealer else base
        other = base if is_dealer else base
        return (pay * 3 if is_dealer else base * 2 + base) + honba * 100 * 3 + riichi * 1000
    return (base * 4 if not is_dealer else base * 6) + honba * 300 + riichi * 1000


def parse_msg(msg):
    """返回 (kind, han, fu, yaku, pts) 或 None。满贯以上 han 用等效番数。"""
    m = BIG_PAT.search(msg)
    if m:
        return (m.group(1),
                {'满贯': 5, '跳满': 6, '倍满': 8, '三倍满': 11,
                 '累计役满': 13, '役满': 13}[m.group(2)],
                30, (m.group(3) or ''), int(m.group(4) or 0))
    m = MSG_PAT.search(msg)
    if m:
        return (m.group(1), int(m.group(2)), int(m.group(3)),
                (m.group(4) or ''), int(m.group(5) or 0))
    return None


def main():
    files = sorted(glob.glob(os.path.join(ROOT, 'logs', 'mahjong_session_*_on_close.json')))
    files += sorted(glob.glob(os.path.join(ROOT, 'logs', 'archive',
                                           'mahjong_session_*_on_close.json')))
    seen = set()
    wins = []
    dealt = []
    for fp in files:
        try:
            d = json.load(io.open(fp, encoding='utf-8'))
        except Exception:
            continue
        for e in (d.get('events') or []):
            if e.get('type') != 'system_log':
                continue
            msg = (e.get('details') or {}).get('message') or ''
            if not any(k in msg for k in ('荣和', '自摸')):
                continue
            ts = e.get('timestamp')
            if ts in seen:
                continue
            seen.add(ts)
            p = parse_msg(msg)
            if p:
                kind, han, fu, yaku, pts = p
                wins.append({'ts': ts, 'kind': kind, 'han': han, 'fu': fu,
                             'yaku': yaku, 'pts': pts, 'msg': msg,
                             'file': os.path.basename(fp)})
            # 放铳：别家荣和 + 我出现在同一行的提示（本地推断行会写「你点炮」之类）
            if '放铳' in msg or '点炮' in msg or '你打出的' in msg:
                dealt.append({'ts': ts, 'msg': msg, 'file': os.path.basename(fp)})

    print('=' * 76)
    print(' 我方和牌档案（session system_log，按 timestamp 去重）')
    print('=' * 76)
    print(' 扫描 session 文件 %d 个，去重后命中和牌行 %d 条，放铳相关行 %d 条'
          % (len(files), len(wins), len(dealt)))
    if not wins:
        print(' 无数据')
        return
    print(' 时间跨度 %s ~ %s' % (min(w['ts'] for w in wins)[:19],
                                max(w['ts'] for w in wins)[:19]))
    print()
    c = Counter(w['han'] for w in wins)
    print(' 番数分布：')
    for h in sorted(c):
        label = {1: '1番(1000-1300)', 2: '2番(2000-2600)', 3: '3番(3900-5200)',
                 4: '4番(7700-8000)', 5: '满贯8000', 6: '跳满12000',
                 8: '倍满16000', 11: '三倍满24000', 13: '役满32000'}.get(h, '%d番' % h)
        print('   %-16s %4d 次  %5.1f%%' % (label, c[h], 100.0 * c[h] / len(wins)))
    print()
    print(' 和牌类型：%s' % dict(Counter(w['kind'] for w in wins)))
    print()
    print('=' * 76)
    print(' 役种构成（每手拆开统计）')
    print('=' * 76)
    yc = Counter()
    for w in wins:
        for y in re.split(r'[·、,，]', w['yaku'] or ''):
            y = y.strip()
            y = re.sub(r'\d+$', '', y).strip()
            if y:
                yc[y] += 1
    for y, n in yc.most_common(25):
        print('   %-16s %4d 次  %5.1f%%' % (y, n, 100.0 * n / len(wins)))
    print()
    print('=' * 76)
    print(' 关键：**立直**出现在多少手？宝牌/里宝呢？')
    print('=' * 76)
    for key in ('立直', '门清', '自摸', '平和', '断幺', '七对子', '一杯口',
                '三色', '一气', '混一色', '清一色', '对对和', '混全', '纯全',
                '宝牌', '里宝', '一发', '役牌', '混老头', '国士', '九莲'):
        n = sum(1 for w in wins if key in (w['yaku'] or ''))
        if n:
            print('   %-10s %4d 手  %5.1f%%' % (key, n, 100.0 * n / len(wins)))
    # 1 番手占了多少
    low = [w for w in wins if w['han'] <= 2]
    print()
    print(' ★1~2 番的"小牌"占 %.1f%%（%d/%d）★'
          % (100.0 * len(low) / len(wins), len(low), len(wins)))
    only_yakuhai = [w for w in low if '役牌' in (w['yaku'] or '')
                    and not any(k in (w['yaku'] or '')
                                for k in ('立直', '断幺', '平和', '自摸'))]
    print(' 其中纯「役牌」无立直/断幺/平和：%d 手（%.1f%%）'
          % (len(only_yakuhai), 100.0 * len(only_yakuhai) / len(wins)))
    print()
    print(' 最近 12 手明细：')
    for w in wins[-12:]:
        print('   %s  %s %d番%d符  [%s]' % (w['ts'][:19], w['kind'],
                                            w['han'], w['fu'], w['yaku'][:40]))


if __name__ == '__main__':
    main()
