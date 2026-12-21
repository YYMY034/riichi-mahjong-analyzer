# -*- coding: utf-8 -*-
"""【r57.37】变异测试 —— 验证 probe_r5737_route_plan.py 的断言真有区分度。

## 为什么必须做
记忆里的原话：「没做变异测试的断言等于没写」。上一轮四组变异全部
没跑成（字符串锚点对不上：`B_yakuhai_score` 命中 0、`D_meld_yao`
把 `\\n` 转义丢了生成 `if True:/n` ⇒ SyntaxError）。这一轮改成
**先读源文件校验命中数 = 1** 再落盘，命中 0 或 >1 直接判「变异体没造出来」
（这也是一条失败，不许静默跳过 —— 否则"变异被杀"是假象）。

## 五组变异
M1_sort         排序键退回 `(steps, -han)`     ⇒ B1 必须红（3 番被 1 番压）
M2_yakuhai_tag  删掉役牌对子的 routes.append   ⇒ G2 必须红（分数进了标签没进）
M3_shorten      浮窗压缩返回整条 body          ⇒ H5 必须红（备选没被砍）
M4_meld_yao     副露幺九守门 `if not _meld_yao37:` 改 `if True:` ⇒ F2a 必须红
M5_riichi       门清立直兜底 `if not plans and not is_open_hand:` 改 `if False:`
                                               ⇒ E1 必须红（报成"做不出任何役"）

## 判定
每组：变异体落盘 → 跑探针（argv[1] 指向变异体）→ 断言
  ① 探针退出码 != 0
  ② 期望的断言名出现在 `FAIL: xxx` 列表里
两条都满足才算「被杀」。变异体放 `.workbuddy/tmp/`，跑完即删。

用法：python mut_r5737_invariants.py [源码路径]
"""

import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5737_route_plan.py')
TMP = os.path.join(ROOT, '.workbuddy', 'tmp')
PY = sys.executable

with open(SRC, 'r', encoding='utf-8') as f:
    SRC_TEXT = f.read()

# (名字, 原文, 替换文, 期望变红的断言名列表, 说明)
MUTS = [
    ('M1_sort',
     """        plans.sort(key=lambda p: (p['steps'] * 2 - p['han'],
                                  -p['han'], p['steps']))""",
     """        plans.sort(key=lambda p: (p['steps'], -p['han']))""",
     ['B1'],
     '排序退回"步数一刀切" ⇒ 1 番役牌压住 3 番染手'),

    ('M2_yakuhai_tag',
     """                routes.append(f'役牌({_CN37.get(_v37, "?")}对子)')""",
     """                pass""",
     ['G2'],
     '役牌对子只加分数不写 routes ⇒ 下游显示说不出"可做役牌"'),

    ('M3_shorten',
     """        out = '🧭 ' + main""",
     """        out = '🧭 ' + body""",
     ['H5'],
     '浮窗压缩不过滤备选 ⇒ 两条挤进 46 字符'),

    ('M4_meld_yao',
     """        if not _meld_yao37:""",
     """        if True:""",
     ['F2a'],
     '副露幺九守门失效 ⇒ 断幺九报"差1张"（那 1 张永远打不掉）'),

    ('M5_riichi',
     """        if not plans and not is_open_hand:""",
     """        if False:""",
     ['E1'],
     '门清兜底失效 ⇒ 门清手被报成"做不出任何役"'),

    # 变异把浮窗类上的实现改名（＝"函数只长在隔壁 GUI 类上"），
    # 复刻 r57.37 第一版那个生产 AttributeError。
    ('M6_overlay_owner',
     """    def _shorten_route_plan(text):
        \"\"\"把「🧭 路线: 主线 混一色(3番)差2步：3筒剩3·7条剩2｜备选 …」
        压成小浮窗一行（浮窗约 46 字符宽）。

        【r57.37b】""",
     """    def _shorten_route_plan_gui_only(text):
        \"\"\"把「🧭 路线: 主线 混一色(3番)差2步：3筒剩3·7条剩2｜备选 …」
        压成小浮窗一行（浮窗约 46 字符宽）。

        【r57.37b】""",
     ['J1', 'J2'],
     '压缩函数只长在 GUI 类上 ⇒ 小浮窗一遇 🧭 行就 AttributeError'),
]

P = F = 0
FAILS = []


def chk(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


print('=' * 74)
print(' r57.37 变异测试 · 断言区分度')
print(' 源码: %s' % SRC)
print('=' * 74)

# ---- 先证基线：未变异源码必须 0 FAIL（否则"变异被杀"毫无意义）----
print('\n[基线] 未变异源码')
_r = subprocess.run([PY, PROBE, SRC], capture_output=True, text=True,
                    encoding='utf-8', errors='replace',
                    env=dict(os.environ, PYTHONIOENCODING='utf-8'))
print('    exit=%d' % _r.returncode)
chk('BASE 基线探针 0 FAIL（退出码 0）', _r.returncode == 0,
    (_r.stdout or '')[-600:])

os.makedirs(TMP, exist_ok=True)

for _nm, _old, _new, _want, _desc in MUTS:
    print('\n[%s] %s' % (_nm, _desc))
    _hit = SRC_TEXT.count(_old)
    if _hit != 1:
        chk('%s 变异体构造（锚点命中数 == 1）' % _nm, False,
            '命中 %d 次 —— 锚点过期，变异没造出来' % _hit)
        continue
    _mut = SRC_TEXT.replace(_old, _new, 1)
    chk('%s 变异体文本确实变了' % _nm, _mut != SRC_TEXT, '替换后文本相同')
    # ★变异体必须落在**项目根**★：主程序 `from mahjong_analyzer_complete
    # import ...` 是靠同目录解析的，放进 .workbuddy/tmp/ 会 ModuleNotFoundError
    # —— 那时探针 exit=1 但一条断言都没跑，看着像"变异被杀"其实是假红。
    _path = os.path.join(ROOT, '_mut37_%s.py' % _nm)
    with open(_path, 'w', encoding='utf-8') as f:
        f.write(_mut)
    try:
        _r = subprocess.run([PY, PROBE, _path], capture_output=True, text=True,
                            encoding='utf-8', errors='replace',
                            env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        _out = (_r.stdout or '') + (_r.stderr or '')
        # 语法坏了 / 导入失败也算失败，但要区分开来说清楚（不许混成"被杀"）
        if ('SyntaxError' in _out or 'IndentationError' in _out
                or 'Traceback (most recent call last)' in _out):
            chk('%s 变异体可被探针加载（无 Traceback）' % _nm, False,
                _out[-500:])
            continue
        # ★探针必须真的跑完★：没有汇总行 = 根本没执行到断言
        if '合计' not in _out:
            chk('%s 探针跑完整（有汇总行）' % _nm, False, _out[-500:])
            continue
        _reds = re.findall(r'FAIL:\s*([^\n]+)', _out)
        _reds = [x.strip().split(' ')[0] for x in _reds]
        print('    exit=%d  红灯=%s' % (_r.returncode, _reds))
        chk('%s 探针确实报错退出' % _nm, _r.returncode != 0, _out[-400:])
        for _w in _want:
            chk('%s 断言 %s 被杀（真红）' % (_nm, _w),
                any(x == _w for x in _reds), '红灯=%s' % (_reds,))
    finally:
        try:
            os.remove(_path)
        except Exception:
            pass

print('\n' + '=' * 74)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 74)
sys.exit(0 if F == 0 else 1)
