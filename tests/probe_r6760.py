import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6760', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
mod.AKOCHAN_DEF_VETO = False          # 模拟启动器 [2]：全局防守否决关闭
mod.AKO_WAIT_NARROW_VETO = False


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


def mk(top='9万', ako='8条', ours=1, akos=2, our_uk=8, ako_uk=11,
       our_sc=0, riichi=True, fold=False, our_d=1, ako_d=0):
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = {2} if riichi else set()
    o._ako_take_answer = lambda: ako
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: ({2} if riichi else set())
    o.tiles_left = 19
    o._kuikae_ban = None
    o._fold_mode_now = fold
    o._get_field_status = lambda: {'al_chase': False}
    dm = {top: our_d, ako: ako_d}
    o._danger_of_result = lambda r, ri: dm.get(str(r.get('tile')), 0)
    o._auto_diag_throttle = lambda *a, **k: diags.append(
        (k.get('tag', 'AKO'), a[1] if len(a) > 1 else ''))
    topd = {'tile': top, 'exact_shanten_after': ours,
            'shanten_change': our_sc, 'new_ukeire': our_uk, 'han_est': 0}
    cand = {'tile': ako, 'exact_shanten_after': akos,
            'shanten_change': max(0, akos - ours), 'new_ukeire': ako_uk,
            'han_est': 0}
    return o, [topd], [topd, cand]


print('[A] 全局防守否决关闭时，r67.16 进听否决仍生效（11:41 实锤）')
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A1 AKOCHAN_DEF_VETO=False 仍拦 8条（向听1→2，只换3张活张）',
      res is False and str(top_rec[0].get('tile')) == '9万'
      and any('进听否决' in m for t, m in diags), (res, diags[-1:]))

diags.clear()
o, top_rec, results = mk(ako_uk=12)
res = o._ako_apply_final(top_rec, results)
check('A2 活张增益 4（不小于4）⇒ 放行退听', res is True
      and str(top_rec[0].get('tile')) == '8条', res)

print()
print('[B] 全局防守否决关闭时，r67.13 拆听否决仍生效（无立直）')
diags.clear()
o, top_rec, results = mk(top='1条', ako='白', ours=0, akos=1,
                         our_uk=6, ako_uk=9, our_sc=0, riichi=False,
                         our_d=1, ako_d=0)
res = o._ako_apply_final(top_rec, results)
check('B1 无立直 + 我方打后0向 + ako 打后1向 ⇒ 拦',
      res is False and str(top_rec[0].get('tile')) == '1条'
      and any('拆听否决' in m for t, m in diags), (res, diags[-1:]))

diags.clear()
mod.TENPAI_KEEP_NO_RIICHI = False
o, top_rec, results = mk(top='1条', ako='白', ours=0, akos=1,
                         our_uk=6, ako_uk=9, our_sc=0, riichi=False,
                         our_d=1, ako_d=0)
res = o._ako_apply_final(top_rec, results)
check('B2 自己的开关关掉 ⇒ 放行', res is True
      and str(top_rec[0].get('tile')) == '白', res)
mod.TENPAI_KEEP_NO_RIICHI = True

print()
print('[C] r67.16 自己的开关')
diags.clear()
_g = mod.AKO_RETREAT_GAIN_MAX
mod.AKO_RETREAT_GAIN_MAX = 0
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('C1 ZSMJ_AKO_RETREAT_GAIN=0 ⇒ 不拦', res is True
      and str(top_rec[0].get('tile')) == '8条', res)
mod.AKO_RETREAT_GAIN_MAX = _g

print()
print('[D] 接线')
src = open(SRC, encoding='utf-8').read()
check('D1 无立直分支不再挂 AKOCHAN_DEF_VETO',
      'if AKOCHAN_DEF_VETO and not (getattr(self, \'riichi_players\'' not in src)
check('D2 有立直分支不再挂 AKOCHAN_DEF_VETO',
      'if AKOCHAN_DEF_VETO and (getattr(self, \'riichi_players\'' not in src)
check('D3 两个窄规则各自还有内层开关',
      'TENPAI_KEEP_NO_RIICHI' in src and 'AKO_RETREAT_GAIN_MAX > 0' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
