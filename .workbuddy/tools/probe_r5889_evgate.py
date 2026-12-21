# -*- coding: utf-8 -*-
"""r58.89 行为探针：EV 攻守终审（逐字提取源码规则块执行）。

## 立论
  数学核三战三胜（+14.6/+11.2/+7.9）的核心判据上桌：
  EV_push = P_win×E_WIN − P_deal(危)×E_LOSS；
  EV_push<0 且 EV_fold−EV_push≥800（立直在场、非 chase）⇒ 换最安全候选。

## 场景（危险度→放铳率用 r58.80 实测映射表）
  A 靶心：危10 Top1(P和30%,EV−360) + 危2 退向替代 ⇒ 换安全
  B 强手不弃：听牌 P和92% 打危8 ⇒ EV_push 2728 > 0 ⇒ 不干预
  C chase-yield 在场 ⇒ 不干预（追分让路）
  D 开关关 ⇒ 不干预
  E margin 调 3000 ⇒ 不干预（灵敏度可调）
  F 最安全候选是死手 ⇒ 跳过它，找不到合格替代就不动
  G 危7 推进（P和45%,EV+1170>0）⇒ 不干预（EV 为正不拦）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5889_evgate.py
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
_start = src.find('【r58.89】EV 攻守终审 —— 最后一道门')
assert _start > 0
# 块体 = 从 try: 到配对的 except
_try = src.find('        try:', _start)
_end41 = src.find('【r58.41】', _try)
BLOCK = src[_try:_end41]

DANGER = {}


class _StubSelf(object):
    tiles_left = 20

    def _danger_of_result(self, r, riichi_now):
        return DANGER.get(r['tile'], 0)


def run_case(cands, top, chase=False, gate=True, margin=800, wall=20):
    """cands: [(tile, sh, uke, danger)]；返回 Top1 tile。"""
    DANGER.clear()
    DANGER.update({c[0]: c[3] for c in cands})
    _StubSelf.tiles_left = wall
    results = [{'tile': c[0], 'shanten_after': c[1], 'new_ukeire': c[2],
                'total_score': 100 - i * 5} for i, c in enumerate(cands)]
    # ★真实管线里 top_recommend[0] 是 results 的成员（同一对象、全字段）★
    top_obj = next(r for r in results if r['tile'] == top)
    ns = {
        'self': _StubSelf(),
        'riichi_now': ['south'],
        'results': results,
        'top_recommend': [top_obj],
        '_chase_yield48': chase,
        '_trace_mark': lambda m: None,
        'auto_diag': lambda m, tag='GUARD': None,
        'EV_GATE_ON': gate,
        'EV_GATE_MARGIN': margin,
        'E_WIN_EV': mod.E_WIN_EV,
        'E_LOSS_EV': mod.E_LOSS_EV,
        'TENPAI_DRAW_V_EV': mod.TENPAI_DRAW_V_EV,
        'DANGER_P_MAP': mod.DANGER_P_MAP,
        '_ev_win_prob': mod._ev_win_prob,
        'int': int, 'float': float, 'str': str, 'len': len,
        'min': min, 'max': max,
    }
    exec(textwrap.dedent(BLOCK), ns)
    return ns['top_recommend'][0]['tile']


print('[A] 靶心：晚局 2向听+危10 Top1(P和~10%,EV-1120) + 危2 退向 ⇒ 换安全')
t = run_case([('X10', 2, 8, 10), ('S2', 3, 20, 2)], top='X10', wall=12)
chk('A1 Top1 换成 S2', t == 'S2', t)

print('[B] 强手不弃：听牌 P和92% 打危8 ⇒ EV 为正不干预')
t = run_case([('X8', 0, 8, 8), ('S1', 1, 12, 1)], top='X8')
chk('B1 Top1 仍= X8', t == 'X8', t)

print('[C] chase-yield 在场 ⇒ 不干预')
t = run_case([('X10', 1, 9, 10), ('S2', 2, 20, 2)], top='X10', chase=True)
chk('C1 Top1 仍= X10', t == 'X10', t)

print('[D] 开关关 ⇒ 不干预')
t = run_case([('X10', 1, 9, 10), ('S2', 2, 20, 2)], top='X10', gate=False)
chk('D1 Top1 仍= X10', t == 'X10', t)

print('[E] margin=3000 ⇒ 不干预（灵敏度）')
t = run_case([('X10', 1, 9, 10), ('S2', 2, 20, 2)], top='X10', margin=3000)
chk('E1 Top1 仍= X10', t == 'X10', t)

print('[F] 最安全候选是死手 ⇒ 跳过，无合格替代就不动')
cands = [('X10', 1, 9, 10), ('DEAD', 2, 20, 2), ('M5', 2, 8, 5)]
DANGER.clear()
DANGER.update({c[0]: c[3] for c in cands})
results = [{'tile': c[0], 'shanten_after': c[1], 'new_ukeire': c[2],
            'total_score': 100 - i * 5} for i, c in enumerate(cands)]
for r in results:
    if r['tile'] == 'DEAD':
        r['yaku_reach_after'] = 0
        r['yaku_reach_before'] = 1
ns = {'self': _StubSelf(), 'riichi_now': ['south'], 'results': results,
      'top_recommend': [next(r for r in results if r['tile'] == 'X10')],
      '_chase_yield48': False,
      '_trace_mark': lambda m: None,
      'auto_diag': lambda m, tag='GUARD': None,
      'EV_GATE_ON': True, 'EV_GATE_MARGIN': 800,
      'E_WIN_EV': mod.E_WIN_EV, 'E_LOSS_EV': mod.E_LOSS_EV,
      'TENPAI_DRAW_V_EV': mod.TENPAI_DRAW_V_EV,
      'DANGER_P_MAP': mod.DANGER_P_MAP, '_ev_win_prob': mod._ev_win_prob,
      'int': int, 'float': float, 'str': str, 'len': len,
      'min': min, 'max': max}
exec(textwrap.dedent(BLOCK), ns)
chk('F1 Top1 仍= X10（死手 DEAD 被跳过，M5 的 EV 差距不足）',
    ns['top_recommend'][0]['tile'] == 'X10',
    ns['top_recommend'][0]['tile'])

print('[G] 危7 推进（EV 为正）⇒ 不干预（不拦正常牌效）')
t = run_case([('X7', 1, 9, 7), ('S1', 1, 12, 1)], top='X7')
chk('G1 Top1 仍= X7', t == 'X7', t)

print('[H] 源码契约')
chk('H1 EV_GATE_ON 默认开', "ZSMJ_EV_GATE', '1'" in src)
chk('H2 margin 默认 800', "ZSMJ_EV_GATE_MARGIN', '800'" in src)
chk('H3 门在 FINAL 汇总之前（最后一层）',
    0 < src.find('【r58.89】EV 攻守终审') < src.find('【r58.41】Top1 终局定稿汇总'))
chk('H4 chase 豁免在场', 'and not _chase_yield48):' in src[src.find('【r58.89】EV 攻守终审 —— 最后一道门'):][:1400])

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
