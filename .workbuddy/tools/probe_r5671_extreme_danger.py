# -*- coding: utf-8 -*-
"""r56.71 行为探针:极端危险档否决"保向听重分区"抬回 Top1。

被测真身:源码里 r56.8 保向听重分区 + r56.71 收窄块的**原文片段** —— 运行时
从源码抠出来 exec,不复制逻辑、不改写一字(与 r56.69 探针同法)。

为什么必须抠片段而不是直接调 `_smart_discard_analysis_core`:那函数 1.5 万行、
依赖整个 GUI 状态;而且对 1.5MB 源码做 re.S 惰性正则 = 灾难性回溯,必须用
`str.find` 定位。

探针隔离铁律:导入源码后**立刻**把 auto_diag / _update_work_log 换成捕获器,
否则污染实盘 logs/auto_debug_*.log。
"""
import ast
import importlib.util
import os
import sys
import textwrap
import time

SRC = (sys.argv[1] if len(sys.argv) > 1
       else r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py')
P = F = 0

BEGIN = '_ext_ids = set()'
ENDMARK = '_safe_names),'
TAIL = "tag='DEFENSE')"
ANCHOR = '否决保向听重分区'


def ck(name, cond):
    global P, F
    if cond:
        P += 1
        print('  PASS', name)
    else:
        F += 1
        print('  FAIL', name)


def _load(path):
    sys.path.insert(0, os.path.dirname(os.path.abspath(path)))
    spec = importlib.util.spec_from_file_location(
        'probe_r5671_%d' % time.time_ns(), path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def extract_block(src):
    """抠出 r56.8 重分区 + r56.71 否决块的原文片段(纯 str.find,无正则)。"""
    i0 = src.find(BEGIN)
    if i0 < 0:
        raise AssertionError('抠不到起点 %r' % BEGIN)
    # ⚠️ find 返回的是标记本身的位置(不含行首缩进)⇒ 必须回退到行首,
    # 否则 dedent 的公共前缀算成 0、第二行起保留缩进 ⇒ IndentationError。
    i0 = src.rfind('\n', 0, i0) + 1
    i1 = src.find(ENDMARK, i0)
    if i1 < 0:
        raise AssertionError('抠不到终点标记 %r' % ENDMARK)
    i2 = src.find(TAIL, i1)
    if i2 < 0:
        raise AssertionError('抠不到尾部 %r' % TAIL)
    end = src.find('\n', i2)
    if end < 0:
        end = len(src)
    return textwrap.dedent(src[i0:end])


def make_runner(block, GUI, MOD=None):
    code = compile(block, '<r5671-block>', 'exec')

    def run(results, riichi_now=(), fold_sort=False, dead_tenpai=False,
            dead_ids=None, tiles_left=26, gui=GUI, mc='live'):
        diag = []

        class FakeSelf(object):
            pass

        s = FakeSelf()
        s.tiles_left = tiles_left
        # 【r58.66b】重分区新增了“有立直者时组内按危险度排序”，
        # 会调 self._danger_of_result。FakeSelf 是空类 ⇒ 补个桩（直接读候选的
        # danger_score 字段，与产品在“无 opp_danger”时的口径一致）。
        s._danger_of_result = lambda r, _rn=None: int(
            (r or {}).get('danger_score', 0) or 0)
        # MC 可用性(r56.71 第二道判据):live=缓存命中 / stale=key 漂移 /
        # none=缓存空 / absent=根本没有 _mc_cache / nokey=状态键取不到
        if mc == 'live':
            s._mc_cache = {'key': 'K', 'tables': {'dummy': 1}}
        elif mc == 'stale':
            s._mc_cache = {'key': 'OLD', 'tables': {'dummy': 1}}
        elif mc == 'none':
            s._mc_cache = {}
        if mc == 'nokey':
            def _boom():
                raise RuntimeError('no state key')
            s._mc_state_key = _boom
        else:
            s._mc_state_key = lambda: 'K'
        ns = {
            'results': results,
            'riichi_now': riichi_now,
            '_fold_sort': fold_sort,
            '_dead_tenpai': dead_tenpai,
            '_dead_ids': set(dead_ids or ()),
            # 【r56.94】代码块新增了 `_all_dead`（全候选都判 dead 的标志）。
            # 摘块执行时必须按同样口径提供 —— 用"dead 覆盖全部候选"来算，
            # 与主程序里 `_dead_n == len(results)` 完全一致。
            '_all_dead': bool(results) and len(set(dead_ids or ()))
            == len(results),
            'self': s,
            'auto_diag': lambda msg, tag='AUTO': diag.append((tag, msg)),
            'CompleteMahjongRecordEnhancedGUI': gui,
            # 【r58.41】产品代码在这段里调了 `_trace_mark('死待过滤')`。
            # 摘块执行时它只在闭包里存在 ⇒ 必须补一个 no-op，否则
            # `NameError: name '_trace_mark' is not defined`（本探针
            # 会从 35 项掉到 3 项）。埋点是纯诊断，对摘块断言零影响。
            '_trace_mark': lambda *_a, **_k: None,
            # 这段代码（`_apply or _EXTREME_DANGER`）本来就引用 `_apply`；
            # 以前它被 `_trace_mark` 的 NameError 挡住从没执行到，现在补上。
            # 摘块场景没有守门 ⇒ 取 0，正好让表达式退到 `_EXTREME_DANGER`
            # 分支（与主程序里 `_apply=0` 时的口径一致）。
            '_apply': 0,
            # 下面三个同理：全在 `ast` 的"外部引用"清单里，以前没跑到。
            # `_guard_keep_ids` = 保役豁免集合（摘块场景没有役判定 ⇒ 空集）
            # `_opp_tp`        = 全场最高对手听牌率（None = 未知，不启用收紧）
            # `base_shanten`   = 基准向听（摘块断言只看分区顺序 ⇒ 2 向听）
            '_guard_keep_ids': (),
            '_opp_tp': None,
            'base_shanten': 2,
        }
        # 【r58.41】摘块执行还缺这些模块级常量 —— 从产品模块取**真值**
        # （不要写死字面量：它们都能被环境变量覆盖，写死就与产品漂移）。
        for _cn in ('ENDGAME_DROP_TENPAI', 'ENDGAME_DROP_TENPAI_GAP',
                    'ENDGAME_DROP_TENPAI_WALL', 'RIICHI_STACK_DANGER',
                    'RIICHI_STACK_GAP', 'RIICHI_STACK_GUARD',
                    'RIICHI_STACK_MIN'):
            if MOD is not None and hasattr(MOD, _cn):
                ns[_cn] = getattr(MOD, _cn)
        exec(code, ns)
        return diag
    return run


def R(tile, danger=0, sc=0, opp=None):
    d = {'tile': tile, 'danger_score': danger, 'shanten_change': sc}
    if opp:
        d['opp_danger'] = opp
    return d


def order(results):
    return [r['tile'] for r in results]


def has(diag, needle, tag=None):
    for t, m in diag:
        if needle in m and (tag is None or t == tag):
            return True
    return False


def run(path):
    global P, F
    P = F = 0
    CUR = _load(path)
    # —— 隔离:导入后立刻掐掉实盘副作用 ——
    msgs = []
    CUR.auto_diag = lambda msg, tag='AUTO': msgs.append((tag, msg))
    GUI = CUR.CompleteMahjongRecordEnhancedGUI

    src = open(path, encoding='utf-8').read()
    block = extract_block(src)
    run_block = make_runner(block, GUI, CUR)

    print('—— A 抠片段自检 ——')
    ck('A0 抠出的片段含 r56.71 否决动作', ANCHOR in block)
    ck('A0b 片段含 r56.60 的"不翻守门的案"与"维持向听优先"两支',
       '不翻守门的案' in block and '维持向听优先' in block)
    ck('A0c 片段含 r56.71 收窄判据 _keep2_safe',
       '_keep2_safe' in block)

    print('—— B 核心:极端档不许被抬回 Top1 ——')
    # 守门后次序:[安全2条, 中(9), 7万(3)];keep2=[中,7万] drop2=[2条]
    res = [R('2条', 0, +1), R('中', 9, 0), R('7万', 3, 0)]
    d = run_block(res, dead_ids=None)
    ck('B1 极端档 中 被压到队尾', order(res)[-1] == '中')
    ck('B1b Top1 变成非极端的保向听候选 7万', order(res)[0] == '7万')
    ck('B1c 落了 DEFENSE 诊断(否决保向听重分区)', has(d, ANCHOR, 'DEFENSE'))
    ck('B1d 诊断带上被压的牌面', has(d, '中'))

    print('—— C r56.60 原判必须保住:全 keep2 极端时不拦 ——')
    # 09:24:49 实盘:西(客风孤张)不在 ≥9 普查名单 ⇒ 西=非极端,
    # 抬回后 Top1=西 是用户认定的正解,不许被本规则反掉
    res = [R('2条', 0, +1), R('西', 8, 0), R('发', 9, 0), R('白', 10, 0)]
    d = run_block(res, dead_ids=None)
    ck('C1 西(非极端)仍是 Top1 —— r56.60 的"摸切西"正解未被反掉',
       order(res)[0] == '西')
    ck('C2 发/白 两个极端档被压到队尾', order(res)[-2:] == ['发', '白'])
    # 真·全极端:反正必须打其中一张 ⇒ 不拦
    res = [R('2条', 0, +1), R('发', 9, 0), R('白', 10, 0)]
    d = run_block(res, dead_ids=None)
    ck('C3 keep2 全极端 ⇒ 不否决,维持 r56.60 原判(发 仍 Top1)',
       order(res)[0] == '发')
    ck('C3b 全极端时不落否决诊断', not has(d, ANCHOR))

    print('—— D 门槛恰好是 9 ——')
    res = [R('2条', 0, +1), R('8档', 8, 0)]
    d = run_block(res, dead_ids=None)
    ck('D1 档8 不触发(Top1 仍是 8档)', order(res)[0] == '8档'
       and not has(d, ANCHOR))
    res = [R('2条', 0, +1), R('9档', 9, 0), R('7万', 3, 0)]
    d = run_block(res, dead_ids=None)
    ck('D2 档9 触发(被压到队尾,Top1=非极端保向听候选)',
       order(res) == ['7万', '2条', '9档'] and has(d, ANCHOR))
    # 边界 + 收窄口径交叉:唯一保向听候选就是极端档 ⇒ 不拦(反正必须打它)
    res = [R('2条', 0, +1), R('9档', 9, 0)]
    d = run_block(res, dead_ids=None)
    ck('D3 唯一保向听候选即极端档 ⇒ 不拦(全极端豁免优先于阈值)',
       order(res) == ['9档', '2条'] and not has(d, ANCHOR))

    print('—— E 只动次序,不动非极端候选的相对次序 ——')
    res = [R('A', 5, 0), R('B', 7, 0), R('中', 9, 0), R('C', 0, +1),
           R('D', 2, +1)]
    d = run_block(res, dead_ids=None)
    ck('E1 非极端候选原序保留、极端档落尾',
       order(res) == ['A', 'B', 'C', 'D', '中'], )

    print('—— F 口径跟 _danger_of_result(opp_danger 也计入) ——')
    res = [R('2条', 0, +1), R('中', 3, 0, opp={'下家': 9}), R('7万', 3, 0)]
    d = run_block(res, dead_ids=None)
    ck('F1 danger_score 只有 3 但 opp_danger=9 ⇒ 判为极端并压制',
       order(res)[-1] == '中' and has(d, ANCHOR))
    res = [R('2条', 0, +1), R('中', 3, 0, opp={'下家': 9}), R('7万', 3, 0)]
    d = run_block(res, riichi_now=('下家',), dead_ids=None)
    ck('F2 该对手已立直 ⇒ opp_danger 不计入,danger_score=3 ⇒ 不压',
       order(res)[0] == '中' and not has(d, ANCHOR))

    print('—— G 没发生抬回时一律不动 ——')
    res = [R('2条', 0, +1), R('中', 9, 0), R('7万', 3, 0)]
    d = run_block(res, fold_sort=True)
    ck('G1 fold_sort ⇒ 整段不跑,次序原样',
       order(res) == ['2条', '中', '7万'] and not has(d, ANCHOR))
    res = [R('2条', 0, +1), R('中', 9, 0), R('7万', 3, 0)]
    ids = (id(res[1]), id(res[2]))
    d = run_block(res, dead_ids=ids, tiles_left=2)
    ck('G2 牌山见底(<=4)且 keep2 全危险 ⇒ 守门的案不翻,不看抬回',
       order(res) == ['2条', '中', '7万'] and has(d, '不翻守门的案'))
    res = [R('2条', 0, +1), R('中', 9, 0), R('7万', 3, 0)]
    ids = (id(res[1]), id(res[2]))
    d = run_block(res, dead_ids=ids, tiles_left=10)
    ck('G3 牌山还有未来 ⇒ 先抬回(r56.60),再被 r56.71 否决',
       order(res)[0] == '7万' and has(d, ANCHOR) and has(d, '维持向听优先'))

    print('—— H 阈值读取异常 ⇒ 静默降级(不崩、不误拦) ——')
    class NoThr(object):
        @staticmethod
        def _danger_of_result(r, riichi_now):
            return int(r.get('danger_score', 0) or 0)

    res = [R('2条', 0, +1), R('中', 9, 0), R('7万', 3, 0)]
    try:
        run_block(res, gui=NoThr)
        ok = True
    except Exception as e:
        ok = False
        print('    异常冒泡:', e)
    ck('H1 取不到 _EXTREME_DANGER 时不崩(静默降级)', ok)
    ck('H1b 降级后不误拦(维持抬回结果 中 打头)', order(res)[0] == '中')

    print('—— J MC 不可用 ⇒ 不许认"极端档"(sync U6 回归钉) ——')
    # 离线/降级路径(主线程无 MC 缓存)的危险度来自旧启发式,而启发式对无筋
    # 中张系统性高估(源码自述) ⇒ 拿它当"极端档"会在合成用例里乱动。
    # test_majsoul_sync.py U6 实锤:807 → 806,5筒 被压出 Top2。
    for _mc, _lbl in (('none', '缓存为空'), ('absent', '无 _mc_cache 属性'),
                      ('stale', 'key 漂移'), ('nokey', '状态键取不到')):
        res = [R('2条', 0, +1), R('中', 9, 0), R('7万', 3, 0)]
        d = run_block(res, dead_ids=None, mc=_mc)
        ck('J MC %s ⇒ 不否决,次序维持抬回结果(中 仍打头)' % _lbl,
           order(res) == ['中', '7万', '2条'] and not has(d, ANCHOR))
    res = [R('2条', 0, +1), R('中', 9, 0), R('7万', 3, 0)]
    d = run_block(res, dead_ids=None, mc='live')
    ck('J4 MC 可用 ⇒ 才认极端档(中 被压到队尾)',
       order(res) == ['7万', '2条', '中'] and has(d, ANCHOR))

    print('—— I 结构锚(AST,防方法误插/死代码) ——')
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        ck('I0 源码可解析', False)
        print('    SyntaxError', e)
        tree = None
    cls = None
    if tree:
        for n in tree.body:
            if isinstance(n, ast.ClassDef) and \
                    n.name == 'CompleteMahjongRecordEnhancedGUI':
                cls = n
                break
    ck('I1 找到主类', cls is not None)
    if cls:
        names = set()
        for n in cls.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(n.name)
        for m in ('_apply_danger_guard', '_danger_of_result',
                  '_generate_discard_reasons_v2', '_smart_discard_analysis_core'):
            ck('I2 %s 仍是类体直接子节点' % m, m in names)
        attr = None
        for n in cls.body:
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name) and t.id == '_EXTREME_DANGER':
                        attr = n.value
        ok_num = (isinstance(attr, ast.Constant) and attr.value == 9)
        ck('I3 _EXTREME_DANGER 是类属性且 == 9', ok_num)
    # 【r58.41】旧断言 `src.count(ANCHOR) == 1` 数的是**全文含注释** ⇒
    # 13526 行的 r57.31 原注释里也写了同一个词组，于是恒为 2、永远红。
    # 这条本来就没跑过（本探针长期在 `_trace_mark` NameError 处崩掉，
    # 从没执行到这里）。改成只数**代码行**（去掉 `#` 之后的内容）。
    _code_only = '\n'.join(ln.split('#', 1)[0] for ln in src.split('\n'))
    if _code_only.count(ANCHOR) != 1:
        print('     I4 代码行 %d 次 / 全文 %d 次'
              % (_code_only.count(ANCHOR), src.count(ANCHOR)))
    ck('I4 否决动作在源码代码里只有一处（注释不算）',
       _code_only.count(ANCHOR) == 1)
    i_veto = src.find(ANCHOR)
    i_lift = src.find('results[:] = _keep2 + _drop2')
    ck('I5 否决位置在"抬回"之后(顺序不能反)', 0 < i_lift < i_veto)
    return P, F


if __name__ == '__main__':
    p, f = run(SRC)
    print('结果: PASS=%d FAIL=%d' % (p, f))
    sys.exit(0 if f == 0 else 1)