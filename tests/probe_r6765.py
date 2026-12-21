import importlib.util
import os
import sys

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6765', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


f = mod._safe_first_step
print('[A] 安全牌优先的向听代价：远手不再用一档向听换安全')
check('A1 向听1（近手）⇒ 仍允许 +1 向听', f(1) == 1, f(1))
check('A2 向听2（远手）⇒ 只允许零代价', f(2) == 0, f(2))
check('A3 向听3（更远）⇒ 只允许零代价', f(3) == 0, f(3))
check('A4 向听0（听牌）⇒ 返回近手档（规则本身不跑）', f(0) == 1, f(0))
check('A5 缺省/None ⇒ 不抛异常', f(None) == 1, f(None))

_f = mod.RIICHI_SAFE_FIRST_STEP_FAR
mod.RIICHI_SAFE_FIRST_STEP_FAR = 1
check('A6 FAR 可调回 1（旧行为）', f(2) == 1, f(2))
mod.RIICHI_SAFE_FIRST_STEP_FAR = _f

_s = mod.RIICHI_SAFE_FIRST_STEP
mod.RIICHI_SAFE_FIRST_STEP = 2
check('A7 近手 STEP 可调', f(1) == 2, f(1))
mod.RIICHI_SAFE_FIRST_STEP = _s

print()
print('[B] 接线')
src = open(SRC, encoding='utf-8').read()
check('B1 常量存在', 'RIICHI_SAFE_FIRST_STEP_FAR' in src
      and "ZSMJ_RIICHI_SAFE_FIRST_STEP_FAR" in src)
check('B2 规则里用动态 step',
      '_sv_cost > _safe_first_step(' in src)
check('B3 不再直接用固定 STEP',
      '_sf_stop + int(RIICHI_SAFE_FIRST_STEP)' not in src)
check('B4 默认值 0', getattr(mod, 'RIICHI_SAFE_FIRST_STEP_FAR', None) == 0)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')
