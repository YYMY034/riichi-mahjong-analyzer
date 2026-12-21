# -*- coding: utf-8 -*-
"""r58.71 探针：手切分子（_opp_tsumogiri）与舍牌分母（public_discards）
必须**同进同出** —— 不能出现「分子多 1 条」。

判据（全部静态解析源码 + 行为断言）：
  A. 源码里分子 if 与 分母 if 用的是**同一个** `_in_river` 变量
  B. 分子条件含 `_in_river`（旧 bug：只有 pos_key）
  C. 分母条件含 `_in_river`
  D. 行为：pos_key 不在 public_discards 时，两个计数器都不增长
  E. 行为：pos_key 在 public_discards 时，两个都增长 1
  F. 回归：手切数永远 <= 舍牌数（不再触发「物理不可能」）
"""
import io, re, sys, os

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
SRC = os.path.join(ROOT, "日麻记牌器增强版.py")

P = F = 0
def chk(name, cond, detail=""):
    global P, F
    if cond:
        P += 1; print(f"  [PASS] {name}" + (f"  {detail}" if detail else ""))
    else:
        F += 1; print(f"  [FAIL] {name}" + (f"  {detail}" if detail else ""))

src = io.open(SRC, encoding="utf-8", errors="replace").read()

print("[A-C] 静态：两处条件同源")
chk("A1 存在 _in_river 定义",
    "_in_river = bool(pos_key and pos_key in self.public_discards)" in src)
chk("A2 分子 if 使用 _in_river",
    re.search(r"if \(not is_my_discard and _in_river\s*\n\s*and game_data\.get\('moqie'\) is not None\):", src) is not None)
chk("A3 分母 if 使用 _in_river",
    re.search(r"if _in_river:\s*\n\s*self\.public_discards\[pos_key\]\.append\(", src) is not None)
chk("B1 分子**不再**只判 pos_key（旧 bug 已消除）",
    "if (not is_my_discard and pos_key\n" not in src)
chk("C1 分母**不再**重复写 in public_discards（已收敛到 _in_river）",
    "if pos_key and pos_key in self.public_discards:\n                    self.public_discards[pos_key].append(" not in src)

print("[D-E] 行为：模拟两条写入路径")

class FakeTile:
    def __init__(self, s, v): self.suit, self.value = s, v
    def __repr__(self): return f"{self.value}{self.suit}"

def simulate(pos_key, in_river_keys, moqie, is_my_discard):
    """按修复后的逻辑跑一次 discard 帧，返回 (分子增, 分母增)"""
    public_discards = {k: [] for k in in_river_keys}
    opp_tsumogiri = {}
    # --- 修复后的逻辑 ---
    _in_river = bool(pos_key and pos_key in public_discards)
    d_mq = 0
    if not is_my_discard and _in_river and moqie is not None:
        opp_tsumogiri.setdefault(pos_key, []).append(bool(moqie))
        d_mq = 1
    d_river = 0
    if _in_river:
        public_discards[pos_key].append(FakeTile('man', 5))
        d_river = 1
    return d_mq, d_river

# D: pos_key 不在 public_discards（这是触发旧 bug 的场景）
d_mq, d_river = simulate('west', ['east','south','north'], True, False)
chk("D1 方位键缺失时 分子不增", d_mq == 0, f"分子+{d_mq}")
chk("D2 方位键缺失时 分母不增", d_river == 0, f"分母+{d_river}")
chk("D3 方位键缺失时 两者一致（仍同进同出）", d_mq == d_river)

# E: 正常场景
d_mq, d_river = simulate('west', ['east','south','west','north'], True, False)
chk("E1 正常时 分子+1", d_mq == 1)
chk("E2 正常时 分母+1", d_river == 1)
chk("E3 正常时 两者一致", d_mq == d_river)

# 我方出牌：分子不该记，分母该记（语义不同，这是设计如此）
d_mq, d_river = simulate('west', ['east','south','west','north'], True, True)
chk("E4 我方舍牌：分子不记（读牌信号只记别家）", d_mq == 0)
chk("E5 我方舍牌：分母照记（牌河要有自己的牌）", d_river == 1)

print("[F] 回归：全序列不变量 手切 <= 舍牌")
import random
random.seed(7)
bad = 0
for trial in range(300):
    keys = ['east','south','west','north']
    # 随机制造"方位键缺失"的窗口
    alive = set()
    mq = {}; river = {}
    for _ in range(40):
        if random.random() < 0.12:
            alive = set(random.sample(keys, random.randint(0, 4)))
        pos = random.choice(keys)
        moqie = random.choice([True, False, None])
        is_my = random.random() < 0.02
        _in_river = bool(pos and pos in alive)
        if not is_my and _in_river and moqie is not None:
            mq[pos] = mq.get(pos, 0) + 1
        if _in_river:
            river[pos] = river.get(pos, 0) + 1
    for k in keys:
        if mq.get(k, 0) > river.get(k, 0):
            bad += 1
chk("F1 300 组随机序列，手切数从未超过舍牌数", bad == 0, f"违规 {bad} 次")

print("-" * 62)
print(f"PASS={P} FAIL={F}")
sys.exit(1 if F else 0)
