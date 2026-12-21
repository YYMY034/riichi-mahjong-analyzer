# -*- coding: utf-8 -*-
"""r57.63 天梯裁判断言：`bb_ladder.judge_stage` 到底判得对不对。

★被测对象★  `.workbuddy/tools/bb_ladder.py`
    · `ttest(a,b)`  → (均值差, t, 标准误, 样本量)
    · `mde(se)`     → 最小可检测效应 = 2.84 × SE
    · `ci95(m,se)`  → m ± 2SE
    · `compare(rows, cand_players)` → 配对差值 + CI + MDE
    · `judge_stage(c, cm, bm, ...)` → 晋级判定（纯函数）

★为什么要有这个探针★ 旧裁判藏在 `run()` 的 for 循环里，只有一句：
    `ev_ok = c['d_ev'] >= args.margin`   （margin 写死 600）
    它是**内联的**，没有任何办法单独喂给它一个"已知是噪声"的样本去质问它。
    本探针的第一条核心断言（D1）就是拿历史天梯的真实噪声样本
    （6 对局、ΔEV +600、SE≈3,600）喂进去，期望它说「样本不够 / 不通过」——
    旧代码在这里会返回 True，也就是当年那 3 次假"晋级"的来源。

★设计原则★ 每条断言必须能对**真实输入**验证，不许拿内部变量自己验自己。
    所有 `judge_stage` 用例的输入都是手工算过 CI/MDE 的四元组，
    和 `compare()` 的真实输出结构一致（见 C2 断言键集合）。

用法：
    python probe_r5763_ladder_judge.py [被测文件路径]
"""
import ast
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'bb_ladder.py')

fails = []
oks = []


def ck(name, cond, extra=''):
    if cond:
        oks.append(name)
        print('  PASS  %s%s' % (name, ('  [%s]' % extra) if extra else ''))
    else:
        fails.append(name)
        print('  FAIL  %s%s' % (name, ('  [%s]' % extra) if extra else ''))


