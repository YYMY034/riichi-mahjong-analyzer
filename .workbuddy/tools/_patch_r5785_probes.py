# -*- coding: utf-8 -*-
"""r57.85 探针更新：三个套件各补"金间档"预期（都因 nomi-first / 一向听对日
的预期变化而失败）。原则：机制测试段关新开关（保留工艺覆盖），另加新行为
断言；runner 基线同步 +3/+2。
每处替换断言唯一命中。
"""
import os

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
TMP = os.path.join(ROOT, '.workbuddy', 'tmp')


def patch(path, pairs):
    with open(path, encoding='utf-8') as f:
        s = f.read()
    for name, old, new in pairs:
        if new in s and old not in s:
            print('SKIP(已应用)', os.path.basename(path), name)
            continue
        n = s.count(old)
        assert n == 1, '%s: %s 锚点命中 %d（应 1）' % (os.path.basename(path), name, n)
        s = s.replace(old, new, 1)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(s)
    print('OK', os.path.basename(path))


# ── 1) r5643 危险闸门：B3/B4 关金间开关验旧契约，B5/B6 验新阈值 ──
p1 = os.path.join(TMP, 'probe_r5643_danger_all.py')
patch(p1, [
    ('关开关', "r_d2 = mk('D', 1, 0, {'east': 0, 'south': 0, 'north': 0})",
     "r_d2 = mk('D', 1, 0, {'east': 0, 'south': 0, 'north': 0})\n"
     "CUR.KINGDOM_PUSH_1SHANTEN = False   # 【r57.85】B3/B4 先验玉间旧契约"),
    ('B5B6', """chk('B4 C 被垫后（非立直7>=6）', rs[-1]['tile'] == 'C',
    [r['tile'] for r in rs])""",
     """chk('B4 C 被垫后（非立直7>=6）', rs[-1]['tile'] == 'C',
    [r['tile'] for r in rs])
CUR.KINGDOM_PUSH_1SHANTEN = True     # 【r57.85 金间档】一向听对日 6→8
th, rs = guard([r_c, r_d2], riichi_now={'east'}, fold_sort=False,
               base_shanten=1)
print('  金间阈值=%s 分区后=%s' % (th, [r['tile'] for r in rs]))
chk('B5 【金间】一向听阈值=8', th == 8, str(th))
chk('B6 【金间】7 分不再垫后', [r['tile'] for r in rs] == ['C', 'D'],
    [r['tile'] for r in rs])"""),
])

# ── 2) r5691 craft 窗口：加载后关 nomi-first，文件尾加 E 组新行为断言 ──
p2 = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5691_craft_window.py')
patch(p2, [
    ('关开关', "spec.loader.exec_module(CUR)",
     "    spec.loader.exec_module(CUR)\n"
     "    CUR.KINGDOM_NOMI_FIRST = False   "
     "# B/C/D 组测 craft 机制本身；nomi-first 见 E 组"),
    ('E组', """print()
print('===== 结果：%d PASS / %d FAIL =====' % (PASS[0], FAIL[0]))""",
     """print()
print('===== E. 【r57.85 金间档】KINGDOM_NOMI_FIRST：ty 绕路让位 nomi 先制 =====')
CUR.KINGDOM_NOMI_FIRST = True
gE = mkinst(44)
rE = gE._evaluate_riichi(parse('234m 456m 789p 55s 46s 5p'), [], False, 1, None)
ck('E1 ty 场景跳过 craft（state=noyaku）', rE.get('state') == 'noyaku',
   repr(rE.get('state')))
ck('E2 verdict ✅ nomi 先制立直', str(rE.get('verdict', '')).startswith('✅'),
   repr(rE.get('verdict')))
ck('E3 _craft_target 已清空', gE._craft_target is None,
   repr(gE._craft_target))
CUR.KINGDOM_NOMI_FIRST = False

print()
print('===== 结果：%d PASS / %d FAIL =====' % (PASS[0], FAIL[0]))"""),
])

# ── 3) r5757_craft_ty：G5 测 ty 机制本身 ⇒ 关 nomi-first ──
p3 = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5757_craft_ty.py')
patch(p3, [
    ('G5关开关', "        full.RIICHI_CRAFT_TY = True",
     "        full.RIICHI_CRAFT_TY = True\n"
     "        mod.KINGDOM_NOMI_FIRST = False   "
     "# 【r57.85】G5 测 ty 机制本身；nomi-first 行为由 r5691 E 组覆盖"),
])

# ── 4) runner 基线：r5643 14→16，r5691 32→35 ──
p4 = os.path.join(ROOT, '.workbuddy', 'tools', 'run_regress_r5678.py')
patch(p4, [
    ('r5643 基线', '"probe_r5643_danger_all.py"),         "14")',
     '"probe_r5643_danger_all.py"),         "16")'),
    ('r5691 基线', '"probe_r5691_craft_window.py"), "32")',
     '"probe_r5691_craft_window.py"), "35")'),
])

print('全部探针补丁完成')
