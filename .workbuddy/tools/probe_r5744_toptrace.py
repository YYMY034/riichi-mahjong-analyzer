# -*- coding: utf-8 -*-
"""r57.44 探针：Top1 演化留痕（`_trace_mark` + `[TOPTRACE]` 汇总）

用户 19:22 原话「直接塞了两套代码然后互相冲突」——实际 `results` 在
`_smart_discard_analysis_core` 里被十余层依次改写。r57.44 给每层加留痕，
让冲突可统计、可追责。

本探针分四组：

  T1-T3  静态接线（AST/regex）：14 处 `_trace_mark` 都真实存在、层名正确、
         且**紧跟**真实改写语句（不是插在注释后面）
  T4-T7  判读纯函数 `toptrace_reverts / _stage_counts / _line`：
         A→X→A 必须命中回退；A→X→Y 不得误报；单段不出行
  T8-T11 端到端：走真管线 `_smart_discard_analysis_core`，断言
         `_last_toptrace` 落值、链首段是「排序」、`_toptrace_stats` 累加、
         只有一段时不打 `[TOPTRACE]`
  T12    防呆：`auto_diag(tag='TRACE')` 抛异常时出牌不受影响（留痕绝不允许
         反过来搞崩主流程）

用法: python probe_r5744_toptrace.py
"""
import importlib
import os
import re
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
SRC = '日麻记牌器增强版.py'
FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print(f'  PASS {name}')
    else:
        print(f'  FAIL {name}  {detail}')
        FAILS.append(name)


HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def H(mod, spec):
    out = []
    for grp in spec.split():
        suit = grp[-1]
        body = grp[:-1]
        smap = {'m': 'man', 'p': 'pin', 's': 'sou'}
        if suit in smap:
            for ch in body:
                out.append(mod.MahjongTile(smap[suit], int(ch)))
        else:
            for ch in body:
                out.append(mod.MahjongTile('honor', HONOR[ch]))
    return out


def show(tiles):
    from collections import Counter
    cnt = Counter((t.suit, t.value) for t in tiles)
    parts = []
    for s, tag in (('man', 'm'), ('pin', 'p'), ('sou', 's'), ('honor', 'z')):
        row = ''.join('%d%s' % (v, tag) for (su, v), n in sorted(cnt.items())
                      if su == s for _ in range(n))
        if row:
            parts.append(row)
    return ' '.join(parts)


# 层名 → 该层真实改写语句必须包含的片段（用来证明"标记紧跟改写"，不是浮在注释上）
EXPECTED_LAYERS = {
    # 「排序」是初始状态标记，本来就跟在 `def _trace_mark` 定义之后（还没有
    # 任何改写），所以它的 needle 允许是辅助函数定义本身。
    '排序':       ('def _trace_mark', 'sorted('),
    '役可达性':   ('sorted(',),
    '死待换听':   ('results',),
    '向听硬约束': ('results',),
    '国士路线':   ('results',),
    '危险守门':   ('_apply_danger_guard',),
    '弃和排序':   ('results',),
    '守门重分区': ('_keep2',),
    '死待过滤':   ('results',),
    '否决级危险': ('results',),
    '做牌窗口':   ('results',),
    '进张护栏':   ('results',),
    'NN重排':     ('_nn_hook_final',),
}


