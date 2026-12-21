# -*- coding: utf-8 -*-
"""_diag_ryukyoku_gap.py —— 流局率 8.87% vs 真实 ~15%：先量，别猜。

用户/记忆里的待办 ④：「流局率 8.87%（真实约 15%）⇒ 牌山几乎从没走完。
只确认显著，没定因（抢速 or ActionNoTile/九种九牌没进桶）」。

本脚本只回答一个问题：**这些局到底是"没被记下来"还是"真的没有流局"**。
四步：
  A. 每局（kyoku）按原始事件流，数 ActionNewRound / ActionHule / ActionNoTile / ActionLiuJu
  B. 找出「下一局 new_round 之前没有任何终止事件」的局 = 未终止局（unterminated）
  C. 数 ActionNoTile 之外的流局通道（九种九牌 / 四风连打 / 三家和 / 途中流局）
  D. 按天输出，看 10/29 的 0.65% 是"测量断链"还是"真的没流局"

用法：
  python _diag_ryukyoku_gap.py            # 汇总
  python _diag_ryukyoku_gap.py --detail   # 逐局未终止明细
"""
from __future__ import annotations

import glob
import os
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding='utf-8')

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOGS_DIR = os.path.join(ROOT, 'logs')

TERMS = {
    'hule': 'ActionHule -> hule',
    'notile': 'ActionNoTile -> notile',
    'liuju': 'ActionLiuJu -> liuju',
}
START = 'ActionNewRound -> new_round'

# 流局的其它入口（雀魂/日麻共 5 种途中流局 + 荒牌）
OTHER_DRAW = {
    '九种九牌': '九种九牌',
    '四风连打': '四风连打',
    '四家立直': '四家立直',
    '三家和了': '三家和了',
    '流局满贯': '流局满贯',
}

# 和了事件（用于交叉验证：有 hule 事件但无「荣和/自摸」文本）
RE_HORA = re.compile(r'🎉\s*(我|玩家(\d))\s*(荣和|自摸)')
# 终局（一场结束）
GAME_END = 'NotifyGameEndResult -> game_end'
MATCH_START = 'NotifyMatchGameStart -> match_start'


def day_of(path):
    m = re.search(r'replay_(\d{8})_', os.path.basename(path))
    return m.group(1) if m else '?'


def scan_file(path):
    """返回该文件里每一局（按 new_round 切）的终止情况。"""
    with open(path, encoding='utf-8') as f:
        import json
        d = json.load(f)
    out = []
    cur = None
    n_matches = 0
    for e in d.get('events', []):
        msg = ''
        if e.get('type') == 'system_log':
            msg = (e.get('details') or {}).get('message') or ''
        elif e.get('type') != 'system_log':
            # 非 system_log 事件也可能带 action 名
            msg = str(e.get('details') or '')
        if MATCH_START in msg:
            n_matches += 1
            if cur is not None:
                out.append(cur)
                cur = None
            continue
        if START in msg:
            if cur is not None:
                out.append(cur)          # 上一局没等到终止事件
            cur = {'match': n_matches, 'term': None, 'hora_txt': False,
                   'hora_n': 0, 'other': []}
            continue
        if cur is None:
            continue
        for name, key in TERMS.items():
            if key in msg:
                if cur['term'] is None:
                    cur['term'] = name
                cur['hora_n'] += (name == 'hule')
        if RE_HORA.search(msg):
            cur['hora_txt'] = True
        for name, kw in OTHER_DRAW.items():
            if kw in msg:
                cur['other'].append(name)
    if cur is not None:
        out.append(cur)
    return {'kyokus': out, 'matches': n_matches, 'file': os.path.basename(path)}


