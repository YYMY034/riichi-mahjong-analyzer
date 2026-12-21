import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6754', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


o = GUI0.__new__(GUI0)
f = o._chase_relax_skip
_cap, _near = mod.CHASE_RELAX_CAP, mod.CHASE_RELAX_NEAR

print('[A] 追分放宽的“追不上”跳过')
check('A1 需8番 + 向听1 ⇒ 不跳过（近手继续追）',
      f({'han_need': 8, 'al_chase': False}, 1) is False)
check('A2 需8番 + 向听2 ⇒ 跳过（远手放弃）',
      f({'han_need': 8, 'al_chase': False}, 2) is True)
check('A3 需3番 ⇒ 不跳过（追得上）',
      f({'han_need': 3, 'al_chase': False}, 2) is False)
check('A4 末局AL ⇒ 不跳过', f({'han_need': 8, 'al_chase': True}, 3) is False)
mod.CHASE_RELAX_NEAR = False
check('A5 env 关 ⇒ 向听1 也跳过（旧口径）',
      f({'han_need': 8, 'al_chase': False}, 1) is True)
mod.CHASE_RELAX_NEAR = _near
mod.CHASE_RELAX_CAP = False
check('A6 CAP 关 ⇒ 永不跳过', f({'han_need': 8, 'al_chase': False}, 3) is False)
mod.CHASE_RELAX_CAP = _cap

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 守门放宽走 helper',
      'if self._chase_relax_skip(_fs_ch, base_shanten):' in src)
check('B2 开关默认开', getattr(mod, 'CHASE_RELAX_NEAR', None) is True)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')