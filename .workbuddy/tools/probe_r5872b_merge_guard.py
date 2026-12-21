# -*- coding: utf-8 -*-
"""r58.72b/c 探针：所有 public_discards 清空点都必须受 RIVER_MERGE_MODE 保护，
且 _start_new_game 必须同步清分子。"""
import io, os, re, sys

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
SRC = os.path.join(ROOT, "日麻记牌器增强版.py")
P = F = 0
def chk(n, c, d=""):
    global P, F
    if c: P += 1; print(f"  [PASS] {n}" + (f"  {d}" if d else ""))
    else: F += 1; print(f"  [FAIL] {n}" + (f"  {d}" if d else ""))

src = io.open(SRC, encoding="utf-8", errors="replace").read()
lines = src.splitlines()

print("[A] 所有 public_discards 清空点都有保护")
clears = []
for i, l in enumerate(lines):
    st = l.strip()
    if st.startswith("self.public_discards") and st.endswith("= []"):
        ctx = "\n".join(lines[max(0, i-12):i])
        guarded = "RIVER_MERGE_MODE" in ctx
        clears.append((i+1, st, guarded))
for ln, st, g in clears:
    print(f"    L{ln}: {st[:52]:<54} 保护={g}")
# 只允许 _start_new_game 那处无保护（开局必须清）
unguarded = [c for c in clears if not c[2]]
chk("A1 无保护的清空点只剩 1 处（_start_new_game）",
    len(unguarded) == 1, f"实际 {len(unguarded)} 处")
if unguarded:
    ln = unguarded[0][0]
    ctx = "\n".join(lines[max(0, ln-30):ln])
    chk("A2 那处确实是 _start_new_game", "def _start_new_game" in ctx)

print("[B] _start_new_game 同步清分子")
i_new = next(i for i, l in enumerate(lines) if "def _start_new_game" in l)
seg = "\n".join(lines[i_new:i_new+60])
chk("B1 清了 _opp_tsumogiri", "_opp_tsumogiri = {}" in seg)

print("[C] sync 里两处清空都被保护")
i_sync = next(i for i, l in enumerate(lines)
              if "def _sync_other_players_from_game_state" in l)
seg_sync = "\n".join(lines[i_sync:i_sync+260])
n_guard = seg_sync.count("if not RIVER_MERGE_MODE:")
chk("C1 sync 内至少 2 处 merge 保护", n_guard >= 2, f"实际 {n_guard}")

print("[D] 行为：模拟 15:21:26 那次「清空→重建」")
def sync(public_discards, snap_codes, merge=True):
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

# 15:21:20 west 河[8条]
pd = {'west': ['8条'], 'south': ['9条'], 'east': ['北'], 'north': []}
# 15:21:26 快照：west 空（滞后）
snap = {'west': [], 'south': ['9条'], 'east': ['北'], 'north': []}
r = sync(pd, snap, merge=True)
chk("D1 merge 模式：west 保住 8条", r['west'] == ['8条'], str(r['west']))
r_old = sync(pd, snap, merge=False)
chk("D2 旧模式（对照）：8条 丢失", r_old['west'] == [], str(r_old['west']))

print("-"*60)
print(f"PASS={P} FAIL={F}")
sys.exit(1 if F else 0)
