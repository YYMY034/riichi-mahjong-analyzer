# -*- coding: utf-8 -*-
"""r57.61 探针：构造期断幺九承诺（`_tanyao_plan_term`）。

修的是什么
----------
`_evaluate_yaku_impact` 里：

    need_tanyao = is_open_hand and not has_confirmed_yaku

**只有已经副露的手才努力做断幺九**，门清手被整段排除。
可断幺九的因果顺序恰好相反：先清幺九 → 才是断幺九形 → 这时鸣牌才合法。
引擎只做了后半段。

数据（444 局回放 / 1455 次副露机会）
------------------------------------
  机会时点平均幺九张数          2.95
  断幺九可行（幺九<=4）        81.5%
  耐副露役完全无路             12.3%

断言分组
--------
  T1 结构（方法在类体直接子节点 / SCORE_TERMS / phi 字典 / 调用点）
  T2 生效：门清 + 有幺九 ⇒ 打幺九得负分，打中张得 0
  T3 代价排序：孤张 > 边坎 > 对子 > 完整顺子 > 刻子(不动)
  T4 幺九张数单调：越接近清零，最后一击给得越重
  T5 六个「不介入」分支
  T6 端到端语义：断幺九形的手 `_yaku_routes` 真的给出「断幺九」
"""
import ast
import importlib
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

FAILS = []
PASSES = []
SRC = sys.argv[1] if len(sys.argv) > 1 else '日麻记牌器增强版.py'


def ok(name, cond, detail=''):
    if cond:
        PASSES.append(name)
        print('  PASS %s %s' % (name, detail))
    else:
        FAILS.append(name + ('  ' + detail if detail else ''))
        print('  FAIL %s %s' % (name, detail))


def strip_docstrings(tree):
    """ast.dump 会 dump docstring ⇒ 先剥掉，否则源码文本钉桩假阳。"""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body = node.body[1:]
    return tree


# ── 牌名 → MahjongTile ────────────────────────────────────────────
_HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}
_SUIT = {'万': 'man', '筒': 'pin', '条': 'sou'}


def mk(mod, spec):
    """'123万4筒东' → [MahjongTile,...]。数字逐张成牌，字牌单独成张。"""
    T = mod.MahjongTile
    out = []
    i = 0
    while i < len(spec):
        ch = spec[i]
        if ch in _HONOR:
            out.append(T('honor', _HONOR[ch]))
            i += 1
            continue
        if ch.isdigit():
            nxt = spec[i + 1] if i + 1 < len(spec) else ''
            if nxt in _SUIT:
                out.append(T(_SUIT[nxt], int(ch)))
                i += 2
                continue
        i += 1
    assert len(out) >= 2, '牌张数异常 %d : %s' % (len(out), spec)
    return out


def term(mod, GUI, spec, tile_str, is_open=False, melds=None,
         yakuhai=(5, 6, 7), on=True):
    """注意 on 默认 **True**：本机制生产默认关（见类常量注释的 A/B 数据），
    探针要测的是机制本身，不是当前的开关状态。"""
    hand = mk(mod, spec)
    tc = Counter(hand)
    # 找候选牌：与 tile_str 同名的第一张（从 hand 里拿，保证同一对象语义）
    target = None
    for t in hand:
        if str(t) == tile_str:
            target = t
            break
    if target is None:
        raise AssertionError('候选牌 %s 不在 %s 里' % (tile_str, spec))
    inst = GUI.__new__(GUI)          # ★不建 Tk（探针纪律第⑦条）
    return inst._tanyao_plan_term(
        target, hand, tc, is_open, melds, set(yakuhai), on)


def cheap(mod, GUI, spec, tile_str):
    hand = mk(mod, spec)
    tc = Counter(hand)
    target = [t for t in hand if str(t) == tile_str][0]
    inst = GUI.__new__(GUI)
    return inst._yaochu_drop_cheapness(target, tc)


