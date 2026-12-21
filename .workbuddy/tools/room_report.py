# -*- coding: utf-8 -*-
"""分房间战绩报告（room-stratified daily report）r58.34

为什么必须有这个：2026-11-04 的教训 —— 全天混合统计 2.25「四天最佳」，
按房间拆开后银间其实 2.82/45% 四位。铜间的胜利把银间的问题藏住了。
自动匹配的 NotifyMatchGameStart 里有 match_mode_id（拦截器 r55 就在解析），
每场对局的房间归属可以从日志精确还原，不用猜。

归属规则（时间区间法，抗"首场 match_start 漏记"）：
  场 j 的房间 = (上一场结束时刻, 本场结束时刻] 内最后一次
  「🎯 匹配成功: match_mode_id=N」的 N；没有 → ?。
mode_id → 房间名映射默认 {5:银间, 2:铜间}（2026-11-04 用户确认），
存 .workbuddy/room_map.json 可改；打印永远带 mode_id，错映射看得见。

局级指标：调 result_metrics.py --csv（座位解析/切局的成熟口径），
再按 (source, match_idx) → 会话内第 j 场 → 房间。

用法：
  python .workbuddy/tools/room_report.py 20261104
  python .workbuddy/tools/room_report.py            # 默认最近有数据的一天
"""
import collections
import csv
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding='utf-8')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')
ROOM_MAP_FILE = os.path.join(ROOT, '.workbuddy', 'room_map.json')
PY = sys.executable
RESULT_METRICS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'result_metrics.py')

RE_RESULT = re.compile(r'游戏结束 —— 终局点数 .+?（我 (\d+) 点，第 (\d) 名）')
RE_MODE = re.compile(r'match_mode_id=(\d+)')


def _sec(t):
    t = t.split('T')[-1]
    h, mi, s = t.split(':')
    return int(h) * 3600 + int(mi) * 60 + float(s)


def load_room_map():
    try:
        with open(ROOM_MAP_FILE, encoding='utf-8') as f:
            d = json.load(f)
        return {int(k): str(v) for k, v in d.items()}
    except Exception:
        return {5: '银间', 2: '铜间'}


def collect(date):
    """返回 matches[(sec, mode)], results[(sec, iso, pts, rank)],
    sessions[{start, final, results_iso[...]}]"""
    files = sorted(glob.glob(os.path.join(LOGS, f'replay_{date}_*_game_end.json')))
    matches, results, sess = {}, {}, collections.defaultdict(list)
    for p in files:
        try:
            head = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        ss = head.get('session_start', '?')
        sess[ss].append(p)
        for e in head.get('events', []):
            if e.get('type') != 'system_log':
                continue
            m = e.get('details', {}).get('message', '')
            ts = e.get('timestamp', '')
            mm = RE_MODE.search(m)
            if mm and ts not in matches:
                matches[ts] = int(mm.group(1))
            rm = RE_RESULT.search(m)
            if rm and ts not in results:
                results[ts] = (int(rm.group(1)), int(rm.group(2)))
    mlist = sorted((_sec(k), v) for k, v in matches.items())
    rlist = sorted((_sec(k), k, v[0], v[1]) for k, v in results.items())
    out_sess = []
    for ss, ps in sess.items():
        final = max(ps, key=lambda p: os.path.getsize(p))
        try:
            head = json.load(open(final, encoding='utf-8'))
        except Exception:
            continue
        rts = [e['timestamp'] for e in head.get('events', [])
               if e.get('type') == 'system_log'
               and RE_RESULT.search(e.get('details', {}).get('message', ''))]
        if rts:
            out_sess.append({'start': ss, 'final': os.path.basename(final),
                             'results': sorted(rts)})
    return mlist, rlist, out_sess


def attribute(results, matches, sessions):
    """全局逐场归属 + 会话内按场次序（match_idx 对齐）归属。"""
    def mode_in(t_prev, t_cur):
        cands = [m for t, m in matches if t_prev < t <= t_cur]
        return cands[-1] if cands else None

    out, prev = [], 0.0
    for t_sec, iso, pts, rank in results:
        out.append((iso, pts, rank, mode_in(prev, t_sec)))
        prev = t_sec
    per_session = {}
    for s in sessions:
        prev, attrs = 0.0, []
        for r in s['results']:
            t = _sec(r)
            attrs.append(mode_in(prev, t))
            prev = t
        per_session[s['final']] = attrs
    return out, per_session