def main():
    detail = '--detail' in sys.argv
    files = sorted(glob.glob(os.path.join(LOGS_DIR, 'replay_*_game_end.json')))
    per_day = defaultdict(lambda: {'n': 0, 'term': Counter(), 'other': Counter(),
                                   'hora_txt_no_ev': 0, 'ev_no_hora_txt': 0,
                                   'matches': 0, 'files': 0, 'unterm': []})
    for p in files:
        day = day_of(p)
        r = scan_file(p)
        a = per_day[day]
        a['files'] += 1
        a['matches'] += r['matches']
        for k in r['kyokus']:
            a['n'] += 1
            a['term'][k['term'] or 'UNTERM'] += 1
            if k['term'] == 'hule' and not k['hora_txt']:
                a['ev_no_hora_txt'] += 1
            if k['hora_txt'] and k['term'] != 'hule':
                a['hora_txt_no_ev'] += 1
            for o in k['other']:
                a['other'][o] += 1
            if k['term'] is None:
                a['unterm'].append((r['file'], k['match'], k['other']))

    print('=' * 96)
    print('A. 逐日终止事件构成（分母 = 每局 new_round 切出的局数）')
    print('=' * 96)
    hdr = f'{"日期":>10s} {"文件":>4s} {"场":>4s} {"局":>5s} {"和了":>5s} {"荒牌":>5s} {"途中":>5s} {"未终止":>6s} {"流局率":>7s} {"未终止率":>8s}'
    print(hdr)
    tot = Counter()
    for day in sorted(per_day):
        a = per_day[day]
        n = a['n']
        if n == 0:
            continue
        un = a['term']['UNTERM']
        ry = a['term']['notile'] + a['term']['liuju']
        tot['n'] += n
        tot['notile'] += a['term']['notile']
        tot['liuju'] += a['term']['liuju']
        tot['hule'] += a['term']['hule']
        tot['un'] += un
        print(f'{day:>10s} {a["files"]:>4d} {a["matches"]:>4d} {n:>5d} '
              f'{a["term"]["hule"]:>5d} {a["term"]["notile"]:>5d} {a["term"]["liuju"]:>5d} '
              f'{un:>6d} {100.0*ry/n:>6.1f}% {100.0*un/n:>7.1f}%')
    n = tot['n']
    ry = tot['notile'] + tot['liuju']
    print('-' * 96)
    print(f'{"合计":>10s} {"":>4s} {"":>4s} {n:>5d} {tot["hule"]:>5d} {tot["notile"]:>5d} '
          f'{tot["liuju"]:>5d} {tot["un"]:>6d} {100.0*ry/n:>6.1f}% {100.0*tot["un"]/n:>7.1f}%')

    print()
    print('=' * 96)
    print('B. 其它流局通道计数（九种九牌 / 四风连打 / 四家立直 / 三家和了 / 流局满贯）')
    print('=' * 96)
    allother = Counter()
    for a in per_day.values():
        allother.update(a['other'])
    if not allother:
        print('  全部为 0 —— 日志里从未出现这些词。')
    else:
        for k, v in allother.most_common():
            print(f'  {k:>10s}  {v}')

    print()
    print('=' * 96)
    print('C. 交叉验证：事件 vs 文本')
    print('=' * 96)
    e_no_t = sum(a['ev_no_hora_txt'] for a in per_day.values())
    t_no_e = sum(a['hora_txt_no_ev'] for a in per_day.values())
    print(f'  有 ActionHule 事件、但没有「🎉 xx 荣和/自摸」文本 : {e_no_t}')
    print(f'  有「🎉 xx 荣和/自摸」文本、但没有 ActionHule 事件 : {t_no_e}')
    for day in sorted(per_day):
        a = per_day[day]
        if a['ev_no_hora_txt'] or a['hora_txt_no_ev']:
            print(f'    {day}: 事件无文本 {a["ev_no_hora_txt"]} / 文本无事件 {a["hora_txt_no_ev"]}')

    if detail:
        print()
        print('=' * 96)
        print('D. 未终止局明细（前 40 条）')
        print('=' * 96)
        cnt = 0
        for day in sorted(per_day):
            for f, m, o in per_day[day]['unterm']:
                print(f'  {day}  {f}  第{m}场  other={o}')
                cnt += 1
                if cnt >= 40:
                    break
            if cnt >= 40:
                break


if __name__ == '__main__':
    main()
