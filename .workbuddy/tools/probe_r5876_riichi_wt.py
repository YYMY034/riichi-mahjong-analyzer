# -*- coding: utf-8 -*-
"""r58.76 探针：_evaluate_riichi 判役必须传 winning_tile。

实锤 2026-11-09 22:50:33：门清听 2万/5万 **真无役**，但因漏传
winning_tile 被判成「平和」假役 ⇒ 绕过无役分支 ⇒ 被"大番路线"拦下
⇒ 不立直 ⇒ 无役不能荣和，只能等自摸，等于放弃和牌。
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

print("[A] 静态：_evaluate_riichi 里两处 analyze_yaku 都传了 winning_tile")
# 定位该段
i = src.find("# ⑤ 找出\"打一张后即听牌\"的形态")
j = src.find("if y_now and not yk_now:", i)
seg = src[i:j] if i > 0 and j > i else ""
chk("A1 找到 ⑤ 判役段", bool(seg), f"长度 {len(seg)}")
n_call = seg.count("YakuAnalyzer.analyze_yaku(")
n_wt = seg.count("winning_tile=wt")
chk("A2 两处 analyze_yaku 都带 winning_tile", n_call == 2 and n_wt == 2,
    f"analyze_yaku={n_call} winning_tile={n_wt}")

print("[B] 行为：假平和必须被真实待ち形破掉")
sys.path.insert(0, os.path.join(ROOT, ".workbuddy", "tools"))
import importlib.util
spec = importlib.util.spec_from_file_location("mjmod", SRC)
m = importlib.util.module_from_spec(spec); sys.modules["mjmod"] = m
spec.loader.exec_module(m)
MT = m.MahjongTile; YA = m.YakuAnalyzer
SU = {'万': 'man', '筒': 'pin', '条': 'sou'}
HO = '东南西北白发中'
def make(s):
    return [MT('honor', HO.index(t)+1) if t in HO
            else MT(SU[t[-1]], int(t[:-1])) for t in s.split()]

h13 = make("5条 4筒 3万 4万 5筒 8条 2万 6条 6筒 9条 7条 5万 4条")
wt = make("2万")[0]

y_no = YA.analyze_yaku(h13+[wt], is_menzen=True, is_richi=False,
                       round_wind='east', seat_wind='east', is_sanma=False)
y_yes = YA.analyze_yaku(h13+[wt], winning_tile=wt, is_menzen=True,
                        is_richi=False, round_wind='east', seat_wind='east',
                        is_sanma=False)
chk("B1 不传 winning_tile ⇒ 假平和（复现 bug）", '平和' in y_no, str(y_no))
chk("B2 传 winning_tile ⇒ 无役（正确）", y_yes == [], str(y_yes))

print("[C] 立直后必须有役")
y_ri = YA.analyze_yaku(h13+[wt], winning_tile=wt, is_menzen=True,
                       is_richi=True, round_wind='east', seat_wind='east',
                       is_sanma=False)
chk("C1 立直后役含「立直」", '立直' in y_ri, str(y_ri))

print("[D] 口径一致性：与 _win_has_yaku（无役权威）同源")
k = src.find("def _win_has_yaku")
seg2 = src[k:k+2500]
chk("D1 _win_has_yaku 传 winning_tile", "winning_tile=wt" in seg2)

print("-"*60)
print(f"PASS={P} FAIL={F}")
sys.exit(1 if F else 0)