def round_stats(date, per_session):
    """局级指标（result_metrics CSV 口径）按房间聚合。"""
    tmp = os.path.join(tempfile.gettempdir(), f'_room_csv_{date}.csv')
    r = subprocess.run([PY, RESULT_METRICS, '--csv', tmp], capture_output=True,
                       timeout=600)
    if not os.path.exists(tmp):
        print('  （result_metrics 失败，跳过局级）', r.stderr[-200:])
        return {}
    rows = [x for x in csv.DictReader(open(tmp, encoding='utf-8-sig'))
            if x['source'].startswith(f'replay_{date}')]
    per_room = collections.defaultdict(collections.Counter)
    for x in rows:
        attrs = per_session.get(x['source'])
        if not attrs:
            continue
        try:
            j = int(x['match_idx'])
        except Exception:
            continue
        mode = attrs[j] if j < len(attrs) else None
        per_room[mode][x['res']] += 1
    try:
        os.remove(tmp)
    except Exception:
        pass
    return per_room


def main():
    args = [a for a in sys.argv[1:] if a]
    if args:
        date = args[0]
    else:
        cands = [os.path.basename(p)[7:15]
                 for p in glob.glob(os.path.join(LOGS, 'replay_*_game_end.json'))]
        date = max(cands) if cands else ''
    rmap = load_room_map()
    matches, results, sessions = collect(date)
    print(f'══ 分房间战绩 · {date} ══')
    print(f'匹配记录 {len(matches)} 条, 完成场 {len(results)}, 有结果的会话 {len(sessions)}')
    print('房间映射:', ', '.join(f'mode {k}={v}' for k, v in sorted(rmap.items())),
          '（.workbuddy/room_map.json 可改）')
    if not results:
        print('该日期无完成对局')
        return
    attributed, per_session = attribute(results, matches, sessions)

    print('\n── 逐场 ──')
    cur = None
    for iso, pts, rank, mode in attributed:
        hm = iso[11:16]
        if cur is None or hm[:2] != cur:
            cur = hm[:2]
            print(f'  ── {cur}时 ──')
        name = rmap.get(mode, f'?({mode})') if mode is not None else '?漏记'
        print(f'  {hm} {name:<12} 第{rank}  {pts - 25000:+d}')

    print('\n── 按房间 ──')
    agg = collections.defaultdict(list)
    for iso, pts, rank, mode in attributed:
        key = rmap.get(mode, f'?({mode})') if mode is not None else '?漏记'
        agg[key].append(rank)
    for name in sorted(agg):
        rs = agg[name]
        n = len(rs)
        line = (f'  {name:<12} {n:>3}场  均顺 {sum(rs)/n:.2f}  '
                f'1位 {rs.count(1)/n:.0%}  4位 {rs.count(4)/n:.0%}  '
                f'净顺位和 {sum(rs)}')
        print(line)
        best = cur_run = 0
        for r in rs:
            cur_run = 0 if r == 1 else cur_run + 1
            best = max(best, cur_run)
        if best >= 3:
            print(f'     ⚠️ 最长 {best} 连场无 1 位')

    print('\n── 局级指标（按房间） ──')
    per_room = round_stats(date, per_session)
    for mode in sorted(per_room, key=lambda x: (x is None, x)):
        c = per_room[mode]
        n = sum(c.values())
        if not n:
            continue
        name = rmap.get(mode, f'?({mode})') if mode is not None else '?漏记'
        w = c.get('me_ron', 0) + c.get('me_tsumo', 0)
        print(f'  {name:<12} {n:>4}局  我和 {w/n:.0%}  放铳 {c.get("me_deal_in",0)/n:.0%}'
              f'  被自摸 {c.get("other_tsumo",0)/n:.0%}  互铳 {c.get("other_ron",0)/n:.0%}'
              f'  流局 {c.get("ryukyoku",0)/n:.0%}')


if __name__ == '__main__':
    main()
