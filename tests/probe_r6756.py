import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6756', SRC)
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


def mk(our_tile='2条', ako_tile='9条', our_sh=2, ako_sh=3, our_d=3, ako_d=2,
       riichi=True, wall=19, fold=False, our_ch=0):
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._ako_take_answer = lambda: ako_tile
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: ({2} if riichi else set())
    o.tiles_left = wall
    o._kuikae_ban = None
    o._fold_mode_now = fold
    o._get_field_status = lambda: {'al_chase': False}
    dm = {our_tile: our_d, ako_tile: ako_d}
    o._danger_of_result = lambda r, ri: dm.get(str(r.get('tile')), 0)
    o._auto_diag_throttle = lambda *a, **k: diags.append(
        (k.get('tag', 'AKO'), a[1] if len(a) > 1 else ''))
    top = {'tile': our_tile, 'exact_shanten_after': our_sh, 'shanten_change': our_ch}
    c = {'tile': ako_tile, 'exact_shanten_after': ako_sh, 'shanten_change': 0}
    return o, [top], [top, c]


print('[A] 退向听保护（ako 打后向听更差 + 本地在安全带）')
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A1 00:06:43 场景：本地 2条(危3,2向) vs ako 9条(危2,3向) ⇒ 保持本地',
      res is False and str(top_rec[0].get('tile')) == '2条'
      and any('退向听保护' in m for t, m in diags), (res, top_rec[0], diags[-2:]))

diags.clear()
o, top_rec, results = mk(our_d=5, ako_d=1)
res = o._ako_apply_final(top_rec, results)
check('A2 本地比 ako 危险≥4档（5 vs 1）⇒ 允许退向听换安全',
      res is True and str(top_rec[0].get('tile')) == '9条', res)

diags.clear()
o, top_rec, results = mk(our_d=3, ako_d=0)
res = o._ako_apply_final(top_rec, results)
check('A3 危险差 3 < 4 ⇒ 仍保持本地', res is False
      and str(top_rec[0].get('tile')) == '2条', res)

diags.clear()
o, top_rec, results = mk(our_d=7)
res = o._ako_apply_final(top_rec, results)
check('A4 本地 危7 超安全带（阈值6）⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '9条', res)

diags.clear()
o, top_rec, results = mk(riichi=False)
res = o._ako_apply_final(top_rec, results)
check('A5 无立直也拦（阈值8，本地危3）', res is False
      and str(top_rec[0].get('tile')) == '2条', res)

diags.clear()
o, top_rec, results = mk(fold=True)
res = o._ako_apply_final(top_rec, results)
check('A6 弃和中 ⇒ 不拦（弃和本来就要退向听）', res is True
      and str(top_rec[0].get('tile')) == '9条', res)

diags.clear()
o, top_rec, results = mk(our_sh=1, ako_sh=2)
res = o._ako_apply_final(top_rec, results)
check('A7 base 向听1 ⇒ 不归这条管（r67.16 的范围）', res is True
      and str(top_rec[0].get('tile')) == '9条', res)

diags.clear()
o, top_rec, results = mk(ako_sh=2)
res = o._ako_apply_final(top_rec, results)
check('A8 ako 打后向听不变（2=2）⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '9条', res)

_p = mod.AKO_RETREAT_PRESERVE
mod.AKO_RETREAT_PRESERVE = False
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A9 env 关 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '9条', res)
mod.AKO_RETREAT_PRESERVE = _p

_g = mod.AKO_RETREAT_DANGER_GAP
mod.AKO_RETREAT_DANGER_GAP = 2
diags.clear()
o, top_rec, results = mk(our_d=5, ako_d=3)
res = o._ako_apply_final(top_rec, results)
check('A10 GAP 可调（=2 时 5 vs 3 放行）', res is True
      and str(top_rec[0].get('tile')) == '9条', res)
mod.AKO_RETREAT_DANGER_GAP = _g

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 闸门存在', 'if AKO_RETREAT_PRESERVE and not getattr(' in src)
check('B2 留痕存在', '[AKO] 退向听保护：akochan' in src)
check('B3 默认开/默认GAP4', getattr(mod, 'AKO_RETREAT_PRESERVE', None) is True
      and getattr(mod, 'AKO_RETREAT_DANGER_GAP', None) == 4)
check('B4 用统一守门阈值', '_riichi_guard_threshold(' in src)
_and = src.find('[AKO] 退向听保护')
_ban = src.find("ban = getattr(self, '_kuikae_ban'", _and)
check('B5 在换听变窄之后、下一个食替检查之前',
      _and > src.find('[AKO] 换听变窄否决') and _ban > _and)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
