import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6759', SRC)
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
mod.TENPAI_KEEP_NO_RIICHI = False


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


def mk(our_uk=15, ako_uk=12, our_sh=2, ako_sh=2, our_han=0, ako_han=0,
       our_d=0, ako_d=0, riichi=False, fold=False):
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._ako_take_answer = lambda: '5万'
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: ({2} if riichi else set())
    o.tiles_left = 40
    o._kuikae_ban = None
    o._fold_mode_now = fold
    o._get_field_status = lambda: {'al_chase': False}
    dm = {'8筒': our_d, '5万': ako_d}
    o._danger_of_result = lambda r, ri: dm.get(str(r.get('tile')), 0)
    o._auto_diag_throttle = lambda *a, **k: diags.append(
        (k.get('tag', 'AKO'), a[1] if len(a) > 1 else ''))
    top = {'tile': '8筒', 'exact_shanten_after': our_sh,
           'shanten_change': 0, 'new_ukeire': our_uk, 'han_est': our_han}
    c = {'tile': '5万', 'exact_shanten_after': ako_sh,
         'shanten_change': 0, 'new_ukeire': ako_uk, 'han_est': ako_han}
    return o, [top], [top, c]


print('[A] 进张保护：同向听少进张的 ako 牌不许顶掉本地')
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A1 11:39:02 场景：本地 8筒(活15) vs ako 5万(活12) ⇒ 保持本地',
      res is False and str(top_rec[0].get('tile')) == '8筒'
      and any('进张保护' in m for t, m in diags), (res, top_rec[0], diags[-1:]))

diags.clear()
o, top_rec, results = mk(our_uk=13, ako_uk=12)
res = o._ako_apply_final(top_rec, results)
check('A2 只少 1 张（<GAP2）⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '5万', res)

diags.clear()
o, top_rec, results = mk(our_uk=11, ako_uk=9)
res = o._ako_apply_final(top_rec, results)
check('A3 本地进张 <12（不健康）⇒ 不归这条管', res is True
      and str(top_rec[0].get('tile')) == '5万', res)

diags.clear()
o, top_rec, results = mk(ako_han=1, our_han=0)
res = o._ako_apply_final(top_rec, results)
check('A4 ako 番更高 ⇒ 允许换', res is True
      and str(top_rec[0].get('tile')) == '5万', res)

diags.clear()
o, top_rec, results = mk(our_d=7, ako_d=0)
res = o._ako_apply_final(top_rec, results)
check('A5 本地危7 vs ako危0（差≥4）⇒ 允许换安全', res is True
      and str(top_rec[0].get('tile')) == '5万', res)

diags.clear()
o, top_rec, results = mk(our_sh=2, ako_sh=1)
res = o._ako_apply_final(top_rec, results)
check('A6 向听不同 ⇒ 不归这条管', res is True
      and str(top_rec[0].get('tile')) == '5万', res)

diags.clear()
o, top_rec, results = mk(fold=True)
res = o._ako_apply_final(top_rec, results)
check('A7 弃和中 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '5万', res)

_p = mod.AKO_UKEIRE_KEEP
mod.AKO_UKEIRE_KEEP = False
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A8 env 关 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '5万', res)
mod.AKO_UKEIRE_KEEP = _p

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 闸门存在', 'if AKO_UKEIRE_KEEP and not getattr(' in src)
check('B2 留痕存在', '[AKO] 进张保护：akochan' in src)
check('B3 默认开/GAP2/MIN12',
      getattr(mod, 'AKO_UKEIRE_KEEP', None) is True
      and getattr(mod, 'AKO_UKEIRE_KEEP_GAP', None) == 2
      and getattr(mod, 'AKO_UKEIRE_KEEP_MIN', None) == 12)
check('B4 用 new_ukeire/advance_count 回退',
      "cand.get('new_ukeire')" in src and "cand.get('advance_count')" in src)
check('B5 危险差复用 AKO_RETREAT_DANGER_GAP',
      'if _od_u - _ad_u < AKO_RETREAT_DANGER_GAP:' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