def main():
    os.chdir(ROOT)
    modname = os.path.basename(SRC)
    if modname.endswith('.py'):
        modname = modname[:-3]
    mod = importlib.import_module(modname)
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    print('=' * 76)
    print('r57.61 构造期断幺九承诺   源: %s' % SRC)
    print('=' * 76)

    # ================= T1 结构 =================
    print('\n=== T1 结构（py_compile 查不出的那一类）===')
    with open(os.path.join(ROOT, SRC), 'r', encoding='utf-8') as f:
        src_text = f.read()
    tree = strip_docstrings(ast.parse(src_text))

    _cls = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == 'CompleteMahjongRecordEnhancedGUI':
            _cls = node
            break
    ok('T1a 找到 GUI 类', _cls is not None)

    _direct = set()
    if _cls is not None:
        _direct = set(n.name for n in _cls.body
                      if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
    for _m in ('_tanyao_plan_term', '_yaochu_drop_cheapness', '_yakuhai_vals_safe'):
        ok('T1b %s 是类体直接子节点（不是误插进别的函数体）' % _m, _m in _direct)

    # SCORE_TERMS 已登记
    ok('T1c SCORE_TERMS 含 tanyao_plan', "'tanyao_plan'" in src_text)

    # phi 字典里真有这个键（不是只写在注释里）
    _phi_dicts = [n for n in ast.walk(tree)
                  if isinstance(n, ast.Dict)]
    _has_phi = False
    for d in _phi_dicts:
        _keys = set()
        for k in d.keys:
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                _keys.add(k.value)
        if 'yaku_impact' in _keys and 'tanyao_plan' in _keys:
            _has_phi = True
            break
    ok('T1d phi 字典里同时有 yaku_impact 与 tanyao_plan', _has_phi)

    # 调用点在位，且拿到了 melds
    ok('T1e 调用点传了 melds（暗杠幺九要靠它拦）',
       'self._tanyao_plan_term(\n                tile, hand, tile_counts, is_open_hand, melds)'
       in src_text, '→ 检查 L8155 附近')

    ok('T1f 开关常量 TANYAO_PLAN 在位', 'TANYAO_PLAN = os.environ.get' in src_text)

    # ★默认必须是关★ —— 离线 A/B 已否决这个方向（0.35% 变化率、剩余幺九
    #   −0.003）。这条断言是"别忘了它为什么关着"的钉子：谁想默认打开，
    #   必须先把 `audit_yaochu_lock.py` 与 `ab_tanyao_plan.py` 重跑一遍。
    ok('T1g ★生产默认关（离线 A/B 否决了这个方向）★',
       GUI.TANYAO_PLAN is False,
       '→ GUI.TANYAO_PLAN=%r（应为 False；`ZSMJ_TANYAO_PLAN=1` 可开）'
       % (GUI.TANYAO_PLAN,))

    # ================= T2 生效 =================
    print('\n=== T2 生效：门清 + 有幺九 ⇒ 打幺九得负分 ===')
    # 13 张，幺九只有 1万 一张（9条已经换成 6条/3条 避免混进第二张幺九）
    H1 = '1万4万5万6万2筒3筒4筒5筒5筒7条8条3条6条'
    ok('T2a 夹具张数 13', len(mk(mod, H1)) == 13, '→ %d' % len(mk(mod, H1)))
    ok('T2a 夹具幺九恰 1 张',
       sum(1 for t in mk(mod, H1) if t.is_yaochu()) == 1,
       '→ %d' % sum(1 for t in mk(mod, H1) if t.is_yaochu()))
    v1 = term(mod, GUI, H1, '1万')
    ok('T2a 打孤张幺九 1万 ⇒ -9.0', v1 == -9.0, '→ %r' % v1)
    v2 = term(mod, GUI, H1, '4万')
    ok('T2b 打中张 4万 ⇒ 0（不是幺九，不进这一层）', v2 == 0.0, '→ %r' % v2)
    v3 = term(mod, GUI, H1, '5筒')
    ok('T2c 打中张对子 5筒 ⇒ 0', v3 == 0.0, '→ %r' % v3)

    # 字牌孤张：幺九=1万+东 = 2 张
    H2 = '1万4万5万6万2筒3筒4筒5筒5筒7条8条3条东'
    ok('T2d 夹具幺九恰 2 张',
       sum(1 for t in mk(mod, H2) if t.is_yaochu()) == 2,
       '→ %d' % sum(1 for t in mk(mod, H2) if t.is_yaochu()))
    v4 = term(mod, GUI, H2, '东', yakuhai=(5, 6, 7))
    ok('T2d 打孤张客风东（非役牌）⇒ -7.0', v4 == -7.0, '→ %r' % v4)

    # ================= T3 代价排序 =================
    print('\n=== T3 代价排序（拆顺子/拆刻子必须几乎不奖）===')
    c_iso = cheap(mod, GUI, '1万4万5万6万2筒3筒4筒7条8条5筒5筒3条6条', '1万')
    c_pen = cheap(mod, GUI, '1万2万4万5万6万2筒3筒4筒7条8条5筒5筒3条', '1万')
    c_pair = cheap(mod, GUI, '1万1万4万5万6万2筒3筒4筒7条8条5筒3条6条', '1万')
    c_seq = cheap(mod, GUI, '1万2万3万4万5万6万2筒3筒4筒7条8条5筒3条', '1万')
    c_trip = cheap(mod, GUI, '1万1万1万4万5万6万2筒3筒4筒7条8条5筒3条', '1万')

    ok('T3a 孤张系数 = 1.00', c_iso == 1.0, '→ %r' % c_iso)
    ok('T3b 边张(12万) < 孤张', c_pen < c_iso, '→ 边张 %r < 孤张 %r' % (c_pen, c_iso))
    ok('T3c 对子 < 边张', c_pair < c_pen, '→ 对子 %r < 边张 %r' % (c_pair, c_pen))
    ok('T3d 完整顺子(123万) 远小于对子', c_seq < c_pair,
       '→ 顺子 %r < 对子 %r' % (c_seq, c_pair))
    ok('T3e 刻子 = 0（建议别拆）', c_trip == 0.0, '→ %r' % c_trip)
    ok('T3f ★拆完整顺子的奖励 1.08 远小于保向听代价 50★',
       abs(-9.0 * c_seq) < 50 * 0.04, '→ %r' % (-9.0 * c_seq))

    # ================= T4 单调 =================
    print('\n=== T4 幺九张数单调：越接近清零，最后一击越重 ===')
    A1 = '9条4万5万6万2筒3筒4筒5筒5筒3条6条4条7筒'      # 幺九=9条 → 1
    A2 = '9条1万4万5万6万2筒3筒4筒5筒5筒3条6条7筒'      # +1万 → 2
    A3 = '9条1万东4万5万6万2筒3筒4筒5筒5筒3条6条'        # +东 → 3
    A4 = '9条1万东1筒4万5万6万2筒3筒4筒5筒5筒3条'        # +1筒 → 4
    for _nm, _h, _want in (('T4a', A1, 1), ('T4b', A2, 2),
                           ('T4c', A3, 3), ('T4d', A4, 4)):
        _n = sum(1 for t in mk(mod, _h) if t.is_yaochu())
        ok('%s 夹具 %s 张数13、幺九=%d' % (_nm, _h, _want),
           len(mk(mod, _h)) == 13 and _n == _want,
           '→ %d 张 / 幺九 %d' % (len(mk(mod, _h)), _n))
    v_a1 = term(mod, GUI, A1, '9条', yakuhai=(5, 6, 7))
    v_a2 = term(mod, GUI, A2, '9条', yakuhai=(5, 6, 7))
    v_a3 = term(mod, GUI, A3, '9条', yakuhai=(5, 6, 7))
    v_a4 = term(mod, GUI, A4, '9条', yakuhai=(5, 6, 7))
    ok('T4a 幺九=1 ⇒ -9.0', v_a1 == -9.0, '→ %r' % v_a1)
    ok('T4b 幺九=2 ⇒ -7.0', v_a2 == -7.0, '→ %r' % v_a2)
    ok('T4c 幺九=3 ⇒ -5.5', v_a3 == -5.5, '→ %r' % v_a3)
    ok('T4d 幺九=4 ⇒ -4.0', v_a4 == -4.0, '→ %r' % v_a4)
    _seq = [abs(v_a1), abs(v_a2), abs(v_a3), abs(v_a4)]
    ok('T4e 单调递减（最后一击最重）', _seq == sorted(_seq, reverse=True),
       '→ %r' % (_seq,))

    # ================= T5 不介入 =================
    print('\n=== T5 六个「不介入」分支 ===')
    ok('T5a 副露手 ⇒ 0（交给 need_tanyao，不重复加罚）',
       term(mod, GUI, H1, '1万', is_open=True) == 0.0)
    ok('T5b 开关关 ⇒ 0',
       term(mod, GUI, H1, '1万', on=False) == 0.0)

    ok('T5c 已有断幺九形（0 张幺九）⇒ 0',
       term(mod, GUI, '4万5万6万2筒3筒4筒5筒5筒7条8条3条6条4条', '4万') == 0.0)

    ok('T5d 幺九 6 张 ⇒ 0（代价太大；国士形也走这条门）',
       term(mod, GUI, '1万1万9万9万东东4万5万2筒3筒7条8条5筒', '1万') == 0.0)

    ok('T5h 国士形（13 张全幺九）⇒ 0（由张数门拦，无单独守卫）',
       term(mod, GUI, '1万9万1筒9筒1条9条东南西北白发中', '1万') == 0.0)

    ok('T5e 握有役牌对子（白白）⇒ 0（碰掉更快）',
       term(mod, GUI, '1万白白4万5万6万2筒3筒7条8条5筒3条6条', '1万') == 0.0)

    ok('T5f 混一色潜力（筒 13 张）⇒ 0',
       term(mod, GUI, '4筒5筒6筒7筒8筒9筒4筒5筒6筒2筒3筒1筒9筒', '9筒') == 0.0)

    ok('T5g 七对子潜力（对子 5 组）⇒ 0',
       term(mod, GUI, '1万1万3万3万2筒2筒4筒4筒7条7条5筒6筒东', '1万') == 0.0)

    _ankan = [{'is_ankan': True, 'tiles': mk(mod, '1万1万1万1万')}]
    ok('T5i 暗杠里有幺九（1万暗杠）⇒ 0（拿不出来了）',
       term(mod, GUI, '9条4万5万6万2筒3筒4筒7条8条5筒3条5筒6条',
            '9条', melds=_ankan) == 0.0)

    ok('T5j 候选是幺九刻子（111万）⇒ 0（拆刻子换 1 番不划算）',
       term(mod, GUI, '1万1万1万4万5万6万2筒3筒7条8条5筒3条6条', '1万') == 0.0)

    # ================= T6 端到端语义 =================
    print('\n=== T6 端到端：断幺九形的手，役路清单真的给出「断幺九」===')
    inst = GUI.__new__(GUI)
    _tanyao_hand = mk(mod, '4万5万6万2筒3筒4筒5筒6筒7筒3条4条5条6条')
    try:
        _res = inst._open_hand_yaku_routes(_tanyao_hand, [])
        _routes = _res.get('routes') if isinstance(_res, dict) else None
    except Exception as e:
        _routes = None
        print('  [info] _open_hand_yaku_routes 直调异常：%s' % e)
    ok('T6a 0 张幺九 ⇒ 役路含「断幺九」（这是副露能成立的前提）',
       bool(_routes) and '断幺九' in _routes, '→ %r' % (_routes,))

    _yao_hand = mk(mod, H1)
    try:
        _res2 = inst._open_hand_yaku_routes(_yao_hand, [])
        _routes2 = _res2.get('routes') if isinstance(_res2, dict) else None
    except Exception:
        _routes2 = None
    ok('T6b 有 1 张幺九 ⇒ 役路**不含**断幺九（只剩立直，鸣牌必被否）',
       bool(_routes2) and '断幺九' not in _routes2, '→ %r' % (_routes2,))

    # ---------------- 汇总 ----------------
    print('\n' + '=' * 76)
    # 别用行首 "PASS" 开头 —— run_regress 的 _parse 会把汇总行也数成一条 PASS
    print('汇总：PASS %d / FAIL %d' % (len(PASSES), len(FAILS)))
    if FAILS:
        for f in FAILS:
            print('  FAILED: %s' % f)
        print('=' * 76)
        sys.exit(1)
    print('全部通过')
    print('=' * 76)


if __name__ == '__main__':
    main()
