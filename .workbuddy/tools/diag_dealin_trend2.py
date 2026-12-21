# -*- coding: utf-8 -*-
"""跨天放铳率趋势 v2 —— 不依赖 replay 的 my_seat_no

★为什么重写★
  replay 在 10-21~10-25 的 my_seat_no 是 **None** ⇒ 按座位判"我放铳"
  一律 False，得出"早期 0 次放铳"的假结论。
  记忆里也记过这条：早中期日志的座位号不可靠，必须反解。

新口径（不碰座位号）：
  对 replay 里每一次「荣和」，取它的时刻 T 与和牌牌面 X，
  若 auto_debug 在 [T-3s, T+1s] 内存在 `落地确认：X 已生效`
  ⇒ 那一手是我刚打的，即 **我放铳**。
  分母 = auto_debug 里 `落地确认` 的总次数（我方实际打出的每一手）。

  注意：这个口径**只覆盖自动出牌的局**。手动打牌（没开自动出牌）
  不会产生「落地确认」，因此那天若大量手动，分母会被低估。
  所以同时输出"落地确认/对局数"，低于 30 手/局的日子标 ⚠️ 不可比。
"""
import json, sys, glob, re, os
sys.stdout.reconfigure(encoding='utf-8')

RE_RON = re.compile(r'🎉 ')
RE_PAI = re.compile(r'([1-9][mps]|[ESWNPFC])')
RE_LAND = re.compile(r'落地确认：(\S+) 已生效')

CN2SUIT = {'万': 'm', '筒': 'p', '条': 's'}
HONOR = {'东': 'E', '南': 'S', '西': 'W', '北': 'N', '白': 'P', '发': 'F', '中': 'C'}


def cn2mj(s):
    s = str(s).strip()
    if s in HONOR:
        return HONOR[s]
    if len(s) == 2 and s[1] in CN2SUIT:
        return s[0] + CN2SUIT[s[1]]
    return s


DAYS = ['20261021', '20261022', '20261023', '20261024',
        '20261025', '20261026', '20261027']


def parse_debug(path):
    """→ [(sec, ts, body)]"""
    out = []
    if not os.path.exists(path):
        return out
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\[(\d\d):(\d\d):(\d\d)\.\d+\] (.*)', line)
        if m:
            h, mi, s, body = m.groups()
            out.append((int(h) * 3600 + int(mi) * 60 + int(s),
                        '%s:%s:%s' % (h, mi, s), body.rstrip()))
    return out


print('%-9s %5s %5s %7s %9s %9s %7s' % (
    '日期', '对局', '荣和', '落地手数', '匹配到我放铳', '放铳率', '手/局'))
print('-' * 70)

for day in DAYS:
    # --- battle 数 ---
    sessions = {}
    for fp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % day)):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        ss = d.get('session_start') or fp
        evs = d.get('events') or []
        if ss not in sessions or len(evs) > len(sessions[ss][1]):
            sessions[ss] = (d, evs)
    n_game = len(sessions)

    # --- auto_debug ---
    dbg = parse_debug('logs/auto_debug_%s.log' % day)
    lands = [(sec, RE_LAND.search(b).group(1))
             for sec, ts, b in dbg if RE_LAND.search(b)]
    n_hand = len(lands)

    # --- 荣和 → 是否我放的 ---
    rons = []
    for ss, (d, evs) in sessions.items():
        for e in evs:
            msg = str((e.get('details') or {}).get('message') or '')
            if not msg.startswith('🎉') or '荣和' not in msg:
                continue
            ts = e.get('timestamp') or ''
            if len(ts) < 19:
                continue
            T = (int(ts[11:13]) * 3600 + int(ts[14:16]) * 60 + int(ts[17:19]))
            # 从消息里抽和牌牌面（'和牌 6z' 形式）
            mm = re.search(r'和牌\s+([1-9][mps]|[ESWNPFC])', msg)
            pai = mm.group(1) if mm else None
            rons.append((T, pai, msg))

    # 去重（同局多次导出已被 sessions 去重，这里按 T+pai 再保险）
    seen, uniq = set(), []
    for T, pai, msg in rons:
        k = (T, pai)
        if k in seen:
            continue
        seen.add(k)
        uniq.append((T, pai, msg))

    hit = 0
    for T, pai, msg in uniq:
        for sec, tile in lands:
            if abs(T - sec) <= 3 and pai and cn2mj(tile) == pai:
                hit += 1
                break

    rate = 100.0 * hit / n_hand if n_hand else 0.0
    per = n_hand / n_game if n_game else 0
    flag = '' if per >= 30 else ' ⚠️手动多/不可比'
    print('%-9s %5d %5d %7d %9d %8.2f%% %6.0f%s'
          % (day, n_game, len(uniq), n_hand, hit, rate, per, flag))

print()
print('口径：放铳率 = 匹配到我放铳 / 我方落地出牌手数')
print('     「匹配」= 荣和时刻 ±3s 内存在同名牌的落地确认')
print('     ⚠️ 手/局 < 30 的日子说明大量手打（无落地确认）⇒ 分母偏小，')
print('        放铳率会虚高，不可与其他日直接比较。')
