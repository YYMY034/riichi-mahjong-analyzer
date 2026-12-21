# -*- coding: utf-8 -*-
"""立直 / 副露 的**规则审计**：引擎的判断和 Mortal 差多少、差在哪、值多少点。

★★ 为什么是「审计」而不是「训头」★★
Mortal 的 review 里，立直/副露决策本来就有 q 值，而且结构非常干净：
    reach 决策：候选 = [reach, dahai, dahai, ...]
                ⇒ 立直 vs 打某张，可以直接比 q
    pon   决策：候选 = [none, daiminkan, pon, ...]
    chi   决策：候选 = [none, chi, ...]
                ⇒ 鸣牌 vs 过，也可以直接比 q
实测规模：立直 234 / 碰 531 / 吃 864 / 明杠 31 = 1660 个决策点。

但**训头需要每类的样本量足够**（立直 234 个，正样本 155 个，
分 5 折后每折只有 30 个正例 —— 训不动）。而且这些决策的收益量级
远大于打牌（立直均值 +1.58，单个决策就能顶几十个打牌决策的损失），
**规则里的一条阈值错了，比模型少学 1% 严重得多**。

所以先做审计：引擎在哪些点上和 Mortal 不一致、不一致的代价有多大、
有没有系统性偏向（比如「永远不敢立直」）。审计结果决定下一步是
改规则还是训头 —— 而不是先花一周训一个 234 样本的头。

★★ 怎么拿到引擎的判断★★
立直：`bb.decide()` 的 `verdict` 就是引擎那条「🎲 立直判断 [✅推荐立直]」，
      首字符 ✅ / ⚠️ / ❌ / 📌 即四档裁决。
副露：`bb.meld_decide()` 直接调 `_analyze_meld_opportunities()`，
      与浮窗/大字位**同一个**函数，返回 'pon' / 'chi' / 'kan' / None。

★★ 状态重建的关键点★★
· 立直决策：发生在**我自己**的 dahai 事件之前（手里 14 张）。
· 副露决策：发生在**别家**的 dahai 事件**之后**（牌已进牌河才能被鸣）。
  所以副露快照要把这张牌算进牌河，且 `concealed` 是我当时的手牌（13−3k 张）。
· 座位口径：mjai 的 actor 要按 `(actor − dealer) % 4` 折成方位名，
  与 replay_export 完全一致 —— 这条错了整个防守通道会静默失效。

用法：
  python audit_reach_meld.py --limit 0        # 全部（约 15 分钟）
  python audit_reach_meld.py --limit 40       # 先跑 40 局看口径对不对
"""
import argparse
import glob
import json
import os
import sys
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(TOOLS))
sys.path.insert(0, HERE)
sys.path.insert(0, TOOLS)

from replay_export import (MJAI_DIR, detect_layout, iter_game_events,  # noqa: E402
                           load_review, parse_pai)

_SEATNAME = ('east', 'south', 'west', 'north')
_BAKAZE = {'E': '东', 'S': '南', 'W': '西', 'N': '北'}


def parse_reach_verdict(v):
    """从 `🎲 立直判断 [<裁决>] <理由…>` 里取方括号内的裁决。

    ★为什么不能看首字符★
    2026-10-28 那版写的是 `v.startswith('✅')`，而 `v` 恒以 `'🎲'` 开头
    ⇒ 判断恒为 False ⇒ **116 个立直决策点全部被记成 'no'**，
    得出「引擎 116/116 全判不立直、漏立直 79 个」的假结论。
    真实情况是其中 78 个明确 `[✅推荐立直]`。

    ★为什么取方括号而不是全文搜 ✅★
    有的行同时含两种标记，例如
    `🎲 立直判断 [✅推荐立直] ⚠️ 宣言牌 5条 在对家的待牌清单里排第 1 位` ——
    裁决是方括号里的那个，`⚠️` 只是附带的风险提示。
    """
    v = str(v or '')
    if not v:
        return 'empty'
    i = v.find('立直判断')
    if i < 0:
        # 没有立直判断行 ⇒ 引擎的立直模块根本没触发（不是"判断为不立直"）
        return 'empty'
    j = v.find('[', i)
    k = v.find(']', j) if j >= 0 else -1
    core = v[j + 1:k] if (j >= 0 and k > j) else v[i:]
    if '✅' in core:
        return 'yes'
    if '⚠️' in core:
        return 'maybe'
    return 'no'


