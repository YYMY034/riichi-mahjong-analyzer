# -*- coding: utf-8 -*-
"""「机会没把握住」按局对账（v3 · 去重版）

★为什么有两版★
────────────────
v1 读 `logs/工作日志_*.txt`：该文件同段混着 UTF-8 与乱码、且顶部会倒插最新
片段（line1=22:30:02，line60=21:58:19）⇒ 「往后 8 行」实际在往更早扫，
「漏和=0」是假结论。废弃。
v2 读 replay JSON（干净）但**没去重**：replay 是**累积快照**，同一局会出现在
多个文件里（例：20261027_090408 与 _092531 都含 08:42:00 那局）⇒ 304 局是
虚的。本版按「局开始时间戳」全局去重，同一局多文件出现时按**并集**合并
（后者可能只截到半局）。

数据源与锚点
────────────
`logs/replay_*_game_end.json` → events[i].details.message（= 工作日志同源，
但带单调 session_time、无编码问题）
  局边界   `新局开始`（已核：与 ActionNewRound / 对局初始化 三者在样本文件里
           计数完全相等 ⇒ 可靠）
  立直机会 `服务器允许的操作:` 含 `立直`
  已立直   `📌 [雀魂] 我已立直`
  我和了   `🎉 我荣和` / `🎉 我自摸`
  别家和了 `🎉 玩家N荣和` / `🎉 玩家N自摸`
`logs/auto_debug_*.log` → `🎲 立直判断 [...]`（只进 auto_debug，工作日志没有）
  按 (日期, HH:MM:SS) 落到立直机会局的时间窗里，用来解释「为什么没立」。

用法
────
  python diag_r5752_rounds.py
  python diag_r5752_rounds.py --since 20261027
  python diag_r5752_rounds.py --since 20261027 --why     # 打印「没立」的理由
"""
import os
import re
import sys
import glob
import json
import re as _re
import argparse
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
LOG_DIR = os.path.join(ROOT, 'logs')

RE_ALLOW = re.compile(r'服务器允许的操作[:：]\s*(.+)$')
RE_OPP = re.compile(r'🎉 玩家(\d)(荣和|自摸)')
RE_RANK = re.compile(r'游戏结束.*?（我\s*(-?\d+)\s*点，第\s*(\d)\s*名）')
RE_RIICHI_DIAG = re.compile(r'🎲 立直判断 \[([^\]]+)\]\s*(.*)$')


def _round():
    return dict(start=None, end=None, riichi_ch=False, riichi_ok=False,
                ron_ch=False, tsumo_ch=False, hora_me=False, opp=0,
                turns=0, diag=[])


def scan_replay(path, bucket, fid=0):
    """把一局的信息并进 bucket[start_ts]（跨文件并集）。"""
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            d = json.load(f)
    except Exception:
        return
    evs = []
    for e in d.get('events') or []:
        evs.append((e.get('session_time') or 0.0, e.get('timestamp') or '',
                    (e.get('details') or {}).get('message') or ''))
    evs.sort(key=lambda x: x[0])
    cur_key = None
    for _, ts, m in evs:
        if '新局开始' in m:
            cur_key = ts[:19]
            r = bucket.setdefault(cur_key, _round())
            r['start'] = cur_key
            continue
        if cur_key is None:
            continue
        r = bucket[cur_key]
        r['end'] = ts[:19]
        if '我已立直' in m:
            r['riichi_ok'] = True
        if '🎉 我荣和' in m or '🎉 我自摸' in m:
            r['hora_me'] = True
        # ★同一局会出现在多份累积快照里★ ⇒ 计数型字段必须按「文件」分开记、
        # 最后取 max，不能跨文件 +=（实测会得到 2.11 次和了/局这种不可能值，
        # 因为一局只有一个和了者）。
        pf = r.setdefault('pf', {}).setdefault(fid, [0, 0])
        if RE_OPP.search(m):
            pf[0] += 1
        ma = RE_ALLOW.search(m)
        if ma:
            pf[1] += 1
            ops = ma.group(1)
            if '立直' in ops:
                r['riichi_ch'] = True
            if '荣和' in ops:
                r['ron_ch'] = True
            if '自摸' in ops:
                r['tsumo_ch'] = True


def load_riichi_diag():
    """auto_debug 里所有立直判断，按 (日期, 秒) 建索引。"""
    idx = []
    for p in sorted(glob.glob(os.path.join(LOG_DIR, 'auto_debug_*.log'))):
        day = os.path.basename(p).replace('auto_debug_', '').replace('.log', '')
        try:
            with open(p, 'r', encoding='utf-8', errors='replace') as f:
                for line in f:
                    if '立直判断' not in line:
                        continue
                    mt = _re.match(r'\[(\d{2}):(\d{2}):(\d{2})', line)
                    md = RE_RIICHI_DIAG.search(line)
                    if not mt or not md:
                        continue
                    sec = int(mt.group(1)) * 3600 + int(mt.group(2)) * 60 \
                        + int(mt.group(3))
                    idx.append((day, sec, md.group(1).strip(),
                                md.group(2).strip()))
        except Exception:
            pass
    return idx


