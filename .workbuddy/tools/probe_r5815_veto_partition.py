# -*- coding: utf-8 -*-
"""【r58.15】「全极端组也分层」分支不许删候选 —— 分区必须互斥且**穷尽**。

## 现场（2026-11-02 20:50:04，我方听牌）

    🎲 立直判断 [⚠️谨慎立直] 牌山仅剩 8 张（终盘）
    [DEFENSE] 保向听组全是危险牌(4条)但牌山还剩 8 张 ⇒ 维持向听优先
    [DEFENSE] 候选危险度全表(阈值6, 共11张)：4万:10(Δ+1) 3条:10(Δ+1)
              5万:10(Δ+1) 6万:9(Δ+1) 4条:8 8万:8(Δ+1) 6筒:8(Δ+1)
              5条:7(Δ+1) 9筒:7(Δ+1) 5筒:7(Δ+1) 7筒:2(Δ+1)
    [DEFENSE] 否决级危险档(4万/3条/5万, 危险度>=10)即使是全极端组也沉到队尾
              ⇒ 改打 6万(档9)
    [PLAY]    排程检查：推荐=6万 op=1,7 ...      ← 7 = 立直权限 ⇒ 已听牌
    [PLAY]    注入出牌 6万（上家 6万 要牌率 18%）

手牌 14 张、`op` 含 7 ⇒ **base_shanten = 0**：4条 是唯一保听的切法
（Δ向听 0），其余每一张都 Δ+1 = **拆听牌**。

## 根因（纪律 #39）

旧代码：

    _ex_veto = [r for r in results if id(r) in _ext_ids and danger >= 10]
    _ex_ok   = [r for r in results if id(r) in _ext_ids
                and id(r) not in {id(x) for x in _ex_veto}]
    results[:] = _ex_ok + _ex_veto

`_ex_ok` 多带了一个 `id(r) in _ext_ids`（危险 >= 9）⇒ 危险 6~8 那条带
**不属于任何一组 ⇒ 被整段删掉**。11 张候选只剩 4 张（4万/3条/5万/6万），
保听的 4条(8) 与 7筒(2) 一起消失 ⇒ Top1 = 破听的 6万。

**凡 `results[:] = A + B`，必须问 A∪B 是否等于全集。**

## 断言

A. 复刻现场 11 张：修好后 Top1 必须是保听的 4条（4万/3条/5万 沉底）
A2. 候选张数不变（11 → 11）—— 一个都不许丢
B. 沉底只动档10，其余保持守门刚排好的相对次序（4条 仍在 6万/8万 之前）
C. 档10 与 4条 之外，7筒(档2) 这类低危候选不许被提到保听牌之前
D. 退化保护：全是档10 ⇒ 原样（不沉、不删）
E. 日志打印的实际危险度必须是 Top1 的真值，不是常量 9

用法：python probe_r5815_veto_partition.py [源码路径]
"""

import importlib.util
import os
import sys
import textwrap
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = (sys.argv[1].strip() if len(sys.argv) > 1 and sys.argv[1].strip()
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
if os.path.dirname(os.path.abspath(SRC)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(SRC)))

# 片段锚点（纯 str.find，无正则）
BEGIN = '_veto_thr = CompleteMahjongRecordEnhancedGUI._EXTREME_VETO'
# ⚠️ ENDMARK 不能用 `tag='DEFENSE')` —— r58.15 在这个块里新增了"分区不穷尽"
# 的留痕，它自己就带一个 `tag='DEFENSE')` 且位置更靠前 ⇒ 片段会被截在闸门
# 那里，后面的 `results[:] = ...` 全被切掉（探针假红，且红得毫无线索）。
# 锚定正文最后一句的**独有文字**，再找它之后的 `tag='DEFENSE')` 收尾。
END_ANCHOR = '非否决级候选保序不变'
ENDMARK = "tag='DEFENSE')"

P = F = 0
FAILS = []


