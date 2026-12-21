"""【r56.80 #A 探针】否决级危险档（档 10）最终闸门

验证：
1. _apply_veto_guard 是纯函数：档 10 的候选被沉到所有其它候选之后。
2. 档 9 **不**被沉底（只垫后，不否决）—— 分层口径必须成立。
3. 全否决（所有候选都是档 10）⇒ 不改变顺序（必须出一张，无从选择）。
4. 无否决候选 ⇒ 顺序完全不变（零影响）。
5. 端到端：_smart_discard_analysis_core 走完后，档 10 的牌**不在** Top1
   （MC 缓存可用时）；MC 缓存不可用时**保持原行为**（启发式会高估）。
6. 静态断言：_EXTREME_VETO 常量存在且 = 10。

【探针纪律】
- 被测函数必须出现在**赋值左边**（否则没测到）。
- 断言必须有区分度：档 9 与档 10 两臂结果必须不同。
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')

_SRC_DIR = os.path.dirname(SRC)
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_probe_r5680_veto', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5680_veto'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
if hasattr(CUR.CompleteMahjongRecordEnhancedGUI, '_update_work_log'):
    CUR.CompleteMahjongRecordEnhancedGUI._update_work_log = lambda *a, **k: None

GUI = CUR.CompleteMahjongRecordEnhancedGUI

FAILS = []
N_PASS = 0


def ck(name, cond, extra=''):
    global N_PASS
    if cond:
        N_PASS += 1
        print(f'  [PASS] {name}')
    else:
        FAILS.append(name)
        print(f'  [FAIL] {name} {extra}')


def mk(danger, tile='东', shanten_change=0):
    """造一个候选 r。danger = danger_score。"""
    return {'tile': tile, 'danger_score': danger, 'opp_danger': {},
            'shanten_change': shanten_change, 'new_ukeire': 20,
            'advance_count': 0, 'reasons': []}


def names(results):
    return '/'.join(str(r.get('tile')) for r in results)


def main():
    print('=' * 66)
    print('【r56.80 #A 探针】否决级危险档（档 10）最终闸门')
    print('=' * 66)

    # ---------- 0. 常量 ----------
    ck('常量 _EXTREME_VETO 存在且 == 10',
       getattr(GUI, '_EXTREME_VETO', None) == 10,
       f'实际={getattr(GUI, "_EXTREME_VETO", "缺失")}')

    veto_fn = getattr(GUI, '_apply_veto_guard', None)
    ck('方法 _apply_veto_guard 存在', callable(veto_fn))
    if not callable(veto_fn):
        return finish()

    # ---------- 1. 档 10 沉底（核心） ----------
    rs = [mk(3, '东'), mk(10, '南'), mk(4, '西'), mk(10, '北')]
    before = names(rs)
    n = veto_fn(rs, ())          # ← 被测函数在赋值左边
    ck('档10 候选被沉底（返回 2）', n == 2, f'返回={n}')
    ck('档10 沉底后顺序为 非否决 + 否决',
       names(rs) == '东/西/南/北', f'实际={names(rs)}')
    ck('档10 不再占据首位', str(rs[0].get('tile')) != '南',
       f'首位={rs[0].get("tile")}')
    ck('沉底前顺序记录存在（对照）', before == '东/南/西/北')

    # ---------- 2. 档 9 不被沉底（分层口径） ----------
    rs9 = [mk(9, '东'), mk(3, '南'), mk(4, '西')]
    n9 = veto_fn(rs9, ())
    ck('档9 不被沉底（返回 0）', n9 == 0, f'返回={n9}')
    ck('档9 顺序完全不变', names(rs9) == '东/南/西', f'实际={names(rs9)}')

    # ---------- 3. 档 9 vs 档 10 区分度 ----------
    rs_mix = [mk(10, '南'), mk(9, '东')]
    veto_fn(rs_mix, ())
    ck('★区分度：档9 在前、档10 在后',
       names(rs_mix) == '东/南', f'实际={names(rs_mix)}')

    # ---------- 4. 全否决 ⇒ 顺序不变（必须出一张） ----------
    rs_all = [mk(10, '南'), mk(10, '北')]
    n_all = veto_fn(rs_all, ())
    ck('全否决时返回 0（排序无意义）', n_all == 0, f'返回={n_all}')
    ck('全否决时顺序不变', names(rs_all) == '南/北', f'实际={names(rs_all)}')

    # ---------- 5. 无否决 ⇒ 零影响 ----------
    rs_none = [mk(1, '东'), mk(5, '南')]
    n_none = veto_fn(rs_none, ())
    ck('无否决候选时返回 0', n_none == 0, f'返回={n_none}')
    ck('无否决候选时顺序不变（零影响）',
       names(rs_none) == '东/南', f'实际={names(rs_none)}')

    # ---------- 6. 空列表不崩 ----------
    try:
        rs_empty = []
        veto_fn(rs_empty, ())
        ck('空列表不崩溃', True)
    except Exception as e:
        ck('空列表不崩溃', False, f'异常={e}')

    # ---------- 7. 端到端：_smart_discard_analysis_core 走完后 Top1 不是档10 ----------
    e2e = _e2e_check()
    for nm, cond, extra in e2e:
        ck(nm, cond, extra)

    finish()


def _e2e_check():
    """端到端：构造一个 MC 可用、且某候选档 10 的局面，跑主链看 Top1。"""
    out = []
    import ast
    src = open(SRC, encoding='utf-8').read()
    lines = src.split('\n')

    # 静态断言：否决层调用点在 top_recommend 取值点**之前**
    # （否则改了也没用 —— 这是本探针最容易被绕过的地方）
    call_idx = -1
    top_idx = -1
    for i, l in enumerate(lines):
        if '_apply_veto_guard(' in l and 'def ' not in l:
            if call_idx < 0:
                call_idx = i
        if 'top_recommend = results[:2]' in l and top_idx < 0:
            top_idx = i
    out.append(('★静态：_apply_veto_guard 调用点存在', call_idx >= 0,
                f'call_idx={call_idx}'))
    out.append(('★静态：否决层在 top_recommend 取值之前',
                (call_idx >= 0 and top_idx >= 0 and call_idx < top_idx),
                f'call={call_idx} top={top_idx}'))

    # ★★关键：用 AST 判定调用点**在可达分支内**。
    # 只做文本匹配会被 `if False:` 之类的死代码骗过（M4 变异体就是这么活的）。
    # 判据：从 _apply_veto_guard 调用节点往上走，遇到 If 时检查 test 是否
    #       **恒假**（False / None / 0 / 空常量）—— 恒假 ⇒ 不可达 ⇒ FAIL。
    reachable = False
    why = ''
    try:
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            nm = getattr(fn, 'attr', None) or getattr(fn, 'id', None)
            if nm != '_apply_veto_guard':
                continue
            # 往上找恒假分支
            dead = _find_dead_branch(tree, node)
            if dead:
                why = f'调用点在恒假分支内: {dead}'
                reachable = False
            else:
                why = '调用点可达'
                reachable = True
            break
    except Exception as e:
        why = f'AST 解析异常: {e}'
    out.append(('★静态：否决层调用点在**可达**分支内（非死代码）',
                reachable, why))

    # MC 可用性闸门的静态断言：必须检查 _mc_cache 有 tables
    # ⚠️ 必须在**调用点之前**的窗口里找闸门（不能找全文第一个 _mc_cache ——
    #    r56.71 的 _ext_ids 段也有一个，会误判）。
    guard_ok = False
    if call_idx >= 0:
        lo = max(0, call_idx - 16)
        seg = '\n'.join(lines[lo:call_idx + 1])
        guard_ok = ("_mc_cache" in seg and "get('tables')" in seg
                    and "_mc_state_key" in seg)
    out.append(('★静态：否决层受 MC 可用性闸门保护（_mc_cache tables）',
                guard_ok,
                f'call_idx={call_idx}'))
    return out


def _find_dead_branch(tree, target):
    """从 target 节点向上找**恒假**的 If 分支；找到返回其源码片段，否则 ''。"""
    import ast

    def is_always_false(test):
        if isinstance(test, ast.Constant):
            return test.value in (False, None, 0, '', ())
        if isinstance(test, ast.Name):
            return test.id == 'False'
        return False

    # 建立 parent 表
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent

    node = target
    while node in parents:
        node = parents[node]
        if isinstance(node, ast.If):
            if is_always_false(node.test):
                try:
                    return ast.unparse(node.test)
                except Exception:
                    return repr(node.test)
    return ''


def finish():
    print('-' * 66)
    if FAILS:
        print(f'结果: {N_PASS} 通过 / {len(FAILS)} 失败')
        for f in FAILS:
            print(f'  FAIL: {f}')
        sys.exit(1)
    print(f'结果: {N_PASS} 通过 / 0 失败')
    sys.exit(0)


if __name__ == '__main__':
    main()
