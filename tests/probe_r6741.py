import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6741', SRC)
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


print('[A] 本地无役死手判定')
o = GUI0.__new__(GUI0)
dead1 = '🔔 ⚠️谨慎 可吃: 8筒 → 7筒8筒9筒 | 6筒7筒8筒 → ❌ 不推荐：副露后无役，唯一役路【立直】被打断，和不了牌'
check('A1 无役文案 ⇒ 死手', o._meld_local_dead_hand(False, dead1) is True)
check('A2 只写「和不了牌」也认',
      o._meld_local_dead_hand(False, '副露会拆掉立直，和不了牌') is True)
check('A3 本地已推荐 ⇒ 不是死手（不拦 ako）',
      o._meld_local_dead_hand(True, dead1) is False)
check('A4 有役文案 ⇒ 不拦',
      o._meld_local_dead_hand(False, '⚠️谨慎 可碰: 中 → 确定有役，碰后仍听牌') is False)
_dead_real = ('🔔 ⚠️谨慎 可吃: 8筒 → 7筒8筒9筒 | 6筒7筒8筒（最优 6筒7筒8筒）'
              '（南家刚出）→ 🎭 战术放行（无役搅局）：起手3向听 ⇒ 一定胡档，'
              '本次吃提速 3→2 向听 | ⚠️ 但要清楚：**这手放弃和牌** —— '
              '无役副露荣和、自摸都不成立。收益只有两条：消耗对手进张、'
              '手牌变少更好打安全牌。目标是拖到流局，不是胡牌。')
check('A6 12-12 16:23 实盘原文（放弃和牌/无役搅局）⇒ 死手',
      o._meld_local_dead_hand(False, _dead_real) is True)
check('A7 同一文本但本地已推荐 ⇒ 不拦',
      o._meld_local_dead_hand(True, _dead_real) is False)
mod.AKO_MELD_DEAD_VETO = False
check('A5 env 关 ⇒ 不拦', o._meld_local_dead_hand(False, dead1) is False)
mod.AKO_MELD_DEAD_VETO = True

print()
print('[B] 仲裁层硬否决')
def mk_arb(verdict, hand=None):
    o = GUI0.__new__(GUI0)
    o._ako_peek_reaction = lambda t: verdict
    o._ako_timeout_n = 0
    o.player_hands = {'east': list(hand or [_MT('pin', 5), _MT('pin', 5),
                                            _MT('sou', 2), _MT('sou', 3), _MT('man', 9)])}
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o._ako_post_meld_answer = None
    o._auto_chi_preferred = None
    o._set_meld_alert = lambda *a, **k: None
    return o

_pon = {'type': 'pon', 'pai': '5p', 'consumed': ['5p', '5p'],
        'moves': [{'type': 'pon'}]}
_chi = {'type': 'chi', 'pai': '1s', 'consumed': ['2s', '3s'],
        'moves': [{'type': 'chi'}]}
_none = {'type': 'none', 'moves': [{'type': 'none'}]}

diags.clear()
o = mk_arb(_pon)
res = o._ako_meld_arbiter_apply(1, False, dead1, (1, 3), hard_veto=True)
check('B1 硬否决：akochan 想碰也不采纳', res == (1, False), res)
check('B2 硬否决留痕', any('副露硬否决' in m for t, m in diags), diags[-2:])
check('B3 硬否决不落补打答案/不改吃牌组合',
      o._ako_post_meld_answer is None and o._auto_chi_preferred is None,
      (o._ako_post_meld_answer, o._auto_chi_preferred))

diags.clear()
o = mk_arb(_pon)
res = o._ako_meld_arbiter_apply(1, True, dead1, (1, 3), hard_veto=True)
check('B4 本地已推荐时硬否决不生效（ako 接管照旧）', res == (1, True), res)
check('B5 接管日志仍在', any('副露接管' in m for t, m in diags), diags[-2:])

diags.clear()
o = mk_arb(_pon)
res = o._ako_meld_arbiter_apply(1, False, dead1, (1, 3), hard_veto=False)
check('B6 开关没传/关 ⇒ 恢复旧行为（ako 可顶，原判 否）',
      res == (1, True), res)

diags.clear()
o = mk_arb(_none)
res = o._ako_meld_arbiter_apply(1, False, dead1, (1, 3), hard_veto=True)
check('B7 akochan 也过 + 死手 ⇒ 仍不推荐', res == (1, False), res)

diags.clear()
o = mk_arb(_chi)
res = o._ako_meld_arbiter_apply(0, False, dead1, (1, 2), hard_veto=True)
check('B8 吃也拦（死手窗口不止碰）', res == (0, False)
      and o._auto_chi_preferred is None, (res, o._auto_chi_preferred))

print()
print('[C] 接线')
src = open(SRC, encoding='utf-8').read()
check('C1 常量默认开', getattr(mod, 'AKO_MELD_DEAD_VETO', None) is True)
check('C2 调用点传 hard_veto=self._meld_local_dead_hand(...)',
      'hard_veto=self._meld_local_dead_hand(' in src)
check('C3 仲裁层在接管分支前硬否决',
      src.index('副露硬否决：本地判') < src.index("'[AKO] 副露接管：akochan %s %s（原判 %s）'"))

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')