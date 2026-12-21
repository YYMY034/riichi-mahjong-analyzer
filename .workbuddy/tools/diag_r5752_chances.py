# -*- coding: utf-8 -*-
"""「机会没把握住」体检：把和牌机会与实际和牌逐条对账（只读）

为什么要有这个工具
──────────────────
用户 2026-10-28 原话：「最近都没怎么赢，这已经不是运气问题了，就是机会
没把握住」。上一轮（r57.38）用 14/14 = 100% 断言「漏和 0」，但那是另一段
时间、另一个口径。这个脚本把「服务器给了什么权限」和「我们做了什么」逐条
对齐，任何一次「给了荣和却没和」都会被点名。

口径（每个字段都写清来源，避免拿不同口径互相对账）
────────────────────────────────────────────────
· 和牌机会  = `📡 [雀魂] 服务器允许的操作:` 里出现 `荣和` / `自摸` 的行
              （服务器**只在合法时**给权限 ⇒ 给了就是真机会）
· 实际和牌  = `🎉 我荣和` / `🎉 我自摸`
· 漏和      = 机会出现后，抽查其后 LOOKAHEAD 行里没有「和了/荣和注入」痕迹
              的那次机会（逐条打印现场，人工可复核）
· 立直机会  = 同上，`立直`
· 立直成功  = `📌 [雀魂] 我已立直`
· 听牌次数  = `🎧 听牌`（`🎲 听牌` 是旧版前缀）
· 名次      = `🏁 [雀魂] 游戏结束 —— 终局点数 … （我 … 点，第 N 名）`

★注意★ 工作日志里也会混入离线工装进程的输出（同一份 `_update_work_log`
路径）。用 `.workbuddy/tools/audit_log_pids.py` 只能查 auto_debug；工作日志
按时间片判断：一个文件 = 一次程序运行，正常只有 `[START]`/关闭各一次。

用法
────
  python diag_r5752_chances.py                 # 默认最近 12 份工作日志
  python diag_r5752_chances.py -n 30
  python diag_r5752_chances.py --files logs/工作日志_20261028_223019.txt
  python diag_r5752_chances.py --detail        # 打印每次漏和的现场
"""
import os
import re
import sys
import glob
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG_DIR = os.path.join(ROOT, 'logs')

LOOKAHEAD = 8          # 机会之后看几行判断有没有和

RE_TS = re.compile(r'^\[(\d{2}:\d{2}:\d{2})\]')
RE_ALLOW = re.compile(r'服务器允许的操作[:：]\s*(.+)$')
RE_GAME_END = re.compile(r'游戏结束.*?（我\s*(\d+)\s*点，第\s*(\d+)\s*名）')
RE_NEWROUND = re.compile(r'新局开始')

# 「我们真的和了」的痕迹（工作日志 / auto_debug 两套措辞都认）
HORA_OK = re.compile(r'(🎉\s*我(荣和|自摸))|(自动荣和已注入)|(自动自摸已注入)'
                     r'|(🤖.*(荣和|自摸).*注入)')
# 「明确放弃」的痕迹
HORA_SKIP = re.compile(r'(未排程|不代点|跳过|弃和|❌\s*不推荐)')


def lines_of(p):
    try:
        with open(p, 'r', encoding='utf-8', errors='replace') as f:
            return f.read().split('\n')
    except Exception:
        return []


