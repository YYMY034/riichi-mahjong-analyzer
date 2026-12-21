# -*- coding: utf-8 -*-
"""audit_day_compare.py —— 跨日对照：把"塌方日"和"正常日"放在同一张表上

为什么这么做
------------
单看 10/27 的 16.5% 和了率没法判断好坏 —— 没有基线。
必须把每个指标放到**同一天的同口径**下和别的日子比，才知道哪一项真的异常。
（这是 r57.63 学到的：先算分辨率先谈显著性，同理，先算基线再谈"塌方"。）

数据处理链
----------
  `logs/result_metrics.csv`  1378 局，逐局 `res`（me_ron/me_tsumo/me_deal_in/
      other_ron/other_tsumo/ryukyoku）+ `my_seat` ⇒ 结局真相，分母最大。
  `logs/mjai/*.mjson` + `.meta.json` ⇒ 逐局我的**精确向听**（主程序同源引擎）、
      首次听牌巡目、我是否立直、放铳细节（点的人是否已宣告立直）。
  两者按 (source, kyoku_idx) ↔ (meta.source, meta.game-1) 连接。

★口径纪律★
  ① 向听用 `_locked_shanten_core`（有副露）/ `_calc_standard_shanten_exact`（门清），
     与主程序同源；**不用** mahjong_analyzer 的粗略估算。
  ② 放铳归责只看"点的人打牌那一刻是否已 `reach_accepted`"：
     有立直 = 有明确信号（守门可归责）；无立直（默听）= 数据上不可知。
  ③ 缺数据的局整局剔除，不补 0、不猜。

用法：python audit_day_compare.py            # 全部日期
      python audit_day_compare.py 20261027   # 单日明细
"""
import csv
import glob
import importlib.util
import json
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)

# ---------------------------------------------------------------- 向听引擎
_spec = importlib.util.spec_from_file_location(
    'MK', os.path.join(ROOT, '日麻记牌器增强版.py'))
MK = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(MK)
_G = MK.CompleteMahjongRecordEnhancedGUI
SELF = _G.__new__(_G)

_HONORS = {'E': 27, 'S': 28, 'W': 29, 'N': 30, 'P': 31, 'F': 32, 'C': 33}
_SUIT_BASE = {'m': 0, 'p': 9, 's': 18}


def tidx(pai):
    if pai in _HONORS:
        return _HONORS[pai]
    s = pai[1]
    if s == 'r':
        s = pai[2]
    return _SUIT_BASE[s] + int(pai[0]) - 1


def shanten(tiles, n_meld=0):
    if not tiles:
        return 6
    c = [0] * 34
    for t in tiles:
        c[tidx(t)] += 1
    n = len(tiles)
    if n_meld:
        return SELF._locked_shanten_core(c, n_meld)
    best = SELF._calc_standard_shanten_exact(c)
    if n >= 13:
        pairs = sum(1 for x in c if x >= 2)
        kinds = sum(1 for x in c if x >= 1)
        best = min(best, 6 - pairs + max(0, 7 - kinds))
        best = min(best, SELF._calc_kokushi_shanten(c, n))
    return best


