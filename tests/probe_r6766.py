import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6766', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


def mk(rivers=None, last=None):
    o = GUI0.__new__(GUI0)
    o.public_discards = dict(rivers or {})
    o._last_public_discard = last
    return o


print('[A] 硬安全：现物/刚舍牌无人荣和，不靠 MC 预测')
o = mk({'east': [MT('honor', 1)], 'south': [MT('honor', 1)]})
check('A1 两个立直家河里都有东 ⇒ 硬安全',
      o._is_hard_safe_tile(MT('honor', 1), {'east', 'south'}) is True)

o = mk({'east': [MT('honor', 1)], 'south': [MT('pin', 3)]})
check('A2 只对一个立直家是现物 ⇒ 不算硬安全',
      o._is_hard_safe_tile(MT('honor', 1), {'east', 'south'}) is False)

o = mk({'east': [MT('pin', 5)]})
o._last_public_discard = ('pin', 5, 0)
check('A3 上家刚打出且无人荣和（即使无立直）⇒ 硬安全',
      o._is_hard_safe_tile(MT('pin', 5), set()) is True)

o = mk({'east': [MT('pin', 5)]})
check('A4 无立直、也不是最近舍牌 ⇒ 不算硬安全',
      o._is_hard_safe_tile(MT('pin', 5), set()) is False)

o = mk({'east': [MT('honor', 2)]})
check('A5 单立直 + 现物 ⇒ 硬安全',
      o._is_hard_safe_tile(MT('honor', 2), {'east'}) is True)

o = mk({})
check('A6 牌/参数缺失 ⇒ 不抛异常', o._is_hard_safe_tile(None, {'east'}) is False)

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 硬安全检查存在', 'def _is_hard_safe_tile(' in src)
check('B2 只在要付向听代价时要求硬安全',
      '_sv_cost > 0' in src and '_is_hard_safe_tile(' in src)
check('B3 远手仍零代价（r67.65）',
      'return (int(RIICHI_SAFE_FIRST_STEP_FAR) if _sh >= 2' in src)
check('B5 硬安全要求可单独关（A/B）',
      "RIICHI_SAFE_FIRST_HARD_ONLY" in src
      and getattr(mod, 'RIICHI_SAFE_FIRST_HARD_ONLY', None) is True)
check('B4 硬安全检查在 safe-first 块内',
      src.find('_is_hard_safe_tile(') > src.find('RIICHI_SAFE_FIRST'),
      src.find('_is_hard_safe_tile('))

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
