# -*- coding: utf-8 -*-
"""r58.70：大番豁免标定 —— 「豁免」到底值不值？

用户 2026-11-06 确认做这件事。

## 问题（r58.69 已定位）

`_assess_defense_state` 的"大番豁免"用

```python
_def_pot = max(路线分, 番数潜力)
if _def_pot >= DEFENSE_BIG_HAN_POT(6.5): 不弃和
```

而**路线分是叠加的**（6 个"各差一点"的方向加起来 7.05），
番数潜力不叠加。实测那手 `9筒9筒 6万5万 4筒 3万3万 4万 1万 5筒 1万 3万 4筒 6万`
路线分 7.05 / 番数潜力 1.0 ⇒ 豁免 ⇒ 打危险 7 的牌。

## 标定要回答

**豁免触发之后，我方是"和了"还是"点炮"？**

- 若豁免后和牌率 > 点炮率 ⇒ 豁免是对的（该继续做牌）
- 若相反 ⇒ 豁免虚高，需要收紧（取 max 而非 sum / 打折 / 换门槛）

## 口径

对每次"大番豁免"日志：

1. 记时刻 T、路线分、番数潜力、当时的向听/牌山
2. 找 T 之后 **同一局** 的和牌事件：
   - 我方荣和/自摸 ⇒ **成功**
   - 别人荣和且我方是最后出牌者 ⇒ **点炮**
   - 都没有（流局/别家互铳）⇒ **中性**
3. 按 `potential` 分档统计

判"同一局"：用 `[START]`/`新局` 与时间间隔。简化：T 之后 120 秒内的第一个 🎉。

用法：
    python -X utf8 .workbuddy/tools/calib_big_han_exempt.py 20261104 20261105 20261106
"""
import glob
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')

RE_EXEMPT = re.compile(
    r'^\[(\d\d):(\d\d):([\d.]+)\].*?大番豁免：打点潜力 ([\d.]+)'
    r'（路线([^/）]*)/番面([^）]*)）')
RE_FINAL = re.compile(
    r'^\[(\d\d):(\d\d):([\d.]+)\].*?\[FINAL\] 最终出牌 (\S+)'
    r'｜危险 (\d+)（本巡最低 (\d+)）｜向听(\d+)')
RE_LANDED = re.compile(
    r'^\[(\d\d):(\d\d):([\d.]+)\].*?落地确认：(\S+) 已生效')
RE_HULE_MSG = re.compile(r'🎉')


def sec(hh, mm, ss):
    return int(hh) * 3600 + int(mm) * 60 + float(ss)


def load_day(day):
    p = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(p):
        return [], []
    ex, fin = [], []
    cur = None
    for ln in io.open(p, encoding='utf-8', errors='replace'):
        m = RE_EXEMPT.search(ln)
        if m:
            hh, mm, ss, pot, routes, parts = m.groups()
            cur = {'t': sec(hh, mm, ss), 'pot': float(pot),
                   'routes': routes.strip(), 'parts': parts.strip()}
            ex.append(cur)
            continue
        m = RE_FINAL.search(ln)
        if m:
            hh, mm, ss, tile, d, dmin, sh = m.groups()
            fin.append({'t': sec(hh, mm, ss), 'tile': tile,
                        'danger': int(d), 'dmin': int(dmin),
                        'shanten': int(sh), 'landed': None})
            continue
        m = RE_LANDED.search(ln)
        if m and fin:
            fin[-1]['landed'] = sec(m.group(1), m.group(2), m.group(3))
    return ex, fin


