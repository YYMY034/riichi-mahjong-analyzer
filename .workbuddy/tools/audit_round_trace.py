# -*- coding: utf-8 -*-
"""逐巡导出：11:09–11:52 那盘 13 局的 起手→每巡向听→打出的牌→当时进张

## 为什么要它
用户 11-04：「10 局里 8 次别家自摸，你连反击的机会都没有。第 4 局那条轨迹
很典型：4 向听硬推到听牌，进张从 34 掉到 3，结果还是个死听。查一下。」

## 数据源（两个都读，按 session_start 去重）
  · `logs/auto_debug_YYYYMMDD.log` 的 `[SNAP]` 行 —— 有向听/进张/Top1/危险度
    （r58.34 才加的，所以只有 11-04 之后有）
  · `logs/mahjong_session_*_on_close.json` 的事件流 —— 有真实手牌与舍牌

## 输出
每局一段：
  起手 13 张 / 起手向听
  每巡：时刻 | 我打出 | 向听 | 进张 | Top1 | Top1 危险度
  结局：谁和了 / 我是否听牌 / 最后一次听牌时的活张

用法：python -X utf8 .workbuddy/tools/audit_round_trace.py 20261104
"""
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


def load_snaps(day):
    """从 auto_debug 取 [SNAP] 行：(时刻, 出口, 手牌, 张数, 向听, 进张,
    Top1, 危险, 剩余, 分差)"""
    p = 'logs/auto_debug_%s.log' % day
    out = []
    if not os.path.exists(p):
        return out
    for ln in io.open(p, encoding='utf-8', errors='replace'):
        if '[SNAP]' not in ln:
            continue
        m = re.match(r'\[(\d\d:\d\d:\d\d)\.\d+\]', ln)
        if not m:
            continue
        ts = m.group(1)
        ex = re.search(r'判据\[([^\]]*)\]', ln)
        hand = re.search(r'手牌\[([^\]]*)\]', ln)
        n = re.search(r'\]\s*(\d+)张', ln)
        sh = re.search(r'向听(-?\d+)', ln)
        uk = re.search(r'进张(\d+)', ln)
        t1 = re.search(r'Top1=(\S+?)\(', ln)
        dg = re.search(r'危(\d+)', ln)
        left = re.search(r'剩(\d+)张', ln)
        gap = re.search(r'分差(-?[\d.]+)', ln)
        out.append(dict(ts=ts, ex=ex.group(1) if ex else '',
                        hand=hand.group(1) if hand else '',
                        n=int(n.group(1)) if n else 0,
                        sh=int(sh.group(1)) if sh else None,
                        uk=int(uk.group(1)) if uk else None,
                        top1=t1.group(1) if t1 else '',
                        dgr=int(dg.group(1)) if dg else None,
                        left=int(left.group(1)) if left else None,
                        gap=float(gap.group(1)) if gap else None))
    return out


def load_rounds(day):
    """从 session json 取每局的真实手牌/舍牌/结果"""
    import glob
    files = sorted(glob.glob('logs/replay_%s_*_game_end.json' % day))
    files += sorted(glob.glob('logs/mahjong_session_%s_*_on_close.json'
                              % day))
    # ★同一 session 会落**多份快照**★（replay_*_014651 / _020242 / … 都是
    # session_start=01:24:53 的增量快照）⇒ 必须取"事件最多"的那份，
    # 而不是遇到第一份就用。第一版直接 return 第一份 ⇒ 只看到 6 局
    # （实际那盘有 62 局），且 11:09 那盘的 SNAP 被硬套进 01:xx 的局里。
    by_sess = {}
    for p in files:
        try:
            d = json.load(io.open(p, encoding='utf-8'))
        except Exception:
            continue
        ev = d.get('events') or []
        if len(ev) < 100:
            continue          # 没打局（12:07 那种只有 2 条事件）
        sk = d.get('session_start')
        if sk not in by_sess or len(ev) > len(by_sess[sk].get('events') or []):
            by_sess[sk] = d
    if not by_sess:
        return None
    # ★默认选 11:08 那盘（用户问的 13 局），可用 --after HH:MM 覆盖★
    # 那盘是"13 局只和 1 次"的现场；01:24 那盘有 62 局，混着看会串。
    after = os.environ.get('AUDIT_AFTER', '11:00')
    cand = []
    for sk, d in by_sess.items():
        ev = d.get('events') or []
        if not ev:
            continue
        t0 = (ev[0].get('timestamp') or '')[11:19]
        if t0 >= after:
            cand.append((t0, d))
    if cand:
        cand.sort(key=lambda x: x[0])
        return cand[0][1]
    def _n(d):
        return sum(1 for e in (d.get('events') or [])
                   if '新局开始' in ((e.get('details') or {}).get('message') or ''))
    return max(by_sess.values(), key=_n)


