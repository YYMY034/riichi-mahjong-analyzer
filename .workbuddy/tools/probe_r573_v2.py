# -*- coding: utf-8 -*-
"""探针 v2：复用 own_discard_review 的已验证夹具，重放指定决策点

用户诉求：验证 `_keep2_safe` 改用 `_apply`（6/8）而非 `_EXTREME_DANGER`(9)
之后，Top1 是否会换成一张**真正安全**的牌。

输出每个决策点的全候选表：牌 / danger / 守门判 safe|dead / 总分 / 向听Δ
"""
import sys
import os
import json
import glob
import importlib.util

sys.stdout.reconfigure(encoding='utf-8')
BASE = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, BASE)
sys.path.insert(0, os.path.join(BASE, '.workbuddy', 'tools'))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


ODR = _load('odr', os.path.join(BASE, '.workbuddy', 'tools',
                                'own_discard_review.py'))
mod = ODR.load_module()
MT = mod.MahjongTile
G = mod.CompleteMahjongRecordEnhancedGUI

import tkinter as tk

root = tk.Tk()
root.withdraw()

TARGETS = ['20261027_13242']


def run_one(fp):
    evs = [json.loads(l) for l in open(fp, encoding='utf-8') if l.strip()]
    seat = None
    for e in evs:
        if e.get('type') == 'start_kyoku':
            best, bs = -1, 0
            for pid, th in enumerate(e.get('tehais') or []):
                v = sum(1 for x in th if x != '?')
                if v > best:
                    best, bs = v, pid
            seat = bs
            break
    if seat is None:
        return

    snaps = ODR.build_state(evs, seat, MT, mod)
    print()
    print('▓ %s  座位=%s  决策点=%d'
          % (os.path.basename(fp), seat, len(snaps)))

    for sn in snaps:
        if len(sn['hand']) != 14:
            continue
        try:
            g = G.__new__(G)
            tm = ODR.MockTurnManager(sn['my_wind_cn'])
            tm._pos = {'东': 'east', '南': 'south',
                       '西': 'west', '北': 'north'}[sn['my_wind_cn']]
            g.turn_manager = tm
            g.root = root
            pos = tm._pos
            g.player_hands = {k: [] for k in ('east', 'south', 'west', 'north')}
            g.player_melds = {k: [] for k in ('east', 'south', 'west', 'north')}
            g.public_discards = {k: list(sn['discards'].get(s, []))
                                 for s, k in ODR._SEAT_KEY.items()}
            g.player_hands[pos] = list(sn['hand'])
            g.player_melds[pos] = [dict(m) for m in sn['melds']]
            g.round_wind_var = tk.StringVar(value=sn['bakaze_cn'])
            g.player_wind_var = tk.StringVar(value=sn['my_wind_cn'])
            g.is_dealer_var = tk.BooleanVar(value=bool(sn['is_dealer']))
            g.current_dora_indicators = list(sn['dora'])
            g.is_sanma = False
            g.mini_overlay = None
            g.riichi_players = {ODR._SEAT_KEY[s] for s in sn['riichi']}
            g._is_my_turn = True
            g._analysis_thread = None
            g._last_hand_snapshot = None
            g._analysis_loading_active = False
            g.tiles_left = sn['tiles_left']
            g.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}
            g._kyuushu_available = False
            g._kyuushu_seen = False
            g._kyuushu_stamp = 0.0
            g.root.after = lambda ms, func=None, *a: (func(*a) if func else None)
            g._stop_analysis_loading = lambda: None
            g._update_work_log = lambda msg: None
            g._stop_meld_flash = lambda: None
            g._start_mini_meld_flash = lambda *a, **kw: None
            g.analysis_text = tk.Text(root)
            g.rec_text = tk.Text(root)
            g.rec_highlight_lbl = tk.Label(root)
            g.work_log_text = tk.StringVar()

            cap = {}

            def _wrap(results, *a, **kw):
                cap['rows'] = [dict(r) for r in results]
                cap['args'] = a
                return orig_guard(results, *a, **kw)

            orig_guard = g._apply_danger_guard
            g._apply_danger_guard = _wrap
            g._smart_discard_analysis_core()

            rows = cap.get('rows') or []
            if not rows:
                continue
            args = cap.get('args') or ()
            riichi_now = bool(args[0]) if args else False
            base_sh = args[2] if len(args) > 2 else 0
            thr = (8 if int(base_sh) <= 0 else 6) if riichi_now else 8
            tl = sn['tiles_left']
            if 0 < tl <= 12:
                thr = min(thr, 6)

            print()
            print('  ── 摸=%s 巡?/牌山%d 立直=%s 阈值=%d ──'
                  % (sn['tsumo_pai'], tl, riichi_now, thr))
            print('     %-5s %7s %8s %7s %7s %s'
                  % ('牌', 'danger', '总分', '向听Δ', '判定', '新判据下'))
            rows_sorted = sorted(rows, key=lambda r: float(
                r.get('total_score', 0) or 0))
            for r in rows_sorted[:8]:
                try:
                    dv = G._danger_of_result(r, riichi_now)
                except Exception:
                    dv = r.get('danger_score', 0)
                flag = 'safe' if dv < thr else 'dead'
                newok = '✓安全' if dv < thr else '✗'
                print('     %-5s %7s %8.1f %7s %7s %s'
                      % (r.get('tile'), dv,
                         float(r.get('total_score', 0) or 0),
                         r.get('shanten_change', 0), flag, newok))
        except Exception as ex:
            import traceback
            print('  [skip] %s' % ex)
            traceback.print_exc()


for t in TARGETS:
    for fp in sorted(glob.glob('logs/mjai/*%s*.mjson' % t)):
        run_one(fp)

root.destroy()
print()
print('=' * 84)
print('判定说明：')
print('  safe = danger < 守门阈值(6/8)  ⇒ 这才是真正的"安全候选"')
print('  dead = danger >= 阈值          ⇒ 按守门定义应垫后')
print('  当前代码把 "不在极端档(>=9)" 当成安全 ⇒ 危险度 6~8 的牌被误当安全')
