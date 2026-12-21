# -*- coding: utf-8 -*-
"""r58.38 探针：起手向听三档 + 无役搅局

## 用户原话（2026-11-04，第三次提出）
> 「起手3向听的就设为一定要胡的模式，就快速听大番的容易胡的牌，
>   然后起手56向听的就直接可以准备弃胡或者准备点超大番路线，
>   但是别被人点炮或者打乱别人节奏的搅屎棍，可以无役」

## 三档
  sprint  起手 0~3 ⇒ 一定要胡：只追速度与和牌率，不为大番退向听
  chase   起手 4~5 ⇒ 超大番 or 搅局（允许无役副露）
  abandon 起手 6+  ⇒ 准备弃胡；只有潜力 >= 8 才值得一搏

## 无役搅局六条硬限制（`_chaos_meld_ok`）
  ① 档位 sprint/chase（abandon 不搅）② 巡目 >= 8
  ③ 场上有立直者 ⇒ 不许 ④ 当前向听 >= 2
  ⑤ 必须真的提速 ⑥ 开关打开

## 验什么
  A 三档判档正确（边界 3/4/5/6）
  B 起手未知 ⇒ None（零行为变化）
  C sprint 档策略= speed（不为大番退向听）
  D abandon 档：潜力 < 8 ⇒ speed；>= 8 ⇒ 可搏
  E 无役搅局六条逐条（任一不满足 ⇒ False）
  F 文案：放行必须明说"放弃和牌"
  G 源码纪律：放行分支在硬否决**内部**、有 return、不改 ❌ 语义

用法：python -X utf8 .workbuddy/tools/probe_r5838_start_tier.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    'gui_mod', os.path.join(ROOT, '日麻记牌器增强版.py'))
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
MT = mod.MahjongTile

print('=' * 74)
print('r58.38 起手向听三档 + 无役搅局')
print('=' * 74)


def mk(start=None, turns=0, riichi=()):
    g = GUI.__new__(GUI)
    g._round_start_shanten = start
    g._round_my_discards = turns
    g.riichi_players = set(riichi)
    g.public_discards = {}
    return g


def tier_of(s0):
    g = mk(start=s0)
    return g._start_tier()


# 【探针适配】产品 START_TIER_ON 现默认 False（政策关闭）。本探针测的是
# 机制本身 ⇒ 测期内 patch 开，汇总前还原真值。
_mod_st = mod.START_TIER_ON
mod.START_TIER_ON = True

# ── A. 三档边界 ──
chk('A1 起手 0 ⇒ sprint', tier_of(0) == 'sprint', tier_of(0))
chk('A2 起手 3 ⇒ sprint（边界内）', tier_of(3) == 'sprint', tier_of(3))
chk('A3 起手 4 ⇒ chase（边界）', tier_of(4) == 'chase', tier_of(4))
chk('A4 起手 5 ⇒ chase', tier_of(5) == 'chase', tier_of(5))
chk('A5 起手 6 ⇒ abandon（边界）', tier_of(6) == 'abandon', tier_of(6))
chk('A6 起手 8 ⇒ abandon', tier_of(8) == 'abandon', tier_of(8))

# ── B. 起手未知 ──
chk('B1 起手 None ⇒ None（零行为变化）', tier_of(None) is None, tier_of(None))
_old = mod.START_TIER_ON
try:
    mod.START_TIER_ON = False
    chk('B2 开关关闭 ⇒ None', tier_of(2) is None, tier_of(2))
finally:
    mod.START_TIER_ON = _old

# ── C/D. 策略档位 ──
def strat(s0, shanten, potential=0.0):
    g = mk(start=s0)
    g._measure = None
    # 直接打桩：_start_tier 真跑，其余依赖全 mock
    g._evaluate_big_yaku_strength = lambda *a, **k: (potential, [])
    g._get_known_used_counter = lambda *a, **k: None
    g._get_current_dora_tiles = lambda: []
    g._get_field_status = lambda: {'gap_leader': None, 'tiles_left': 40}
    hand = [MT('man', 1)] * 14
    return g._assess_strategy_tier(hand, [], False, shanten)


try:
    _s = strat(2, 3)
    chk('C1 起手2（sprint）⇒ speed 档', _s.get('tier') == 'speed', _s.get('tier'))
    chk('C2 sprint 理由含"不为大番退向听"',
        '不为大番退向听' in (_s.get('reason') or ''), _s.get('reason'))
    chk('C3 sprint 标记在返回值里',
        _s.get('start_tier') == 'sprint', _s.get('start_tier'))
except Exception as e:
    chk('C1 起手2（sprint）⇒ speed 档', False, repr(e))

try:
    _a1 = strat(6, 4, potential=3.0)
    chk('D1 起手6 潜力3（<8）⇒ speed（不拖时间）',
        _a1.get('tier') == 'speed', _a1.get('tier'))
    _a2 = strat(6, 4, potential=9.0)
    chk('D2 起手6 潜力9（>=8）⇒ 不停在 speed（值得一搏）',
        _a2.get('tier') != 'speed', _a2.get('tier'))
except Exception as e:
    chk('D1 起手6 潜力3（<8）⇒ speed', False, repr(e))

# ── E. 无役搅局六条 ──
def chaos(s0=4, turns=10, riichi=(), sh_now=3, sh_after=2):
    g = mk(start=s0, turns=turns, riichi=riichi)
    if not riichi:
        g._riichi_pos_set = lambda: set()
    return g._chaos_meld_ok(sh_now, sh_after, turn=turns,
                            riichi_now=set(riichi))


chk('E1 六条全满足 ⇒ True（起手4/10巡/无立直/3向/提速）',
    chaos() is True, chaos())
chk('E2 巡目 7（< 8）⇒ False', chaos(turns=7) is False, chaos(turns=7))
chk('E3 有立直者 ⇒ False', chaos(riichi=('south',)) is False,
    chaos(riichi=('south',)))
chk('E4 当前向听 1（< 2）⇒ False',
    chaos(sh_now=1, sh_after=0) is False, chaos(sh_now=1, sh_after=0))
chk('E5 不提速（3→3）⇒ False',
    chaos(sh_now=3, sh_after=3) is False, chaos(sh_now=3, sh_after=3))
chk('E6 越打越慢（3→4）⇒ False',
    chaos(sh_now=3, sh_after=4) is False, chaos(sh_now=3, sh_after=4))
chk('E7 起手6（abandon 档）⇒ False（不搅局）',
    chaos(s0=6) is False, chaos(s0=6))
chk('E8 起手2（sprint 档）⇒ True', chaos(s0=2) is True, chaos(s0=2))
chk('E9 起手3（sprint 边界）⇒ True', chaos(s0=3) is True, chaos(s0=3))
chk('E10 起手未知 ⇒ False', chaos(s0=None) is False, chaos(s0=None))
_old2 = mod.START_TIER_ON
try:
    mod.START_TIER_ON = False
    chk('E11 开关关闭 ⇒ False', chaos() is False, chaos())
finally:
    mod.START_TIER_ON = _old2

# ── F/G. 源码纪律 ──
src = io.open(os.path.join(ROOT, '日麻记牌器增强版.py'),
              encoding='utf-8').read()
_i_dead = src.index("        if after['dead']:")
_i_chaos = src.index("🎭 战术放行（无役搅局）")
chk('G1 放行分支在 `after[\'dead\']` 硬否决**内部**', _i_chaos > _i_dead,
    (_i_dead, _i_chaos))
_blk = src[_i_dead:_i_chaos + 1200]
chk('G2 放行分支有 return（不会继续往下走 ❌）',
    'return tips' in _blk, 'ok')
chk('G3 放行文案明确"放弃和牌"', '放弃和牌' in _blk, 'ok')
chk('G4 放行文案说明"收益只有两条"',
    '消耗对手进张' in _blk and '安全牌' in _blk, 'ok')
chk('G5 不改 ❌ 语义（原分支仍在）',
    '❌ 不推荐：手牌已无役' in src, 'ok')
chk('G6 六条限制函数 _chaos_meld_ok 存在', '_chaos_meld_ok' in src, 'ok')
chk('G7 开关存在（默认关=政策位，机制由探针 patch 验证）',
   'START_TIER_ON' in src and 'ZSMJ_START_TIER_SPRINT_MAX' in src, 'ok')

mod.START_TIER_ON = _mod_st   # 还原产品真值
print('-' * 74)
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)
