# -*- coding: utf-8 -*-
"""【r57.38】验证「立直判定」和「听牌状态」真的会写进日志。

## 为什么单独写这一个探针
这两行是**纯诊断代码**，改错了不会崩、也不会改变推荐 —— 只会"什么都没打出来"，
然后下一轮我又得靠猜。本项目历史上"写了看不见"已经发生过多次
（小浮窗白名单、`_simplify` 丢行），所以必须钉死：
  · 调用点**在正确的分支里**（立直那条要在 `isinstance(_ri, dict)` 内，
    否则 `_ri` 可能是 None / 异常路径）；
  · 守卫**方向正确**（跳过 📌 噪音，而不是只记 📌）；
  · 听牌那条要在 `_listen_line` **算好之后**（否则永远是空串）；
  · 格式化对超长文本不抛（日志里本来就带 `…` 和长理由）。

用法：python probe_r5738_diag_log.py [源码路径]
"""
import ast
import importlib.util
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
if os.path.dirname(os.path.abspath(SRC)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))

spec = importlib.util.spec_from_file_location('mj_dlg38', SRC)
MOD = importlib.util.module_from_spec(spec)
sys.modules['mj_dlg38'] = MOD
spec.loader.exec_module(MOD)
MOD.auto_diag = lambda *a, **k: None

SRC_TEXT = io.open(SRC, encoding='utf-8').read()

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
print(' r57.38 诊断日志落盘（立直判定 + 听牌状态）')
print('=' * 74)

# ---------------- A: 立直判定日志 ----------------
print('\n[A] 🎲 立直判断 落盘')
_i = SRC_TEXT.find('🎲 立直判断 [',
                          SRC_TEXT.find('if isinstance(_ri, dict):'))   # 【r57.87 后】从 isinstance 分支向后找（r57.87 注释引用了同款日志行）
chk('A1 源码里有该日志', _i > 0, '未找到')
# 必须在 isinstance(_ri, dict) 之后 300 字符内（同一个分支）
_j = SRC_TEXT.find('if isinstance(_ri, dict):')
chk('A2 位于 isinstance(_ri, dict) 分支内',
    0 < _j < _i < _j + 900, 'offset=%d' % (_i - _j if _j >= 0 else -1))
chk('A3 走 auto_diag（不是不存在的 self.log）',
    'auto_diag(f"🎲 立直判断 [' in SRC_TEXT, '')
_guard = re.search(r"if _rv and not _rv\.startswith\('📌'\)", SRC_TEXT)
chk('A4 守卫方向正确：跳过 📌 噪音（不是只记 📌）', bool(_guard),
    '守卫缺失或方向反了')

# ---------------- B: 听牌状态日志 ----------------
print('\n[B] 🎧 听牌 落盘')
_k = SRC_TEXT.find('🎧 听牌')
chk('B1 源码里有该日志', _k > 0, '未找到')
_m = SRC_TEXT.find("if _listen_line:\n                        self.rec_text.insert")
chk('B2 在 _listen_line 算好之后（否则永远空串）',
    0 < _m < _k, 'offset=%d' % (_k - _m if _m >= 0 else -1))
_n = SRC_TEXT.find('⏳ 手牌 {len(current_hand)} 张（未摸牌）')
chk('B3 在「未摸牌短报告」那一段内（早于 return）', 0 < _k < _n, '')
# ★"位置对"不等于"会执行"★：`if False:` 既保留了位置、又永久关掉了日志。
# 必须有断言钉住"守卫是 _listen_line"这个语义。
chk('B4 守卫是 `if _listen_line`（不是恒假/恒真）',
    # 【r58.46】原正则要求 `if _listen_line:` 后面**紧跟** auto_diag。
    # r58.46 在中间插了一行 `self._last_listen_line = _listen_line`
    # （给 `[RIICHI]` 立直落点埋点用），把紧邻关系拆开 ⇒ 断言假红。
    # 语义应该只钉两件事：①守卫是 `_listen_line`；②块内确实有那条日志。
    # 中间允许夹其它语句（`[^if]*?` 不跨到下一个 if）。
    bool(re.search(
        r'if _listen_line:\s*\n(?:[ \t]+[^\n]*\n){0,4}?[ \t]+'
        r'auto_diag\(f"🎧 听牌', SRC_TEXT)),
    '守卫被改掉 ⇒ 日志要么不打要么乱打')

# ---------------- C: 格式化健壮性 ----------------
print('\n[C] 格式化不抛（日志里带长理由/省略号）')
try:
    _rv = '⚠️谨慎立直（振听——只能自摸）'
    _rr = '和牌张 2 枚、期望和率仅 9%（同枚数下无筋与筋牌的差距可达 3 倍）' * 3
    _s = f"🎲 立直判断 [{_rv[:16]}] {str(_rr)[:90]}"
    chk('C1 立直日志格式化不抛', _s.startswith('🎲'), _s[:40])
except Exception as e:
    chk('C1 立直日志格式化不抛', False, repr(e))
try:
    _ll = '听: 1筒(剩0张)【现物】 4筒(无役) ' * 6
    _s2 = f"🎧 听牌 {_ll[2:][:110]}"
    chk('C2 听牌日志格式化不抛', _s2.startswith('🎧'), _s2[:40])
except Exception as e:
    chk('C2 听牌日志格式化不抛', False, repr(e))

# ---------------- D: 不许破坏原有行为 ----------------
print('\n[D] 原逻辑没被吃进日志块')
# ★别用整行字面量比对★：源码里那行混了不可见字符，`in` 判定为 False
# 而肉眼看完全一样（我第一版就这么误报了一次）。用正则只钉住语义骨架。
chk('D1 riichi_ok 仍在（自动立直闸门）',
    bool(re.search(r"riichi_ok\s*=\s*str\(_ri\.get\(\s*'verdict'",
                   SRC_TEXT)), 'riichi_ok 赋值不见了')
chk('D2 _update_work_log 仍在（未摸牌短报告）',
    '⏳ 手牌 {len(current_hand)} 张（未摸牌）' in SRC_TEXT, '')

# ---------------- E: 结构合法性（方法没插进函数体中间） ----------------
print('\n[E] 结构：改动没把代码挤出可达范围')
_tree = ast.parse(SRC_TEXT)
_cls = [n for n in _tree.body if isinstance(n, ast.ClassDef)
        and n.name == 'CompleteMahjongRecordEnhancedGUI']
chk('E1 GUI 类存在', bool(_cls), '')
if _cls:
    _names = [f.name for f in _cls[0].body if isinstance(f, ast.FunctionDef)]
    for _fn in ('_analyze_hand', '_evaluate_riichi', '_plan_yaku_routes'):
        chk('E2 %s 是类的直接方法' % _fn, _fn in _names,
            '类直接方法里没有它 ⇒ 可能被插到某个函数体内部成了死代码')

print('\n' + '=' * 74)
print(' 合计 %d PASS / %d FAIL' % (P, F))
if FAILS:
    for x in FAILS:
        print('   FAIL: %s' % x)
print('=' * 74)
sys.exit(0 if F == 0 else 1)
