# -*- coding: utf-8 -*-
"""r58.88 探针：追分期盲区炮封堵（源码结构 + 契约）。

## 实测账（2026-11-13，14 场 69 局净 -54,100，0×1位）
  · 全天落后 ⇒ chase 模式几乎常开（追分放宽 104 次）⇒ r58.50 的
    chase-yield 把 r58.48 双臂（危险度校正）整个跳过 ⇒ 危 0-3 盲区炮
    4 笔 ≈ -26,600（2条 危1 -8000、西 危0 -2600、白 危3 -8000、
    1筒 危1 -8000）；
  · 19:00:00 实锤：立直在场，进张护栏把 Top1 推到 8条(危10)，r58.54
    硬规则因"找不到危≤3 替代（全场最低危5）"放弃 ⇒ 危10 出门 -7,700。

## 修法三处
  ①等效威胁臂/②热桌下限臂：chase-yield 不再跳过（校正≠禁令）
  ③r58.54 硬规则：危≥10 分支 chase 不豁免 + 不要求危≤3（换全场最低危，
    按 (危,分) 双键选）

## 本探针验什么
  H1-H5 源码：两臂无 chase 跳过 / 危10 分支存在 / cap 逻辑 / 双键选择
  R    回归契约：危9 普通 chase 场面仍由 chase 豁免（不扩大拦截面）

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5888_chase.py
"""
import io
import os
import sys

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


src = open(SRC, encoding='utf-8').read()

print('[H] 源码结构')
# ① 等效威胁臂：chase 跳过已移除
_k1 = src.find('【r58.88】chase-yield 不再跳过本臂')
chk('H1a 等效威胁臂无 chase 跳过（全文件 0 处臂级跳过）',
    'not _chase_yield48:' not in src
    and _k1 > 0)
# ② 热桌下限臂
_k2 = src.find('【r58.88】chase-yield 不再跳过本臂(理由同等效威胁臂')
_seg2 = src[_k2:_k2 + 400]
chk('H1b 热桌下限臂无 chase 跳过',
    'if THREAT_ALL_ON and opp_danger:' in _seg2)
# ③ 危10 分支
_k88 = src.find('_lr_hard10 = False')
chk('H2 危10 分支存在', _k88 > 0)
seg = src[_k88:_k88 + 1800]
chk('H3 chase 只在危≥10 时不豁免',
    '_lr_gate = (not _chase_yield48) or _lr_hard10' in seg)
chk('H4 危10 cap=9 / 危9 维持 ≤3',
    '_lr_cap = (9 if _lr_hard10 else int(LAST_RULE_SAFE))' in seg)
chk('H5 双键选择 (危,分)', '((_dv, _sc) if _lr_hard10 else _sc)' in seg)
chk('H6 危9 普通 chase 仍豁免（不扩大拦截面）',
    'not _chase_yield48) or _lr_hard10' in seg)

print('[R] 回归契约（源码级）')
chk('R1 LAST_RULE_DANGER/SAFE 常量未动',
    "ZSMJ_LAST_RULE_DANGER', '9'" in src and "ZSMJ_LAST_RULE_SAFE', '3'" in src)
chk('R2 r58.87 振听收紧仍在车',
    "ZSMJ_FURITEN_TP_DISCOUNT', '2'" in src)
chk('R3 r58.82 零提速否决仍在车',
    "ZSMJ_MELD_ZERO_GAIN_VETO', '1'" in src)

print()
if FAILS:
    print('FAILED %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL PASS')
