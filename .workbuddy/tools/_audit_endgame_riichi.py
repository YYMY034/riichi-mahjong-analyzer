# -*- coding: utf-8 -*-
"""【r58.16 诊断】终盘立直到底值不值？——用 replay 数「立直后和了率」。

## 要回答的问题（用户 2026-11-02 21:45："你拿过去的对局经验来判断吧"）

20:50:04 那手已听牌（服务器给了 `打牌、立直`），但立直判断落在 ⑧ 终盘档
（`tiles_left <= 18` 无条件判 ⚠️谨慎），自动链不出手。

用户第一反应是"可以不立直，但也不能出危险张吧" —— 也就是说，
**不立直本身可以接受**，关键是不能放铳。那么问题变成：

    「终盘立直」和「终盘不立直」哪个更值？

## 口径（铁律 #23：和率不需要座位）

  · 只数 `🎉 我荣和` / `🎉 我自摸`（不需要 my_seat，最稳口径）。
  · 立直事件 = `📡 [雀魂] 服务器允许的操作: ...立直` 之后我方真的宣告
    （`reach=True` 出现在注入出牌或操作请求里）。
  · 时间分档用 `剩余牌: N`（replay 里每巡都有），N<=18 算终盘。
  · 立直后到本局结束 ≤ 60 秒内出现的"我和"算这次立直换来的和牌。

## 输出

  终盘立直 N 次 ⇒ 和 X 次、放铳 Y 次
  终盘未立直（听牌但没立）M 次 ⇒ 和 …
  中盘立直 / 中盘未立直 作对照

**只做描述性统计**；样本 <30 不当作定案（MEMORY.md 测量学）。
"""

import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

RE_LEFTP = re.compile(r'剩余牌: (\d+)')
RE_TSUMO = re.compile(r'🎉 我荣和|🎉 我自摸')
RE_RON = re.compile(r'🎉 玩家(\d)荣和')
RE_RIICHI_PERM = re.compile(r'服务器允许的操作:.*立直')
RE_REACH_ON = re.compile(r'reach=True')
RE_MYDISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_DIAG = re.compile(r'摸牌诊断:.*my_seat=(\d)')

WIN_SEC = 60.0


def hms2s(s):
    h, m, sec = s.split(':')
    return int(h) * 3600 + int(m) * 60 + float(sec)


def sec_of(e):
    try:
        return hms2s((e.get('timestamp') or '')[11:19])
    except Exception:
        return None


def msg_of(e):
    d = e.get('details') or {}
    return str(d.get('message') or '') if isinstance(d, dict) else ''


def analyze(f):
    try:
        d = json.load(open(f, encoding='utf-8'))
    except Exception:
        return []
    evs = d.get('events') or []
    seat = None
    for e in evs:
        m = RE_DIAG.search(msg_of(e))
        if m:
            seat = int(m.group(1))
            break
    # 每局的「最近一次剩余牌」
    cur_left = None
    rows = []          # 每次立直判定点
    for i, e in enumerate(evs):
        msg = msg_of(e)
        ml = RE_LEFTP.search(msg)
        if ml:
            cur_left = int(ml.group(1))
        if not RE_RIICHI_PERM.search(msg):
            continue
        t0 = sec_of(e)
        if t0 is None:
            continue
        # 判定这一巡我方是否真的宣告立直（10 秒内出现 reach=True）
        declared = False
        for j in range(i + 1, min(i + 60, len(evs))):
            mj = msg_of(evs[j])
            tj = sec_of(evs[j])
            if tj is None or tj - t0 > 12:
                break
            if RE_REACH_ON.search(mj) or '立直已生效' in mj:
                declared = True
                break
        # 60 秒内结局
        win = lose = False
        for j in range(i + 1, len(evs)):
            tj = sec_of(evs[j])
            if tj is None:
                continue
            if tj - t0 > WIN_SEC:
                break
            mj = msg_of(evs[j])
            if RE_TSUMO.search(mj):
                win = True
                break
            mr = RE_RON.search(mj)
            if mr and seat is not None and int(mr.group(1)) != seat:
                lose = True
                break
        rows.append({'left': cur_left, 'declared': declared,
                     'win': win, 'lose': lose, 'file': os.path.basename(f)})
    return rows


def main():
    files = sorted(glob.glob(os.path.join(LOGS, 'replay_*_game_end.json')))
    if not files:
        print('没找到 replay')
        return 1
    rows = []
    for f in files:
        rows.extend(analyze(f))
    print('=' * 84)
    print(' 终盘立直 vs 不立直 —— replay 全样本（%d 个 replay，%d 次立直判定点）'
          % (len(files), len(rows)))
    print('=' * 84)

    def rep(tag, rs):
        n = len(rs)
        if not n:
            print('\n【%s】无样本' % tag)
            return
        w = sum(1 for r in rs if r['win'])
        l = sum(1 for r in rs if r['lose'])
        print('\n【%s】%d 次' % (tag, n))
        print('   我和 %d (%.1f%%) ／ 放铳 %d (%.1f%%) ／ 其它 %d'
              % (w, 100.0 * w / n, l, 100.0 * l / n, n - w - l))
        if n < 30:
            print('   ⚠️ 样本 <30，按 MEMORY.md 不当定案')

    end = [r for r in rows if r['left'] is not None and r['left'] <= 18]
    mid = [r for r in rows if r['left'] is not None and r['left'] > 18]
    rep('终盘(牌山<=18) 立直', [r for r in end if r['declared']])
    rep('终盘(牌山<=18) 未立直', [r for r in end if not r['declared']])
    rep('中盘(牌山>18) 立直', [r for r in mid if r['declared']])
    rep('中盘(牌山>18) 未立直', [r for r in mid if not r['declared']])

    print('\n' + '-' * 84)
    print(' 终盘未立直的逐条（看看"不立直"之后到底发生了什么）')
    print('-' * 84)
    for r in [x for x in end if not x['declared']][:40]:
        print('  %-42s 牌山%3d ⇒ 我和=%-5s 放铳=%s'
              % (r['file'], r['left'], r['win'], r['lose']))
    print('\n注：只做描述性统计。立直判定点 = 服务器给出立直权限的那一刻。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
