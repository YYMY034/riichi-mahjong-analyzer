# -*- coding: utf-8 -*-
"""复现 2026-10-31 实盘七对拆对案例：14 张 6 对手，南 vs 7筒 的 φ 对比。"""
import os, sys, json, threading
os.environ['ZSMJ_NO_LOCK'] = '1'
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, '..', '..'))
import bb_sim2 as S

mod = S.load_mod(); SP = None
import bb_selfplay as SP
SP.set_mod(mod)
bb = S.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)

def T(suit, val):
    return mod.MahjongTile(suit, val)

# 14 张：1条1条2万2万3条3条4筒4筒6筒6筒6筒7筒南南（南为摸切牌，放最后）
hand = [T('sou',1), T('sou',1), T('man',2), T('man',2), T('sou',3), T('sou',3),
        T('pin',4), T('pin',4), T('pin',6), T('pin',6), T('pin',6),
        T('sou',7), T('honor',2), T('honor',2)]   # 南=z2
res = {}
def work():
    best, verdict, diag = bb.decide(hand, {s: [] for s in SP.SEATS},
                                    {s: [] for s in SP.SEATS}, None, [],
                                    True, 1, seat='east')
    cands = getattr(bb.app, '_last_candidates', None) or []
    out = []
    for c in cands:
        phi = c.get('phi') or {}
        out.append({'tile': str(c['tile']), 'score': round(c.get('total_score') or 0, 2),
                    'shanten': phi.get('shanten'), 'ukeire': phi.get('ukeire_abs'),
                    'ukeire_rate': phi.get('ukeire_rate'), 'pair': phi.get('pair'),
                    'good_shape': phi.get('good_shape'), 'float_v': phi.get('float_value'),
                    'advance': phi.get('advance'), 'compound': phi.get('compound')})
    res['top'] = out[:6]
    res['best'] = best
    res['diag_top'] = [d for d in diag if '南' in d or '七对' in d][:6]
th = threading.Thread(target=work, daemon=True); th.start()
bb.app.root.after(200, lambda: None)
def w():
    if th.is_alive(): bb.app.root.after(150, w)
    else: bb.app.root.quit()
bb.app.root.after(150, w)
bb.app.root.mainloop()
print('best =', res.get('best'))
for r in res.get('top', []):
    print(r)
for d in res.get('diag_top', []):
    print('DIAG:', d[:120])
with open(os.path.join('..', 'logs', '_probe_chiitoi_out.json'), 'w', encoding='utf-8') as f:
    json.dump(res, f, ensure_ascii=False, indent=1)
