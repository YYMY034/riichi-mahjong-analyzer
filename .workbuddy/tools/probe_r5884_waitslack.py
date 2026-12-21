# -*- coding: utf-8 -*-
"""r58.84 前置测量：听牌决策的"良形 slack"——同役级下有没有更宽的听没选。

★纯测量工具，不改主程序★。用 bb_sim2 的候选列表（app._last_candidates）：
  每个听牌维持/过渡决策（打后0向，非 fold）记录：
    chosen_ukeire（所选等待的活张）vs best_ukeire（同役级、同向听档的
    候选里 new_ukeire 最大者）。
  役级 = yaku_reach_after > 0（能和）vs <= 0（无役死手）。
  slack = best_ukeire - chosen_ukeire > 1.5 且 best_yaku 可和。

产出：slack 占比 + (chosen, best, 门清, 分差) 样本表。
若门清 slack 显著 ⇒ r58.84 良形偏好杠杆有可执行人口；若 slack 全是
"役级不同"（宽听=无役死手）⇒ 现状已最优，本线关闭（narrow_diag 同款教训）。

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5884_waitslack.py [--games 15]
"""
import io
import os
import sys
import threading
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ.pop('ZSMJ_NN_POLICY', None)
sys.path.insert(0, HERE)

import bb_sim2 as S       # noqa: E402
import bb_selfplay as SP  # noqa: E402

mod = S.load_mod()
SP.set_mod(mod)

GAMES = 15
if '--games' in sys.argv:
    GAMES = int(sys.argv[sys.argv.index('--games') + 1])

rows = []


def sh_of(r):
    v = r.get('exact_shanten_after')
    if v is None:
        v = r.get('shanten_after')
    try:
        return int(v)
    except Exception:
        return None


def yaku_ok(r):
    try:
        y = r.get('yaku_reach_after')
        if y is None:
            return True     # 无记录按可和算（保守）
        return int(y) > 0
    except Exception:
        return True


def run():
    bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)

    def work():
        brains = {s: SP.AlgoBrain(bb, 'P%d' % (SP.SEATS.index(s) + 1),
                                  model=None, melds=True)
                  for s in SP.SEATS}
        orig = bb.decide
        a = bb.app

        def decide2(*args, **kw):
            out = orig(*args, **kw)
            try:
                # decide(concealed, public_discards, melds, ...) ⇒ args[2]=melds
                _menzen = False
                try:
                    _menzen = S.is_menzen(args[2] or {})
                except Exception:
                    _menzen = not (args[2] or {})
                cands = list(getattr(a, '_last_candidates', None) or [])
                if len(cands) >= 2:
                    best_tile = getattr(a, '_current_best_discard', None)
                    chosen = None
                    for c in cands:
                        if str(c.get('tile')) == str(best_tile):
                            chosen = c
                            break
                    if chosen is None:
                        chosen = cands[0]
                    sh = sh_of(chosen)
                    if sh == 0:    # 打后听牌决策
                        menzen = getattr(a, '_hand_menzen_flag', None)
                        cu = float(chosen.get('new_ukeire') or 0)
                        cy = yaku_ok(chosen)
                        # 同役级 + 同向听(听牌) 的候选里最宽
                        best_u, best_c, n_same = -1.0, None, 0
                        for c in cands:
                            if c is chosen or sh_of(c) != 0:
                                continue
                            if yaku_ok(c) != cy:
                                continue
                            n_same += 1
                            u = float(c.get('new_ukeire') or 0)
                            if u > best_u:
                                best_u, best_c = u, c
                        rows.append(dict(
                            chosen=round(cu, 1), best=round(best_u, 1),
                            slack=round(best_u - cu, 1), yaku_ok=cy,
                            n_same=n_same,
                            menzen=_menzen,
                            tile=str(chosen.get('tile')),
                            alt=(str(best_c.get('tile')) if best_c else '-'),
                            sc=round(float(chosen.get('total_score') or 0)),
                            sc_alt=round(float(best_c.get('total_score') or 0)) if best_c else 0))
            except Exception:
                pass
            return out
        bb.decide = decide2
        for sd in range(991001, 991001 + GAMES):
            try:
                SP.simulate_game(sd, dict(brains))
            except Exception as e:
                print('局 %d 异常: %r' % (sd, e))

    th = threading.Thread(target=work, daemon=True)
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


t0 = time.time()
run()
from collections import Counter          # noqa: E402
print('听牌决策采样 %d 条（%d 局，%.0fs）' % (len(rows), GAMES, time.time() - t0))
if not rows:
    print('无数据：_last_candidates 未命中，需检查主程序 L14214 落点')
    sys.exit(1)
slack = [r for r in rows if r['best'] > 0 and r['slack'] > 1.5 and r['n_same'] >= 1]
print('同役级同向听可比 %s 条' % Counter(r['n_same'] >= 1 for r in rows))
print('slack>1.5 的人口: %d (%.1f%%)' % (len(slack), 100.0 * len(slack) / max(1, len(rows))))
bymz = Counter((r['menzen'], r['slack'] > 1.5) for r in rows)
for k in sorted(bymz, key=str):
    print('  menzen=%s slack=%s: %d' % (k[0], k[1], bymz[k]))
print('\nslack 样本 (chosen→best 活张, 门清, 役可和, 分chosen/分alt, 打chosen/换alt):')
for r in sorted(slack, key=lambda x: -x['slack'])[:20]:
    print('  %.1f→%.1f 门清%s 役%s %s/%s %s/%s' % (
        r['chosen'], r['best'], r['menzen'], r['yaku_ok'],
        r['sc'], r['sc_alt'], r['tile'], r['alt']))
