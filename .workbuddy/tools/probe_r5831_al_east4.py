# -*- coding: utf-8 -*-
"""r58.31 探针：all-last 判定必须认识四人东。

## 用户原话（2026-11-03 深夜）

> 「你看我就是打不到第一啊，亏死了」

## 实锤

段位房打的是 **四人东**（11-03 全天 180 局场风全 E，仅爆仓南入），
但 all-last 两处判定硬编码 '南4'：

  ① `_assess_position_strategy`：`is_all_last = ('南4局' in stage)`
     —— 末位进攻(safety ×0.75→×0.6525)/领先防守(×1.35→×1.6875)的放大
  ② `_evaluate_riichi` P2③ AL 追分：`'南4' in stage`
     —— 落后 ≤AL_CHASE_GAP 把 ⚠️谨慎 抬 ✅

stage 在四人东恒为「东N局」⇒ 两条**从未生效**。
11-03 全天：35 个东4局，10 个落后 ≤10000（追分射程内）。

## 本探针验什么

  A `_is_all_last_stage`：南4局恒真；东4局默认真；东3/南1 假
  B 默认开关必须为开（KINGDOM_AL_INCLUDE_EAST4 True）
  C 场况偏置集成：东4末位 ⇒ safety 0.75×0.87；东3末位 ⇒ 0.75（无放大）
  D 场况偏置集成：东4领先 ⇒ 1.35×1.25；东3领先 ⇒ 1.35
  E 南4局旧路径不受影响（南4 领先 ⇒ 1.6875）
  F 开关关（ZSMJ_AL_INCLUDE_EAST4=0）⇒ 东4 不再是 all-last、南4 仍真
  G 追分分支源码改走 `_is_all_last_stage`，且不再有裸 `'南4' in stage`
  H 文案不再写死「南4」

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5831_al_east4.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod_31a', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI

IAL = mod._is_all_last_stage

print('=== A `_is_all_last_stage` ===')
chk('A1 南4局 恒真', IAL('南4局') is True, '')
chk('A2 东4局 默认真', IAL('东4局') is True, '')
chk('A3 东3局 假', IAL('东3局') is False, '')
chk('A4 南1局 假', IAL('南1局') is False, '')
chk('A5 空/None 安全', IAL('') is False and IAL(None) is False, '')

print('=== B 默认开关 ===')
chk('B1 KINGDOM_AL_INCLUDE_EAST4 默认 True',
    mod.KINGDOM_AL_INCLUDE_EAST4 is True, '')

print('=== C/D/E 场况偏置集成 ===')


class _Var:
    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v


def _bias(stage_scores, chang, ju, dealer=False):
    g = GUI.__new__(GUI)
    g.game_scores = list(stage_scores)
    g.game_chang = chang
    g.game_ju = ju
    g.tiles_left = 30
    g._get_my_abs_seat_num = lambda: 0
    g.is_dealer_var = _Var(bool(dealer))
    return g._assess_position_strategy()


# 东4：我 15000 第4位（我坐 0 位 ⇒ 把最低分放座位 0；chang=0, ju=3）
out = _bias([15000, 35000, 22000, 28000], 0, 3)
chk('C1 东4末位 bias=offense', out.get('bias') == 'offense', out.get('reason'))
chk('C2 东4末位 safety 放大 0.75×0.87',
    abs(out['w_safety_mult'] - 0.75 * 0.87) < 1e-9, out['w_safety_mult'])
# 东3：同一局面 ju=2
out3 = _bias([15000, 35000, 22000, 28000], 0, 2)
chk('C3 东3末位 无末局放大（0.75）',
    abs(out3['w_safety_mult'] - 0.75) < 1e-9, out3['w_safety_mult'])
chk('C4 东3 与 东4 必须不同（否则死代码没修）',
    abs(out3['w_safety_mult'] - out['w_safety_mult']) > 0.01, '')
# 东4 领先
out1 = _bias([40000, 20000, 22000, 18000], 0, 3)
chk('D1 东4领先 bias=defense', out1.get('bias') == 'defense', '')
chk('D2 东4领先 safety 1.35×1.25',
    abs(out1['w_safety_mult'] - 1.35 * 1.25) < 1e-9, out1['w_safety_mult'])
# 南4 旧路径（chang=1, ju=3）
outs = _bias([40000, 20000, 22000, 18000], 1, 3)
chk('E1 南4领先 safety 1.35×1.25（旧路径不受影响）',
    abs(outs['w_safety_mult'] - 1.35 * 1.25) < 1e-9, outs['w_safety_mult'])

print('=== F 开关关 ⇒ 东4 退出 all-last ===')
os.environ['ZSMJ_AL_INCLUDE_EAST4'] = '0'
_spec2 = importlib.util.spec_from_file_location('gui_mod_31b', SRC)
mod2 = importlib.util.module_from_spec(_spec2)
_spec2.loader.exec_module(mod2)
chk('F1 开关关后东4 不是 all-last',
    mod2._is_all_last_stage('东4局') is False, '')
chk('F2 开关关后南4 仍是 all-last',
    mod2._is_all_last_stage('南4局') is True, '')
os.environ.pop('ZSMJ_AL_INCLUDE_EAST4', None)

print('=== G/H 源码形态 ===')
src = open(SRC, encoding='utf-8').read()
chk('G1 偏置处改走 _is_all_last_stage',
    'is_all_last = _is_all_last_stage(stage)' in src, '')
chk('G2 追分分支改走 _is_all_last_stage',
    'KINGDOM_AL_MODE and _is_all_last_stage(stage)' in src, '')
chk('G3 不再有裸 \'南4\' in stage（旧判定清零）',
    ("'南4' in stage" not in src) and ("'南4局' in stage" not in src), '')
chk('H1 追分文案不再写死 南4',
    '【金间·AL追分】末局落后' in src, '')
chk('H2 末位进攻文案不再写死 南4',
    '（末局最后一圈，更要冲）' in src, '')
chk('H3 反向证明非死代码：helper 定义存在',
    'def _is_all_last_stage(stage):' in src, '')

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 23 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（23 项）')
