# -*- coding: utf-8 -*-
"""r58.72 探针：读牌 sync 时牌河（分母）不许被滞后快照缩水。

真实场景（logs/auto_debug_20261109.log）：
  12:44:03 east 舍2 手切2 河[1条·白]   ← 正确
  12:44:10 east 舍1 手切2 河[1条]       ← 白牌丢了，报"物理不可能"
"""
import io, os, sys

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
SRC = os.path.join(ROOT, "日麻记牌器增强版.py")
P = F = 0
def chk(n, c, d=""):
    global P, F
    if c: P += 1; print(f"  [PASS] {n}" + (f"  {d}" if d else ""))
    else: F += 1; print(f"  [FAIL] {n}" + (f"  {d}" if d else ""))

src = io.open(SRC, encoding="utf-8", errors="replace").read()

print("[A] 静态")
chk("A1 常量 RIVER_MERGE_MODE 已定义", "RIVER_MERGE_MODE = os.environ.get(" in src)
chk("A2 清空动作受 RIVER_MERGE_MODE 保护",
    "if not RIVER_MERGE_MODE:\n            for pos_key in self.public_discards:" in src)
chk("A3 回填改为只补尾部", "if RIVER_MERGE_MODE:\n                    # 【r58.72】" in src)
chk("A4 回滚开关存在", "ZSMJ_RIVER_MERGE" in src)

print("[B] 行为：复现 12:44:03 → 12:44:10 的缩水")
def sync(public_discards, snap_codes, merge=True):
    """照抄源码逻辑。public_discards: dict pos->list（分母）
       snap_codes: dict pos->list[str]（快照牌河）"""
    import copy
    pd = copy.deepcopy(public_discards)
    if not merge:
        for k in pd: pd[k] = []
    for pk, codes in snap_codes.items():
        have = len(pd.get(pk) or [])
        codes = list(codes or [])
        if merge:
            codes = codes[have:] if len(codes) > have else []
        pd.setdefault(pk, [])
        pd[pk].extend(codes)
    return pd

# 12:44:03 状态：east 河 [1条, 白]
pd_now = {'east': ['1条', '白'], 'north': ['9万'], 'west': ['南']}
# 12:44:10 快照：只有 [1条]（滞后，丢了白）
snap = {'east': ['1条'], 'north': ['9万'], 'west': ['南']}

r_new = sync(pd_now, snap, merge=True)
chk("B1 合并模式：east 仍为 2 张（白没丢）", len(r_new['east']) == 2, f"实际{len(r_new['east'])}")
chk("B2 合并模式：内容仍是 [1条, 白]", r_new['east'] == ['1条', '白'], str(r_new['east']))

r_old = sync(pd_now, snap, merge=False)
chk("B3 旧模式（对照）：east 缩到 1 张（复现 bug）", len(r_old['east']) == 1, f"实际{len(r_old['east'])}")

print("[C] 手切不变量（分子按分母长度对齐后）")
def align_mq(mq, river):
    out = {}
    for pk, lst in river.items():
        want = len(lst)
        cur = list(mq.get(pk) or [])
        if len(cur) > want: cur = cur[:want]
        elif len(cur) < want: cur = cur + [True]*(want-len(cur))
        out[pk] = cur
    return out

mq = {'east': [False, False]}   # 2 张手切
m1 = align_mq(mq, r_new)
td1 = sum(1 for f in m1['east'] if not f)
chk("C1 合并模式：手切2 <= 舍牌2", td1 <= len(r_new['east']), f"手切{td1} 舍牌{len(r_new['east'])}")
m0 = align_mq(mq, r_old)
td0 = sum(1 for f in m0['east'] if not f)
chk("C2 旧模式（对照）：对齐后手切被截成 1（读牌信号丢失）",
    td0 == 1, f"手切{td0}")

print("[D] 快照超前时仍能补齐")
pd2 = {'east': ['1条']}
snap2 = {'east': ['1条', '白', '3万']}
r2 = sync(pd2, snap2, merge=True)
chk("D1 快照更长时补到 3 张", len(r2['east']) == 3, str(r2['east']))

print("[E] 不变量：任意滞后量下 舍牌数不减")
import random
random.seed(23)
bad = 0
for _ in range(400):
    n_have = random.randint(0, 14)
    n_snap = random.randint(0, 14)
    pd = {'east': ['x']*n_have}
    sn = {'east': ['y']*n_snap}
    r = sync(pd, sn, merge=True)
    if len(r['east']) < n_have:
        bad += 1
chk("E1 400 组随机：舍牌数从未减少", bad == 0, f"违规 {bad}")

print("-"*60)
print(f"PASS={P} FAIL={F}")
sys.exit(1 if F else 0)
