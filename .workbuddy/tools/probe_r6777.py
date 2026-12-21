# -*- coding: utf-8 -*-
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time
import types

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS = os.path.join(ROOT, '.workbuddy', 'tools')
sys.path.insert(0, ROOT)
sys.path.insert(0, TOOLS)

import lag_reader as LR

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


def mk_reader(tmp, **kw):
    events = []

    def notify(rec, msg, show):
        events.append((rec, msg, show))
    r = LR.LagReader(log_dir=tmp, notify=notify, **kw)
    return r, events


def base_round(r, tiles, doras=(), my_seat=0):
    r.feed({'type': 'new_round', 'my_seat': my_seat, 'tiles': list(tiles),
            'doras': list(doras), 'bakaze': 'E', 'kyoku': 1, 'honba': 0,
            'left_tile_count': 70})


def lag_cycle(r, dseat, tile, dt, op_types=(), is_replay=False,
              deal_is_replay=False, t0=None, next_seat=None):
    t0 = time.time() if t0 is None else t0
    ns = (dseat + 1) % 4 if next_seat is None else next_seat
    r.feed({'type': 'discard', 'seat': dseat, 'tile': tile, 'ws_ts': t0,
            'op_types': list(op_types), 'is_replay': is_replay})
    return r.feed({'type': 'deal', 'seat': ns, 'tile': '', 'ws_ts': t0 + dt,
                   'left_tile_count': 60, 'is_replay': deal_is_replay})


