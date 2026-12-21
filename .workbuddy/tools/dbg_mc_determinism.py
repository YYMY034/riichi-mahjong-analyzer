# -*- coding: utf-8 -*-
"""MC 确定性核查：同一快照重复算，AUC 是否稳定。

疑惑：proto_bayes_v2 与 proto_bayes_v3 用的是同一份 26 个回放文件、
同一批 48 个立直荣和事件，但 MC 臂的 AUC 分别是 0.747 与 0.713。
同一算法同一输入不该出现这个差 —— 要么有非确定性，要么有超时安全阀
在负载不同时把 tables 整套丢弃（budget*2.5 = 3.0s）。

本脚本：
  C1 对每个快照连算 3 次，比较 p_ron 是否逐字节一致
  C2 记录每次 _mc_get_tables 的 elapsed，看有没有逼近 3.0s 安全阀
  C3 看 tables 是否为空（空 = 回落启发式 = MC 臂其实不是 MC）
"""

import collections
import glob
import os
import sys
import time

ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'tools'))

import replay_danger_calibration as H  # noqa: E402

ALL = [(s, v) for s in ('man', 'pin', 'sou') for v in range(1, 10)] + \
      [('honor', v) for v in range(1, 8)]


def collect():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'logs', 'replay_202610*.json'))):
        try:
            rounds = H.parse_rounds(f, want=('warn', 'mine', 'ron'))
        except Exception:
            continue
        for rd in rounds:
            for o in rd.obs:
                if o.get('kind') != 'ron' or o.get('is_tsumo'):
                    continue
                wa = o.get('winner')
                if wa is None or wa == rd.my_seat:
                    continue
                snap = o['snap']
                if wa not in (snap.get('riichi') or set()):
                    continue
                out.append((snap, rd.pos_of(wa)))
    return out


def run_once(snap, wpos):
    g = H.build_engine(snap)
    my_pos = g.turn_manager.get_my_position()
    t0 = time.time()
    g._mc_get_tables(force=True)
    el = time.time() - t0
    tab = (g._mc_cache or {}).get('tables') or {}
    tbl = tab.get(wpos) or {}
    kc = g._get_known_used_counter(my_pos)
    prof = g._read_opponent_profile(wpos)
    d = {(t.suit, t.value if t.value else 5):
         g._danger_against(t, prof, kc) for t in H._all_kinds(g)}
    return {
        'elapsed': el,
        'n_tables': len(tab),
        'has_pos': bool(tbl),
        'p_ron': dict(tbl.get('p_ron') or {}),
        'danger': d,
    }


def main():
    ev = collect()
    print('立直荣和事件 %d' % len(ev))
    differ = 0
    empty_tbl = 0
    slow = 0
    els = []
    per_el = []
    for i, (snap, wpos) in enumerate(ev[:20]):
        runs = [run_once(snap, wpos) for _ in range(3)]
        els.append(runs[0]['elapsed'])
        per_el.append((runs[0]['elapsed'], runs[0]['n_tables'], runs[0]['has_pos'],
                       len(runs[0]['p_ron'])))
        if not runs[0]['n_tables']:
            empty_tbl += 1
        if runs[0]['elapsed'] > 1.5:
            slow += 1
        if not (runs[0]['p_ron'] == runs[1]['p_ron'] == runs[2]['p_ron']):
            differ += 1
            print('  [#%d] p_ron 三次不一致: %d/%d/%d 项'
                  % (i, len(runs[0]['p_ron']), len(runs[1]['p_ron']),
                     len(runs[2]['p_ron'])))
        if not (runs[0]['danger'] == runs[1]['danger'] == runs[2]['danger']):
            differ += 1
            print('  [#%d] danger 三次不一致' % i)

    print('\n[C1] 前 20 个事件重算 3 次: 不一致 %d 处' % differ)
    print('[C2] elapsed  最大 %.2fs  中位 %.2fs  >1.5s 的有 %d/%d'
          % (max(els), sorted(els)[len(els) // 2], slow, len(els)))
    print('[C3] tables 为空（=MC 臂其实回落启发式）: %d/%d'
          % (empty_tbl, len(els)))
    print('\n逐事件: elapsed | n_tables | has_pos | p_ron项数')
    for e, nt, hp, np_ in per_el:
        flag = '  <<< 空表' if nt == 0 else ('' if np_ else '  <<< 该家无 p_ron')
        print('   %5.2fs  %d  %-5s  %2d%s' % (e, nt, hp, np_, flag))


if __name__ == '__main__':
    main()