def sec_of(iso):
    """ISO 'YYYY-MM-DDTHH:MM:SS' → (yyyymmdd, seconds)"""
    return iso[:10].replace('-', ''), \
        int(iso[11:13]) * 3600 + int(iso[14:16]) * 60 + int(iso[17:19])


def attach_diag(bucket, diag):
    """把立直判断塞进时间窗落在该局内的记录。"""
    for r in bucket.values():
        if not r['start']:
            continue
        d0, s0 = sec_of(r['start'])
        _, s1 = sec_of(r['end'] or r['start'])
        if s1 < s0:
            s1 = s0 + 3600
        for day, sec, verdict, reason in diag:
            if day == d0 and s0 - 2 <= sec <= s1 + 2:
                r['diag'].append((verdict, reason))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default='')
    ap.add_argument('--why', action='store_true', help='打印没立直的理由')
    ap.add_argument('-v', '--verbose', action='store_true')
    a = ap.parse_args()

    bucket = {}
    files = sorted(glob.glob(os.path.join(LOG_DIR, 'replay_*_game_end.json')))
    if a.since:
        files = [f for f in files
                 if os.path.basename(f) >= 'replay_' + a.since]
    for i, p in enumerate(files):
        scan_replay(p, bucket, fid=i)
    if a.since:
        cut = a.since
        bucket = {k: v for k, v in bucket.items()
                  if k[:8] >= cut[:8] or k[:10].replace('-', '') >= cut}
    diag = load_riichi_diag()
    attach_diag(bucket, diag)

    rounds = [r for r in bucket.values() if r['start']]
    rounds.sort(key=lambda r: r['start'])
    n = len(rounds)
    if not n:
        print('没有任何局，检查 --since / 日志目录')
        return 1

    hora = sum(1 for r in rounds if r['hora_me'])
    rich = sum(1 for r in rounds if r['riichi_ch'])
    riok = sum(1 for r in rounds if r['riichi_ok'])
    ronch = sum(1 for r in rounds if r['ron_ch'])
    miss_ron = [r for r in rounds if r['ron_ch'] and not r['hora_me']]
    miss_ri = [r for r in rounds if r['riichi_ch'] and not r['riichi_ok']]
    # 计数型字段：每局取「所有快照里的最大值」（最完整的那个快照）
    def _mx(r, i):
        return max([v[i] for v in (r.get('pf') or {}).values()] or [0])
    opp = sum(_mx(r, 0) for r in rounds)
    turns = sum(_mx(r, 1) for r in rounds)

    byday = Counter(k[:10] for k in bucket)
    print('== 覆盖 ==')
    print('  replay 文件 %d 个' % len(files))
    for k in sorted(byday):
        print('    %s  %3d 局' % (k, byday[k]))
    print('  去重后合计 %d 局（按「新局开始」时间戳唯一化，跨文件取并集）'
          % n)
    print()
    print('== 核心对账（按局）==')
    print('  和了        %3d / %3d = %5.1f%%   （四麻基准 ~25%%）'
          % (hora, n, 100.0 * hora / n))
    print('  立直机会    %3d 局；实际立直 %3d 局 ⇒ 转化 %5.1f%%'
          % (rich, riok, 100.0 * riok / max(1, rich)))
    print('  荣和机会    %3d 局；没和 %3d ⇒ 漏和 %5.1f%%'
          % (ronch, len(miss_ron), 100.0 * len(miss_ron) / max(1, ronch)))
    print('  别家和了    %3d 次 / %d 局 ⇒ 每局 %.2f 次'
          % (opp, n, opp / n))
    print('  平均巡数    %.1f 巡/局（服务器给权限次数）' % (turns / n))
    print()
    print('== 立直判断文本分布（auto_debug，共 %d 条）==' % sum(
        len(r['diag']) for r in rounds))
    cv = Counter(d[0] for r in rounds for d in r['diag'])
    cr = Counter()
    for r in rounds:
        for v, reason in r['diag']:
            tok = (reason.split('】')[0].replace('【', '') or reason)[:10]
            cr[(v, tok)] += 1
    for k, v in cv.most_common():
        print('  %-22s %3d' % (k, v))
    print('  -- 裁决 × 首个原因词 --')
    for (v, tok), c in cr.most_common(12):
        print('  %-22s %-12s %3d' % (v, tok, c))

    if a.why and miss_ri:
        print()
        print('== 「给了立直权限却没立」%d 局现场 ==' % len(miss_ri))
        for r in miss_ri:
            print('  %s  巡%d  立直判断%d条' %
                  (r['start'].replace('T', ' '), _mx(r, 1), len(r['diag'])))
            for v, reason in r['diag'][:6]:
                print('      [%s] %s' % (v, reason[:150]))
            if not r['diag']:
                print('      （无立直判断 ⇒ 没进 _evaluate_riichi：'
                      '弃和 fold_mode / can_recommend=False / 张数≠14）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
