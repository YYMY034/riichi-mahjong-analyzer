# -*- coding: utf-8 -*-
"""【r58.15 审计】终盘「保听牌打危险牌」到底放没放铳 —— 用 replay 对账。

## 为什么必须用 replay（MEMORY.md 铁律 #25）

`auto_debug_*.log` 里**没有结局记录**（`🎉` 全部只出现在
`logs/replay_*_game_end.json` 的 `events` 里）。只数 auto_debug 会得到
"放铳 0 次"的荒谬结论 —— 我第一次跑就撞到了这个坑。
⇒ 裁决取自 auto_debug，结局取自同一天的 replay，按 `HH:MM:SS` 对齐。

## 现场（2026-11-02 20:50:04，已核实为真放铳）

    auto_debug:  保向听组全是危险牌(4条)…维持向听优先 ⇒ 否决门槛 10
                 候选危险度全表：4万:10 3条:10 5万:10 6万:9(Δ+1) 4条:8(Δ0) …
                 否决级危险档(4万/3条/5万)…⇒ 改打 6万(档9)
                 注入出牌 6万（摸切）
    replay:      20:50:04 摸牌 6万  手牌 14张 45668m 56799p 0344s
                 服务器允许：打牌、立直
                 智能分析推荐：6万｜打出后退向听 —— 但本手所有切法都会退
                 20:50:05 自动出牌：6万（摸切）已注入
                 20:50:08 🎉 玩家3荣和 3番40符（5200点）   ← ★放铳★

## 口径

  · 裁决 = auto_debug 的 `保向听组全是危险牌(...)` 行。
  · 我方出牌 = 裁决后 15 秒内、同一 session 的第一条
    `🤖 自动出牌：X ... 已注入`。
  · 放铳 = 该出牌之后 8 秒内出现 `🎉 玩家N荣和`（N != my_seat）。
  · 我方和 = 同窗口内 `🎉 我荣和` / `🎉 我自摸`。
  · **只做描述性统计**；样本 <30 的比率按 MEMORY.md 不当定案。

用法：python _audit_endgame_keep.py
"""

import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

RE_VERDICT = re.compile(r'保向听组全是危险牌\(([^)]*)\)')
RE_WALL = re.compile(r'牌山还剩 (\d+) 张')
RE_THR = re.compile(r'否决门槛 (\d+|n/a)')
RE_DKEEP = re.compile(r'保向听危险度 (\d+)')
RE_DDROP = re.compile(r'退向听最安全 (\d+)')
RE_TIME = re.compile(r'^\[(\d\d:\d\d:\d\d)\.')
RE_INJECT = re.compile(r'自动出牌：(\S+?)[（(]')
RE_RON = re.compile(r'🎉 玩家(\d)荣和')
RE_MINE = re.compile(r'🎉 我(?:荣和|自摸)')
RE_DEAL = re.compile(r'剩余牌: (\d+)')

WIN_SEC = 8.0     # 出牌后多少秒内的荣和算"这一张导致的"
PICK_SEC = 15.0   # 裁决后多少秒内找我方出牌


def hms2s(s):
    h, m, sec = s.split(':')
    return int(h) * 3600 + int(m) * 60 + float(sec)


def load_replay(day):
    """返回该日所有 replay 的 events（按 session 分开），已拍平成 (秒, 文本)。"""
    pat = os.path.join(LOGS, 'replay_%s_*_game_end.json' % day)
    out = []
    for f in sorted(glob.glob(pat)):
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        evs = []
        for e in (d.get('events') or []):
            try:
                ts = e.get('timestamp') or ''
                t = hms2s(ts[11:19])
            except Exception:
                continue
            msg = ''
            det = e.get('details') or {}
            if isinstance(det, dict):
                msg = str(det.get('message') or '')
            evs.append((t, msg))
        seat = None
        for t, m in evs:
            mm = re.search(r'摸牌诊断:.*my_seat=(\d)', m)
            if mm:
                seat = int(mm.group(1))
                break
        out.append({'file': os.path.basename(f), 'events': evs, 'seat': seat})
    return out


def find_outcome(sessions, t_play):
    """在我方出牌后 WIN_SEC 内找结局。返回 (结局, 说明)。"""
    best = None
    for s in sessions:
        seat = s['seat']
        for t, m in s['events']:
            if t < t_play or t > t_play + WIN_SEC:
                continue
            mr = RE_RON.search(m)
            if mr:
                n = int(mr.group(1))
                kind = '放铳' if (seat is None or n != seat) else '我和'
                if best is None:
                    best = (t, kind, m[:90])
                continue
            if RE_MINE.search(m):
                if best is None:
                    best = (t, '我和', m[:90])
    if best:
        return best[1], best[2]
    return '流局/他家自摸', ''


def find_play(sessions, t0):
    """裁决后 PICK_SEC 内我方第一条注入出牌。"""
    for s in sessions:
        for t, m in s['events']:
            if t < t0 or t > t0 + PICK_SEC:
                continue
            mi = RE_INJECT.search(m)
            if mi:
                return t, mi.group(1)
    return None, None