def load_hora(day):
    """[(sec, seat, is_mine, is_ron, msg)]"""
    seen = set()
    out = []
    for f in sorted(glob.glob(os.path.join(
            LOGDIR, 'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(io.open(f, encoding='utf-8'))
        except Exception:
            continue
        for e in (d.get('events') or []):
            msg = str((e.get('details') or {}).get('message', ''))
            if not RE_HULE_MSG.search(msg):
                continue
            ts = str(e.get('timestamp', ''))
            if (ts, msg) in seen:
                continue
            seen.add((ts, msg))
            m = re.match(r'^\d{4}-\d\d-\d\dT(\d\d):(\d\d):(\d\d)', ts)
            if not m:
                continue
            out.append({
                't': sec(m.group(1), m.group(2), m.group(3)),
                'mine': ('我自摸' in msg or '我荣和' in msg),
                'ron': '荣和' in msg,
                'msg': msg[:70],
            })
    return out


def main(days, window=120.0):
    print('=' * 72)
    print('大番豁免标定（窗口 %.0f 秒）' % window)
    print('=' * 72)

    buckets = defaultdict(lambda: {'n': 0, 'win': 0, 'lose': 0, 'none': 0,
                                   'self_ron': 0, 'self_tsumo': 0, 'unsure': 0})
    samples = []
    tot_ex = 0

    for day in days:
        ex, fin = load_day(day)
        hora = load_hora(day)
        tot_ex += len(ex)
        for e in ex:
            t0 = e['t']
            # 该次豁免之后的第一个和牌
            nxt = None
            for h in hora:
                if 0 <= h['t'] - t0 <= window:
                    if nxt is None or h['t'] < nxt['t']:
                        nxt = h
            # 该次豁免之后的我方出牌（判断是否点炮）
            my_play = next((f for f in fin if 0 <= f['t'] - t0 <= window),
                           None)
            b = buckets[min(10, int(e['pot']))]
            b['n'] += 1
            if nxt is None:
                b['none'] += 1
                continue
            if nxt['mine']:
                b['win'] += 1
                if '自摸' in nxt['msg']:
                    b['self_tsumo'] += 1
                else:
                    b['self_ron'] += 1
            else:
                # ★★【r58.70 修正】只有**荣和**才算点炮 ★★
                #
                # 第一版把"别家自摸"也算成了点炮 ⇒ 虚报 15 次。
                # 核对：15 个里**确认点炮 0 个**、不是点炮 4 个、
                # 牌面未记录 11 个。自摸与我出什么牌无关。
                #
                # 判据：
                #   ① 必须是荣和（`ron`）
                #   ② 必须是我方 8 秒内刚出过牌
                #   ③ 若和牌张可知 ⇒ 必须与我打的牌完全一致
                is_lose = False
                if nxt.get('ron') and my_play:
                    t_play = my_play['landed'] or my_play['t']
                    if 0 <= nxt['t'] - t_play <= 8:
                        _wt = re.search(r'和牌\s*(\d)([mps])', nxt['msg'])
                        if _wt:
                            _cn = {'万': 'm', '筒': 'p', '条': 's'}
                            _mt = str(my_play['tile'])
                            _mine = (_mt[0] + _cn[_mt[-1]]
                                     if _mt and _mt[-1] in _cn else None)
                            is_lose = (_mine == (_wt.group(1) + _wt.group(2)))
                        else:
                            # 牌面未记录 ⇒ 存疑，单独计一档
                            b['unsure'] = b.get('unsure', 0) + 1
                            b['none'] += 1
                            continue
                if is_lose:
                    b['lose'] += 1
                    samples.append((day, e, my_play, nxt))
                else:
                    b['none'] += 1

    print('豁免总数：%d' % tot_ex)
    print()
    print('%-8s %-8s %-8s %-8s %-8s %s'
          % ('潜力档', '次数', '我方和', '点炮', '无结果', '和/铳'))
    agg = {'n': 0, 'win': 0, 'lose': 0, 'none': 0}
    for k in sorted(buckets):
        b = buckets[k]
        for kk in agg:
            agg[kk] += b[kk]
        ratio = ('%.2f' % (b['win'] / b['lose'])) if b['lose'] else (
            '∞' if b['win'] else '-')
        print('%-8s %-8d %-8d %-8d %-8d %s'
              % ('%d~' % k if k == 10 else k, b['n'], b['win'],
                 b['lose'], b['none'], ratio))
    print('-' * 60)
    r = ('%.2f' % (agg['win'] / agg['lose'])) if agg['lose'] else (
        '∞' if agg['win'] else '-')
    print('%-8s %-8d %-8d %-8d %-8d %s'
          % ('合计', agg['n'], agg['win'], agg['lose'], agg['none'], r))

    print()
    print('★判读★')
    if agg['lose'] == 0:
        print('  点炮 0 次 —— 样本不足或豁免后确实没点炮，无法定论')
    elif agg['win'] > agg['lose']:
        print('  和/铳 = %.2f > 1 ⇒ **豁免是正收益**，门槛 6.5 合理' %
              (agg['win'] / agg['lose']))
    else:
        print('  和/铳 = %.2f <= 1 ⇒ **豁免虚高**，需要收紧' %
              (agg['win'] / agg['lose']))

    if samples:
        print()
        print('★豁免后点炮的样本（前 10）★')
        for day, e, mp, h in samples[:10]:
            print('  %s 潜力%.1f（%s）→ 打%s 危%d → %s'
                  % (day[4:], e['pot'], e['routes'][:14],
                     mp['tile'], mp['danger'], h['msg'][:40]))


if __name__ == '__main__':
    main(sys.argv[1:] or ['20261104', '20261105', '20261106'])