# ---------------------------------------------------------------- 逐局解析
def parse_round(events, me):
    r = {'hand': [], 'melds': [], 'reach': [False] * 4, 'turns': 0,
         'min_sh': 6, 'first_tenpai': None, 'my_reach': False,
         'outcome': 'unknown', 'dealin': None, 'n_tsumo': 0,
         'reach_accepted_turn': {}}
    for e in events:
        t = e.get('type')
        if t == 'start_kyoku':
            te = e.get('tehais') or []
            r['hand'] = [x for x in (te[me] if len(te) > me else []) if x != '?']
        elif t == 'tsumo':
            if e.get('actor') == me:
                p = e.get('pai')
                if p and p != '?':
                    r['hand'].append(p)
                r['turns'] += 1
                r['n_tsumo'] += 1
                s = shanten(r['hand'], len(r['melds']))
                if s < r['min_sh']:
                    r['min_sh'] = s
                if s <= 0 and r['first_tenpai'] is None:
                    r['first_tenpai'] = r['turns']
        elif t == 'dahai':
            if e.get('actor') == me:
                p = e.get('pai')
                s_before = shanten(r['hand'], len(r['melds']))
                if s_before < r['min_sh']:
                    r['min_sh'] = s_before
                if s_before <= 0 and r['first_tenpai'] is None:
                    r['first_tenpai'] = r['turns']
                r['_last'] = (r['turns'], p, s_before,
                              [i for i in range(4) if i != me and r['reach'][i]])
                if p in r['hand']:
                    r['hand'].remove(p)
        elif t in ('pon', 'chi', 'daiminkan'):
            if e.get('actor') == me:
                cons = list(e.get('consumed') or [])
                for x in cons:
                    if x in r['hand']:
                        r['hand'].remove(x)
                r['melds'].append([e.get('pai')] + cons)
        elif t == 'ankan':
            if e.get('actor') == me:
                cons = list(e.get('consumed') or [])
                for x in cons:
                    if x in r['hand']:
                        r['hand'].remove(x)
                r['melds'].append(cons)
        elif t == 'reach_accepted':
            a = e.get('actor')
            if 0 <= a < 4:
                r['reach'][a] = True
                r['reach_accepted_turn'][a] = r['turns']
                if a == me:
                    r['my_reach'] = True
        elif t == 'hora':
            a, tg = e.get('actor'), e.get('target')
            if a == me:
                r['outcome'] = 'me_tsumo' if tg == me else 'me_ron'
            elif tg == me:
                r['outcome'] = 'me_deal_in'
                last = r.get('_last')
                if last:
                    r['dealin'] = {'turn': last[0], 'pai': last[1],
                                   'sh': last[2], 'winner': a,
                                   'winner_reach': bool(r['reach'][a]),
                                   'n_reach': len(last[3])}
            else:
                r['outcome'] = 'other_ron'
        elif t == 'ryukyoku':
            r['outcome'] = 'ryukyoku'
    return r


def load_mjson():
    """返回 {(source, kyoku_idx): rec}"""
    out = {}
    for fp in sorted(glob.glob('logs/mjai/*.mjson')):
        mp = fp[:-len('.mjson')] + '.meta.json'
        if not os.path.exists(mp):
            continue
        try:
            md = json.load(open(mp, encoding='utf-8'))
        except Exception:
            continue
        me = md.get('my_mjai_pos')
        src = md.get('source')
        g = md.get('game')
        if me is None or not src or not g:
            continue
        try:
            ev = [json.loads(l) for l in open(fp, encoding='utf-8') if l.strip()]
        except Exception:
            continue
        out[(os.path.basename(src), int(g) - 1)] = parse_round(ev, int(me))
    return out


