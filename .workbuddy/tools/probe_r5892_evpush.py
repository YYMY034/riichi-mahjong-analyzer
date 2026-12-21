# -*- coding: utf-8 -*-
"""r58.92 回滚契约探针：EV 正向豁免**已回滚**（悬案）。

## 为什么回滚（2026-11-17 13:21:20 悬案）
  听牌 6 活、墙剩 7、摸 危10 ⇒ 硬闸拆听 ⇒ 流局未听 -1,000。
  表面看 EV(推) = +1,692 > 弃和 -1,000，但：**墙 <10 时模型的 p 被钳 0.6、
  多进张 1 向听被算出 ~50% 胜率——饱和失真**，EV 对比在此不可信。
  r58.68 硬闸有 4/4 放铳的实证账 ⇒ 按预检铁律，模糊单例不做刀，回滚。
  重开条件：模型先做短墙标定（墙 ≤10 的和牌率实测）。

## 本探针守的契约
  P1 硬闸+墙7+危10 ⇒ 照旧换安全（r58.68 行为保留）
  P2 硬闸+墙20+EV 负 ⇒ 照旧换安全
  P3 硬闸+fold ⇒ 照旧换安全
  S  源码：豁免代码不存在（EV_PUSH_OK 无、_hl_ev_ok 无）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5892_evpush.py
"""
import io
import os
import sys
import textwrap

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → %s' % str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

src = open(SRC, encoding='utf-8').read()

# ── 块提取 ──
_k_gate = src.find('if GUARD_LEAK_HARD and len(top_recommend) >= 1:')
_try_gate = src.rfind('        try:', 0, _k_gate)
_end_gate = src.find('# 【r56.49 NN-final】', _k_gate)
BLOCK_GATE = src[_try_gate:_end_gate]
_k54 = src.find('_lr_hard10 = False')
_try54 = src.rfind('        try:', 0, _k54)
_end54 = src.find('【r57.91】', _k54)
BLOCK54 = src[_try54:_end54]
chk('X0 双块提取成功', len(BLOCK_GATE) > 800 and len(BLOCK54) > 800,
    (len(BLOCK_GATE), len(BLOCK54)))

DANGER = {}


class _StubSelf(object):
    tiles_left = 20

    def _danger_of_result(self, r, riichi_now):
        return DANGER.get(r['tile'], 0)


def run_block(block, cands, top, wall, fold_sort=False, push_ok=1000,
              riichi=('south',), chase=False):
    DANGER.clear()
    DANGER.update({c[0]: c[3] for c in cands})
    results = [{'tile': c[0], 'shanten_after': c[1], 'new_ukeire': c[2],
                'total_score': 100 - i * 5} for i, c in enumerate(cands)]
    top_obj = next(r for r in results if r['tile'] == top)
    ns = {'self': _StubSelf(), 'riichi_now': list(riichi),
          'results': results, 'top_recommend': [top_obj],
          '_chase_yield48': chase,
          '_trace_mark': lambda m: None,
          'auto_diag': lambda m, tag='GUARD': None,
          'GUARD_LEAK_HARD': True, 'GUARD_LEAK_GAP': 6,
          'GUARD_LEAK_MIN_DANGER': 8,
          'LAST_RULE_ON': True, 'LAST_RULE_DANGER': 9,
          'LAST_RULE_SAFE': 3, 'HARD10_CHASE_PROOF': False,
          'EV_PUSH_OK': push_ok, 'EV_GATE_ON': True,
          'EV_GATE_MARGIN': 800,
          'E_WIN_EV': mod.E_WIN_EV, 'E_LOSS_EV': mod.E_LOSS_EV,
          'TENPAI_DRAW_V_EV': mod.TENPAI_DRAW_V_EV,
          'DANGER_P_MAP': mod.DANGER_P_MAP, '_ev_win_prob': mod._ev_win_prob,
          '_fold_sort': fold_sort, 'fold_mode': fold_sort,
          'tiles_left': wall, 'int': int, 'float': float, 'str': str,
          'len': len, 'min': min, 'max': max, 'bool': bool}
    exec(textwrap.dedent(block), ns)
    return ns['top_recommend'][0]['tile']


print('[P1] 硬闸+墙7+危10 ⇒ 照旧换安全（r58.68 行为保留）')
# 13:21:20 重建：手 13张 9万5筒9万4筒7条33s9条5筒6筒4条8条5条 + 摸 3筒
t = run_block(BLOCK_GATE,
              [('3p', 0, 6, 10), ('9s', 1, 12, 2)],
              top='3p', wall=7)
chk('P1 Top1 换成 9s（拆听，r58.68 契约）', t == '9s', t)

print('[P2] 硬闸+墙20+2向听+危10(EV 负) ⇒ 照旧换安全')
t = run_block(BLOCK_GATE,
              [('X10', 2, 8, 10), ('S2', 3, 20, 2)],
              top='X10', wall=20)
chk('P2 Top1 换成 S2', t == 'S2', t)

print('[P3] 硬闸+fold 模式 ⇒ 豁免失效（保命优先）')
t = run_block(BLOCK_GATE,
              [('3p', 0, 6, 10), ('9s', 1, 12, 2)],
              top='3p', wall=7, fold_sort=True)
chk('P3 Top1 换成 9s', t == '9s', t)

print('[P4] r58.54+危9+EV ≥ 1000 ⇒ 不换')
# 听牌 10 活、墙 8：pwin = 1-(1-0.6)^3 ≈ 0.936 → EV = 3557-1272 = 2285
t = run_block(BLOCK54,
              [('X9', 0, 10, 9), ('S3', 2, 12, 3)],
              top='X9', wall=8)
chk('P4 Top1 换成 S3（r58.54 契约，无豁免）', t == 'S3', t)

print('[P5] r58.54+危9+EV < 1000+有危3替代 ⇒ 照旧换')
# 2向听 8活、墙20：pwin 低 → EV 负
t = run_block(BLOCK54,
              [('X9', 2, 8, 9), ('S3', 3, 20, 3)],
              top='X9', wall=20)
chk('P5 Top1 换成 S3', t == 'S3', t)

print('[S] 源码契约')
chk('S1 EV_PUSH_OK 赋值/使用已移除', 'EV_PUSH_OK =' not in src and 'EV_PUSH_OK >' not in src)
chk('S2 硬闸豁免已移除', '_hl_ev_ok' not in src)
chk('S3 r58.54 豁免已移除', '_lr_ev_ok' not in src)
chk('S4 双键选择未被破坏', '((_dv, _sc) if _lr_hard10 else _sc)' in src)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
