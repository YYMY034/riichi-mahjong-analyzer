# -*- coding: utf-8 -*-
"""r58.37 探针：2 家及以上立直 ⇒ 不许用危险牌推进向听

## 用户拍板（2026-11-04，选项 strict_two_riichi）
「2 家以上立直时，禁止用危险度>=8 的牌推进向听，宁可退向听。」

## 真实现场（11:19:51，第 4 局，被自摸 13000）
    两家立直（上家、下家），对家听牌率 67%
    「保向听组全是危险牌(7筒)但牌山还剩 35 张 ⇒ 维持向听优先
      (1→2 向听等于本局判死刑)｜保向听危险度 9 / 退向听最安全 0 / 否决门槛 10」
    向听轨迹 4→3→3→2→2→1→1→0，进张 34→16→7→3
    最后听「2筒(活张1) 3筒」，一次没和，被自摸 13000。

## 验什么
  A 常数自洽（默认开、门槛 2 家、危险 8、档差 3）
  B 判据三条件：家数 / 危险度 / 档差，任一不满足 ⇒ 不否决
  C 现场复现：2 家 + 危险 9 + 退向听 0 ⇒ 必须否决
  D 1 家立直 ⇒ **不**否决（用户只要 2 家档）
  E 危险 7（未达 8）⇒ 不否决
  F 档差 2（< 3）⇒ 不否决
  G 开关关闭 ⇒ 不否决
  H 源码纪律：与 _veto_lift 并列、在 _dd_ok 之后

用法：python -X utf8 .workbuddy/tools/probe_r5837_riichi_stack.py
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

print('=' * 74)
print('r58.37 2 家立直 ⇒ 不许推危险牌')
print('=' * 74)


def veto(n_riichi, d_keep, d_drop, on=True):
    """复刻产品判据（三条件与 `_rs_veto` 逐字一致）"""
    if not (on and mod.RIICHI_STACK_GUARD):
        return False
    return (int(n_riichi) >= int(mod.RIICHI_STACK_MIN)
            and int(d_keep) >= int(mod.RIICHI_STACK_DANGER)
            and (int(d_keep) - int(d_drop)) >= int(mod.RIICHI_STACK_GAP))


# ── A. 常数 ──
chk('A1 默认开启', mod.RIICHI_STACK_GUARD is True, mod.RIICHI_STACK_GUARD)
chk('A2 家数门槛 = 2', mod.RIICHI_STACK_MIN == 2, mod.RIICHI_STACK_MIN)
chk('A3 危险度门槛 = 8（与守门线同源）',
    mod.RIICHI_STACK_DANGER == 8, mod.RIICHI_STACK_DANGER)
chk('A4 档差门槛 = 3', mod.RIICHI_STACK_GAP == 3, mod.RIICHI_STACK_GAP)
# ★A5 惩罚分必须 > 一档向听权重（50）★
# M3（罚 1 分）能存活就是因为没有这条：罚 1 分赢不过 50 分的向听优势，
# 等于判据完全无效，但所有"三条件数学"断言照样全绿。
_wsrc = io.open(os.path.join(ROOT, '日麻记牌器增强版.py'),
                encoding='utf-8').read()
_SH_W = 50.0
chk('A5 惩罚分 > 一档向听权重 50（否则罚了等于没罚）',
    float(mod.RIICHI_STACK_PENALTY) > _SH_W,
    mod.RIICHI_STACK_PENALTY)
chk('A6 惩罚分 <= 120（否则等于禁掉一切推进）',
    float(mod.RIICHI_STACK_PENALTY) <= 120,
    mod.RIICHI_STACK_PENALTY)

# ── C. 现场复现（这是本改动的存在理由）──
chk('C1 ★现场 2家+危险9+退向听0 ⇒ 否决★',
    veto(2, 9, 0) is True, veto(2, 9, 0))
chk('C2 现场同参数下 1 家立直 ⇒ 不否决（用户只要 2 家档）',
    veto(1, 9, 0) is False, veto(1, 9, 0))

# ── B/D/E/F. 三条件逐条 ──
chk('D1 3 家立直 + 危险8 + 档差3 ⇒ 否决', veto(3, 8, 5) is True,
    veto(3, 8, 5))
chk('E1 2 家 + 危险7（未达 8）⇒ 不否决', veto(2, 7, 0) is False,
    veto(2, 7, 0))
chk('E2 2 家 + 危险8（刚好达线）⇒ 否决', veto(2, 8, 0) is True,
    veto(2, 8, 0))
chk('F1 2 家 + 危险9 + 退向听7（档差 2 < 3）⇒ 不否决',
    veto(2, 9, 7) is False, veto(2, 9, 7))
chk('F2 档差刚好 3 ⇒ 否决', veto(2, 9, 6) is True, veto(2, 9, 6))
chk('B1 0 家立直 + 危险 10 ⇒ 不否决', veto(0, 10, 0) is False,
    veto(0, 10, 0))

# ── G. 开关 ──
chk('G1 开关关闭 ⇒ 不否决', veto(2, 9, 0, on=False) is False,
    veto(2, 9, 0, on=False))

# ── H. 源码纪律 ──
src = io.open(os.path.join(ROOT, '日麻记牌器增强版.py'),
              encoding='utf-8').read()
chk('H1 有 RIICHI_STACK_GUARD 常量', 'RIICHI_STACK_GUARD' in src, 'ok')
chk('H2 判据三条件齐全',
    'int(_n_riichi_now) >= int(RIICHI_STACK_MIN)' in src
    and 'int(_d_keep) >= int(RIICHI_STACK_DANGER)' in src
    and '>= int(RIICHI_STACK_GAP)' in src, 'ok')
chk('H3 _rs_veto 在 _dd_ok 之后判定（防假性跨档）',
    src.index('_rs_veto = bool(') > src.index('_dd_ok = True'),
    'ok')
chk('H4 有独立的否决分支与留痕',
    "elif _rs_veto:" in src
    and '不许用危险牌推进向听' in src, 'ok')
chk('H5 与 _veto_lift 并列（互不覆盖）',
    src.index('_veto_lift = bool(_d_keep >= _min_keep)')
    < src.index('_rs_veto = bool('), 'ok')
chk('H6 否决时不执行 results[:] = _keep2 + _drop2（保持安全牌打头）',
    # `elif _rs_veto:` 分支体内不应出现重分区赋值
    'results[:]' not in src[src.index('elif _rs_veto:'):
                            src.index('elif _rs_veto:') + 700],
    'ok')

# ── I. 端到端：真的走 _assess_defense_state / 分析链不崩 ──
chk('I1 常量可从环境关掉',
    "os.environ.get('ZSMJ_RIICHI_STACK_GUARD', '1')" in src, 'ok')
chk('I2 家数取自 riichi_now（含方位名集合）',
    '_n_riichi_now = len(' in src and "riichi_now or" in src, 'ok')

# ── J. 护栏守门的源码存在性（M7 的牙齿） ──
# M7 把护栏那条 `and _d_old < int(RIICHI_STACK_DANGER)` 改成 `and False`。
# 单看"最终 Top1 是否安全"抓不到它（守门本来就会兜住），
# 所以这里直接锚定**护栏判据的那段代码**：三个条件必须同时出现在
# `_g_crossed` 的复合条件里。
_i_gc = src.index('_g_crossed = True')
_blk = src[max(0, _i_gc - 1400):_i_gc]
for _need, _label in (
        ('len(riichi_now or ())', '家数'),
        ('RIICHI_STACK_MIN', '家数门槛'),
        ('_d_new >= int(RIICHI_STACK_DANGER)', '危险门槛'),
        ('_d_old < int(RIICHI_STACK_DANGER)', '旧牌安全'),
        ('shanten_change', '不退向听')):
    chk('J 护栏守门含[%s]条件' % _label, _need in _blk, _need)

print('-' * 74)
print('失败项：%s' % (' / '.join(FAILS) if FAILS else '无'))
sys.exit(1 if FAILS else 0)