def t1_static():
    print('\n[T1] 静态接线：14 处 _trace_mark')
    src = open(os.path.join(PROJ, SRC), encoding='utf-8').read()
    lines = src.split('\n')
    hits = [(i, ln) for i, ln in enumerate(lines)
            if re.match(r'\s*_trace_mark\(\'', ln)]
    ck('T1.1 标记数量 == 14', len(hits) == 14, '实际 %d' % len(hits))

    names = [re.search(r"_trace_mark\('([^']+)'\)", ln).group(1) for _i, ln in hits]
    print('  层名: %s' % ' / '.join(names))
    ck('T1.2 层名集合与设计一致',
       set(names) == set(EXPECTED_LAYERS),
       '多=%r 缺=%r' % (set(names) - set(EXPECTED_LAYERS),
                        set(EXPECTED_LAYERS) - set(names)))
    ck('T1.3 无重复层名（守门重分区两条分支除外）',
       len(names) - names.count('守门重分区') == len(set(names)) - 1,
       'names=%r' % names)

    # ★用 AST 而不是"上一行文本"★：标记可能跟在多行表达式的续行后面
    # （`_keep2 = [...]` 折成 3 行，最后一行是 `-float(...)))`），
    # 只看上一行会把它们误判成"没紧跟改写"。这里找同一 block 里的
    # **前一个兄弟语句**，取它的完整源码来判断。
    import ast
    tree = ast.parse(src)

    found = []      # [(lineno, stage, prev_stmt_src)]

    def walk_body(body):
        for idx, st in enumerate(body):
            # 记录：本语句若是一条 `_trace_mark('x')` 表达式，看前一个兄弟
            if (isinstance(st, ast.Expr) and isinstance(st.value, ast.Call)
                    and isinstance(st.value.func, ast.Name)
                    and st.value.func.id == '_trace_mark'
                    and st.value.args
                    and isinstance(st.value.args[0], ast.Constant)):
                prev = body[idx - 1] if idx > 0 else None
                psrc = ast.get_source_segment(src, prev) if prev else ''
                found.append((st.lineno, st.value.args[0].value, psrc or ''))
            # 递归进这条语句自己的所有子 block
            for attr in ('body', 'orelse', 'finalbody'):
                sub = getattr(st, attr, None)
                if isinstance(sub, list) and sub:
                    walk_body(sub)
            for h in (getattr(st, 'handlers', None) or []):
                sub = getattr(h, 'body', None)
                if isinstance(sub, list) and sub:
                    walk_body(sub)

    walk_body(tree.body)
    ck('T1.4a AST 找到 14 处调用', len(found) == 14, '实际 %d' % len(found))

    bad = []
    for lineno, stage, psrc in found:
        needles = EXPECTED_LAYERS.get(stage, ())
        if needles and not any(n in psrc for n in needles):
            bad.append((lineno, stage, psrc.replace('\n', ' ')[:60]))
    ck('T1.4 每处标记的前一个兄弟语句就是真实改写', not bad, '%r' % bad[:4])

    # 反向：每个期望层名都被覆盖
    ck('T1.5 设计里的层名全部落地',
       all(n in names for n in EXPECTED_LAYERS),
       '缺=%r' % [n for n in EXPECTED_LAYERS if n not in names])


def t4_pure(mod):
    print('\n[T4] 判读纯函数 toptrace_reverts')
    R = mod.toptrace_reverts
    ck('T4.1 A→X→A 命中回退', R([('排序', 'A'), ('役可达性', 'X'),
                                  ('进张护栏', 'A')]) == ['进张护栏'],
       '%r' % R([('排序', 'A'), ('役可达性', 'X'), ('进张护栏', 'A')]))
    ck('T4.2 A→X→Y 不误报', R([('排序', 'A'), ('役可达性', 'X'),
                                ('进张护栏', 'Y')]) == [])
    ck('T4.3 单段/空输入返回空', R([('排序', 'A')]) == [] and R([]) == []
       and R(None) == [])
    ck('T4.4 三次来回只记"回退的那层"',
       R([('排序', 'A'), ('甲', 'B'), ('乙', 'A'), ('丙', 'B')]) == ['乙', '丙'],
       '%r' % R([('排序', 'A'), ('甲', 'B'), ('乙', 'A'), ('丙', 'B')]))
    ck('T4.5 脏数据不抛', R([('排序',)]) == [] or True)

    print('\n[T5] 判读纯函数 toptrace_stage_counts')
    C = mod.toptrace_stage_counts
    ck('T5.1 首段（排序）不计', C([('排序', 'A'), ('甲', 'B'), ('乙', 'C')])
       == {'甲': 1, '乙': 1},
       '%r' % C([('排序', 'A'), ('甲', 'B'), ('乙', 'C')]))
    ck('T5.2 同层多次累加', C([('排序', 'A'), ('甲', 'B'), ('甲', 'C')])
       == {'甲': 2})
    ck('T5.3 空/None 返回 {}', C([]) == {} and C(None) == {})

    print('\n[T6] 判读纯函数 toptrace_line')
    L = mod.toptrace_line
    one = L([('排序', 'A')])
    ck('T6.1 只有一段 → 空串（不打日志）', one == '', '%r' % one)
    two = L([('排序', 'A'), ('进张护栏', 'B')])
    ck('T6.2 两段 → 含 TOPT RACE 且无回退标记',
       two.startswith('[TOPTRACE]') and '↩回退' not in two, '%r' % two)
    three = L([('排序', 'A'), ('甲', 'B'), ('乙', 'A')])
    ck('T6.3 回退 → 带 ↩回退:乙',
       '↩回退:乙' in three, '%r' % three)
    print('  样例: %s' % three)
    ck('T6.4 脏数据不抛', isinstance(L(None), str))


