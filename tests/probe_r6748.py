import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6748', SRC)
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


def mk(top_name='1条', ako_name='7万', wall=16, dangers=None):
    o = GUI0.__new__(GUI0)
    o._get_my_abs_seat_num = lambda: 0
    o.riichi_players = set()
    o._ako_take_answer = lambda: ako_name
    o._ako_answer = {}
    o._opp_riichi_pos_set = lambda: set()
    o.tiles_left = wall
    o._kuikae_ban = None
    o._fold_mode_now = False
    dm = dict(dangers or {'1条': 2, '7万': 8, '6条': 7, '4条': 4})

    def _danger(r, ri):
        return dm.get(str(r.get('tile')), 0)
    o._danger_of_result = _danger
    top = {'tile': top_name}
    cand = {'tile': ako_name}
    results = [top, cand]
    return o, [top], results, top, cand


print('[A] 窄尾闸')
diags.clear()
o, top_rec, results, top, cand = mk('1条', '7万', 16)
res = o._ako_apply_final(top_rec, results)
check('A1 本地1条(危2) vs ako 7万(危8) 墙16 ⇒ 否决，保持本地',
      res is False and str(top_rec[0].get('tile')) == '1条', (res, top_rec))
check('A2 否决留痕', any('尾闸否决' in m for t, m in diags), diags[-2:])

diags.clear()
o, top_rec, results, top, cand = mk('4条', '7万', 16)
res = o._ako_apply_final(top_rec, results)
check('A3 本地4条(危4) ⇒ 不算真安全牌，照 ako 接管（防过度否决）',
      res is True and str(top_rec[0].get('tile')) == '7万', (res, top_rec))

diags.clear()
o, top_rec, results, top, cand = mk('1条', '7万', 19)
res = o._ako_apply_final(top_rec, results)
check('A4 墙19 ⇒ 不算终盘，照 ako 接管',
      res is True and str(top_rec[0].get('tile')) == '7万', (res, top_rec))

diags.clear()
o, top_rec, results, top, cand = mk('1条', '7万', 16, {'1条': 2, '7万': 7})
res = o._ako_apply_final(top_rec, results)
check('A5 ako 危7 ⇒ 不触发（阈值 8）',
      res is True and str(top_rec[0].get('tile')) == '7万', (res, top_rec))

diags.clear()
mod.AKO_TAIL_SAFE_VETO = False
o, top_rec, results, top, cand = mk('1条', '7万', 16)
res = o._ako_apply_final(top_rec, results)
check('A6 env 关 ⇒ 不拦，照 ako 接管',
      res is True and str(top_rec[0].get('tile')) == '7万', (res, top_rec))
mod.AKO_TAIL_SAFE_VETO = True

diags.clear()
o, top_rec, results, top, cand = mk('1条', '1条', 16)
res = o._ako_apply_final(top_rec, results)
check('A7 ako 与本地同牌 ⇒ 同意路径，不受影响', res is True, res)

print()
print('[B] 接线与默认值')
src = open(SRC, encoding='utf-8').read()
check('B1 开关默认开', getattr(mod, 'AKO_TAIL_SAFE_VETO', None) is True)
check('B2 条件含危>=8 / 本地<=2 / 墙<=18',
      '_ako_dv >= 8 and _our_dv <= 2' in src
      and '0 < _tl_tv <= 18' in src)
check('B3 独立于 AKOCHAN_DEF_VETO',
      'if AKO_TAIL_SAFE_VETO:' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')