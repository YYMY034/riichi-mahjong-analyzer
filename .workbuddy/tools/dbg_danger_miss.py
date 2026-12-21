# -*- coding: utf-8 -*-
"""诊断 replay_danger_calibration 的保真度缺口:打印还原快照 + 每家危险度。"""
import os
import sys
import glob
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import replay_danger_calibration as R  # noqa: E402

ROOT = R.ROOT

SUIT_S = {'man': 'm', 'pin': 'p', 'sou': 's', 'honor': 'z'}
HONOR_S = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}


def tile_cn(t):
    if t is None:
        return '?'
    if t.suit == 'honor':
        return HONOR_S.get(t.value, '?')
    return '%d%s' % (t.value, {'man': '万', 'pin': '筒', 'sou': '条'}[t.suit])


def codes(tiles):
    return ['%s%s' % (('0' if (t.suit != 'honor' and t.value == 5) else t.value),
                      SUIT_S[t.suit]) for t in tiles]


def dump_snap(snap):
    n = 3 if snap['is_sanma'] else 4
    print('  my_seat=%s my_wind=%s dealer=%s n=%d' %
          (snap['my_seat'], snap['my_wind'], snap['dealer'], n))
    print('  dora=%s  riichi=%s  hand(%d)=%s' %
          ([tile_cn(t) for t in snap['dora']], sorted(snap['riichi']),
           len(snap['hand']), codes(snap['hand'])))
    for s in sorted(snap['discards']):
        print('    disc seat%d(=%s) n=%d  %s' %
              (s, R.pos_name_of(s, snap['dealer'], n),
               len(snap['discards'][s]), codes(snap['discards'][s])))
    for s in sorted(snap['melds']):
        ms = [tile_cn(m['tiles'][0]) + 'x%d' % len(m['tiles'])
              for m in snap['melds'][s]]
        print('    meld seat%d(=%s) %s' %
              (s, R.pos_name_of(s, snap['dealer'], n), ms))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stamp', default='')
    ap.add_argument('--limit-files', type=int, default=3)
    ap.add_argument('--tile', default='')
    a = ap.parse_args()

    paths = sorted(glob.glob(os.path.join(ROOT, 'logs/replay_2026*.json')))
    if a.limit_files:
        paths = paths[:a.limit_files]
    all_rounds = []
    for p in paths:
        all_rounds.extend(R.parse_rounds(p))

    targets = [o for r in all_rounds for o in r.obs
               if o['kind'] == 'warn'
               and (not a.stamp or o['stamp'].startswith(a.stamp))]
    if a.tile:
        targets = [o for o in targets if tile_cn(o['tile']) == a.tile]
    print('[i] 命中 %d 条' % len(targets))
    for ob in targets:
        print('=' * 66)
        print('stamp=%s tile=%s log_level=%s log_pos=%s'
              % (ob['stamp'], tile_cn(ob['tile']), ob['level'], ob['pos_cn']))
        dump_snap(ob['snap'])
        for use_mc in (True, False):
            got, gotpos, per = R.compute_danger(ob['snap'], ob['tile'],
                                                use_mc=use_mc)
            print('  [%s] got=%s at %s' % ('MC' if use_mc else '启发', got, gotpos))
        g = R.build_engine(ob['snap'])
        my_pos = g.turn_manager.get_my_position()
        kc = g._get_known_used_counter(my_pos)
        per2 = g._evaluate_tile_danger_by_opponent(ob['tile'], kc)
        print('  per(pos键)=%s  my_pos=%s' % (per2, my_pos))
        print('  rel_map=%s' % (g.turn_manager.get_relative_positions(),))
        print('  turn_manager.player_wind=%s' % g.turn_manager.player_wind)


if __name__ == '__main__':
    main()