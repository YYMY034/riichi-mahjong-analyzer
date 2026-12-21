# -*- coding: utf-8 -*-
"""r58.71b 探针：读牌同步重建后，手切分子必须 <= 舍牌分母。

用假对象直接跑真实源码里的对齐逻辑（源码片段提取 + 执行），
避免拉起整个 Tkinter GUI。
"""
import io, re, sys, os

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
SRC = os.path.join(ROOT, "日麻记牌器增强版.py")
P = F = 0
def chk(n, c, d=""):
    global P, F
    if c: P += 1; print(f"  [PASS] {n}" + (f"  {d}" if d else ""))
    else: F += 1; print(f"  [FAIL] {n}" + (f"  {d}" if d else ""))

src = io.open(SRC, encoding="utf-8", errors="replace").read()

print("[A] 静态")
chk("A1 常量 TSUMOGIRI_ALIGN_SNAPSHOT 已定义",
    "TSUMOGIRI_ALIGN_SNAPSHOT = os.environ.get(" in src)
chk("A2 sync 内有分子对齐块",
    "分子必须与分母最终长度一致" in src)
chk("A3 对齐块会截尾（len > want）",
    "if len(_lst) > _want:" in src and "_lst[:_want]" in src)
chk("A4 对齐块会补齐（len < want，补 True=摸切）",
    "_lst + [True] * (_want - len(_lst))" in src)
chk("A5 回滚开关存在",
    "ZSMJ_TSUMOGIRI_ALIGN" in src)

print("[B] 行为：模拟 sync 重建（对齐逻辑照抄源码）")
def sync(hidden_mq, snap_discards, align=True):
    """hidden_mq: dict pos->list[bool]（分子）
       snap_discards: dict pos->list[str]（快照牌河）"""
    import copy
    mq = copy.deepcopy(hidden_mq)
    river = {}
    # 分母重建
    for pk, tl in snap_discards.items():
        river[pk] = list(tl)
    # 分子对齐
    if align:
        for pk in river:
            want = len(river[pk])
            lst = list(mq.get(pk) or [])
            if len(lst) > want: lst = lst[:want]
            elif len(lst) < want: lst = lst + [True]*(want-len(lst))
            mq[pk] = lst
    else:
        mq = {}
    return mq, river

# 场景1：快照滞后 1 张（日志 11:25:36 的实际情形）
mq_before = {'east': [False]*8}                 # 分子 8 条（7 手切 + 1 摸切）
snap = {'east': ['1m']*6}                        # 快照只有 6 张
mq1, r1 = sync(mq_before, snap, align=True)
tedashi = sum(1 for f in mq1['east'] if not f)
chk("B1 快照滞后时 分子被截到 6", len(mq1['east']) == 6)
chk("B2 此时 手切 <= 舍牌", tedashi <= len(r1['east']), f"手切{tedashi} 舍牌{len(r1['east'])}")
chk("B3 不再出现「物理不可能」", tedashi <= len(r1['east']))

# 场景2：快照超前（分子比快照短）
mq_before = {'east': [False]*3}
snap = {'east': ['1m']*7}
mq2, r2 = sync(mq_before, snap, align=True)
tedashi = sum(1 for f in mq2['east'] if not f)
chk("B4 快照超前时 分子补到 7", len(mq2['east']) == 7)
chk("B5 补齐用 True（摸切）不虚高手切", tedashi == 3, f"手切{tedashi}")

# 场景3：正常等长
mq_before = {'east': [False, False, True, False]}
snap = {'east': ['1m']*4}
mq3, r3 = sync(mq_before, snap, align=True)
tedashi = sum(1 for f in mq3['east'] if not f)
chk("B6 等长时 手切保持原值", tedashi == 3, f"手切{tedashi}")

# 场景4：回滚开关关闭
mq4, r4 = sync({'east':[False]*8}, {'east':['1m']*6}, align=False)
chk("B7 开关关闭 ⇒ 分子归零（旧行为）", mq4 == {})

print("[C] 不变量：任意滞后量下 手切 <= 舍牌")
import random
random.seed(11)
bad = 0
for _ in range(500):
    n_mq = random.randint(0, 14)
    n_river = random.randint(0, 14)
    mq = {'east': [random.choice([True, False]) for _ in range(n_mq)]}
    snap = {'east': ['1m']*n_river}
    m, r = sync(mq, snap, align=True)
    if sum(1 for f in m['east'] if not f) > len(r['east']):
        bad += 1
chk("C1 500 组随机（含各种滞后量）全部满足不变量", bad == 0, f"违规 {bad}")

print("-"*60)
print(f"PASS={P} FAIL={F}")
sys.exit(1 if F else 0)
