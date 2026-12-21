"""【r56.81 变异生成器】把 r5681 四个修复逐个回退，验证探针能抓住

用法：python mut_r5681_yaku_truth.py
产出：同目录 mut_r5681_*.py 变异体（每个只回退一处）
纪律：变异体与源码同目录（保证 import 相对路径可用）；回退必须复刻原代码。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
# 【纪律】变异体必须与源码**同目录**：主程序 import mahjong_analyzer_complete，
# 放在 .workbuddy/tools/ 下会 ModuleNotFoundError 裸崩溃 —— 那种 rc=1 不算"被杀"。
OUT_DIR = ROOT
src = open(SRC, encoding='utf-8').read()

MUTS = []

# ---- M1：役牌对子重新算成立役（回到 _c >= 2 全进 routes）----
old1 = """                if _c >= 3:
                    yakuhai_ok = True
                    yakuhai_detail.append(f"{_name}·刻子)")
                else:
                    yakuhai_via_pair.append(f"{_name}·对子)")"""
new1 = """                if _c >= 2:
                    yakuhai_ok = True
                    yakuhai_detail.append(f"{_name}·对子)")"""
MUTS.append(('mut_r5681_m1_baku_route.py', old1, new1,
             'M1 役牌对子当成立役'))

# ---- M2:三色同顺回到"两色即成立" ----
# 【r56.82 锚点更新】差一色的方向分已从 1.5 恢复到 3.0(只入 score 不入 routes)。
old2 = """            if complete_suits >= 3:
                best_sanshoku = max(best_sanshoku, 3.0)
                _sanshoku_full = True
            elif complete_suits == 2:
                best_sanshoku = max(best_sanshoku, 3.0)
            elif complete_suits == 1 and has_partial:
                best_sanshoku = max(best_sanshoku, 1.0)"""
new2 = """            if complete_suits >= 2:
                best_sanshoku = max(best_sanshoku, 3.0)
                _sanshoku_full = True
            elif complete_suits == 1 and has_partial:
                best_sanshoku = max(best_sanshoku, 1.0)"""
MUTS.append(('mut_r5681_m2_sanshoku.py', old2, new2,
             'M2 三色两色即成立'))

# ---- M3:一气通顺回到"两段即成立" ----
# 【r56.82 锚点更新】两段方向分已恢复 3.0,且新增 n_seq==1 档(0.75)。
old3 = """            if n_seq >= 3:
                score += 3.0
                routes.append('一气通顺')
                break
            elif n_seq == 2:"""
new3 = """            if n_seq >= 2:
                score += 3.0
                routes.append('一气通顺')
                break
            elif n_seq == 1:"""
MUTS.append(('mut_r5681_m3_ikki.py', old3, new3,
             'M3 一气两段即成立'))

# ---- M4：对对和回到只数块数（不看单张/槽位）----
old4 = """        pairish = sum(1 for c in cnt.values() if c >= 2)
        _single_b = sum(1 for c in cnt.values() if c == 1)
        # 面子位向上取整：14 张 = 5 位（4 面子 + 将）、11 张 = 4 位、8 张 = 3 位。
        # 用 len//3 会把 11 张截成 3，把合法的"3 刻 + 1 对"误杀。
        _slots_b = (len(tiles) + 1) // 3
        if pairish >= 4 and _single_b == 0 and pairish <= _slots_b:
            score += 2.5
            routes.append('对对和')
        elif pairish == 3 and _single_b == 0:
            score += 1.0"""
new4 = """        pairish = sum(1 for c in cnt.values() if c >= 2)
        if pairish >= 4:
            score += 2.5
            routes.append('对对和')
        elif pairish == 3:
            score += 1.0"""
MUTS.append(('mut_r5681_m4_toitoi.py', old4, new4,
             'M4 对对和只数块数'))

# ---- M5：route_kill_guard 只罚"打成 dead"（删掉新增的 elif 分支）----
# 【纪律】不能写成 `elif False:` —— AST 结构还在，T8d 查不出来（本轮踩到）。
# 必须**整段删除**，让源码真的退回到 r56.80 的状态。
old5 = """                    if _routes_after and _routes_after.get('dead'):
                        route_kill_guard = 10.0
                    # 【r56.81 ★实盘 23:08:44★】不止"打成 dead"才算打断 ——
                    # 把**手里唯一的成立役路**拆掉同样是致命操作。
                    # 该局：副露 123m/456m 无役，暗手 555z 是唯一役源。
                    # 打 1 张白后剩 55z —— 役牌要刻子，55z 不是役，只剩
                    # "差1张"的 potential。旧逻辑只看 dead，而 55z 有
                    # potential ⇒ 非 dead ⇒ 罚 0，引擎于是被"打白还能做
                    # 三色/一气"的假象一路推到打出白。
                    # 判据：打前有成立役路、打后一条不剩（只剩 potential）
                    #      ⇒ 和"打成 dead"同档重罚。这不需要知道具体役种，
                    # 也不误伤"另有活路"的手（那样 after.routes 非空）。
                    elif (not (_routes_after or {}).get('routes')):
                        route_kill_guard = 10.0"""
new5 = """                    if _routes_after and _routes_after.get('dead'):
                        route_kill_guard = 10.0"""
MUTS.append(('mut_r5681_m5_killguard.py', old5, new5,
             'M5 不罚"役源被打掉"(整段删除,退回只罚 dead)'))

# ---- M6:对对和差一步回到旧口径(只数块数==4)----
# 【r56.82】精确判据 = m+t==3 且对子>=2。回退成 `_n_tt==4` 会重新把
# "1 刻 + 3 对"当差一步 ⇒ S1b 负向断言 / D1 探针必须抓住。
old6 = """            _trip_mt = sum(1 for t in _meld_types if t in ('pon', 'kan'))
            _trip_hidden = sum(1 for c in _hc_p.values() if c >= 3)
            _pair_hidden = sum(1 for c in _hc_p.values() if c == 2)
            if _trip_mt + _trip_hidden == 3 and _pair_hidden >= 2:
                potential.append(('对对和', '再碰/摸一组刻子即成'))"""
new6 = """            _trip_mt = sum(1 for t in _meld_types if t in ('pon', 'kan'))
            _trip_hidden = sum(1 for c in _hc_p.values() if c >= 3)
            _pair_hidden = sum(1 for c in _hc_p.values() if c == 2)
            if _n_tt == 4:
                potential.append(('对对和', '再碰/摸一组刻子即成'))"""
MUTS.append(('mut_r5682_m6_toitoi_loose.py', old6, new6,
             'M6 对对和差一步回退成"只数 4 块"(1 刻+3 对误报)'))

# ---- M7:删掉吃分支的 _near_yakuhai_ok 放行 ----
# 【r56.89 锚点更新】吃硬门槛已合并为
# `elif ((_pot_near or _pot_ty_live) and _sh_a <= 1 and _speed_gain >= 1):`，
# 旧锚点 `elif _pot_near and _sh_a is not None and _sh_a <= 0:` 已不存在。
# 新变异：整段退回"只认 _pot_near + 已听牌"的旧条件（连 yakuhai tier 一起删），
# R6（役牌对子）应被 probe_r5682_meld_near B 段抓成 ❌。
old7 = """                    if _near_yakuhai_ok:
                        # 【r56.82】役牌对子差1张成刻的一步近路:用户 2026-10-22
                        # 定稿"对子=差1张,仍可 ✅ 吃碰"。它不是**成立**役,但属
                        # "1 张内定役";吃后仍听牌 ⇒ 放行(不硬 ❌),与碰/杠同档。
                        tips.append(
                            f"✅ 吃后仍听牌,且有役牌对子差 1 张成刻的一步近路 "
                            f"—— 1 张内定役,吃放行")
                    elif ((_pot_near or _pot_ty_live)
                          and _sh_a is not None and _sh_a <= 1
                          and _speed_gain is not None and _speed_gain >= 1):"""
new7 = """                    if _pot_near and _sh_a is not None and _sh_a <= 0:"""
MUTS.append(('mut_r5682_m7_chi_near.py', old7, new7,
             'M7 删掉吃分支近路放行(R6 回退成 ❌)'))

# ---- M8:strong_ok 不再认 "内定役" ----
old8 = """                                                or '可做【' in t or '确定成立' in t
                                                or '内定役' in t"""
new8 = """                                                or '可做【' in t or '确定成立' in t"""
MUTS.append(('mut_r5682_m8_strong_kw.py', old8, new8,
             'M8 strong_ok 去掉"内定役"关键词(R6/R8 裁决掉回 ⚠️)'))

# ---- M9:删掉"只剩【役牌】一条役路"的 r56.82 兜底警告 ----
old9 = """        # 【r56.82】routes 为空、potential 只有"役牌对子差1张成刻"这一条时,
        # 同口径提示"只剩【役牌】一条役路" —— ✅ 放行不等于无风险,风险照报。
        elif (not after['routes'] and _near_yakuhai
              and len(after.get('potential') or []) == len(_near_yakuhai)):
            tips.append("⚠️ 副露后只剩【役牌】一条役路,别无退路")"""
new9 = ""
MUTS.append(('mut_r5682_m9_r6b_warn.py', old9, new9,
             'M9 删掉 R6b "只剩【役牌】一条役路" 警告'))

# ---- M10:把 _near_yakuhai_ok 求值提到 _full_furiten_after 之前(事故原形)----
# A1 源码序断言必须抓住:该变量在上面还没赋值 ⇒ NameError。
old10 = """        _sh_b = before.get('shanten')
        _sh_a = after.get('shanten')"""
new10 = """        _sh_b = before.get('shanten')
        _sh_a = after.get('shanten')
        _near_yakuhai_ok = (bool(_near_yakuhai) and _sh_a is not None
                            and _sh_a <= 0 and not _full_furiten_after)"""
MUTS.append(('mut_r5682_m10_order.py', old10, new10,
             'M10 _near_yakuhai_ok 提前求值(引用未赋值的 _full_furiten_after)'))

ok = 0
for fname, old, new, desc in MUTS:
    if old not in src:
        print(f'[SKIP] {desc}: 锚点未匹配（源码已变更？）')
        continue
    mut = src.replace(old, new, 1)
    if mut == src:
        print(f'[SKIP] {desc}: 替换无变化')
        continue
    path = os.path.join(OUT_DIR, fname)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(mut)
    print(f'[OK] {fname}  <- {desc}  ({OUT_DIR})')
    ok += 1

print(f'\n生成 {ok}/{len(MUTS)} 个变异体，目录：{OUT_DIR}')
print('注意：跑完变异验证后请删除这些 mut_r5681_*.py（不要留在源码目录）')