def scan(path, detail=False):
    lines = lines_of(path)
    st = {
        'file': os.path.basename(path),
        'rounds': 0, 'hora_me': 0, 'ron_me': 0, 'tsumo_me': 0,
        'opp_ron': 0, 'opp_tsumo': 0,
        'ron_chance': 0, 'tsumo_chance': 0, 'riichi_chance': 0,
        'riichi_ok': 0, 'tenpai': 0, 'missed': [],
        'ranks': [], 'scores': [],
    }
    for i, l in enumerate(lines):
        if RE_NEWROUND.search(l):
            st['rounds'] += 1
        m = RE_GAME_END.search(l)
        if m:
            st['scores'].append(int(m.group(1)))
            st['ranks'].append(int(m.group(2)))
        if '🎉 我荣和' in l:
            st['hora_me'] += 1; st['ron_me'] += 1
        elif '🎉 我自摸' in l:
            st['hora_me'] += 1; st['tsumo_me'] += 1
        elif re.search(r'🎉 玩家\d荣和', l):
            st['opp_ron'] += 1
        elif re.search(r'🎉 玩家\d自摸', l):
            st['opp_tsumo'] += 1
        if '我已立直' in l:
            st['riichi_ok'] += 1
        if '🎧 听牌' in l or '🎲 听牌' in l:
            st['tenpai'] += 1

        ma = RE_ALLOW.search(l)
        if not ma:
            continue
        ops = ma.group(1)
        win = ('荣和' in ops) or ('自摸' in ops)
        if '荣和' in ops:
            st['ron_chance'] += 1
        if '自摸' in ops:
            st['tsumo_chance'] += 1
        if '立直' in ops:
            st['riichi_chance'] += 1
        if not win:
            continue

        # 给了一次真和牌机会 ⇒ 往后 LOOKAHEAD 行里找我们到底和没和
        tail = lines[i + 1: i + 1 + LOOKAHEAD]
        got = any(HORA_OK.search(t) for t in tail)
        skip = any(HORA_SKIP.search(t) for t in tail)
        if not got:
            ts = (RE_TS.match(l).group(1) if RE_TS.match(l) else '?')
            st['missed'].append({
                'ts': ts, 'ops': ops.strip(),
                'skip': bool(skip),
                'tail': [t[11:110] for t in tail[:5]],
            })

    if detail:
        for m in st['missed']:
            print('    ✗ %s 机会[%s] %s' % (m['ts'], m['ops'],
                                          '（有明确放弃痕迹）' if m['skip'] else ''))
            for t in m['tail']:
                print('        | ' + t)
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-n', type=int, default=12, help='取最近 N 份工作日志')
    ap.add_argument('--files', nargs='*')
    ap.add_argument('--detail', action='store_true')
    a = ap.parse_args()

    files = a.files or sorted(
        glob.glob(os.path.join(LOG_DIR, '工作日志_*.txt')))[-a.n:]
    tot = dict(rounds=0, hora_me=0, ron_me=0, tsumo_me=0, opp_ron=0,
               opp_tsumo=0, ron_chance=0, tsumo_chance=0, riichi_chance=0,
               riichi_ok=0, tenpai=0)
    missed_all = []

    print('%-28s %4s %4s %4s %4s %4s %4s %4s' %
          ('文件', '小局', '我和', '荣和机', '漏和', '立机', '已立', '听牌'))
    print('-' * 72)
    for p in files:
        st = scan(p, detail=a.detail)
        for k in tot:
            tot[k] += st[k]
        missed_all += [(p, m) for m in st['missed']]
        print('%-28s %4d %4d %6d %4d %4d %4d %4d' %
              (st['file'][-24:], st['rounds'], st['hora_me'],
               st['ron_chance'], len(st['missed']),
               st['riichi_chance'], st['riichi_ok'], st['tenpai']))

    print('-' * 72)
    print('%-28s %4d %4d %6d %4d %4d %4d %4d' %
          ('合计', tot['rounds'], tot['hora_me'], tot['ron_chance'],
           len(missed_all), tot['riichi_chance'], tot['riichi_ok'],
           tot['tenpai']))
    print()
    print('== 对账 ==')
    n = max(1, tot['rounds'])
    print('  小局 %d，我方和了 %d（荣和 %d / 自摸 %d）⇒ 和了率 %.1f%%'
          % (tot['rounds'], tot['hora_me'], tot['ron_me'], tot['tsumo_me'],
             100.0 * tot['hora_me'] / n))
    print('  别家和了 %d（荣和 %d / 自摸 %d）'
          % (tot['opp_ron'] + tot['opp_tsumo'], tot['opp_ron'],
             tot['opp_tsumo']))
    print('  荣和机会 %d，其中没和 %d ⇒ 漏和率 %.1f%%'
          % (tot['ron_chance'], len(missed_all),
             100.0 * len(missed_all) / max(1, tot['ron_chance'])))
    print('  自摸机会 %d（自摸和了 %d）' % (tot['tsumo_chance'], tot['tsumo_me']))
    print('  立直机会 %d，实际立直 %d ⇒ 立直率 %.1f%%'
          % (tot['riichi_chance'], tot['riichi_ok'],
             100.0 * tot['riichi_ok'] / max(1, tot['riichi_chance'])))
    print('  听牌次数 %d / 小局 %d ⇒ 每小局听牌 %.2f 次'
          % (tot['tenpai'], tot['rounds'], tot['tenpai'] / n))
    if missed_all:
        print()
        print('== 漏和清单（%d 条）==' % len(missed_all))
        for p, m in missed_all:
            print('  %s  %s  机会[%s]%s' %
                  (os.path.basename(p)[-20:], m['ts'], m['ops'],
                   '  有放弃痕迹' if m['skip'] else '  ★无任何放弃理由★'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
