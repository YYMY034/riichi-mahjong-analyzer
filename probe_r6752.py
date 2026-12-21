import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6752', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


f = mod._riichi_guard_threshold
_km = mod.KINGDOM_MODE
_kp = mod.KINGDOM_PUSH_1SHANTEN
_ms = mod.MID_RIICHI_SOFT
mod.KINGDOM_MODE = False
mod.KINGDOM_PUSH_1SHANTEN = False

print('[A] 单立直中盘软档')
check('A1 无人立直 ⇒ 8', f(set(), 2, 40) == 8, f(set(), 2, 40))
check('A2 立直 + 听牌 ⇒ 8', f({1}, 0, 40) == 8, f({1}, 0, 40))
check('A3 单立直 + 向听2 + 中盘40 ⇒ 7', f({1}, 2, 40) == 7, f({1}, 2, 40))
check('A4 单立直 + 向听2 + 终盘20 ⇒ 6', f({1}, 2, 20) == 6, f({1}, 2, 20))
check('A5 双立直 + 向听2 + 中盘 ⇒ 6', f({1, 2}, 2, 40) == 6, f({1, 2}, 2, 40))
check('A6 单立直 + 向听1 + 中盘 ⇒ 7（金间宽松关时）', f({1}, 1, 40) == 7, f({1}, 1, 40))
mod.MID_RIICHI_SOFT = False
check('A7 env 关 ⇒ 单立直向听2 仍 6', f({1}, 2, 40) == 6, f({1}, 2, 40))
mod.MID_RIICHI_SOFT = _ms

mod.KINGDOM_MODE = True
mod.KINGDOM_PUSH_1SHANTEN = True
check('A8 金间一向听宽松口径仍优先（向听1 ⇒ 8）',
      f({1}, 1, 40) == 8, f({1}, 1, 40))
mod.KINGDOM_MODE = _km
mod.KINGDOM_PUSH_1SHANTEN = _kp

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 守门阈值走 helper',
      'threshold = _riichi_guard_threshold(' in src)
check('B2 默认开、env 可回滚',
      getattr(mod, 'MID_RIICHI_SOFT', None) is True)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')