def load(path):
    """按**路径**加载被测模块（变异体是另一个文件名，按名字 import 会读到原件）。"""
    spec = importlib.util.spec_from_file_location('_probe_ladder_mod', path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['_probe_ladder_mod'] = mod
    old = sys.path[:]
    sys.path.insert(0, os.path.dirname(path))   # 让 bb_sim2 / bb_selfplay 可解析
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path[:] = old
    return mod


def _cm(wr, wins, pts):
    return {'win_rate': wr, 'wins': wins, 'avg_pts': pts}


def _c(d_ev, se, t, n_pairs, lo=None):
    return {'d_ev': d_ev, 'se': se, 't_ev': t, 'n_pairs': n_pairs,
            'mde': 2.84 * se,
            'ci_lo': (d_ev - 2.0 * se) if lo is None else lo}


def main():
    print('源: %s' % SRC)
    src = open(SRC, 'r', encoding='utf-8').read()
    tree = ast.parse(src)
    L = load(SRC)

    # ── A. ttest ───────────────────────────────────────────────
    m, t, se, n = L.ttest([5, 5, 5], [5, 5, 5])
    ck('A1 零差样本 ⇒ m=0 se=0 t=0', abs(m) < 1e-12 and se == 0.0 and t == 0.0
       and n == 3, 'm=%.1f se=%.1f n=%d' % (m, se, n))

    m, t, se, n = L.ttest([100, 100, 100, 100, 100, 100], [0] * 6)
    ck('A2 恒差 100×6 ⇒ m=100 se=0', abs(m - 100) < 1e-12 and se == 0.0,
       'm=%.1f se=%.1f' % (m, se))

    a = [1, -1, 1, -1, 1, -1]
    b = [0] * 6
    m, t, se, n = L.ttest(a, b)
    # var = 6/5 = 1.2 ⇒ sd = 1.0954451 ⇒ se = 1.0954451/√6 = 0.44721360
    ck('A3 交替样本 ⇒ se=0.4472136（手算）',
       abs(m) < 1e-12 and abs(se - 0.4472135955) < 1e-9,
       'se=%.7f' % se)
    ck('A3b 交替样本 m=0 ⇒ t=0 而不是除零崩溃', t == 0.0, 't=%.4f' % t)

    m, t, se, n = L.ttest([7], [0])
    ck('A4 n<2 ⇒ se=inf（不能用 0 冒充"无噪声"）',
       se == float('inf') and n == 1, 'se=%r' % se)

    # ── B. mde / ci95 ──────────────────────────────────────────
    ck('B1 mde(100)=284（2.84×SE，α=.05 双侧 + 功效 80%%）',
       abs(L.mde(100.0) - 284.0) < 1e-9, '%.1f' % L.mde(100.0))
    lo, hi = L.ci95(500.0, 100.0)
    ck('B2 ci95(500,100) = (300,700)', abs(lo - 300) < 1e-9
       and abs(hi - 700) < 1e-9, '(%.0f,%.0f)' % (lo, hi))

    # ── C. compare 的配对算术 ──────────────────────────────────
    def pl(delta, win=False, pts=0):
        """一条选手战绩。字段必须和真实 `play()` 产出的一致 ——
        `_pool()` 会读 win/pts/han/delta/dealin/riichi，缺一个就 KeyError。"""
        return {'delta': delta, 'win': win, 'pts': pts, 'han': 3,
                'dealin': False, 'riichi': False}

    def row(p0, p1, p2, p3):
        return {'players': {0: pl(p0), 1: pl(p1),
                            2: pl(p2), 3: pl(p3)}}

    rows = [row(1000, -1000, 0, 0), row(1000, -1000, 0, 0)]
    c = L.compare(rows, [0, 1])
    # 候选均值 = (1000 + -1000)/2 = 0，基线 = 0 ⇒ d_ev 必须 = 0
    # ★如果实现用了 max/求和不除，这里会变成 +1000★
    ck('C1 候选两家 +1000/−1000 ⇒ 均值 0，d_ev=0（不是 +1000）',
       abs(c['d_ev']) < 1e-12, 'd_ev=%.1f' % c['d_ev'])
    need = {'d_ev', 't_ev', 'se', 'n_pairs', 'ci_lo', 'ci_hi', 'mde',
            'cand', 'base'}
    miss = need - set(c)
    ck('C2 compare 返回字段齐全（judge_stage 依赖这 6 个统计量）',
       not miss, '缺 %s' % sorted(miss) if miss else 'ok')

    # ── D. judge_stage 判定 ────────────────────────────────────
    # ★先验存在性★ 否则"函数被改名/被埋进别的函数体"这类变异体会让
    # 本脚本 AttributeError 崩掉，变异测试里就变成**假杀**
    # （崩了 ≠ 断言红了，两者对"探针是否有效"的含义完全不同）。
    SAME = _cm(0.20, 5, 5000)
    JS = getattr(L, 'judge_stage', None)
    if JS is None:
        ck('D0 模块里存在 judge_stage（后续判定断言的前提）', False)

        def JS(*a, **k):
            return {'passed': None, 'enough': None, 'ev_ok': None,
                    'ci_ok': None, 'win_ok': None, 'size_ok': None}

    # D1 ★本轮的核心回归★ 复刻历史天梯：6 对局 / ΔEV +600 / SE≈3600
    bad = JS(_c(600, 3600, 0.167, 6), SAME, SAME, margin=600,
             min_t=2.0)
    ck('D1 历史假晋级样本（6局 +600点 SE=3600）必须不通过',
       bad['passed'] is False, 'passed=%r' % bad['passed'])
    ck('D1b 且必须标"样本不够"（不能冒充"这条没用"）',
       bad['enough'] is False and bad['ev_ok'] is False,
       'enough=%r ev_ok=%r' % (bad['enough'], bad['ev_ok']))

    # D2 同样样本但效应真的很大 ⇒ 必须能通过（证明不是"永远否决"）
    good = JS(_c(300, 100, 3.0, 40), SAME, SAME, min_t=2.0)
    ck('D2 真实强效应（+300 SE=100 t=3.0）必须通过',
       good['passed'] is True, 'passed=%r enough=%r' % (good['passed'],
                                                        good['enough']))

    good2 = JS(_c(800, 250, 3.2, 400), SAME, SAME, min_t=2.0)
    ck('D2b 400 对局 +800点 SE=250 必须通过',
       good2['passed'] is True, 'passed=%r' % good2['passed'])

    # D3 样本够分辨，但 t 不够 ⇒ 仍然不通过（MDE 不是唯一闸门）
    small = JS(_c(50, 30, 1.667, 400), SAME, SAME, min_t=2.0)
    ck('D3 差值小（+50 SE=30 t=1.67）：样本够但 t 不够 ⇒ 不通过',
       small['enough'] is True and small['ev_ok'] is False
       and small['passed'] is False,
       'enough=%r ev_ok=%r passed=%r' % (small['enough'], small['ev_ok'],
                                         small['passed']))

    edge = JS(_c(200, 100, 2.0, 400, lo=0.0), SAME, SAME, min_t=2.0)
    ck('D4 CI 下界恰为 0 ⇒ ci_ok=False（区间必须整段在 0 右侧）',
       edge['ci_ok'] is False and edge['passed'] is False,
       'ci_ok=%r' % edge['ci_ok'])

    ms = JS(_c(800, 250, 3.2, 6), SAME, SAME, min_seeds=30)
    ck('D5 min_seeds=30 而只有 6 对局 ⇒ 不通过',
       ms['passed'] is False and ms['enough'] is False)

    # D6 和了率软否决：放宽 4pt 放过、掉 6pt 否决
    w4 = JS(_c(800, 250, 3.2, 400), _cm(0.16, 60, 5000),
            _cm(0.20, 70, 5000), min_t=2.0)
    ck('D6 和了率降 4pt（<5pt 阈值）⇒ 仍通过',
       w4['win_ok'] is True and w4['passed'] is True,
       'win_ok=%r' % w4['win_ok'])
    w6 = JS(_c(800, 250, 3.2, 400), _cm(0.14, 60, 5000),
            _cm(0.20, 70, 5000), min_t=2.0)
    ck('D6b 和了率降 6pt ⇒ 否决（EV 再好也不行）',
       w6['win_ok'] is False and w6['passed'] is False)

    # D7 打点软否决：降 10% 否决
    p9 = JS(_c(800, 250, 3.2, 400), _cm(0.20, 40, 4500),
            _cm(0.20, 40, 5000), min_t=2.0)
    ck('D7 平均打点降 10%% ⇒ 否决', p9['size_ok'] is False
       and p9['passed'] is False, 'size_ok=%r' % p9['size_ok'])

    # ── E. 源码结构（py_compile 查不出的那类）────────────────────
    mod_names = {n.name for n in tree.body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for fn in ('ttest', 'mde', 'ci95', 'compare', 'judge_stage'):
        ck('E1 %s 是模块级直接子节点（不是被埋在别的函数体里）' % fn,
           fn in mod_names)

    # E2 旧判据必须已经删掉 —— 它正是"拿点数比点数"的那个错
    ck("E2 旧的 `ev_ok = c['d_ev'] >= args.margin` 已不存在",
       "ev_ok = c['d_ev'] >= args.margin\n" not in src)

    # E3 run() 里必须**真的调用** judge_stage（防"定义了但没人用"）
    run_fn = next((n for n in ast.walk(tree)
                   if isinstance(n, ast.FunctionDef) and n.name == 'run'), None)
    if run_fn is None:
        ck('E3 找到 run()', False)
    else:
        calls = {n.func.id for n in ast.walk(run_fn)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        ck('E3 run() 里有 judge_stage(...) 调用', 'judge_stage' in calls,
           sorted(x for x in calls if 'judge' in x) or 'none')
        # E4 run() 必须用 judge_stage 的结论，而不是另算一遍
        ck("E4 run() 里有 `passed = j['passed']`（用返回值，不重算）",
           any(isinstance(n, ast.Assign)
               and any(isinstance(t_, ast.Name) and t_.id == 'passed'
                       for t_ in n.targets)
               and isinstance(n.value, ast.Subscript)
               and isinstance(n.value.slice, ast.Constant)
               and n.value.slice.value == 'passed'
               for n in ast.walk(run_fn)))

    print('\n汇总: %d PASS / %d FAIL' % (len(oks), len(fails)))
    if fails:
        print('FAILED:', fails)
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
