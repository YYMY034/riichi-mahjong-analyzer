import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6762', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
mod.AKOCHAN_DEF_VETO = False
mod.AKO_WAIT_NARROW_VETO = False


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


def mk(riichi=False, fold=False, our_sh=1, ako_sh=2, our_d=3, ako_d=2,
       our_uk=6, ako_uk=14):
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = {2} if riichi else set()
    o._ako_take_answer = lambda: '5筒'
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: ({2} if riichi else set())
    o.tiles_left = 19
    o._kuikae_ban = None
    o._fold_mode_now = fold
    o._get_field_status = lambda: {'al_chase': False}
    dm = {'8筒': our_d, '5筒': ako_d}
    o._danger_of_result = lambda r, ri: dm.get(str(r.get('tile')), 0)
    o._auto_diag_throttle = lambda *a, **k: diags.append(
        (k.get('tag', 'AKO'), a[1] if len(a) > 1 else ''))
    top = {'tile': '8筒', 'exact_shanten_after': our_sh,
           'shanten_change': 0, 'new_ukeire': our_uk, 'han_est': 0}
    cand = {'tile': '5筒', 'exact_shanten_after': ako_sh,
            'shanten_change': 1, 'new_ukeire': ako_uk, 'han_est': 0}
    return o, [top], [top, cand]


print('[A] 无立直 base 向听1 也保（12:22 345筒实锤）')
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A1 本地 8筒(向听1,危3) vs ako 5筒(向听2,危2) ⇒ 保持本地',
      res is False and str(top_rec[0].get('tile')) == '8筒'
      and any('退向听保护' in m for t, m in diags), (res, diags[-1:]))

diags.clear()
o, top_rec, results = mk(riichi=True)
res = o._ako_apply_final(top_rec, results)
check('A2 有立直 base1 仍归 r67.16（活张增益8≥4 ⇒ 放行）',
      res is True and str(top_rec[0].get('tile')) == '5筒', res)

diags.clear()
o, top_rec, results = mk(our_d=9)
res = o._ako_apply_final(top_rec, results)
check('A3 无立直，本地危9 超安全带(8) ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '5筒', res)

diags.clear()
o, top_rec, results = mk(our_d=5, ako_d=1)
res = o._ako_apply_final(top_rec, results)
check('A4 本地危5 vs ako危1（差4）⇒ 允许退听换安全', res is True
      and str(top_rec[0].get('tile')) == '5筒', res)

diags.clear()
o, top_rec, results = mk(our_sh=2, ako_sh=3)
res = o._ako_apply_final(top_rec, results)
check('A5 base 向听2 仍拦（旧行为不变）', res is False
      and str(top_rec[0].get('tile')) == '8筒', res)

diags.clear()
o, top_rec, results = mk(fold=True)
res = o._ako_apply_final(top_rec, results)
check('A6 弃和中 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '5筒', res)

_p = mod.AKO_RETREAT_PRESERVE
mod.AKO_RETREAT_PRESERVE = False
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A7 env 关 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '5筒', res)
mod.AKO_RETREAT_PRESERVE = _p

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 base1 无立直分支存在',
      "or (_base_r == 1 and not _ri_r)" in src)
check('B2 仍是 AKO_RETREAT_PRESERVE 控制',
      'if AKO_RETREAT_PRESERVE and not getattr(' in src)
check('B3 r67.16 有立直分支没被改坏',
      'if (getattr(self, \'riichi_players\', None) or set()):' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
