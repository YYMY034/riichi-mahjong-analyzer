# -*- coding: utf-8 -*-
"""按**起手向听**分档，统计放铳 / 和了 / 被自摸。

## 用户 11-04 原话
> 「怎么老被点炮啊，我觉得不如就是起手3向听的就设为一定要胡的模式，
>   然后起手56向听的就直接可以准备弃胡或者准备点超大番路线，
>   别被人点炮或者打乱别人节奏的搅屎棍，可以无役」

## 这个脚本回答什么
起手向听 是不是**放铳的预测因子**？
  · 若是 ⇒ 分档策略有信息量，可以照做（方向还要看是哪一档高）；
  · 若不是 ⇒ 按起手向听分档等于换一种方式乱打。

## 口径（三个坑，都在第一版踩过）
  ① 局边界 = `🧹 [雀魂] 新局开始`。`对局初始化` 是**半庄**一条，用它
     会把 8 局当成 1 局。
  ② 位子 = `新局状态: my_seat=N`。`对局初始化` 里写的是「待定」。
  ③ 我和了写 `🎉 我荣和` / `🎉 我自摸`，**不是** `玩家N`。按 `玩家(\\d)`
     解析会让"我和了"恒为 0。
  ④ 放铳判定 = 荣和前一发是我出的牌（`🃏 [雀魂] 玩家N出牌`）。
  ⑤ 同一 session 会同时落 `replay_*` 和 `mahjong_session_*` 两份盘
     （session_start 相同）⇒ 必须去重，否则局数翻倍。

用法：python -X utf8 .workbuddy/tools/audit_start_shanten.py 20261101 20261104
"""
import collections
import glob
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
sys.path.insert(0, '.workbuddy/tools')
from _shanten_ref import shanten                          # noqa: E402

RE_ROUND = re.compile(r'新局开始|对局初始化')
RE_SEAT = re.compile(r'新局状态: my_seat=(\d)')
RE_H13 = re.compile(r'手牌更新: 13张 ([0-9mpsz ]+)')
RE_RON = re.compile(r'🎉 (?:玩家(\d)|我)荣和')
RE_TSUMO = re.compile(r'🎉 (?:玩家(\d)|我)自摸')
RE_OUT = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌: (\S+)')


def run(days):
    rows = []
    for day in days:
        # ★同一 session 会落两份盘★（`replay_*_game_end.json` 与
        # `mahjong_session_*_on_close.json`，session_start 相同、事件数
        # 相近）⇒ 必须按 session_start 去重，否则每局算两次。
        files = sorted(glob.glob('logs/replay_%s_*_game_end.json' % day))
        files += sorted(glob.glob('logs/mahjong_session_%s_*_on_close.json'
                                  % day))
        files += sorted(glob.glob('logs/archive/replay_%s_*.json' % day))
        files += sorted(glob.glob('logs/archive/mahjong_session_%s_*.json'
                                  % day))
        seen_session = set()
        for p in files:
            try:
                d = json.load(io.open(p, encoding='utf-8'))
            except Exception:
                continue
            _sk = d.get('session_start')
            if _sk in seen_session:
                continue
            seen_session.add(_sk)
            cur = None
            my_seat = None
            last_out = None
            for e in d.get('events', []):
                m = (e.get('details') or {}).get('message') or ''
                if RE_ROUND.search(m):
                    if cur and cur.get('start_sh') is not None:
                        rows.append(cur)
                    cur = dict(start_sh=None, result=None, meld=0, turns=0,
                               file=os.path.basename(p))
                    last_out = None
                    continue
                if cur is None:
                    continue
                ms = RE_SEAT.search(m)
                if ms:
                    my_seat = int(ms.group(1))
                mh = RE_H13.search(m)
                if mh and cur['start_sh'] is None:
                    try:
                        cur['start_sh'] = shanten(mh.group(1))
                    except Exception:
                        pass
                if '🤖 自动吃' in m or '🤖 自动碰' in m:
                    cur['meld'] += 1
                mo = RE_OUT.search(m)
                if mo:
                    cur['turns'] += 1
                    last_out = int(mo.group(1))
                    continue
                mr = RE_RON.search(m)
                if mr:
                    if mr.group(1) is None:
                        cur['result'] = 'win'
                    elif my_seat is not None and last_out == my_seat:
                        cur['result'] = 'dealin'
                    else:
                        cur['result'] = 'other'
                    last_out = None
                    continue
                mt = RE_TSUMO.search(m)
                if mt:
                    cur['result'] = ('win' if mt.group(1) is None
                                     else 'tsumosen')
            if cur and cur.get('start_sh') is not None:
                rows.append(cur)
    return rows


