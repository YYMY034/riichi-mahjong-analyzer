import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6749', SRC)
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


print('[A] 末局 AL 追分让路')
o = GUI0.__new__(GUI0)
check('A1 末局第四（al_chase）+ 需8番 + 窄手 ⇒ 仍让路',
      o._chase_yield_allowed({'chase_mode': True, 'han_need': 8,
                              'al_chase': True}, 1, 5) is True)
check('A2 非末局 + 需8番 ⇒ 不让路（旧口径不变）',
      o._chase_yield_allowed({'chase_mode': True, 'han_need': 8,
                              'al_chase': False}, 1, 5) is False)
check('A3 非末局 + 需3番 + 听牌 ⇒ 让路（原行为）',
      o._chase_yield_allowed({'chase_mode': True, 'han_need': 3,
                              'al_chase': False}, 0, 5) is True)

print()
print('[B] 尾闸在末局 AL 让行')
def mk(top_name='1条', ako_name='7万', wall=16, al=False):
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._ako_take_answer = lambda: ako_name
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: set()
    o.tiles_left = wall
    o._kuikae_ban = None
    o._fold_mode_now = False
    o._get_field_status = lambda: {'al_chase': al}
    dm = {'1条': 2, '7万': 8, '4条': 4, '6条': 7}
    o._danger_of_result = lambda r, ri: dm.get(str(r.get('tile')), 0)
    top = {'tile': top_name}
    cand = {'tile': ako_name}
    return o, [top], [top, cand], top

diags.clear()
o, top_rec, results, top = mk(al=True)
res = o._ako_apply_final(top_rec, results)
check('B1 末局AL：尾闸让行，ako 7万照打',
      res is True and str(top_rec[0].get('tile')) == '7万', (res, top_rec))
check('B2 让行留痕', any('末局AL追分' in m for t, m in diags), diags[-2:])

diags.clear()
o, top_rec, results, top = mk(al=False)
res = o._ako_apply_final(top_rec, results)
check('B3 非末局：尾闸照旧否决，保 1条',
      res is False and str(top_rec[0].get('tile')) == '1条', (res, top_rec))
check('B4 否决留痕', any('尾闸否决' in m for t, m in diags), diags[-2:])

print()
print('[C] 接线')
src = open(SRC, encoding='utf-8').read()
check('C1 追分放宽 CAP 收在 helper（r67.54 重构后）',
      "if not CHASE_RELAX_CAP:\n                return False" in src)
check('C2 追分让路 helper 有 AL 早退',
      "if (fs or {}).get('al_chase'):\n                return True" in src)
check('C3 尾闸有 AL 分支', "if _al_tv:" in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')