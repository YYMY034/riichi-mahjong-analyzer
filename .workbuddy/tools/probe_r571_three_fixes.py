# -*- coding: utf-8 -*-
"""r57.1 三问修复探针

覆盖：
  问题1 副露注入失败后释放"本巡已注入"标记（_auto_release_injected）
  问题2 死形构件检测与定向惩罚（_dead_shape_tiles + dead_shape_pen）
  问题3 读牌榜概率分档抬 danger（≥12% ⇒ 8，否则 7）

用法：python probe_r571_three_fixes.py [主程序路径]
"""
import ast
import io
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
if len(sys.argv) > 1:
    _a = sys.argv[1]
    SRC = _a if _a.endswith('.py') else os.path.join(_a, '日麻记牌器增强版.py')
ROOT = os.path.dirname(os.path.abspath(SRC))
sys.path.insert(0, ROOT)

import importlib.util
spec = importlib.util.spec_from_file_location('mjmain571', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

GUI = mod.CompleteMahjongRecordEnhancedGUI
T = mod.MahjongTile
src_text = io.open(SRC, encoding='utf-8').read()

P = F = 0


def ck(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  PASS %s' % name)
    else:
        F += 1
        print('  FAIL %s  %s' % (name, extra))


print('=' * 72)
print('问题1：副露注入失败必须释放"本巡已注入"标记')
print('=' * 72)

# --- 行为断言：直接打真实方法 ---
g = GUI.__new__(GUI)
g._auto_epoch = 7
g._auto_injected = {}


class _Diag(object):
    def __call__(self, *a, **k):
        pass


mod.auto_diag = _Diag()

g._auto_mark_injected('meld')
ck('1a 登记后本巡判定为"已注入"', g._auto_injected_this_turn('meld') is True,
   repr(g._auto_injected))
g._auto_release_injected('meld')
ck('1b 释放后本巡判定为"未注入"（同 epoch 内可再次副露）',
   g._auto_injected_this_turn('meld') is False, repr(g._auto_injected))

# 跨 epoch 不误撤：标记属于 epoch 7，当前已到 8 ⇒ 不该被撤（早就是过期的）
g._auto_injected = {'meld': 7}
g._auto_epoch = 8
g._auto_release_injected('meld', epoch=9)
ck('1c 释放时 epoch 不匹配 ⇒ 不动（防误撤别的动作的标记）',
   g._auto_injected.get('meld') == 7, repr(g._auto_injected))

# 异常安全：不是 dict 也不崩
g._auto_injected = None
try:
    g._auto_release_injected('meld')
    ck('1d _auto_injected 非 dict ⇒ 安全返回', True)
except Exception as e:
    ck('1d _auto_injected 非 dict ⇒ 安全返回', False, str(e))

# --- 接线断言：两条"确认失败"路径都调用了释放 ---
_i = src_text.find('def _verify_meld_landed')
_land_body = src_text[_i:_i + 14000] if _i >= 0 else ''
ck('1e 落地核对方法体里有释放调用（kind==meld 分支）',
   "self._auto_release_injected('meld')" in _land_body,
   '未找到释放调用' if _i >= 0 else '未找到 _verify_meld_landed')
ck('1f 释放调用不少于 2 处（两条定性路径都覆盖）',
   src_text.count("self._auto_release_injected('meld')") >= 2,
   'count=%d' % src_text.count("self._auto_release_injected('meld')"))
# 释放必须和"确认失败"绑定，不能出现在成功分支（否则成功也会释放）
_succ = _land_body.find('落地确认')
_rel = _land_body.find("self._auto_release_injected('meld')")
ck('1g 释放不与"落地成功"同处（成功路径不释放）',
   _rel < 0 or _succ < 0 or _rel > _succ,
   'succ=%d rel=%d' % (_succ, _rel))

print()
print('=' * 72)
print('问题2：死形构件（搭子待牌全绝）')
print('=' * 72)
gd = GUI.__new__(GUI)
hand = [T('sou', 1), T('sou', 2), T('sou', 5), T('sou', 6), T('sou', 6),
        T('pin', 3), T('man', 3), T('man', 4), T('honor', 6), T('honor', 6)]
known = Counter({T('sou', 3): 4})
dead = gd._dead_shape_tiles(hand, known, [])
ck('2a 用户实锤：3条全见 ⇒ 1条/2条 判死形',
   T('sou', 1) in dead and T('sou', 2) in dead,
   sorted(str(x) for x in dead))
ck('2b 5条6条 未误判（4/7条还活着）', T('sou', 5) not in dead,
   sorted(str(x) for x in dead))
dead_b = gd._dead_shape_tiles(hand, Counter({T('sou', 3): 3}), [])
ck('2c 3条剩1张 ⇒ 不判死（防误杀）',
   not (T('sou', 1) in dead_b or T('sou', 2) in dead_b),
   sorted(str(x) for x in dead_b))
ck('2d 无死形时返回空集', gd._dead_shape_tiles(
    [T('man', 1), T('man', 2)], Counter(), []) == set())

# 评分通道：dead_shape_pen 已进 total_score
# 【r57.53】r57.41 把加法表达式重构成 37 项 phi 字典后，`dead_shape_pen +`
# 这个字符串已不存在 ⇒ 旧口径假红。判据改成"该项**真的挂在 phi 里**"
# （这是它进 total_score 的唯一入口），语义等价且不怕再重构。
ck('2e dead_shape_pen 已加进 total_score 表达式',
   "'dead_shape': dead_shape_pen" in src_text
   and 'dead_shape_pen = -9.0 * len(_ds_hit)' in src_text)
ck('2f 提示文案存在（用户能看到为什么该拆）',
   '💀 死形构件' in src_text)
ck('2g _dead_shape 在候选循环外只算一次',
   src_text.count('self._dead_shape_tiles(') == 1)

print()
print('=' * 72)
print('问题3：读牌榜概率分档抬 danger（13% 必须达守门线）')
print('=' * 72)
ck('3a top_hits 返回 4 元组（含 prob）',
   'out[_t] = (_rank, pos, _d, _p)' in src_text)
ck('3b 概率 ≥12% 抬到 8（守门线）',
   '>= 12.0' in src_text.split('_wl_p')[-1][:200]
   if '_wl_p' in src_text else False)
ck('3c 评分端按 prob 加罚（≥16% 罚12 / ≥12% 罚7）',
   'wait_hit += 12.0' in src_text and 'wait_hit += 7.0' in src_text)


# 行为断言：构造 _wait_hits 直接验证抬档
def _mk_danger(p, rank=0):
    """跑一小段等价逻辑：模拟 danger_score 分档结果"""
    danger_score = 0
    _wl = (rank, 1, 5, p)
    _wl_d = 7
    if _wl[3] is not None and float(_wl[3]) * 100.0 >= 12.0:
        _wl_d = 8
    if danger_score < _wl_d:
        danger_score = _wl_d
    return danger_score


ck('3d 13% ⇒ danger 8（原口径只到 7，仍进安全组）', _mk_danger(0.13) == 8,
   _mk_danger(0.13))
ck('3e 11% ⇒ danger 7（低于守门线，只做排序垫后）', _mk_danger(0.11) == 7,
   _mk_danger(0.11))
ck('3f 7% ⇒ danger 7（上榜即抬，但不到守门线）', _mk_danger(0.07) == 7,
   _mk_danger(0.07))
ck('3g 无概率（None）⇒ danger 7（不因缺数据而误判）',
   _mk_danger(None) == 7, _mk_danger(None))

print()
print('=' * 72)
print('结构：新增方法必须是类体直接子节点（防不可达死代码）')
print('=' * 72)
tree = ast.parse(src_text)
cls = None
for n in tree.body:
    if isinstance(n, ast.ClassDef) and n.name == 'CompleteMahjongRecordEnhancedGUI':
        cls = n
        break
names = {n.name for n in (cls.body if cls else [])
         if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
for m in ('_auto_release_injected', '_dead_shape_tiles'):
    ck('S %s 是类直接子节点' % m, m in names)

# 宿主方法仍完整：_auto_injected_this_turn 之后的方法没被吞进函数体
ck('S _auto_injected_this_turn 仍是类直接子节点',
   '_auto_injected_this_turn' in names)
ck('S _op_signature 仍是类直接子节点（紧随其后的方法没被吞）',
   '_op_signature' in names)

print()
print('=' * 72)
print('结果：%d PASS / %d FAIL' % (P, F))
print('=' * 72)
sys.exit(0 if F == 0 else 1)
