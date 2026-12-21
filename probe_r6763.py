import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6763', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile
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


def mk():
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._ako_take_answer = lambda: '5筒'
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: set()
    o.tiles_left = 19
    o._kuikae_ban = None
    o._auto_epoch = 0
    o._fold_mode_now = False
    o._get_field_status = lambda: {'al_chase': False}
    dm = {'8筒': 3, '5筒': 2}
    o._danger_of_result = lambda r, ri: dm.get(str(r.get('tile')), 0)
    o._auto_diag_throttle = lambda *a, **k: diags.append(
        (k.get('tag', 'AKO'), a[1] if len(a) > 1 else ''))
    top = {'tile': MT('pin', 8), 'exact_shanten_after': 1,
           'shanten_change': 0, 'new_ukeire': 6, 'han_est': 0}
    cand = {'tile': MT('pin', 5), 'exact_shanten_after': 2,
            'shanten_change': 1, 'new_ukeire': 14, 'han_est': 0}
    return o, [top], [top, cand]


print('[A] AKO_ONLY 出牌全听 ako（默认关）')
_a = mod.AKO_ONLY
mod.AKO_ONLY = True
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A1 开：r67.62 本该拦的 5筒 也直接采用',
      res is True and str(top_rec[0].get('tile')) == '5筒'
      and any('AKO_ONLY' in m for t, m in diags), (res, diags[-1:]))

diags.clear()
o, top_rec, results = mk()
o._kuikae_ban = {'epoch': 0, 'suit': 'pin', 'value': 5}
res = o._ako_apply_final(top_rec, results)
check('A2 开：食替禁牌仍然拦（安全性不跳）', res is False
      and str(top_rec[0].get('tile')) == '8筒', res)

diags.clear()
o, top_rec, results = mk()
cand = results[1]
o._ako_take_answer = lambda: '8筒'
cand['tile'] = MT('pin', 8)
top_rec[0] = results[0]
res = o._ako_apply_final(top_rec, results)
check('A3 开：ako 与本地同牌 ⇒ 同意', res is True
      and str(top_rec[0].get('tile')) == '8筒', res)

mod.AKO_ONLY = False
diags.clear()
o, top_rec, results = mk()
res = o._ako_apply_final(top_rec, results)
check('A4 关：r67.62 退向听保护照旧拦', res is False
      and str(top_rec[0].get('tile')) == '8筒'
      and any('退向听保护' in m for t, m in diags), (res, diags[-1:]))
mod.AKO_ONLY = _a

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 常量默认关', 'AKO_ONLY = os.environ.get(\'ZSMJ_AKO_ONLY\', \'0\') == \'1\'' in src)
check('B2 跳过点在食替检查之后、最终应用之前',
      0 < src.find('if AKO_ONLY:') < src.find('if cand is top_recommend[0]:', src.find('if AKO_ONLY:')))
check('B3 留痕存在', "[AKO] AKO_ONLY：跳过全部否决" in src)
check('B4 环境变量名正确', 'ZSMJ_AKO_ONLY' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
