# -*- coding: utf-8 -*-
"""为什么"感觉"变频繁 —— 只用可靠数据

本地日志的番数/点数大量是"役种信息缺失 ⇒ 0番0点"，不足以算痛感。
改用三个**日志里必然完整**的指标：

  M1 我方和牌率 = 我和了 / 全部和了（和牌能力）
  M2 我方放铳 / 我方和牌（攻守比 —— 最能代表"划算不划算"）
  M3 每局放铳次数（局内集中度 —— 直接对应"感觉"）
  M4 最终顺位（结果层）
"""
import json, sys, glob, re, os
sys.stdout.reconfigure(encoding='utf-8')

DAYS = ['20261021', '20261022', '20261023', '20261024',
        '20261025', '20261026', '20261027']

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


def parse_debug(path):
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


def sessions_of(day):
    ses = {}
    for fp in sorted(glob.glob('logs/replay_%s_*_game_end.json' % day)):
        try:
            d = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        ss = d.get('session_start') or fp
        evs = d.get('events') or []
        if ss not in ses or len(evs) > len(ses[ss][1]):
            ses[ss] = (d, evs)
    return ses


def dealin_points(day):
    """返回 [(T, pai)] 我方放铳点"""
    ses = sessions_of(day)
    dbg = parse_debug('logs/auto_debug_%s.log' % day)
    lands = [(sec, RE_LAND.search(b).group(1))
             for sec, ts, b in dbg if RE_LAND.search(b)]
    seen, out = set(), []
    for ss, (d, evs) in ses.items():
        for e in evs:
            msg = str((e.get('details') or {}).get('message') or '')
            if not msg.startswith('🎉') or '荣和' not in msg:
                continue
            ts = e.get('timestamp') or ''
            if len(ts) < 19:
                continue
            T = int(ts[11:13]) * 3600 + int(ts[14:16]) * 60 + int(ts[17:19])
            mm = re.search(r'和牌\s+([1-9][mps]|[ESWNPFC])', msg)
            pai = mm.group(1) if mm else None
            k = (T, pai)
            if k in seen:
                continue
            seen.add(k)
            for sec, tile in lands:
                if abs(T - sec) <= 3 and pai and cn2mj(tile) == pai:
                    out.append((ss, T, pai))
                    break
    return out, lands


print('=' * 104)
print('核心指标对比（全部来自日志必有字段）')
print('=' * 104)
print('%-9s %4s %6s %6s %7s %8s %8s %9s %9s'
      % ('日期', '对局', '我和了', '对手和', '我和牌率', '我放铳', '出牌手数',
         '放铳/和牌', '每局放铳'))
print('-' * 104)

for day in DAYS:
    ses = sessions_of(day)
    my = op = 0
    for ss, (d, evs) in ses.items():
        for e in evs:
            msg = str((e.get('details') or {}).get('message') or '')
            if not msg.startswith('🎉'):
                continue
            if '我荣和' in msg or '我自摸' in msg:
                my += 1
            elif '荣和' in msg or '自摸' in msg:
                op += 1
    dp, lands = dealin_points(day)
    nh = len(lands)
    rate = 100.0 * my / (my + op) if (my + op) else 0
    ratio = len(dp) / my if my else 0
    per = len(dp) / len(ses) if ses else 0
    print('%-9s %4d %6d %6d %7.1f%% %8d %8d %9.2f %9.2f'
          % (day, len(ses), my, op, rate, len(dp), nh, ratio, per))

print()
print('读法：')
print('  我和牌率 ↓ = 打不出去（越打越弱）')
print('  放铳/和牌 ↑ = 每和一次要陪几个炮（攻守失衡）')
print('  每局放铳 ↑ = 每局都在挨炮（"感觉"的直接来源）')