def grab_cands(bb, terms, aux_keys, k=2):
    """取引擎本次决策的候选块（含 phi / aux / total_score），用于训练。

    `bb.app._last_candidates` 是 `_smart_discard_analysis_core()` 留下的
    **重排前**候选，与 `replay_export` 用的是同一个字段 —— 所以这里的特征
    与 `real_v5.npz` 的 37+6 布局逐位同构，可以直接拼 87 维。
    """
    cs = getattr(getattr(bb, 'app', None), '_last_candidates', None) or []
    out = []
    for c in cs[:k]:
        phi = c.get('phi') or {}
        out.append({
            'phi': [float(phi.get(t, 0.0) or 0.0) for t in terms],
            'aux': [float(c.get(a) or 0.0) for a in aux_keys],
            'ts': float(c.get('total_score') or 0.0),
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--skip', type=int, default=0)
    ap.add_argument('--out', default='buffer/reach_meld_audit.json')
    # ★看门狗★ 2026-10-28 那次全量跑在第 380 局之后**静默挂死**
    # （CPU 停在 82s、日志不再前进、进程不退）。原因多半是引擎里某条
    # 路径弹了模态框 / 卡在某个 Event.wait，而 worker 是 daemon 线程，
    # 主线程的 mainloop 还在转 ⇒ 谁都退不出来。
    # 加看门狗后：只要 `--idle` 秒内没有新决策，就把**已经收到的**行
    # 落盘再 `os._exit`，损失只剩那 1 局，不用重跑几十分钟。
    ap.add_argument('--idle', type=float, default=90.0)
    args = ap.parse_args()

    os.environ['ZSMJ_NO_LOCK'] = '1'
    rev = load_review()
    files = sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson')))
    if args.skip:
        files = files[args.skip:]
    if args.limit:
        files = files[:args.limit]
    print('牌谱 %d 个（skip=%d）' % (len(files), args.skip))

    import bb_sim2 as S
    mod = S.load_mod()
    T = mod.MahjongTile
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    bb = S.BlackBox(mod, GUI)
    terms = list(mod.SCORE_TERMS)
    aux_keys = ('gs_good', 'good_shape_rate', 'advance_count',
                'shanten_change', 'danger_score', 'meld_read')
    print('特征 %d 项 + aux %d 项' % (len(terms), len(aux_keys)))

    def to_tile(code):
        p = parse_pai(code)
        if p is None:
            return None
        try:
            return T(p[0], p[1])
        except Exception:
            try:
                return T(suit=p[0], value=p[1])
            except Exception:
                return None

    rows = []          # 每个决策一行
    stat = {'games': 0, 'reach': 0, 'meld': 0, 'err': 0}
    t0 = time.time()
    beat = {'t': time.time(), 'game': '', 'hang': None}

    def dump(reason):
        """把已收到的行落盘（看门狗 / 正常结束共用）。"""
        op = args.out if os.path.isabs(args.out) else os.path.join(HERE,
                                                                   args.out)
        tmp = op + '.tmp'
        json.dump(rows, open(tmp, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        os.replace(tmp, op)          # 原子替换，避免半截 JSON
        print('\n[%s] 落盘 %d 条 → %s' % (reason, len(rows), op))
        return op

    def run():
        for path in files:
            name = os.path.splitext(os.path.basename(path))[0]
            rec = rev.get(name)
            if not rec:
                continue
            pos_map, my_seat = detect_layout(path, rec)

            # ---- 从 review 抽出「立直决策」和「副露决策」 ----
            reach_at = {}     # dahai_ev_i -> dict
            meld_at = {}      # dahai_ev_i -> dict
            for r in rec:
                ev_i = pos_map.get(int(r.get('idx', -1)))
                if ev_i is None:
                    continue
                cs = r.get('candidates') or []
                tys = {c.get('type') for c in cs}

                def qmax(t):
                    v = [float(c.get('q') or 0.0) for c in cs
                         if c.get('type') == t]
                    return max(v) if v else None

                if int(r.get('trigger_actor', -1)) == int(r.get('seat', -1)):
                    if 'reach' in tys and 'dahai' in tys:
                        qr, qd = qmax('reach'), qmax('dahai')
                        if qr is not None and qd is not None:
                            reach_at[ev_i] = {'qr': qr, 'qd': qd,
                                              'seat': int(r['seat'])}
                else:
                    qn = qmax('none')
                    qp = qmax('pon')
                    qc = qmax('chi')
                    qk = qmax('daiminkan')
                    if (qp is not None or qc is not None) and qn is not None:
                        meld_at[ev_i] = {'qn': qn, 'qp': qp, 'qc': qc,
                                         'qk': qk,
                                         'pai': r.get('trigger_pai'),
                                         'src': int(r.get('trigger_actor', -1)),
                                         'seat': int(r.get('seat', -1))}
            if not reach_at and not meld_at:
                continue

            # ---- 走一遍事件，在决策点重建状态并问引擎 ----
            hand, discards = [], {0: [], 1: [], 2: [], 3: []}
            melds = {0: [], 1: [], 2: [], 3: []}
            riichi, dora = set(), []
            dealer, bakaze = 0, 'E'
            dahai_idx = -1
            for ev in iter_game_events(path):
                t = ev.get('type')
                if t == 'start_kyoku':
                    hand = []
                    discards = {0: [], 1: [], 2: [], 3: []}
                    melds = {0: [], 1: [], 2: [], 3: []}
                    riichi = set()
                    dealer = int(ev.get('oya') or 0)
                    bakaze = ev.get('bakaze') or 'E'
                    dm = ev.get('dora_marker')
                    dora = [dm] if dm else []
                    th = ev.get('tehais') or []
                    if my_seat < len(th):
                        hand = [x for x in th[my_seat] if x != '?']
                    continue
                if t == 'end_kyoku':
                    hand = []
                    continue
                if t == 'tsumo':
                    act = int(ev.get('actor', -1))
                    pai = ev.get('pai')
                    if act == my_seat and pai and pai != '?':
                        hand.append(pai)
                    continue
                if t == 'reach_accepted':
                    riichi.add(int(ev.get('actor', -1)))
                    continue
                if t in ('pon', 'chi', 'daiminkan', 'ankan'):
                    a = int(ev.get('actor', -1))
                    melds[a].append({'type': t if t != 'daiminkan' else 'kan',
                                     'pai': ev.get('pai'),
                                     'consumed': list(ev.get('consumed') or [])})
                    # ★我方副露必须把手牌里被吃/碰/杠的牌扣掉★
                    # 2026-10-28 修：原来这里只往 `melds` 里塞，不碰 `hand`
                    # ⇒ 第一次副露之后，`hand` 永远比真实暗手多 3 张
                    # （实测 1029 条副露决策里有 154 条 `n_hand` 是 12/11/10，
                    # 而正确的应是 10/7/4）⇒ 传给引擎的是"掺着已副露牌的
                    # 13 张"，`_analyze_meld_opportunities` 看到的形状是假的，
                    # 召回率会被系统性低估。
                    if a == my_seat:
                        for c in (ev.get('consumed') or []):
                            for k2, x in enumerate(hand):
                                if (x == c
                                        or x.replace('r', '')
                                        == str(c).replace('r', '')):
                                    hand.pop(k2)
                                    break
                    continue
                if t == 'dora':
                    dm = ev.get('dora_marker')
                    if dm:
                        dora.append(dm)
                    continue
                if t != 'dahai':
                    continue

                dahai_idx += 1
                act = int(ev.get('actor', -1))
                pai = ev.get('pai')
                is_me = (act == my_seat)
                if not pai:
                    continue

                _dl = dealer

                def wind_of(a):
                    return _SEATNAME[(int(a) - _dl) % 4]

                def key(s):
                    return wind_of(s)

                seat_name = wind_of(my_seat)
                riichi_names = [_SEATNAME[s] for s in riichi if 0 <= s < 4]

                def snap_state(include_this_discard):
                    dd = {k: list(v) for k, v in discards.items()}
                    if include_this_discard:
                        dd[act] = dd.get(act, []) + [pai]
                    pub = {}
                    for s in range(4):
                        lst = []
                        for c in dd.get(s, []):
                            tt = to_tile(c)
                            if tt is not None:
                                lst.append(tt)
                        pub[key(s)] = lst
                    ml = {}
                    for s in range(4):
                        arr = []
                        for m in melds.get(s, []):
                            base = to_tile(m.get('pai'))
                            cons = [tc for tc in (to_tile(c)
                                                  for c in (m.get('consumed') or []))
                                    if tc is not None]
                            if m['type'] == 'chi':
                                tys = cons + [base] if base is not None else cons
                            elif m['type'] in ('kan', 'ankan'):
                                tys = cons if len(cons) == 4 else (
                                    [base] * 4 if base is not None else cons)
                            else:
                                tys = [base] * 3 if base is not None else cons
                            if tys:
                                arr.append({'type': m['type'], 'tiles': tys})
                        ml[key(s)] = arr
                    dor = [to_tile(x) for x in dora]
                    dor = [x for x in dor if x is not None]
                    return pub, ml, dor

                # ---------- 立直决策（我自己的打牌）----------
                if is_me and dahai_idx in reach_at:
                    info = reach_at[dahai_idx]
                    beat['t'] = time.time()
                    try:
                        pub, ml, dor = snap_state(False)
                        hd = [to_tile(x) for x in hand]
                        hd = [x for x in hd if x is not None]
                        if not hd:
                            # 手牌为空 ⇒ 座位认错/事件流错位。**不要产出样本**：
                            # 空手牌问引擎必然得到"没判断"，混进统计会把
                            # 引擎的召回率算低（2026-10-28 就吃过这个亏，
                            # 25 条空裁决 / 144 条副露空手牌）。
                            stat['empty'] = stat.get('empty', 0) + 1
                            raise RuntimeError('empty_hand')
                        _b, verdict, _d = bb.decide(
                            hd, pub, ml, dor[0] if dor else None,
                            riichi_names, is_dealer=(my_seat == dealer),
                            round_wind=_BAKAZE.get(bakaze, '东'),
                            seat=seat_name)
                        v = str(verdict or '')
                        eng = parse_reach_verdict(v)
                        # ★空 verdict 的成因必须记下来★
                        # 2026-10-28 那次跑出 25 条 verdict=''，只能靠猜。
                        # `decide()` 在 `_smart_discard_analysis_core()` 抛异常
                        # 或 UI 同步超时时会 `return None, '', ['EXC:…']`
                        # ⇒ verdict 也是空的。所以把 diag 里的 EXC 行和
                        # 手牌张数一起存下来，下一次不用再猜。
                        _dg = getattr(bb, 'diag', None) or []
                        _exc = next((str(x) for x in _dg
                                     if str(x).startswith('EXC')), '')
                        rows.append(dict(kind='reach', game=name,
                                         idx=int(dahai_idx),
                                         mortal='yes' if info['qr'] > info['qd'] else 'no',
                                         engine=eng, verdict=v[:200],
                                         q_yes=info['qr'], q_no=info['qd'],
                                         n_hand=len(hd),
                                         best=(str(_b) if _b is not None
                                               else ''),
                                         exc=_exc[:160],
                                         n_cand=len(getattr(bb.app,
                                                            '_last_candidates',
                                                            None) or []),
                                         feat=grab_cands(bb, terms, aux_keys)))
                        stat['reach'] += 1
                    except Exception as e:
                        stat['err'] += 1
                        if stat['err'] <= 3:
                            print('  reach 异常 %s#%d: %r' % (name, dahai_idx, e))

                # ---------- 副露决策（别家的打牌）----------
                if (not is_me) and dahai_idx in meld_at:
                    info = meld_at[dahai_idx]
                    beat['t'] = time.time()
                    try:
                        pub, ml, dor = snap_state(True)
                        hd = [to_tile(x) for x in hand]
                        hd = [x for x in hd if x is not None]
                        if not hd:
                            stat['empty'] = stat.get('empty', 0) + 1
                            raise RuntimeError('empty_hand')
                        # ★被鸣的牌与出牌者，都必须取 mjai 侧的值★
                        # `info['pai']` / `info['src']` 来自 review，而 review 的
                        # `trigger_actor` 与 mjai 的 `actor` **不是同一套编号**
                        # （见 `detect_layout` 的 docstring：review (0,0,2,'1s')
                        # 对应 mjai dahai#0 actor1）。原来把 review 的
                        # `trigger_actor` 直接当 mjai 编号喂给
                        # `_analyze_meld_opportunities` ⇒ 上家/下家全错 ⇒
                        # 吃（只能吃上家）被系统性拒掉 ⇒ `advice` 返回空。
                        # 实测：1020 条副露决策里 593 条 `n_adv=0`，其中 84 条
                        # Mortal 认为该鸣（白扔 172.1 Q）—— 就是这个 bug 造成的。
                        # 现在一律用当前 `dahai` 事件的 `act` / `pai`（mjai 编号）。
                        called = to_tile(pai) or to_tile(info['pai'])
                        kind, _data = bb.meld_decide(
                            seat_name, hd, pub, ml,
                            dor[0] if dor else None, riichi_names,
                            (my_seat == dealer), _BAKAZE.get(bakaze, '东'),
                            called, key(act))
                        eng = kind or 'none'
                        best_mortal = 'none'
                        best_q = info['qn']
                        for k2, q2 in (('pon', info['qp']), ('chi', info['qc']),
                                       ('kan', info['qk'])):
                            if q2 is not None and q2 > best_q:
                                best_q, best_mortal = q2, k2
                        # 引擎选的那一档的 q（没有就是 none）
                        q_eng = {'pon': info['qp'], 'chi': info['qc'],
                                 'kan': info['qk']}.get(eng, info['qn'])
                        if q_eng is None:
                            q_eng = info['qn']

                        # ★为什么要把 advice 原文存下来★
                        # 副露这一侧的病是**纯召回**（该鸣 163 条只鸣 45 条，
                        # 而"不该鸣却鸣"的损失恒为 0.00）⇒ 要做两段式，
                        # 就得知道引擎到底被哪一道闸拦下：是"不进向听"、
                        # 是"副露后没役"、还是 `_analyze_meld_opportunities`
                        # 干脆没产出候选。这三种的改法完全不同，
                        # 只看 kind=None 是分不出来的。
                        try:
                            _adv = list(bb.app._analyze_meld_opportunities(
                                called, S._SEAT_IDX.get(key(act), 0))
                                or [])
                        except Exception:
                            _adv = []
                        # 向听：副露前（暗手 13−3k 张）
                        try:
                            _shb = int(bb.app._calculate_shanten_exact(
                                list(hd)))
                        except Exception:
                            _shb = None
                        # 手里宝牌张数（打点潜力，模型最可能靠它）
                        try:
                            _dset = set(dor)
                            _nd = sum(1 for t in hd if t in _dset)
                        except Exception:
                            _nd = 0
                        # 被鸣的那张是不是役牌（役牌刻子是最常见的"该碰"）
                        try:
                            _yak = bool(called is not None
                                        and called.suit == 'honor')
                        except Exception:
                            _yak = False

                        rows.append(dict(kind='meld', game=name,
                                         idx=int(dahai_idx),
                                         mortal=best_mortal, engine=eng,
                                         verdict=' | '.join(str(x) for x in _adv)[:300],
                                         q_yes=best_q, q_no=info['qn'],
                                         q_eng=q_eng,
                                         q_pon=info['qp'], q_chi=info['qc'],
                                         q_kan=info['qk'],
                                         n_adv=len(_adv),
                                         sh_before=_shb,
                                         n_dora=_nd,
                                         yakuhai=_yak,
                                         called=str(info['pai']),
                                         n_hand=len(hd),
                                         n_meld=len(ml.get(seat_name, []) or []),
                                         n_cand=len(getattr(bb.app,
                                                            '_last_candidates',
                                                            None) or []),
                                         feat=grab_cands(bb, terms, aux_keys)))
                        stat['meld'] = stat.get('meld', 0) + 1
                    except Exception as e:
                        stat['err'] += 1
                        if stat['err'] <= 3:
                            print('  meld 异常 %s#%d: %r' % (name, dahai_idx, e))

                # 打牌后更新状态
                if is_me:
                    for k2, x in enumerate(hand):
                        if x == pai or x.replace('r', '') == pai.replace('r', ''):
                            hand.pop(k2)
                            break
                    discards[act].append(pai)
                else:
                    discards[act].append(pai)

            stat['games'] += 1
            beat['t'] = time.time()
            beat['game'] = name
            if stat['games'] % 20 == 0:
                print('  %d 局 / 立直 %d / 副露 %d  (%.0fs)'
                      % (stat['games'], stat['reach'], stat['meld'],
                         time.time() - t0), flush=True)

    def watchdog():
        """主循环每 150ms 转一次；worker 卡死时由这里兜底落盘退出。

        ★为什么不能只靠 `th.join(timeout=…)`★
        worker 是 daemon 线程，主线程停在 `mainloop()` 里等它结束；
        一旦 worker 卡在引擎内部的 `Event.wait` / 模态框上，两边互等，
        整个进程就再也退不出来（实测挂 10 分钟 CPU 停在 82s）。
        """
        while True:
            time.sleep(2.0)
            if not th.is_alive():
                return
            idle = time.time() - beat['t']
            if idle > args.idle:
                beat['hang'] = beat['game']
                print('\n!! 看门狗：%s 已卡 %.0fs，落盘退出' % (beat['game'],
                                                              idle),
                      flush=True)
                try:
                    dump('watchdog')
                finally:
                    os._exit(0)

    th = threading.Thread(target=run, daemon=True)
    threading.Thread(target=watchdog, daemon=True).start()
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    try:
        th.join(timeout=60)
        bb.close()
    except Exception:
        pass

    if not rows:
        print('!! 没有产出任何决策')
        return 1
    op = dump('done')
    print('统计 %s' % stat)
    report(rows)
    return 0


def report(rows):
    """审计报告：一致率 + 不一致的代价。"""
    import math

    def p_of(d):
        d = np.asarray([x for x in d if np.isfinite(x)], dtype=float)
        if len(d) < 3 or d.std(ddof=1) < 1e-12:
            return float('nan'), float('nan')
        t = d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))
        return float(t), float(math.erfc(abs(t) / math.sqrt(2.0)))

    print('\n' + '=' * 84)
    print('立直审计（Mortal: q(reach) > q(最优打牌) ⇒ 该立直）')
    print('=' * 84)
    R_all = [r for r in rows if r['kind'] == 'reach']
    # ★'empty' 必须单列★ 它是「引擎这一手根本没产出立直判断行」（内部异常 /
    # UI 同步超时 / 立直模块未触发），既不是"判断为不立直"，也不能算进一致率
    # 的分母 —— 混进去等于默认它是 'no'，会把一致率算低、把损失算高。
    R = [r for r in R_all if r.get('engine') != 'empty']
    R_emp = [r for r in R_all if r.get('engine') == 'empty']
    if R:
        print('  样本 %d（另有 %d 条空裁决，见下）' % (len(R), len(R_emp)))
        print('  Mortal 认为该立直 %d（%.0f%%）'
              % (sum(1 for r in R if r['mortal'] == 'yes'),
                 100 * np.mean([r['mortal'] == 'yes' for r in R])))
        from collections import Counter
        print('  引擎裁决分布：%s'
              % dict(Counter(r['engine'] for r in R)))
        # 严格口径：只有 ✅ 才算立直
        for eng_yes in (('yes',), ('yes', 'maybe')):
            agree = np.mean([(r['mortal'] == 'yes') == (r['engine'] in eng_yes)
                             for r in R])
            print('  一致率（引擎 %s 视为立直）：%.1f%%'
                  % ('/'.join(eng_yes), 100 * agree))
        # 代价：引擎选的 vs Mortal 最优
        cost = np.array([max(r['q_yes'], r['q_no']) -
                         (r['q_yes'] if r['engine'] in ('yes', 'maybe')
                          else r['q_no']) for r in R])
        t, p = p_of(cost)
        print('  引擎相对 Mortal 最优的平均 Q 损失：%+0.3f（t=%.2f, p=%.3f）'
              % (cost.mean(), t, p))
        miss = [r for r in R if r['mortal'] == 'yes' and r['engine'] == 'no']
        wrong = [r for r in R if r['mortal'] == 'no' and r['engine'] == 'yes']
        print('  该立直没立直 %d 个，平均损失 %+0.3f'
              % (len(miss), np.mean([r['q_yes'] - r['q_no'] for r in miss])
                 if miss else 0))
        print('  不该立直却推荐 %d 个，平均损失 %+0.3f'
              % (len(wrong), np.mean([r['q_no'] - r['q_yes'] for r in wrong])
                 if wrong else 0))
        if miss:
            print('  漏立直的裁决分布：%s'
                  % dict(Counter(r['engine'] for r in miss)))
            print('  漏立直最大的 5 个：')
            for r in sorted(miss, key=lambda x: -(x['q_yes'] - x['q_no']))[:5]:
                print('    %s#%-3d  q(立直) %+7.2f  q(打牌) %+7.2f  差 %+6.2f  %s'
                      % (r['game'][-10:], r['idx'], r['q_yes'], r['q_no'],
                         r['q_yes'] - r['q_no'], r['verdict'][:40]))
    if R_emp:
        print('\n  空裁决 %d 条（引擎没产出立直判断行，**不计入上面任何统计**）：'
              % len(R_emp))
        from collections import Counter
        print('    按牌谱聚簇（top5）：%s'
              % Counter(r['game'] for r in R_emp).most_common(5))
        print('    手牌张数分布：%s'
              % Counter(r.get('n_hand') for r in R_emp))
        exc = [r.get('exc') or '' for r in R_emp if r.get('exc')]
        if exc:
            print('    内部异常 %d 条，样例：%s' % (len(exc), exc[0][:100]))
        else:
            print('    无 EXC 行 ⇒ 不是崩溃，是立直模块自己没产出判断'
                  '（多为状态重建漂移：手牌/副露跟踪坏了）')
        print('    Mortal 立直率 %.0f%%'
              % (100 * np.mean([r['mortal'] == 'yes' for r in R_emp])))

    print('\n' + '=' * 84)
    print('副露审计（Mortal: q(最佳鸣牌) > q(过) ⇒ 该鸣）')
    print('=' * 84)
    M = [r for r in rows if r['kind'] == 'meld']
    if M:
        from collections import Counter
        print('  样本 %d' % len(M))
        print('  Mortal 选择：%s' % dict(Counter(r['mortal'] for r in M)))
        print('  引擎选择：%s' % dict(Counter(r['engine'] for r in M)))
        agree = np.mean([r['mortal'] == r['engine'] for r in M])
        print('  完全一致率：%.1f%%' % (100 * agree))
        # 只分「鸣 vs 过」两档（吃/碰具体哪一档另算）
        a2 = np.mean([(r['mortal'] != 'none') == (r['engine'] != 'none')
                      for r in M])
        print('  二分一致率（鸣/过）：%.1f%%' % (100 * a2))
        cost = np.array([r['q_yes'] - r['q_eng'] for r in M])
        t, p = p_of(cost)
        print('  引擎相对 Mortal 最优的平均 Q 损失：%+0.3f（t=%.2f, p=%.3f）'
              % (cost.mean(), t, p))
        over = [r for r in M if r['mortal'] == 'none' and r['engine'] != 'none']
        under = [r for r in M if r['mortal'] != 'none' and r['engine'] == 'none']
        print('  该过却鸣 %d 个，平均损失 %+0.3f'
              % (len(over), np.mean([r['q_no'] - r['q_yes'] for r in over])
                 if over else 0))
        print('  该鸣却过 %d 个，平均损失 %+0.3f'
              % (len(under), np.mean([r['q_yes'] - r['q_no'] for r in under])
                 if under else 0))
        # 按「过」的 q 分档看引擎是否只在明显该鸣时才鸣
        print('\n  按 q(最佳鸣牌) − q(过) 分档：')
        print('    %-16s %6s %8s %10s' % ('区间', '样本', '引擎鸣率', '平均可赚'))
        gaps = np.array([r['q_yes'] - r['q_no'] for r in M])
        for lo, hi in ((-99, 0), (0, 0.5), (0.5, 1.5), (1.5, 3), (3, 99)):
            m = (gaps >= lo) & (gaps < hi)
            if m.sum() < 5:
                continue
            rate = np.mean([M[k]['engine'] != 'none' for k in np.where(m)[0]])
            print('    [%5.1f,%5.1f)      %6d %8.1f%% %10.3f'
                  % (lo, hi, m.sum(), 100 * rate, gaps[m].mean()))


if __name__ == '__main__':
    sys.exit(main())