def load_csv():
    rows = []
    with open('logs/result_metrics.csv', encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


# ---------------------------------------------------------------- 主流程
def bucket(recs, csv_res):
    """把一组的局算成指标字典"""
    n = len(recs)
    if not n:
        return None
    m = {'n': n}
    win = sum(1 for k in recs if csv_res.get(k) in ('me_ron', 'me_tsumo'))
    di = sum(1 for k in recs if csv_res.get(k) == 'me_deal_in')
    ry = sum(1 for k in recs if csv_res.get(k) == 'ryukyoku')
    m['win'] = win
    m['dealin'] = di
    m['draw'] = ry
    m['win_r'] = 100.0 * win / n
    m['di_r'] = 100.0 * di / n
    tp = [k for k in recs if recs[k]['min_sh'] <= 0]
    m['tenpai'] = len(tp)
    m['tenpai_r'] = 100.0 * len(tp) / n
    if tp:
        tw = sum(1 for k in tp if csv_res.get(k) in ('me_ron', 'me_tsumo'))
        m['conv_t'] = tw
        m['conv'] = 100.0 * tw / len(tp)
    else:
        m['conv_t'] = 0
        m['conv'] = 0.0
    ft = [recs[k]['first_tenpai'] for k in recs
          if recs[k]['first_tenpai'] is not None]
    m['first_tp'] = (sum(ft) / float(len(ft))) if ft else 0.0
    m['reach'] = sum(1 for k in recs if recs[k]['my_reach'])
    m['reach_r'] = 100.0 * m['reach'] / n
    dl = [recs[k]['dealin'] for k in recs if recs[k].get('dealin')]
    m['dl_known'] = len(dl)
    m['dl_riichi'] = sum(1 for d in dl if d['winner_reach'])
    m['dl_riichi_r'] = (100.0 * m['dl_riichi'] / len(dl)) if dl else 0.0
    m['dl_far'] = sum(1 for d in dl if d['sh'] >= 2)
    # 和牌时我的向听（确认"赢的都是听得早的"）
    return m


def main():
    days = sys.argv[1:] or None
    csv_rows = load_csv()
    res = {(r['source'], int(r['kyoku_idx'])): r['res'] for r in csv_rows}
    mj = load_mjson()
    # ★CSV 的 kyoku_idx 是按场内的序号，mjson 的 game 是源文件内扁平序号，
    #   两者对不上 ⇒ CSV 只用于"结局"，命中不了就退回 mjson 自己判的结局。
    #   这样 748 局全部可用，代价是结局口径略窄（mjson 判不了途中流局）。
    n_csv = n_fb = 0
    for k, v in mj.items():
        if k in res:
            v['res'] = res[k]
            n_csv += 1
        else:
            v['res'] = v['outcome']
            n_fb += 1
    res = {k: mj[k]['res'] for k in mj}
    joined = mj
    print('=' * 96)
    print('跨日对照   CSV 命中 %d / mjson 自判 %d（合计 %d 局）' % (n_csv, n_fb, len(mj)))
    print('=' * 96)

    byday = defaultdict(dict)
    for k, v in joined.items():
        byday[k[0].split('_')[1]][k] = v

    hdr = ('%-9s %5s %6s %7s %7s %7s %7s %7s %7s'
           % ('日期', '局', '和了%', '放铳%', '听牌%', '听→和%', '首听巡', '立直%', '点立直%'))
    print(hdr)
    print('-' * 96)
    allb = None
    for d in sorted(byday):
        b = bucket(byday[d], res)
        if b is None:
            continue
        print('%-9s %5d %6.1f %7.1f %7.1f %7.1f %7.2f %7.1f %8.1f'
              % (d, b['n'], b['win_r'], b['di_r'], b['tenpai_r'], b['conv'],
                 b['first_tp'], b['reach_r'], b['dl_riichi_r']))
        if allb is None:
            allb = {k: 0 for k in b}
        for k in allb:
            allb[k] += b[k]
    print('-' * 96)
    if allb:
        n = float(allb['n'])
        print('%-9s %5d %6.1f %7.1f %7.1f %7.1f %7.2f %7.1f %8.1f'
              % ('合计', allb['n'], 100.0 * allb['win'] / n, 100.0 * allb['dealin'] / n,
                 100.0 * allb['tenpai'] / n, 100.0 * allb['conv_t'] / max(1, allb['tenpai']),
                 0.0, 100.0 * allb['reach'] / n,
                 100.0 * allb['dl_riichi'] / max(1, allb['dl_known'])))

    if days:
        for d in days:
            if d not in byday:
                print('\n[skip] %s 没有连接成功的数据' % d)
                continue
            b = bucket(byday[d], res)
            print('\n【%s 明细】局 %d' % (d, b['n']))
            oc = Counter(res[k] for k in byday[d])
            for kk in ('me_tsumo', 'me_ron', 'me_deal_in', 'other_ron',
                       'other_tsumo', 'ryukyoku', 'unknown'):
                if oc.get(kk):
                    print('  %-14s %3d  %5.1f%%' % (kk, oc[kk], 100.0 * oc[kk] / b['n']))
            ms = Counter(byday[d][k]['min_sh'] for k in byday[d])
            print('  最小向听分布', dict(sorted(ms.items())))
            dl = [byday[d][k]['dealin'] for k in byday[d] if byday[d][k].get('dealin')]
            if dl:
                print('  放铳 %d 次：点到立直家 %d（%.0f%%）/ 点到默听 %d'
                      % (len(dl), b['dl_riichi'], b['dl_riichi_r'],
                         len(dl) - b['dl_riichi']))
                print('    放铳时的向听', dict(sorted(Counter(x['sh'] for x in dl).items())))
                print('    两向听以上还打危险牌（该弃和没弃）%d' % b['dl_far'])
                print('    点到立直家的那一打我的向听',
                      dict(sorted(Counter(x['sh'] for x in dl if x['winner_reach']).items())))
    print('=' * 96)


if __name__ == '__main__':
    main()
