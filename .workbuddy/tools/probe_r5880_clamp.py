# -*- coding: utf-8 -*-
"""r58.80 探针：被碰走的牌导致 手切>舍牌 时，读取点必须截尾对齐。

实锤 logs/auto_debug_20261110.log：
  13:06:55 north 舍6 手切6 河[9筒·东·9条·9万·中·白]   ← 正常
  13:06:56 自动碰 白（北家刚出）
  13:07:01 north 舍5 手切6 河[9筒·东·9条·9万·中]       ← 白被碰走，差值+1
"""
import io, os, re, sys

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
SRC = os.path.join(ROOT, "日麻记牌器增强版.py")
P = F = 0
def chk(n, c, d=""):
    global P, F
    if c: P += 1; print(f"  [PASS] {n}" + (f"  {d}" if d else ""))
    else: F += 1; print(f"  [FAIL] {n}" + (f"  {d}" if d else ""))

src = io.open(SRC, encoding="utf-8", errors="replace").read()

print("[A] 静态")
chk("A1 常量 TSUMOGIRI_CLAMP_ON_READ 已定义",
    "TSUMOGIRI_CLAMP_ON_READ = os.environ.get(" in src)
chk("A2 读取点有截尾逻辑", "_mq_flags = _mq_flags[-_n_river:]" in src)
chk("A3 用 len(discards) 作基准", "_n_river = len(discards)" in src)
chk("A4 回滚开关存在", "ZSMJ_TSUMOGIRI_CLAMP" in src)
# 确认插入位置在 _tedashi 计算之前
i_clamp = src.find("_n_river = len(discards)")
i_tedashi = src.find("_tedashi = sum(1 for f in _mq_flags if not f)")
chk("A5 截尾在 _tedashi 之前执行", 0 < i_clamp < i_tedashi,
    f"clamp@{i_clamp} tedashi@{i_tedashi}")

print("[B] 行为：复现 13:06:55 → 13:07:01")
def tedashi_calc(mq_flags, n_river, clamp=True):
    flags = list(mq_flags)
    if clamp and len(flags) > n_river:
        flags = flags[-n_river:] if n_river else []
    return sum(1 for f in flags if not f)

# 13:06:55：6 张标记，牌河 6 张
mq = [False]*6      # 全手切
r = tedashi_calc(mq, 6, clamp=True)
chk("B1 碰之前：手切6 = 舍牌6", r == 6, f"手切{r}")

# 13:07:01：白被碰走，牌河 5 张，标记仍 6 条
r_new = tedashi_calc(mq, 5, clamp=True)
chk("B2 碰之后（修复）：手切5 = 舍牌5", r_new == 5, f"手切{r_new}")
r_old = tedashi_calc(mq, 5, clamp=False)
chk("B3 碰之后（旧逻辑，复现bug）：手切6 > 舍牌5", r_old == 6, f"手切{r_old}")

print("[C] 不变量：任意情况下 手切 <= 舍牌")
import random
random.seed(5)
bad = 0
for _ in range(600):
    n_mq = random.randint(0, 20)
    n_river = random.randint(0, 20)
    mq = [random.choice([True, False]) for _ in range(n_mq)]
    t = tedashi_calc(mq, n_river, clamp=True)
    if t > n_river:
        bad += 1
chk("C1 600 组随机全部满足 手切<=舍牌", bad == 0, f"违规 {bad}")

print("[D] 边界")
chk("D1 牌河 0 张 ⇒ 手切 0", tedashi_calc([False, False], 0) == 0)
chk("D2 标记为空 ⇒ 手切 0", tedashi_calc([], 5) == 0)
chk("D3 标记少于牌河 ⇒ 不补（保持原值）",
    tedashi_calc([False], 10) == 1, "不能凭空造手切")

print("-"*60)
print(f"PASS={P} FAIL={F}")
sys.exit(1 if F else 0)