def main():
    days = sys.argv[1:] or ['20261101', '20261102', '20261103', '20261104']
    rows = run(days)
    print('=' * 82)
    print('起手向听 → 结局（%s，%d 局）' % (','.join(days), len(rows)))
    print('=' * 82)

    def bk(x):
        return '0 听牌' if x <= 0 else '%d 向听' % min(x, 6)

    order = ['0 听牌', '1 向听', '2 向听', '3 向听', '4 向听',
             '5 向听', '6 向听']
    agg = collections.defaultdict(collections.Counter)
    for r in rows:
        k = bk(r['start_sh'])
        agg[k][r['result'] or 'none'] += 1
        agg[k]['n'] += 1

    print('%-8s %5s %7s %7s %9s %7s %8s %8s' % (
        '起手', '局数', '我放铳', '我和了', '被自摸', '他家和', '无结果',
        '放铳率'))
    print('-' * 82)
    tot = collections.Counter()
    for k in order:
        if not agg[k]['n']:
            continue
        n = agg[k]['n']
        tot.update(agg[k])
        print('%-8s %5d %7d %7d %9d %7d %8d %7.1f%%' % (
            k, n, agg[k]['dealin'], agg[k]['win'], agg[k]['tsumosen'],
            agg[k]['other'], agg[k]['none'],
            100.0 * agg[k]['dealin'] / n))
    print('-' * 82)
    n = tot['n']
    print('%-8s %5d %7d %7d %9d %7d %8d %7.1f%%' % (
        '合计', n, tot['dealin'], tot['win'], tot['tsumosen'],
        tot['other'], tot['none'], 100.0 * tot['dealin'] / max(1, n)))

    lo_k = ('0 听牌', '1 向听', '2 向听', '3 向听')
    hi_k = ('4 向听', '5 向听', '6 向听')
    lo = sum(agg[k]['n'] for k in lo_k)
    lo_d = sum(agg[k]['dealin'] for k in lo_k)
    lo_w = sum(agg[k]['win'] for k in lo_k)
    hi = sum(agg[k]['n'] for k in hi_k)
    hi_d = sum(agg[k]['dealin'] for k in hi_k)
    hi_w = sum(agg[k]['win'] for k in hi_k)
    print()
    print('★用户提议的两档★')
    print('  起手 0~3 向听（"一定要胡"档）：%d 局  放铳 %.1f%%  和了 %.1f%%'
          % (lo, 100.0 * lo_d / max(1, lo), 100.0 * lo_w / max(1, lo)))
    print('  起手 4~6 向听（"准备弃"档）  ：%d 局  放铳 %.1f%%  和了 %.1f%%'
          % (hi, 100.0 * hi_d / max(1, hi), 100.0 * hi_w / max(1, hi)))
    if lo and hi:
        print('  放铳差 = %+.1f pp｜和了差 = %+.1f pp'
              % (100.0 * lo_d / lo - 100.0 * hi_d / hi,
                 100.0 * lo_w / lo - 100.0 * hi_w / hi))

    out = os.path.join(ROOT, 'logs', 'audit_start_shanten.json')
    json.dump(rows, io.open(out, 'w', encoding='utf-8'), ensure_ascii=False)
    print('\n明细 → %s' % out)


if __name__ == '__main__':
    main()