def split_rounds(d):
    ev = [(e.get('timestamp', '')[11:19],
           (e.get('details') or {}).get('message') or '') for e in d.get('events', [])]
    rounds = []
    cur = None
    for ts, m in ev:
        if '新局开始' in m:
            cur = dict(t0=ts, hand13=None, lines=[], result=None,
                       mydisc=[], win_turn=None)
            rounds.append(cur)
            continue
        if cur is None:
            continue
        mh = re.search(r'手牌更新: 13张 ([0-9mpsz ]+)', m)
        if mh and cur['hand13'] is None:
            cur['hand13'] = mh.group(1).strip()
        mo = re.search(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)', m)
        if mo:
            cur['lines'].append((ts, '出牌', mo.group(2), int(mo.group(1))))
        if '🎉' in m and ('荣和' in m or '自摸' in m):
            who = '我' if re.search(r'🎉 我(荣和|自摸)', m) else '他家'
            cur['result'] = (who, m[:46])
        mrr = re.search(r'🎧 听牌\s+(.+)', m)
        if mrr:
            cur['lines'].append((ts, '听牌', mrr.group(1).strip()[:60], -1))
    return rounds


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else '20261104'
    d = load_rounds(day)
    if d is None:
        print('没有"真正打过"的 session（total_events 太小）')
        return
    rounds = split_rounds(d)
    snaps = load_snaps(day)
    snaps.sort(key=lambda x: x['ts'])
    print('=' * 92)
    print('逐巡导出 %s  session=%s  共 %d 局   SNAP %d 条'
          % (day, d.get('session_start', '')[:19], len(rounds), len(snaps)))
    print('=' * 92)
    # ★SNAP 只取本 session 时间窗内的★ auto_debug 里混着同一进程的
    # 多个 session（01:xx 与 11:xx 同在 20261104 文件里）。
    _t_start = rounds[0]['t0'] if rounds else '00:00:00'
    snaps = [s for s in snaps if s['ts'] >= _t_start]
    for i, r in enumerate(rounds):
        t0 = r['t0']
        # 本局的 SNAP 时间窗：从本局开始到下一局开始
        t1 = rounds[i + 1]['t0'] if i + 1 < len(rounds) else '99:99:99'
        mine = [s for s in snaps if t0 <= s['ts'] < t1]
        res = r['result']
        print()
        print('─' * 92)
        print('第 %2d 局  开始 %s  结局：%s'
              % (i + 1, t0, (res[1] if res else '无记录')))
        print('  起手 13 张：%s' % (r['hand13'] or '未捕获'))
        _rec = [s for s in mine if s['ex'].startswith('出推荐')]
        _wait = [s for s in mine if s['ex'].startswith('待摸')]
        if mine:
            _shs = [s['sh'] for s in mine if s['sh'] is not None]
            print('  向听轨迹：%s' % (' → '.join(str(x) for x in _shs[:14])))
            _uks = [s['uk'] for s in mine if s['uk'] is not None]
            print('  进张轨迹：%s' % (' → '.join(str(x) for x in _uks[:14])))
        print('  %-8s %-6s %-5s %-5s %-8s %-4s %s'
              % ('时刻', '出口', '向听', '进张', 'Top1', '危', '剩牌'))
        for s in mine[:18]:
            print('  %-8s %-6s %-5s %-5s %-8s %-4s %s'
                  % (s['ts'], s['ex'][:5], s['sh'], s['uk'], s['top1'],
                     s['dgr'], s['left']))
        _w = [l for l in r['lines'] if l[1] == '听牌']
        if _w:
            print('  🎧 听牌记录：')
            for ts, _k, txt, _x in _w[:4]:
                print('     %s %s' % (ts, txt))


if __name__ == '__main__':
    main()
