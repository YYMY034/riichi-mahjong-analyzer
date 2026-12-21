import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6747', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
fails = []
diags = []
mod.auto_diag = lambda msg, tag='AUTO': diags.append((tag, msg))
_MT = mod.MahjongTile


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        fails.append(name)


print('[A] 追分让路的手牌质量闸')
o = GUI0.__new__(GUI0)
check('A1 听牌（向听0）⇒ 追分让路',
      o._chase_yield_allowed({'chase_mode': True, 'han_need': 3}, 0, 5) is True)
check('A2 窄 1 向听（进张10）⇒ 不让路（12-12 18:43 那手）',
      o._chase_yield_allowed({'chase_mode': True, 'han_need': 3}, 1, 10) is False)
check('A3 1 向听但进张25 ⇒ 让路',
      o._chase_yield_allowed({'chase_mode': True, 'han_need': 3}, 1, 25) is True)
check('A4 非追分 ⇒ 不让路',
      o._chase_yield_allowed({'chase_mode': False, 'han_need': 3}, 0, 30) is False)
check('A5 需 6 番（追不上）⇒ 不让路',
      o._chase_yield_allowed({'chase_mode': True, 'han_need': 6}, 0, 30) is False)
mod.CHASE_YIELD_MIN_UKEIRE = 0
check('A6 env=0 ⇒ 恢复旧口径（窄手也放）',
      o._chase_yield_allowed({'chase_mode': True, 'han_need': 3}, 1, 0) is True)
mod.CHASE_YIELD_MIN_UKEIRE = 20

print()
print('[B] 退听牌现物查询（只用于日志）')
o = GUI0.__new__(GUI0)
o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
o.public_discards = {
    'east': [_MT('sou', 1)],
    'north': [_MT('sou', 2)],
    'west': [],
}
check('B1 2条 在北家河里 ⇒ 现物=是', o._tile_in_opp_river('2条') is True)
check('B2 1条 只在自己河里 ⇒ 不算（现物=否）',
      o._tile_in_opp_river('1条') is False)
check('B3 7万 谁都没出 ⇒ 否', o._tile_in_opp_river('7万') is False)

print()
print('[C] 接线与默认值')
src = open(SRC, encoding='utf-8').read()
check('C1 终盘豁免墙默认 18',
      getattr(mod, 'RETREAT_SAFE_WALL', None) == 18,
      getattr(mod, 'RETREAT_SAFE_WALL', None))
check('C2 追分让路进张阈值默认 20',
      getattr(mod, 'CHASE_YIELD_MIN_UKEIRE', None) == 20)
check('C3 退向听闸门不再写死 15',
      '_tl52 <= 15' not in src and '_tl52 <= RETREAT_SAFE_WALL' in src)
check('C4 追分让路走质量闸',
      'self._chase_yield_allowed(\n                    _fs48, base_shanten, base_ukeire)'
      in src)
check('C5 退听日志带现物标记',
      '终盘安全豁免：保 %s(危%d) 不打' in src
      and '_tile_in_opp_river(' in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')