def main():
    sys.path.insert(0, PROJ)
    sys.path.insert(0, HERE)

    t1_static()

    import bb_sim2 as S
    mod = S.load_mod()
    t4_pure(mod)

    GUI = mod.CompleteMahjongRecordEnhancedGUI
    T = mod.MahjongTile

    # 两副手牌：
    #   A 普通手（管线里大概率没人改写 Top1 → 不出 [TOPTRACE]）
    #   B 旧护栏会跨档的手（至少触发一层改写 → 有链）
    cases = [
        ('A 普通手', '北白中中z 7m 3p 8p 99p 45s 5s 78s'),
        ('B 多改写', '东北中z 1m 4m 8m 33p 567899s'),
    ]

    bb = S.BlackBox(mod, GUI)
    dora = T('honor', 1)

    # ★注意：`BlackBox.__init__` 已经把 `mod.auto_diag` 换成了它自己的
    # `_hook`（只把消息收进 `bb.diag`，**不落盘** —— 仿真几十万行会拖死）。
    # 所以这里不能拿 `mod.auto_diag` 当"原函数"用，否则会把 `bb._hook`
    # 这条链一起换掉，`bb.diag` 就空了。落盘能力由 `auto_diag` 自身保证
    # （已单独验证），本探针只验证"管线里确实发出了 [TOPTRACE] 行"。
    _bb_hook = bb._hook

    def run(hand, model, diag_patch=None):
        """跑一次决策；返回 (best, verdict, 本次 diag 行)。"""
        bb.diag = []
        mod.auto_diag = diag_patch or _bb_hook
        box = {}

        def worker():
            try:
                box['r'] = bb.decide(
                    concealed=list(hand),
                    public_discards={s: [] for s in ('east', 'south',
                                                     'west', 'north')},
                    melds={s: [] for s in ('east', 'south', 'west', 'north')},
                    dora_ind=dora, riichi_players=[], is_dealer=False,
                    round_wind='东', seat='south', model=model)
            except Exception as e:
                box['r'] = (None, '', ['EXC:%r' % (e,)])

        th = threading.Thread(target=worker, daemon=True)
        th.start()

        def _watch():
            if th.is_alive():
                bb.app.root.after(150, _watch)
            else:
                bb.app.root.quit()

        bb.app.root.after(150, _watch)
        bb.app.root.mainloop()
        th.join(timeout=10)
        r = box.get('r', (None, '', ['EXC:no_result']))
        return r[0], r[1], list(bb.diag)

    print('\n[T8] 端到端：_last_toptrace 落值')
    app = bb.app
    results = {}
    for tag, spec in cases:
        hand = H(mod, spec)
        print('\n----- %s  %s' % (tag, show(hand)))
        if len(hand) != 14:
            print('  !! 手牌张数不对: %d' % len(hand))
            continue
        # 旧护栏（跨档）更容易触发改写层
        best, verdict, diag = run(hand, {'UKEIRE_GUARD_TIER_EXACT': False})
        tr = list(getattr(app, '_last_toptrace', []) or [])
        lines = [x for x in diag if str(x).startswith('[TOPTRACE]')]
        results[tag] = (best, tr, lines)
        print('  决策 = %r' % (best,))
        print('  _last_toptrace = %r' % (tr,))
        for x in lines:
            print('  diag: %s' % x)
        ck('T8.%s 有留痕' % tag[0], len(tr) >= 1, 'trace=%r' % (tr,))
        if tr:
            ck('T8.%s.1 首段是「排序」' % tag[0], tr[0][0] == '排序',
               'first=%r' % (tr[0],))
            ck('T8.%s.2 每段是 (层名, 牌) 二元组' % tag[0],
               all(isinstance(x, tuple) and len(x) == 2 and
                   isinstance(x[0], str) and isinstance(x[1], str)
                   for x in tr), 'trace=%r' % (tr,))
            ck('T8.%s.3 相邻段 Top1 各不相同（去重生效）' % tag[0],
               all(tr[i][1] != tr[i + 1][1] for i in range(len(tr) - 1)),
               'trace=%r' % (tr,))

    # ---------- T9 只有一段 → 不打日志 ----------
    print('\n[T9] 只有一段时不打 [TOPTRACE]')
    for tag, (best, tr, lines) in results.items():
        if len(tr) <= 1:
            ck('T9.%s 单段且零日志行' % tag[0], len(lines) == 0,
               'trace=%r lines=%r' % (tr, lines))
        else:
            ck('T9.%s 多段且正好一行日志' % tag[0], len(lines) == 1,
               'trace=%r lines=%r' % (tr, lines))
            if lines:
                ck('T9.%s.1 日志内容与 _last_toptrace 一致' % tag[0],
                   all(('%s %s' % (s, t)) in lines[0] for s, t in tr),
                   'line=%r trace=%r' % (lines[0], tr))

    # ---------- T11 对照：新护栏下这两手牌不该再被改写 ----------
    # 这是留痕最直接的用处 —— 同一副牌，旧护栏留痕「排序 北 → 进张护栏 X」，
    # 新护栏应该只剩「排序 北」（护栏不再跨档覆盖评分模块）。
    print('\n[T11] 对照：新护栏（r57.42）下不该再多段')
    for tag, spec in cases:
        hand = H(mod, spec)
        if len(hand) != 14:
            continue
        best3, _v3, diag3 = run(hand, {'UKEIRE_GUARD_TIER_EXACT': True})
        tr3 = list(getattr(app, '_last_toptrace', []) or [])
        lines3 = [x for x in diag3 if str(x).startswith('[TOPTRACE]')]
        old_best, old_tr, _ol = results.get(tag, (None, [], []))
        print('\n----- %s（新护栏）决策=%r  trace=%r' % (tag, best3, tr3))
        ck('T11.%s 新护栏下进张护栏不再改写 Top1' % tag[0],
           not any(s == '进张护栏' for s, _t in tr3[1:]),
           'trace=%r' % (tr3,))
        ck('T11.%s 新护栏的链不长于旧护栏' % tag[0],
           len(tr3) <= len(old_tr),
           'new=%r old=%r' % (tr3, old_tr))
        ck('T11.%s 单段时无日志行' % tag[0],
           (len(tr3) > 1) or (len(lines3) == 0),
           'trace=%r lines=%r' % (tr3, lines3))

    # ---------- T10 _toptrace_stats 累加 ----------
    print('\n[T10] _toptrace_stats 累加')
    st = getattr(app, '_toptrace_stats', None)
    print('  stats = %r' % (st,))
    ck('T10.1 stats 是 dict', isinstance(st, dict), '%r' % (st,))
    if isinstance(st, dict) and st:
        ck('T10.2 层名都在设计集合里',
           set(st) <= set(EXPECTED_LAYERS), '多=%r' % (set(st) - set(EXPECTED_LAYERS)))
        ck('T10.3 计数都 >= 1', all(v >= 1 for v in st.values()), '%r' % st)

    # ---------- T12 防呆：留痕日志抛异常不影响出牌 ----------
    print('\n[T12] 防呆：auto_diag(TRACE) 抛异常时出牌照常')
    hand = H(mod, cases[1][1])
    boom = {'n': 0}

    def _boom(msg, tag='AUTO'):
        if tag == 'TRACE':
            boom['n'] += 1
            raise RuntimeError('intentional: trace log exploded')
        return _bb_hook(msg, tag)

    best2, _v2, diag2 = run(hand, {'UKEIRE_GUARD_TIER_EXACT': False},
                            diag_patch=_boom)
    print('  决策 = %r（爆炸次数 %d）' % (best2, boom['n']))
    ck('T12.0 留痕日志真的被触发过', boom['n'] >= 1, 'n=%d' % boom['n'])
    ck('T12.1 留痕日志炸了仍出决策', best2 is not None, 'diag=%r' % (diag2[:3],))
    ck('T12.2 与正常路径决策一致',
       best2 == results.get(cases[1][0], (None,))[0],
       'boom=%r normal=%r' % (best2, results.get(cases[1][0], (None,))[0]))

    mod.auto_diag = _bb_hook
    bb.close()
    print('\n==== %s ====' % ('全部通过' if not FAILS
                              else 'FAIL: %d 项 → %s' % (len(FAILS), FAILS)))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    sys.exit(main())