def main():
    tmp = tempfile.mkdtemp(prefix='lag_probe_')
    try:
        print('== A. 卡顿检测与三类确定性反推 ==')
        r, evs = mk_reader(tmp)
        tiles = ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                 'E', 'E', 'E', 'P']
        base_round(r, tiles, doras=['1m'])
        hit = lag_cycle(r, 1, '1m', 2.2)
        chk('A1 1m seen=3 停顿2.2s → A类命中',
            hit is not None and hit.get('kind') == 'A'
            and hit.get('target_seat') == 2
            and hit.get('inferred_shapes') == [['2m', '3m']]
            and hit.get('danger_tiles') == ['1m', '4m']
            and hit.get('seen') == 3,
            hit and {k: hit.get(k) for k in ('kind', 'target_seat', 'inferred_shapes', 'danger_tiles', 'seen')})
        chk('A2 浮窗/通知文案含 1万已见3 与 23万',
            len(evs) == 1 and evs[0][2] is True
            and '1万已见3' in evs[0][1] and '23万' in evs[0][1],
            evs[0][1] if evs else None)
        rlow, evslow = mk_reader(tmp)
        base_round(rlow, tiles, doras=['1m'])
        hlow = lag_cycle(rlow, 1, '1m', 2.6)
        chk('A5 2.5–3.5s → low_conf 且不推浮窗',
            hlow is not None and hlow.get('low_conf') is True
            and len(evslow) == 1 and evslow[0][2] is False,
            (hlow, evslow))

        rself, evsself = mk_reader(tmp)
        base_round(rself, tiles, doras=['1m'])
        hself = lag_cycle(rself, 0, '1m', 2.2, op_types=[])
        chk('A6 自出牌（discard_seat==my_seat）⇒ 不判卡顿',
            hself is None and len(evsself) == 0,
            (hself, evsself))

        logf = os.path.join(tmp, 'lag_reads_%s.jsonl' % time.strftime('%Y%m%d'))
        chk('A3 JSONL 落盘字段齐全',
            os.path.isfile(logf)
            and all(k in json.loads(open(logf, encoding='utf-8').readline())
                    for k in ('ts', 'game_uuid', 'bakaze', 'kyoku', 'honba',
                              'tiles_left', 'discard_seat', 'my_seat', 'tile',
                              'seen', 'dt', 't_base', 'kind', 'low_conf', 'target_seat',
                              'inferred_shapes', 'danger_tiles')))

        r2, evs2 = mk_reader(tmp)
        base_round(r2, ['9p', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                        'E', 'S', 'W', 'N'], doras=['9p'])
        hit2 = lag_cycle(r2, 1, '9p', 2.2)
        chk('A4 9p seen=3 → 78p 危 6p/9p',
            hit2 is not None and hit2.get('kind') == 'A'
            and hit2.get('inferred_shapes') == [['7p', '8p']]
            and hit2.get('danger_tiles') == ['6p', '9p'],
            hit2)

        r3, evs3 = mk_reader(tmp)
        base_round(r3, ['E', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                        'S', 'W', 'N', 'P'])
        hitb = lag_cycle(r3, 1, 'E', 2.2)
        chk('B1a 字牌 E seen=2 → B1_pon(对子碰)',
            hitb is not None and hitb.get('kind') == 'B1_pon'
            and hitb.get('danger_tiles') == ['E']
            and hitb.get('seen') == 2
            and hitb.get('target_seat') is None,
            hitb)
        chk('B1a seen==2 → 低置信，不推浮窗、不进 assist_dangers',
            hitb is not None and hitb.get('kind') == 'B1_pon'
            and hitb.get('low_conf') is True
            and len(evs3) == 1 and evs3[0][2] is False
            and 'E' not in r3.assist_dangers(),
            (hitb, evs3, r3.assist_dangers()))

        r3b, evs3b = mk_reader(tmp)
        base_round(r3b, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                         'E', 'S', 'P', 'N'])
        hitb1 = lag_cycle(r3b, 1, 'W', 2.2)
        chk('B1b 客风 W seen=1 → B1_pon_or_kan(对子或暗刻)',
            hitb1 is not None and hitb1.get('kind') == 'B1_pon_or_kan'
            and hitb1.get('seen') == 1
            and hitb1.get('danger_tiles') == ['W']
            and hitb1.get('target_seat') is None,
            hitb1)
        chk('B1b 浮窗含「疑似对手藏 2~3 张（保门清/雀头/暗刻，山内活张极薄）」',
            len(evs3b) == 1 and evs3b[0][2] is True
            and '疑似对手藏 2~3 张（保门清/雀头/暗刻，山内活张极薄）' in evs3b[0][1],
            evs3b[0][1] if evs3b else None)

        r3c, evs3c = mk_reader(tmp)
        base_round(r3c, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                         'E', 'E', 'S', 'W'])
        hitb3 = lag_cycle(r3c, 1, 'E', 2.2)
        chk('B1c 字牌 E seen=3 → C类(过水荣和)',
            hitb3 is not None and hitb3.get('kind') == 'C'
            and hitb3.get('seen') == 3
            and hitb3.get('danger_tiles') == ['E'],
            hitb3)

        print('== A2. 上家切数牌排除吃 → B2 确定碰/杠锁定 ==')
        r6, evs6 = mk_reader(tmp)
        base_round(r6, ['5m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                        'E', 'S', 'W', 'N'], my_seat=1)
        hit_b2_1 = lag_cycle(r6, 0, '1m', 2.2, op_types=[])
        chk('B2a 上家切1m seen=1 无吃窗 → B2_pon_or_kan',
            hit_b2_1 is not None and hit_b2_1.get('kind') == 'B2_pon_or_kan'
            and hit_b2_1.get('seen') == 1
            and hit_b2_1.get('danger_tiles') == ['1m']
            and hit_b2_1.get('target_seat') is None,
            hit_b2_1)
        chk('B2a 浮窗含「上家切牌排除吃」与藏牌提示',
            len(evs6) == 1 and evs6[0][2] is True
            and '上家切牌排除吃' in evs6[0][1]
            and '疑似对手藏 2~3 张（保门清/雀头/暗刻，山内活张极薄）' in evs6[0][1],
            evs6[0][1] if evs6 else None)

        r7, evs7 = mk_reader(tmp)
        base_round(r7, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                        'E', 'S', 'W', 'N'], my_seat=1)
        hit_b2_2 = lag_cycle(r7, 0, '1m', 2.5, op_types=[])
        chk('B2b 上家切1m seen=2 无吃窗 → B2_pon',
            hit_b2_2 is not None and hit_b2_2.get('kind') == 'B2_pon'
            and hit_b2_2.get('seen') == 2
            and hit_b2_2.get('danger_tiles') == ['1m']
            and hit_b2_2.get('target_seat') is None,
            hit_b2_2)
        chk('B2b seen==2 → 低置信，不推浮窗、不进 assist_dangers',
            hit_b2_2 is not None and hit_b2_2.get('kind') == 'B2_pon'
            and hit_b2_2.get('low_conf') is True
            and len(evs7) == 1 and evs7[0][2] is False
            and '1m' not in r7.assist_dangers(),
            (hit_b2_2, evs7, r7.assist_dangers()))

        r8, evs8 = mk_reader(tmp)
        base_round(r8, ['1m', '1m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                        'E', 'S', 'W', 'N'], my_seat=1)
        hit_b2_3 = lag_cycle(r8, 0, '1m', 2.2, op_types=[])
        chk('B2c 上家切1m seen=3 无吃窗 → 升级 C 类过水荣和警报',
            hit_b2_3 is not None and hit_b2_3.get('kind') == 'C'
            and hit_b2_3.get('seen') == 3
            and hit_b2_3.get('danger_tiles') == ['1m']
            and hit_b2_3.get('target_seat') is None,
            hit_b2_3)
        chk('B2c C 类 conf=low_conf、不推浮窗但文案正确',
            hit_b2_3 is not None and hit_b2_3.get('conf') == 'low_conf'
            and len(evs8) == 1 and evs8[0][2] is False
            and '过水荣和' in evs8[0][1]
            and '绝张数牌' in evs8[0][1]
            and '绝张字牌' not in evs8[0][1],
            (hit_b2_3, evs8[0][1] if evs8 else None))

        _kam_d1 = LR.analyze_discard('1m', 1, 0, my_seat=1, my_had_op=False)
        _kam_d2 = LR.analyze_discard('1m', 2, 0, my_seat=1, my_had_op=False)
        _kam_d3 = LR.analyze_discard('1m', 3, 0, my_seat=1, my_had_op=False)
        _kam_op = LR.analyze_discard('1m', 1, 0, my_seat=1, my_had_op=True)
        _not_kam = LR.analyze_discard('1m', 1, 0, my_seat=2, my_had_op=False)
        chk('B2d 直接规则：上家+无吃窗三档 + 非上家/有吃窗不误判 B2',
            _kam_d1['kind'] == 'B2_pon_or_kan'
            and _kam_d2['kind'] == 'B2_pon'
            and _kam_d3['kind'] == 'C'
            and _kam_op['kind'] == 'D'
            and _not_kam['kind'] == 'D',
            (_kam_d1['kind'], _kam_d2['kind'], _kam_d3['kind'],
             _kam_op['kind'], _not_kam['kind']))

        r4, evs4 = mk_reader(tmp)
        base_round(r4, ['E', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                        'S', 'W', 'N', 'P'], doras=['E'])
        hitc = lag_cycle(r4, 1, 'E', 2.6)
        chk('C1 字牌 E seen=3 → C类(过水荣和极危)',
            hitc is not None and hitc.get('kind') == 'C'
            and hitc.get('seen') == 3
            and hitc.get('danger_tiles') == ['E'],
            hitc)

        r5, _ = mk_reader(tmp)
        base_round(r5, tiles, doras=['1m'])
        hitd = lag_cycle(r5, 1, '5p', 2.2)
        chk('D1 数牌 seen<=2 → D类 ambiguous 无硬危险牌',
            hitd is not None and hitd.get('kind') == 'D'
            and hitd.get('danger_tiles') == [],
            hitd)

        print('== B. 去噪与假卡顿过滤 ==')
        r, _ = mk_reader(tmp)
        base_round(r, tiles, doras=['1m'])
        h = lag_cycle(r, 1, '1m', 2.5, op_types=[2, 3, 5, 9])
        chk('B1 我方有吃碰杠荣权限(my_had_op) ⇒ 不判卡顿', h is None, h)

        r, _ = mk_reader(tmp)
        base_round(r, tiles, doras=['1m'])
        h = lag_cycle(r, 1, '1m', 7.5)
        chk('B2 dt>7.0s（断线/切屏）⇒ 不判卡顿', h is None, h)

        r, _ = mk_reader(tmp)
        base_round(r, tiles, doras=['1m'])
        h = lag_cycle(r, 1, '1m', 2.5, is_replay=True)
        chk('B3 回放期舍牌(is_replay) ⇒ 不产生 pending/不判卡顿', h is None, h)

        r, _ = mk_reader(tmp)
        base_round(r, tiles, doras=['1m'])
        h = lag_cycle(r, 1, '1m', 2.5, deal_is_replay=True)
        chk('B4 回放期摸牌(deal is_replay) ⇒ 不判卡顿', h is None, h)

        r, _ = mk_reader(tmp)
        base_round(r, tiles, doras=['1m'])
        r.feed({'type': 'discard', 'seat': 1, 'tile': '1m', 'ws_ts': time.time(),
                'op_types': []})
        r.feed({'type': 'sync'})
        h = r.feed({'type': 'deal', 'seat': 2, 'tile': '', 'ws_ts': time.time() + 2.6,
                    'left_tile_count': 60})
        chk('B5 sync 重置 ⇒ 不判卡顿', h is None, h)

        r, _ = mk_reader(tmp)
        base_round(r, tiles, doras=['1m'])
        r.feed({'type': 'discard', 'seat': 1, 'tile': '1m', 'ws_ts': time.time(),
                'op_types': []})
        r.feed({'type': 'meld', 'seat': 2, 'meld_type': 1,
                'tiles': ['1m', '1m', '1m'], 'froms': [2, 2, 1]})
        h = r.feed({'type': 'deal', 'seat': 3, 'tile': '', 'ws_ts': time.time() + 2.6,
                    'left_tile_count': 60})
        chk('B6 舍牌后紧跟 meld ⇒ pending 清空不判卡顿', h is None, h)

        r, _ = mk_reader(tmp)
        base_round(r, ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
                       'E', 'S', 'W', 'P'], doras=['1m'])
        for _ in range(5):
            t0 = time.time()
            lag_cycle(r, 1, '5s', 1.2, t0=t0)
        t0 = time.time()
        h = lag_cycle(r, 1, '1m', 2.2, t0=t0)
        chk('B7 自适应基线 t_base≈1.2 → 2.2s < t_base+1.3(2.5) 不判卡顿',
            h is None and abs(r._t_base() - 1.2) < 0.01,
            (h, r._t_base()))
        h2 = lag_cycle(r, 1, '1m', 2.65, t0=time.time())
        chk('B8 同一基线 → 2.65s >= 2.5s 命中且 t_base 记入记录',
            h2 is not None and abs(h2.get('t_base') - 1.2) < 0.01,
            h2)

        print('== C. Mortal Q 值纠结手软介入钩子 ==')
        spec = importlib.util.spec_from_file_location(
            'main_r6777', os.path.join(ROOT, '日麻记牌器增强版.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        G = mod.CompleteMahjongRecordEnhancedGUI
        MT = mod.MahjongTile
        mod.AKO_ONLY = True
        mod.LAG_Q_GAP = 0.08
        logs = []

        def fake_diag(msg, *a, **k):
            logs.append((k.get('tag'), str(msg)))
        mod.auto_diag = fake_diag

        def mk_gui(q1, q2, top2_tile=('pin', 5), top2_pai='5p',
                   dangers=None, tiles_left=30, ban=None, hand_has_top2=True,
                   shadow_dir=None, overlay_msgs=None):
            g = object.__new__(G)
            g.riichi_players = set()
            g._get_my_abs_seat_num = lambda: 0
            g._ako_take_answer = lambda: '1万'
            ranked = [
                {'moves': [{'type': 'dahai', 'actor': 0, 'pai': '1m'}], 'score': q1},
                {'moves': [{'type': 'dahai', 'actor': 0, 'pai': top2_pai}], 'score': q2},
            ]
            g._ako_answer = {'pai': '1m', 'cn': '1万', 'reach': False,
                             'ranked': ranked}
            g._auto_epoch = 50
            g._kuikae_ban = ban
            g.tiles_left = tiles_left
            g.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'E')
            hand = [MT('man', 1), MT('man', 4)]
            if hand_has_top2:
                hand.append(MT(top2_tile[0], top2_tile[1]))
            g.player_hands = {'E': hand}
            d = dict(dangers) if dangers is not None else {'1m': 'A:下家有23万搭子(已副露)'}
            lr_stub = types.SimpleNamespace(assist_dangers=lambda: d)
            if shadow_dir:
                lr_stub.log_dir = shadow_dir
                lr_stub.game_uuid = 'probe-shadow-uuid'
                lr_stub.bakaze = 'E'
                lr_stub.kyoku = 1
                lr_stub.honba = 0
            g._lag_reader = lr_stub
            if overlay_msgs is not None:
                g.mini_overlay = types.SimpleNamespace(
                    is_visible=lambda: True,
                    update_log=lambda m: overlay_msgs.append(m))
            else:
                g.mini_overlay = None
            cand1 = {'tile': MT('man', 1), 'danger_score': 2}
            cand2 = {'tile': MT(top2_tile[0], top2_tile[1]), 'danger_score': 2}
            results = [cand1, cand2]
            return g, results

        mod.LAG_ASSIST = False
        logs.clear()
        _ov1 = []
        g, results = mk_gui(0.50, 0.45, shadow_dir=tmp, overlay_msgs=_ov1)
        tr = [results[0]]
        ok = g._ako_apply_final(tr, results)
        chk('C1 默认 LAG_ASSIST=0 ⇒ 不改牌，仅影子日志',
            ok is True and tr[0] is results[0]
            and any('影子命中（未启用）' in m for _, m in logs),
            (ok, tr[0]['tile'], logs[-1:] ))
        chk('C1a 影子命中行推浮窗日志区（小字 update_log，非大字弹窗）',
            len(_ov1) == 1
            and _ov1[0].startswith('⏱ 影子命中：')
            and 'Top1 1万' in _ov1[0] and '可换 5筒' in _ov1[0]
            and 'ΔQ=0.050' in _ov1[0],
            _ov1)
        sfile = os.path.join(tmp, 'lag_shadow_%s.jsonl' % time.strftime('%Y%m%d'))
        srec = json.loads(open(sfile, encoding='utf-8').readline()) if os.path.isfile(sfile) else {}
        chk('C1b 影子命中结构化落盘 lag_shadow_YYYYMMDD.jsonl',
            srec.get('game_uuid') == 'probe-shadow-uuid'
            and srec.get('top1_cn') == '1万'
            and srec.get('top2_cn') == '5筒'
            and abs(float(srec.get('delta') or 0) - 0.05) < 1e-6
            and srec.get('assist_enabled') is False
            and srec.get('switched') is False,
            srec)

        mod.LAG_ASSIST = True
        logs.clear()
        g, results = mk_gui(0.50, 0.45, shadow_dir=tmp)
        tr = [results[0]]
        ok = g._ako_apply_final(tr, results)
        chk('C2 LAG_ASSIST=1 且 ΔQ=0.05<=0.08 ⇒ 切换 Top2(5筒)',
            ok is True and tr[0] is results[1]
            and g._ako_answer.get('pai') == '5p'
            and any('纠结手避卡顿' in m for _, m in logs),
            (ok, tr and str(tr[0]['tile']), g._ako_answer.get('pai'), logs[-1:]))
        _slines = [json.loads(x) for x in open(sfile, encoding='utf-8') if x.strip()]
        chk('C2b 启用切换也写入 lag_shadow（switched=True/assist_enabled=True）',
            len(_slines) >= 2
            and _slines[-1].get('assist_enabled') is True
            and _slines[-1].get('switched') is True
            and _slines[-1].get('top1_pai') == '1m'
            and _slines[-1].get('top2_pai') == '5p',
            _slines[-1] if _slines else {})

        logs.clear()
        g, results = mk_gui(0.50, 0.30)
        tr = [results[0]]
        ok = g._ako_apply_final(tr, results)
        chk('C3 ΔQ=0.20>0.08 ⇒ 尊重 Mortal 不改牌',
            ok is True and tr[0] is results[0]
            and not any('纠结手避卡顿' in m or '影子命中' in m for _, m in logs),
            (ok, str(tr[0]['tile']), logs))

        logs.clear()
        g, results = mk_gui(0.50, 0.45, ban={'epoch': 50, 'suit': 'pin', 'value': 5})
        tr = [results[0]]
        ok = g._ako_apply_final(tr, results)
        chk('C4 Top2 撞食替禁打 ⇒ 不改牌（食替优先拦截）',
            ok is True and tr[0] is results[0]
            and not any('纠结手避卡顿' in m for _, m in logs),
            (ok, str(tr[0]['tile'])))

        logs.clear()
        g, results = mk_gui(0.50, 0.45, dangers={'9s': 'A:x'})
        tr = [results[0]]
        ok = g._ako_apply_final(tr, results)
        chk('C5 Top1 未命中卡顿高危牌 ⇒ 不改牌',
            ok is True and tr[0] is results[0],
            str(tr[0]['tile']))

        logs.clear()
        g, results = mk_gui(0.50, 0.45, tiles_left=36)
        tr = [results[0]]
        ok = g._ako_apply_final(tr, results)
        chk('C6 tiles_left>35（非中终盘）⇒ 不介入/不影子',
            ok is True and tr[0] is results[0]
            and not any('影子命中' in m or '纠结手避卡顿' in m for _, m in logs),
            (str(tr[0]['tile']), logs))

        logs.clear()
        g, results = mk_gui(0.50, 0.45, top2_tile=('sou', 2), top2_pai='2s',
                            hand_has_top2=False)
        tr = [results[0]]
        ok = g._ako_apply_final(tr, results)
        chk('C7 Top2 不在手里 ⇒ 不改牌',
            ok is True and tr[0] is results[0],
            str(tr[0]['tile']))

        logs.clear()
        g, results = mk_gui(0.50, 0.45,
                            dangers={'1m': 'A:x', '5p': 'A:y'})
        tr = [results[0]]
        ok = g._ako_apply_final(tr, results)
        chk('C8 Top2 也命中卡顿高危牌 ⇒ 不改牌',
            ok is True and tr[0] is results[0],
            str(tr[0]['tile']))

        print('== D. 拦截器 ws_ts / is_replay 埋点 ==')
        spec2 = importlib.util.spec_from_file_location(
            'ic_r6777', os.path.join(ROOT, 'majsoul_interceptor.py'))
        ic = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(ic)
        payload = ic._pb_uint_field(1, 1) + ic._pb_bytes_field(2, b'1m')
        proto = (ic._pb_uint_field(1, 5)
                 + ic._pb_bytes_field(2, b'ActionDiscardTile')
                 + ic._pb_bytes_field(3, payload))
        t_before = time.time()
        res = ic.extract_game_data(
            {'msg_type': ic.MSG_KIND_NOTICE, 'method': 'lq.ActionPrototype',
             'data': proto, 'msg_index': 9}, action_data_obfuscated=False)
        chk('D1 实时帧 extract_game_data 带 ws_ts（解析当下）且 is_replay=False',
            isinstance(res, dict) and res.get('type') == 'discard'
            and isinstance(res.get('ws_ts'), float)
            and t_before <= res['ws_ts'] <= time.time() + 0.5
            and res.get('is_replay') is False,
            res and {k: res.get(k) for k in ('type', 'seat', 'tile', 'ws_ts', 'is_replay')})
        res2 = ic.extract_game_data(
            {'msg_type': ic.MSG_KIND_NOTICE, 'method': 'lq.ActionPrototype',
             'data': proto, 'msg_index': None, '__replay__': True},
            action_data_obfuscated=False)
        chk('D2 回放/restore 帧标 is_replay=True',
            isinstance(res2, dict) and res2.get('is_replay') is True,
            res2 and res2.get('is_replay'))

        if FAILS:
            print('PROBE_R6777: %d FAILED: %s' % (len(FAILS), FAILS))
            sys.exit(1)
        print('PROBE_R6777: ALL PASS')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
