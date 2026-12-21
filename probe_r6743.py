import importlib.util
import os
import sys
import types

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_AKOCHAN'] = '1'
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get('ZSMJ_PROBE_SRC') or os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('mlog_gui6743', SRC)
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


TXT = ('🔔 ⚠️谨慎 可碰: 东（手中2张，西家刚出）→ 📌 碰不改变向听（2），'
       '速度上不吃亏 | ⚠️ 七对子路线作废：门清4对（2向听），这次碰用掉'
       '其中的对子 —— 七对子是门清专技，副露即全废（提速0，不为真提速'
       '弃整条路线） | ✅ 碰后可做【役牌·东(场风·刻子)】（副露后仍有役）')


def mk(hand_e=2, river_e=2, meld_e=0, dora_e=0):
    o = GUI0.__new__(GUI0)
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    o.player_hands = {'east': [_MT('honor', 1)] * hand_e + [_MT('man', 5)]}
    o.public_discards = {'north': [_MT('honor', 1)] * (river_e if river_e else 0),
                         'west': [_MT('honor', 1)] * 1 if river_e >= 2 else []}
    if river_e == 1:
        o.public_discards = {'north': [_MT('honor', 1)], 'west': []}
    o.player_melds = {'east': [], 'south': [],
                      'west': [{'tiles': [_MT('honor', 1)] * meld_e}] if meld_e else [],
                      'north': []}
    o.current_dora_indicators = [_MT('honor', 1)] * dora_e
    return o


print('[A] 死役牌碰检测')
o = mk(hand_e=2, river_e=2)
check('A1 手2 + 河2 = 四张全见 ⇒ 候选(东)',
      o._meld_dead_yakuhai_candidate(TXT) == '东',
      o._meld_dead_yakuhai_candidate(TXT))

o = mk(hand_e=2, river_e=1)
check('A2 只见到 3 张（第4张还在牌山）⇒ 不候选',
      o._meld_dead_yakuhai_candidate(TXT) is None)

o = mk(hand_e=1, river_e=2)
check('A3 手里只有 1 张（不是对子）⇒ 不候选',
      o._meld_dead_yakuhai_candidate(TXT) is None)

o = mk(hand_e=2, river_e=1, dora_e=1)
check('A4 河1 + 宝牌指示牌1 = 四张全见 ⇒ 候选',
      o._meld_dead_yakuhai_candidate(TXT) == '东')

check('A5 文案没有「役牌/刻子」⇒ 不候选',
      mk(hand_e=2, river_e=2)._meld_dead_yakuhai_candidate(
          '🔔 ⚠️谨慎 可碰: 东 → 碰不改变向听') is None)

o = mk(hand_e=2, river_e=2)
check('A6 非碰窗口（吃）⇒ 不候选',
      o._meld_dead_yakuhai_candidate(
          '🔔 ⚠️谨慎 可吃: 东 → 役牌 刻子') is None)

print()
print('[B] 仲裁层 hard_allow（akochan 过也不否决）')
def mk_arb(verdict):
    o = GUI0.__new__(GUI0)
    o._ako_peek_reaction = lambda t: verdict
    o._ako_timeout_n = 0
    o._set_meld_alert = lambda *a, **k: None
    o.player_hands = {'east': [_MT('honor', 1), _MT('honor', 1),
                               _MT('man', 5)]}
    o.turn_manager = types.SimpleNamespace(get_my_position=lambda: 'east')
    return o

_none = {'type': 'none', 'moves': [{'type': 'none'}]}
_pon = {'type': 'pon', 'pai': 'E', 'consumed': ['E', 'E'],
        'moves': [{'type': 'pon'}]}

diags.clear()
o = mk_arb(_none)
res = o._ako_meld_arbiter_apply(1, True, TXT, (1, 3), hard_allow=True)
check('B1 akochan 过 + hard_allow ⇒ 仍推荐（不否决）', res == (1, True), res)
check('B2 留痕', any('死役牌碰' in m for t, m in diags), diags[-2:])

diags.clear()
o = mk_arb(_none)
res = o._ako_meld_arbiter_apply(1, True, TXT, (1, 3), hard_allow=False)
check('B3 没开 hard_allow ⇒ 照旧被 akochan 否决',
      res == (1, False) and any('副露否决' in m for t, m in diags), res)

diags.clear()
o = mk_arb(_pon)
res = o._ako_meld_arbiter_apply(1, False, TXT, (1, 3), hard_veto=True)
check('B4 r67.41 死手硬否决不受影响（本地否 + ako 想碰 ⇒ 否）',
      res == (1, False), res)

diags.clear()
o = mk_arb(_pon)
res = o._ako_meld_arbiter_apply(1, True, TXT, (1, 3), hard_allow=True)
check('B5 akochan 要碰 + hard_allow ⇒ 正常接管', res == (1, True), res)

print()
print('[C] 接线与默认值')
src = open(SRC, encoding='utf-8').read()
check('C1 默认关（对照臂只记日志）',
      getattr(mod, 'MELD_DEAD_YAKUHAI', None) is False)
check('C2 调用点传 hard_allow=_meld_dead_yh_allow',
      'hard_allow=_meld_dead_yh_allow' in src)
check('C3 检测在 _w_zero 且「可碰」下触发',
      "if _w_zero and '可碰' in _w_txt:" in src)
check('C4 env 开的那支才抬 _w_yaku',
      "if MELD_DEAD_YAKUHAI:\n"
      "                            _w_yaku = True" in src)

print()
if fails:
    print('FAILED %d 项：%s' % (len(fails), ', '.join(fails)))
    sys.exit(1)
print('ALL PASS')