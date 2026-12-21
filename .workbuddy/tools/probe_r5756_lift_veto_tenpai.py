# -*- coding: utf-8 -*-
"""r57.56 探针：已听牌 + 局面高危 ⇒ 「抬回否决」门槛由档10 回落到档9

背景（2026-10-29 11:07:53 实盘）：
  已听牌、牌山剩 27 张、上家听 3筒 危险度 **9/10**、
  `_max_opponent_tenpai_rate()` 报**对家听牌率 99%**。
  r57.50 把"已听牌"的门槛抬到档10（`max(thr+1, _EXTREME_VETO)`），
  于是档9 不够格 ⇒ 走「维持向听优先」⇒ 硬打 3筒。

  但 r57.50 用的 7.9% 是**全场平均**放铳率；r57.52 已实测
  「全场最高对手听牌率 ≥80%」时放铳率 12.0%，<50% 时只有 2.4%
  —— 5 倍区分度。同一个档9 在不同局面下不是一回事。

本探针验证：
  T1 原口径零回归（不传 opp_tenpai ⇒ 与 r57.50 完全一致）
  T2 新局面口径（≥80% + 牌山≥15 才降档，边界逐项钉死）
  T3 现场复现（11:07:53 那手必须被否决）
  T4 源码在位

用法: python .workbuddy/tools/probe_r5756_lift_veto_tenpai.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import 日麻记牌器增强版 as M

G = M.CompleteMahjongRecordEnhancedGUI
EXTREME = G._EXTREME_VETO
OVER = G._LIFT_VETO_OVER

PASS = 0
FAIL = 0
FAILS = []


def ck(name, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        FAILS.append(f"{name}  {detail}")
        print(f"  ❌ {name}  {detail}")


def sec(t):
    print(f"\n{'=' * 68}\n{t}\n{'=' * 68}")


# ---------------------------------------------------------------- T1
def t1():
    sec("T1 原口径零回归（不传 opp_tenpai）")
    f = G._lift_veto_min_danger
    ck("T1.1 已听牌 thr=8 ⇒ 档10", f(0, 8) == max(8 + OVER, EXTREME), repr(f(0, 8)))
    ck("T1.2 已听牌 thr=6 ⇒ 档10", f(0, 6) == EXTREME, repr(f(0, 6)))
    ck("T1.3 已听牌 thr=10 ⇒ 档11", f(0, 10) == 11, repr(f(0, 10)))
    ck("T1.4 未听牌 thr=8 ⇒ 档9", f(1, 8) == 9, repr(f(1, 8)))
    ck("T1.5 未听牌 thr=6 ⇒ 档7", f(2, 6) == 7, repr(f(2, 6)))
    ck("T1.6 thr=0 ⇒ None", f(0, 0) is None, repr(f(0, 0)))
    ck("T1.7 thr=None ⇒ None", f(0, None) is None, repr(f(0, None)))
    # 显式传 None 也必须与不传一致
    ck("T1.8 显式 opp_tenpai=None 同 T1.1",
       f(0, 8, opp_tenpai=None, tiles_left=27) == f(0, 8), repr(f(0, 8, None, 27)))


# ---------------------------------------------------------------- T2
def t2():
    sec("T2 新局面口径（已听牌 + 高危 + 有未来 ⇒ 档9）")
    f = G._lift_veto_min_danger
    ck("T2.1 opp=99 tiles=27 ⇒ 档9（现场场景）", f(0, 8, 99.0, 27) == 9, repr(f(0, 8, 99.0, 27)))
    ck("T2.2 opp=80.0 tiles=27 ⇒ 档9（下边界含）", f(0, 8, 80.0, 27) == 9, repr(f(0, 8, 80.0, 27)))
    ck("T2.3 opp=79.9 tiles=27 ⇒ 档10（上边界外）", f(0, 8, 79.9, 27) == 10, repr(f(0, 8, 79.9, 27)))
    ck("T2.4 opp=99 tiles=15 ⇒ 档9（牌山下边界含）", f(0, 8, 99.0, 15) == 9, repr(f(0, 8, 99.0, 15)))
    ck("T2.5 opp=99 tiles=14 ⇒ 档10（终盘不降）", f(0, 8, 99.0, 14) == 10, repr(f(0, 8, 99.0, 14)))
    ck("T2.6 opp=99 tiles=0 ⇒ 档10（未知牌山保守）", f(0, 8, 99.0, 0) == 10, repr(f(0, 8, 99.0, 0)))
    ck("T2.7 未听牌 opp=99 ⇒ 仍档9（本就不受此改动影响）",
       f(1, 8, 99.0, 27) == 9, repr(f(1, 8, 99.0, 27)))
    ck("T2.8 未听牌 opp=99 tiles=27 thr=6 ⇒ 档7",
       f(1, 6, 99.0, 27) == 7, repr(f(1, 6, 99.0, 27)))
    ck("T2.9 脏数据 opp='abc' ⇒ 不炸，档10",
       f(0, 8, 'abc', 27) == 10, repr(f(0, 8, 'abc', 27)))
    ck("T2.10 脏数据 tiles=None ⇒ 不炸", f(0, 8, 99.0, None) in (9, 10),
       repr(f(0, 8, 99.0, None)))
    ck("T2.11 已听牌 thr=10 时不会被降到 10 以下",
       f(0, 10, 99.0, 27) == 11, repr(f(0, 10, 99.0, 27)))


# ---------------------------------------------------------------- T3
def t3():
    sec("T3 现场复现：2026-10-29 11:07:53")
    # 全表(阈值8)：3筒:9  4条:6  6条:6  1万:4 ... 最低 0
    d_keep, d_drop, thr = 9, 0, 8
    base_shanten, opp, tiles = 0, 99.0, 27

    # ① 三条基本判据是否成立
    base_veto = G._danger_lift_veto(d_keep, d_drop, thr)
    ck("T3.1 _danger_lift_veto(9,0,8) 成立", base_veto is True, repr(base_veto))

    # ② 旧口径（r57.50）门槛
    old_need = max(thr + OVER, EXTREME)
    ck("T3.2 旧门槛=档10 ⇒ 9 不够格（修复前的错误行为）",
       old_need == 10 and not (d_keep >= old_need), f'need={old_need} d={d_keep}')

    # ③ 新口径门槛
    new_need = G._lift_veto_min_danger(base_shanten, thr, opp, tiles)
    ck("T3.3 新门槛=档9（局面高危降档）", new_need == 9, repr(new_need))
    ck("T3.4 9 >= 9 ⇒ 本手必须被否决（改打安全牌）",
       d_keep >= new_need, f'd={d_keep} need={new_need}')

    # ④ 反例：同一手但全场无人听牌 ⇒ 仍不否决（不能一刀切）
    calm_need = G._lift_veto_min_danger(base_shanten, thr, 40.0, tiles)
    ck("T3.5 同一手但对手听牌率 40% ⇒ 门槛仍档10 ⇒ 不否决",
       calm_need == 10 and not (d_keep >= calm_need), f'need={calm_need}')

    # ⑤ 反例：终盘（牌山 10 张）⇒ 不降档
    end_need = G._lift_veto_min_danger(base_shanten, thr, 99.0, 10)
    ck("T3.6 同一手但牌山仅 10 张 ⇒ 门槛仍档10",
       end_need == 10, repr(end_need))


# ---------------------------------------------------------------- T4
def t4():
    sec("T4 源码在位")
    with open(os.path.join(ROOT, '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()

    ck("T4.1 签名含 opp_tenpai", 'def _lift_veto_min_danger(cls, base_shanten, thr, opp_tenpai=None' in src)
    # 【r57.84 同步】这两条原来是**闭合右括号**的字面匹配
    # （`'tiles_left=0):'` / `... or 0))"`），r57.84 在签名与调用点尾部
    # 追加了 `keep_unique` ⇒ 右括号位置后移 ⇒ 假失败。
    # 断言意图是"参数在位"，不是"它是最后一个参数" ⇒ 去掉右括号依赖。
    ck("T4.2 签名含 tiles_left",
       'tiles_left=0' in src.split('def _lift_veto_min_danger')[1][:200])
    ck("T4.3 有 80.0 局面阈值", 'float(opp_tenpai) >= 80.0' in src)
    ck("T4.4 有牌山 15 张门槛", 'int(tiles_left) >= 15' in src)
    ck("T4.5 调用点传了 opp_tenpai=_opp_tp",
       'opp_tenpai=_opp_tp,' in src)
    ck("T4.6 调用点传了 tiles_left",
       "tiles_left=(getattr(self, 'tiles_left', 0) or 0)" in src)
    ck("T4.7 _min_keep 已初始化", '_min_keep = None' in src)
    ck("T4.8 日志带局面高危标注", '局面高危(最高对手听牌率' in src)


def main():
    print("r57.56 探针：已听牌 + 局面高危 ⇒ 抬回否决门槛回落档9")
    print(f"Python {sys.version.split()[0]}  |  _EXTREME_VETO={EXTREME} OVER={OVER}")
    t1()
    t2()
    t3()
    t4()
    print(f"\n{'=' * 68}")
    print(f"结果: {PASS} 通过 / {FAIL} 失败")
    if FAILS:
        print("失败项:")
        for x in FAILS:
            print(f"  - {x}")
    print('=' * 68)
    return 0 if FAIL == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
