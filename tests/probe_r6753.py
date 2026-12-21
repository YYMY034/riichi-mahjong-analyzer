import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6753', SRC)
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


def mk(top='1条', ako='8万', riichi=True, al=False, risks=None, wall=40):
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._ako_take_answer = lambda: ako
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: ({2} if riichi else set())
    o.tiles_left = wall
    o._kuikae_ban = None
    o._fold_mode_now = False
    o._get_field_status = lambda: {'al_chase': al}
    dm = dict(risks or {'1条': 2, '8万': 4, '4条': 3, '6条': 8, '7万': 2})
    o._danger_of_result = lambda r, ri: dm.get(str(r.get('tile')), 0)
    top_d = {'tile': top}
    cand = {'tile': ako}
    return o, [top_d], [top_d, cand], top_d


print('[A] 有立直时保护本地安全牌')
diags.clear()
o, top_rec, results, top = mk(riichi=True, risks={'1条': 2, '8万': 4})
res = o._ako_apply_final(top_rec, results)
check('A1 立直在场 + 本地危2 + ako危4 ⇒ 否决，保持本地',
      res is False and str(top_rec[0].get('tile')) == '1条', (res, top_rec))
check('A2 留痕', any('安全牌保护' in m for t, m in diags), diags[-2:])

diags.clear()
o, top_rec, results, top = mk(riichi=False, risks={'1条': 2, '8万': 4})
res = o._ako_apply_final(top_rec, results)
check('A3 无立直 ⇒ 不拦，ako 接管', res is True
      and str(top_rec[0].get('tile')) == '8万', (res, top_rec))

diags.clear()
o, top_rec, results, top = mk(riichi=True, al=True, risks={'1条': 2, '8万': 4})
res = o._ako_apply_final(top_rec, results)
check('A4 末局AL追分 ⇒ 让行，ako 接管', res is True
      and str(top_rec[0].get('tile')) == '8万', (res, top_rec))

diags.clear()
o, top_rec, results, top = mk(top='4条', riichi=True, risks={'4条': 3, '8万': 4})
res = o._ako_apply_final(top_rec, results)
check('A5 本地危3（不是真安全牌）⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '8万', (res, top_rec))

diags.clear()
o, top_rec, results, top = mk(riichi=True, risks={'1条': 2, '8万': 3})
res = o._ako_apply_final(top_rec, results)
check('A6 ako 危3 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '8万', (res, top_rec))

diags.clear()
mod.AKO_SAFE_KEEP_VETO = False
o, top_rec, results, top = mk(riichi=True, risks={'1条': 2, '8万': 4})
res = o._ako_apply_final(top_rec, results)
check('A7 env 关 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '8万', (res, top_rec))
mod.AKO_SAFE_KEEP_VETO = True

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 新 elif 条件存在',
      "elif (AKO_SAFE_KEEP_VETO and _ri_tv" in src
      and "_ako_dv >= 4 and _our_dv <= 2" in src)
check('B2 开关默认开', getattr(mod, 'AKO_SAFE_KEEP_VETO', None) is True)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')