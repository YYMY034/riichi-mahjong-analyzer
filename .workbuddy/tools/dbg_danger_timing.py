# -*- coding: utf-8 -*-
"""验证:危险行记录的是"分析时"状态(手牌14张、我方河少一张)还是"行出现时"状态。"""
import os
import sys
import glob
import copy
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import replay_danger_calibration as R  # noqa: E402

ROOT = R.ROOT


def tile_cn(t):
    H = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
    if t.suit == 'honor':
        return H.get(t.value, '?')
    return '%d%s' % (t.value, {'man': '万', 'pin': '筒', 'sou': '条'}[t.suit])


def variant_a(snap):
    """行出现时状态:手牌13,我方河含刚打的那张。"""
    return copy.deepcopy(snap)


def variant_b(snap):
    """分析时状态:把我方最后一张舍牌收回手牌(手牌14,我方河少1)。"""
    s = copy.deepcopy(snap)
    my = s['my_seat']
    rv = s['discards'].get(my)
    if rv:
        back = rv.pop()
        s['hand'] = list(s['hand']) + [back]
    return s


def run(tag, snap, tile):
    got, pos, per = R.compute_danger(snap, tile, use_mc=True)
    hg, hp, hper = R.compute_danger(snap, tile, use_mc=False)
    print('   [%s] hand=%d my_river=%d  MC=%s@%s %s | 启发=%s@%s %s'
          % (tag, len(snap['hand']),
             len(snap['discards'].get(snap['my_seat'], [])), got, pos, per,
             hg, hp, hper))
    return got, pos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stamp', default='')
    ap.add_argument('--limit-files', type=int, default=3)
    a = ap.parse_args()
    paths = sorted(glob.glob(os.path.join(ROOT, 'logs/replay_2026*.json')))
    if a.limit_files:
        paths = paths[:a.limit_files]
    rounds = []
    for p in paths:
        rounds.extend(R.parse_rounds(p))
    for ob in [o for r in rounds for o in r.obs if o['kind'] == 'warn']:
        if a.stamp and not ob['stamp'].startswith(a.stamp):
            continue
        print('=' * 66)
        print('%s tile=%s log=%s@%s' % (ob['stamp'], tile_cn(ob['tile']),
                                        ob['level'], ob['pos_cn']))
        run('A 行出现时', variant_a(ob['snap']), ob['tile'])
        run('B 分析时  ', variant_b(ob['snap']), ob['tile'])


if __name__ == '__main__':
    main()