def ck(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  [PASS] %s' % name)
    else:
        F += 1
        FAILS.append(name)
        print('  [FAIL] %s   %s' % (name, extra))


def _load(path):
    spec = importlib.util.spec_from_file_location(
        'probe_r5815_%d' % time.time_ns(), path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def extract_block(src):
    """抠出「全极端组也分层」那一整段（纯 str.find）。"""
    i0 = src.find(BEGIN)
    if i0 < 0:
        raise AssertionError('抠不到起点 %r' % BEGIN)
    # find 返回标记本身位置（不含行首缩进）⇒ 必须回退到行首，
    # 否则 dedent 的公共前缀算成 0 ⇒ IndentationError。
    i0 = src.rfind('\n', 0, i0) + 1
    i1 = src.find(END_ANCHOR, i0)
    if i1 < 0:
        raise AssertionError('抠不到正文末句 %r' % END_ANCHOR)
    i2 = src.find(ENDMARK, i1)
    if i2 < 0:
        raise AssertionError('抠不到收尾 %r' % ENDMARK)
    end = src.find('\n', i2)
    if end < 0:
        end = len(src)
    return textwrap.dedent(src[i0:end])


def cand(tile, danger, sc=0, opp=None):
    d = {'tile': tile, 'danger_score': danger, 'shanten_change': sc,
         'total_score': 0.0, 'opp_danger': opp or {}}
    return d


def names(rs):
    return [r['tile'] for r in rs]


def make_runner(block, GUI):
    code = compile(block, '<r5815-block>', 'exec')

    def run(results, ext_ids, riichi_now=(), gui=GUI, extra_ns=None,
            diag_out=None):
        diag = diag_out if diag_out is not None else []

        class FakeSelf(object):
            _danger_of_result = staticmethod(GUI._danger_of_result)

        ns = {
            'results': results,
            'riichi_now': riichi_now,
            '_ext_ids': ext_ids,
            'self': FakeSelf(),
            '_trace_mark': lambda *a, **k: None,
            'auto_diag': lambda msg, tag='AUTO': diag.append((tag, msg)),
            'CompleteMahjongRecordEnhancedGUI': gui,
        }
        if extra_ns:
            ns.update(extra_ns)
        exec(code, ns)
        return diag
    return run


def main(path):
    global P, F
    CUR = _load(path)
    msgs = []
    CUR.auto_diag = lambda msg, tag='AUTO': msgs.append((tag, msg))
    GUI = CUR.CompleteMahjongRecordEnhancedGUI
    src = open(path, encoding='utf-8').read()
    block = extract_block(src)
    run_block = make_runner(block, GUI)

    print('=' * 78)
    print(' r58.15 否决级危险档 · 分区必须互斥且穷尽')
    print('=' * 78)
    print(' _EXTREME_DANGER = %d   _EXTREME_VETO = %d'
          % (GUI._EXTREME_DANGER, GUI._EXTREME_VETO))

    print('\n[O] 抠片段自检')
    ck('O1 片段含 r58.15 的修法（_vids）', '_vids' in block)
    ck('O2 片段含沉底动作 results[:] = _ex_ok + _ex_veto',
       'results[:] = _ex_ok + _ex_veto' in block)
    ck('O3 片段不再把 _ex_ok 限定在 _ext_ids 内',
       "id(r) in _ext_ids\n                                      and id(r) not in"
       not in block)
    ck('O4 日志打印真值 _ok_d', '_ok_d' in block)

    # ---- A 复刻现场 ----
    print('\n[A] 复刻 20:50:04 现场（11 张，听牌档，守门已把 4条 排到 Top1）')
    # 守门重分区后的真实次序（保向听 4条 打头，其余按守门危险度升序，
    # 档10 已被守门压到尾部）：4条(8,Δ0) 7筒(2,Δ+1) 5筒(7) 9筒(7)
    # 5条(7) 6筒(8) 8万(8) 4万(10) 3条(10) 5万(10) —— 另加 6万(9)
    res = [cand('4条', 8, 0), cand('7筒', 2, +1), cand('5筒', 7, +1),
           cand('9筒', 7, +1), cand('5条', 7, +1), cand('6筒', 8, +1),
           cand('8万', 8, +1), cand('6万', 9, +1), cand('4万', 10, +1),
           cand('3条', 10, +1), cand('5万', 10, +1)]
    total_before = len(res)
    ext = {id(r) for r in res if r['danger_score'] >= GUI._EXTREME_DANGER}
    print('    输入 %d 张，其中极端档(>=%d) %d 张：%s'
          % (total_before, GUI._EXTREME_DANGER, len(ext),
             '/'.join(r['tile'] for r in res if id(r) in ext)))
    d = run_block(res, ext)
    print('    输出 %d 张：%s' % (len(res), names(res)))
    ck('A1 一张都不许丢（%d 张进 → %d 张出）' % (total_before, total_before),
       len(res) == total_before, '实际 %d 张：%s' % (len(res), names(res)))
    ck('A2 保听的 4条 仍是 Top1（4万/3条/5万 不许挤掉它）',
       names(res)[0] == '4条', '实际 %s' % names(res))
    ck('A3 破听的 6万(9) 不许当 Top1（现场就是它被打了出去）',
       names(res)[0] != '6万', '实际 %s' % names(res))
    ck('A4 三张档10 被沉到队尾三者占末三位',
       set(names(res)[-3:]) == {'4万', '3条', '5万'}, '实际 %s' % names(res))

    # ---- B 组内次序不变 ----
    print('\n[B] 沉底只动档10，其余相对次序原样（与 r56.8 口径一致）')
    keep = [t for t in names(res) if t not in ('4万', '3条', '5万')]
    ck('B1 非档10 的相对次序 == 输入的相对次序',
       keep == ['4条', '7筒', '5筒', '9筒', '5条', '6筒', '8万', '6万'],
       '实际 %s' % keep)
    ck('B2 7筒(档2) 不许被提到保听牌 4条 之前',
       names(res).index('7筒') > names(res).index('4条'),
       '实际 %s' % names(res))
    ck('B3 6万(9) 仍在 4条 之后（不许越权顶掉保听）',
       names(res).index('6万') > names(res).index('4条'),
       '实际 %s' % names(res))

    # ---- C 日志真值 ----
    print('\n[C] 日志里的"改打 X(档N)"必须是 X 的真值')
    hit = [m for _t, m in d if '即使是全极端组也' in m]
    ck('C1 落了「全极端组也分层」诊断', bool(hit), '实际 %s' % d)
    if hit:
        print('    日志: %s' % hit[0])
        ck('C2 日志说"改打 4条"', '改打 4条' in hit[0], hit[0])
        ck('C3 日志印的是真危险度 8，不是常量 9',
           '(档8)' in hit[0], hit[0])

    # ---- D 退化保护 ----
    print('\n[D] 全是否决级 ⇒ 原样（不沉、不删）')
    res = [cand('4万', 10, +1), cand('3条', 10, +1), cand('5万', 10, +1)]
    ext = {id(r) for r in res}
    d = run_block(res, ext)
    ck('D1 三张都是档10 ⇒ 次序与张数都不变',
       names(res) == ['4万', '3条', '5万'], '实际 %s' % names(res))
    ck('D2 不落诊断（_ex_ok 为空 ⇒ 整支跳过）',
       not any('即使是全极端组也' in m for _t, m in d), '实际 %s' % d)

    print('\n[E] 无档10 ⇒ 完全不动')
    res = [cand('4条', 8, 0), cand('6万', 9, +1)]
    ext = {id(r) for r in res if r['danger_score'] >= 9}
    d = run_block(res, ext)
    ck('E1 次序原样、张数不变', names(res) == ['4条', '6万'],
       '实际 %s' % names(res))
    ck('E2 不落诊断', not any('即使是全极端组也' in m for _t, m in d))

    print('\n[F] opp_danger 计入档10 时也要正确分区')
    r1 = cand('4条', 8, 0)
    r2 = cand('6万', 3, +1, opp={'south': 10})   # 有效危险度 10
    r3 = cand('7筒', 2, +1)
    res = [r1, r2, r3]
    ext = {id(r) for r in res if GUI._danger_of_result(r, ()) >= 9}
    ck('F0 夹具自检：6万 的有效危险度=10 且进了 ext', id(r2) in ext)
    run_block(res, ext)
    ck('F1 6万(opp 10) 沉到队尾，7筒 保留，一张不少',
       names(res) == ['4条', '7筒', '6万'], '实际 %s' % names(res))

    print('\n[G] 张数不变量闸真的会拦（把构造改成"会丢牌"看是否翻转）')
    # 用**变异体**验证闸门不是死代码（纪律 #30 ③）：把 _ex_ok 的筛子改回
    # 旧写法（多带 `id(r) in _ext_ids`），闸门必须报警并保住原次序。
    mutant = block.replace(
        '_ex_ok = [r for r in results if id(r) not in _vids]',
        '_ex_ok = [r for r in results if id(r) not in _vids\n'
        '                                  and r in _EXT_SENTINEL]')
    ck('G0 变异体构造成功（源码里能找到被替换的那行）', mutant != block)
    if mutant != block:
        run_mut = make_runner(mutant, GUI)
        res = [cand('4条', 8, 0), cand('7筒', 2, +1), cand('6万', 9, +1),
               cand('4万', 10, +1)]
        ext = {id(r) for r in res if r['danger_score'] >= 9}
        # 变异体里 `_EXT_SENTINEL` 只放 6万 ⇒ _ex_ok 只剩 1 张，合计 2 ≠ 4
        ns_extra = {'_EXT_SENTINEL': [res[2]]}
        diag = []
        try:
            run_mut(res, ext, extra_ns=ns_extra, diag_out=diag)
            ok = True
        except NameError:
            ok = False
        ck('G1 变异体（会丢牌）被闸门拦下，次序保原样',
           ok and names(res) == ['4条', '7筒', '6万', '4万'],
           '实际 %s' % names(res))
        ck('G2 拦截时留痕「分区不穷尽」（不许静默跳过）',
           any('分区不穷尽' in m for _t, m in diag), '实际 %s' % diag)

    print('\n' + '=' * 78)
    print(' 合计 %d PASS / %d FAIL' % (P, F))
    if FAILS:
        for x in FAILS:
            print('   FAIL: %s' % x)
    print('=' * 78)
    return P, F


if __name__ == '__main__':
    p, f = main(SRC)
    sys.exit(0 if f == 0 else 1)