def parse_auto(day):
    path = os.path.join(LOGS, 'auto_debug_%s.log' % day)
    if not os.path.exists(path):
        return []
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
    out = []
    for i, ln in enumerate(lines):
        if '保向听组全是危险牌' not in ln:
            continue
        mt = RE_TIME.match(ln)
        mv = RE_VERDICT.search(ln)
        if not mt or not mv:
            continue
        verdict = '维持听牌'
        for j in range(i, min(i + 4, len(lines))):
            if '否决向听优先' in lines[j]:
                verdict = '否决保听'
                break
            if '维持向听优先' in lines[j]:
                verdict = '维持听牌'
                break
        # 本巡实际打出的牌（向后找"注入出牌"）
        played = None
        for j in range(i + 1, min(i + 30, len(lines))):
            m2 = re.search(r'注入出牌 (\S+?) ', lines[j])
            if m2:
                played = m2.group(1)
                break
        mw = RE_WALL.search(ln)
        out.append({
            't': mt.group(1),
            'wall': int(mw.group(1)) if mw else -1,
            'keep': mv.group(1),
            'd_keep': (RE_DKEEP.search(ln) or [None, '?'])[1]
            if RE_DKEEP.search(ln) else '?',
            'd_drop': (RE_DDROP.search(ln) or [None, '?'])[1]
            if RE_DDROP.search(ln) else '?',
            'thr': (RE_THR.search(ln) or [None, '?'])[1]
            if RE_THR.search(ln) else '?',
            'verdict': verdict,
            'log_play': played,
        })
    return out


def bucket(w):
    if w <= 0:
        return '未知'
    if w <= 13:
        return '终盘(<=13)'
    if w <= 25:
        return '中盘(14~25)'
    return '序盘(>25)'


def main():
    days = sorted({os.path.basename(f)[11:19]
                   for f in glob.glob(os.path.join(LOGS, 'auto_debug_*.log'))
                   if re.search(r'auto_debug_2026(103\d|11\d\d)\.log$', f)})
    rows = []
    for day in days:
        verdicts = parse_auto(day)
        if not verdicts:
            continue
        sessions = load_replay(day)
        for v in verdicts:
            t0 = hms2s(v['t'])
            tp, tile = find_play(sessions, t0)
            kind, note = ('无出牌记录', '')
            if tp is not None:
                kind, note = find_outcome(sessions, tp)
            v['played'] = tile
            v['outcome'] = kind
            v['day'] = day
            rows.append(v)

    print('=' * 92)
    print(' 终盘「保听牌 vs 退向听」真实结局（%d 天，auto_debug 取裁决 + replay 取结局）'
          % len(days))
    print('=' * 92)
    for b in ('终盘(<=13)', '中盘(14~25)', '序盘(>25)', '未知'):
        rs = [r for r in rows if bucket(r['wall']) == b]
        if not rs:
            continue
        n = len(rs)
        ron = sum(1 for r in rs if r['outcome'] == '放铳')
        win = sum(1 for r in rs if r['outcome'] == '我和')
        noev = sum(1 for r in rs if r['outcome'] == '无出牌记录')
        print('\n【%s】%d 次' % (b, n))
        print('   放铳 %d (%.1f%%) ／ 我和 %d (%.1f%%) ／ 无记录 %d ／ 其它 %d'
              % (ron, 100.0 * ron / n, win, 100.0 * win / n, noev,
                 n - ron - win - noev))
        for tag in ('维持听牌', '否决保听'):
            sub = [r for r in rs if r['verdict'] == tag]
            if not sub:
                continue
            s_ron = sum(1 for r in sub if r['outcome'] == '放铳')
            s_win = sum(1 for r in sub if r['outcome'] == '我和')
            print('     · %s %d 次 ⇒ 放铳 %d (%.1f%%) ／ 我和 %d (%.1f%%)'
                  % (tag, len(sub), s_ron, 100.0 * s_ron / len(sub),
                     s_win, 100.0 * s_win / len(sub)))

    print('\n' + '-' * 92)
    print(' 终盘(<=13) 逐条（放铳的排前面）')
    print('-' * 92)
    sub = [r for r in rows if bucket(r['wall']) == '终盘(<=13)']
    sub.sort(key=lambda r: (r['outcome'] != '放铳', r['day'], r['t']))
    for r in sub:
        mark = '★' if r['outcome'] == '放铳' else ' '
        print('%s %s %s 牌山%3d 保听[%-12s] 危%s/退%s 门槛%-3s %s 打出%-4s ⇒ %s'
              % (mark, r['day'], r['t'], r['wall'], r['keep'][:12],
                 r['d_keep'], r['d_drop'], r['thr'], r['verdict'],
                 r['played'] or '?', r['outcome']))

    print('\n' + '=' * 92)
    print(' 说明：裁决取自 auto_debug，结局取自同日 replay「我方出牌后 %.0f 秒内」'
          % WIN_SEC)
    print('       的 🎉 事件。判"放铳"= 玩家N荣和且 N≠my_seat。')
    print('       样本 <30 的比率按 MEMORY.md 不当定案，只看结构。')
    print('=' * 92)
    return 0


if __name__ == '__main__':
    sys.exit(main())
