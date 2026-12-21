# -*- coding: utf-8 -*-
"""r57.51 探针：实盘/工装日志分流 + 保役豁免文案

背景
────
`auto_debug_YYYYMMDD.log` 是手工拼纯文本写的，任何 `import 日麻记牌器增强版`
的进程都能往里写。2026-10-28 22:40 实锤：21:20 之后有 7 个 pid 完全没有
`[START]`（34224/24516/21676/30872/32692/23544/33448），每个恰好 23 条、
全是 `[PLAY] 自动出牌开关=关`，时间正对上离线跑探针/仿真的时刻。
上一轮据此得出「三实例抢 config」——**错误归因**。

r57.51 的修法：模块级 `_MAIN_ENTERED`，只有走过 `main()` 的进程才写
`auto_debug_*`，其余写 `tool_debug_*`（带身份说明行，防误读）。

本探针断言
──────────
T1  非 main 进程 ⇒ 写 tool_debug_*，且**不写** auto_debug_*
T2  tool_debug 首行是「工具进程」身份说明（防以后被当实盘日志读）
T3  set_main_entered(True) 之后 ⇒ 写 auto_debug_*
T4  ZSMJ_DIAG_FORCE=1 且非 main ⇒ 写 auto_debug_*，且首行标明 FORCE
T5  `_SECOND_INSTANCE_QUIET` 优先级不被破坏：quiet+main ⇒ PLAY 丢弃、START 保留
T6  结构：`set_main_entered` 是**模块级函数**（不是类方法），且 `main()` 的
    函数体里**第一个** auto_diag 调用之前就有 set_main_entered(True)
    （否则 main 自己的 [START] 会被写进 tool_debug，`audit_log_pids.py`
     靠 [START] 区分实盘/工装，会直接判错）
T7  文案：保役豁免有「真超线」与「空操作」两条分支（旧实现只有一条，
    会把"危险度0 >= 阈值8"这种自相矛盾的话写进日志）

隔离
────
所有写入都改到临时目录（`mod._DIAG_DIR`），绝不碰项目 logs/。
"""
import os
import sys
import ast
import tempfile
import importlib.util

PY = r'C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe'
ROOT = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将'
# 【纪律】支持 argv[1] 指定被测源码 ⇒ 变异测试可以把变异体放在项目根，
# 用同一个探针跑（变异体丢 .workbuddy/tmp/ 会 ModuleNotFoundError）
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, '日麻记牌器增强版.py')

PASS = []
FAIL = []


def ok(name, cond, extra=''):
    (PASS if cond else FAIL).append(name)
    print('%s %s%s' % ('PASS' if cond else 'FAIL', name,
                       ('  <<< ' + extra) if (extra and not cond) else ''))


def _txt(p):
    """读文件；不存在返回空串。

    ★变异测试要求★：断言不许以异常形式失败 —— 变异体让文件不生成时，
    探针抛 FileNotFoundError 会被判成「假的被杀」（有 Traceback = 零断言执行）。
    """
    if not os.path.exists(p):
        return ''
    try:
        return open(p, encoding='utf-8').read()
    except Exception:
        return ''


def load_mod():
    os.environ['ZSMJ_NO_LOCK'] = '1'          # 别碰 instance.lock
    os.environ.pop('ZSMJ_DIAG_FORCE', None)
    spec = importlib.util.spec_from_file_location('mahjong_probe_r5751', SRC)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['mahjong_probe_r5751'] = mod
    spec.loader.exec_module(mod)
    return mod


def main():
    mod = load_mod()

    tmp = tempfile.mkdtemp(prefix='r5751_')
    mod._DIAG_DIR = tmp                       # ★隔离：不写项目 logs/

    today = mod.datetime.datetime.now().strftime('%Y%m%d')
    auto = os.path.join(tmp, 'auto_debug_%s.log' % today)
    tool = os.path.join(tmp, 'tool_debug_%s.log' % today)

    # ── T1 非 main 进程 ⇒ tool_debug，不碰 auto_debug ──────────────
    mod.set_main_entered(False)
    mod.set_second_instance_quiet(False)
    mod.auto_diag('T1 工装行', tag='PLAY')
    ok('T1 非main写tool_debug', os.path.exists(tool) and not os.path.exists(auto),
       'tool=%s auto=%s' % (os.path.exists(tool), os.path.exists(auto)))

    # ── T2 首行是身份说明 ─────────────────────────────────────────
    head = _txt(tool).split('\n')[0]
    ok('T2 tool_debug首行标明工具进程', '工具进程' in head, head[:80])

    # ── T3 main 进程 ⇒ auto_debug ────────────────────────────────
    mod.set_main_entered(True)
    mod.auto_diag('T3 实盘行', tag='PLAY')
    ok('T3 main写auto_debug',
       os.path.exists(auto) and 'T3 实盘行' in _txt(auto))

    # ── T4 FORCE：非 main 也写 auto_debug，且首行标明 ─────────────
    tmp2 = tempfile.mkdtemp(prefix='r5751f_')
    mod._DIAG_DIR = tmp2
    auto2 = os.path.join(tmp2, 'auto_debug_%s.log' % today)
    mod.set_main_entered(False)
    os.environ['ZSMJ_DIAG_FORCE'] = '1'
    mod.auto_diag('T4 FORCE 行', tag='PLAY')
    txt2 = _txt(auto2)
    ok('T4 FORCE写auto_debug且首行标明',
       'T4 FORCE 行' in txt2 and 'ZSMJ_DIAG_FORCE=1' in txt2.split('\n')[0],
       txt2[:100])
    os.environ.pop('ZSMJ_DIAG_FORCE', None)

    # ── T5 quiet 优先级不被破坏 ─────────────────────────────────
    tmp3 = tempfile.mkdtemp(prefix='r5751q_')
    mod._DIAG_DIR = tmp3
    auto3 = os.path.join(tmp3, 'auto_debug_%s.log' % today)
    mod.set_main_entered(True)
    mod.set_second_instance_quiet(True)
    mod.auto_diag('T5 应被丢弃', tag='PLAY')
    mod.auto_diag('T5 START 应保留', tag='START')
    txt3 = _txt(auto3)
    ok('T5 quiet丢弃PLAY保留START',
       'T5 应被丢弃' not in txt3 and 'T5 START 应保留' in txt3, txt3[:120])
    mod.set_second_instance_quiet(False)

    # ── T6 结构断言（py_compile 查不出这类错）────────────────────
    tree = ast.parse(_txt(SRC))
    mod_level_funcs = {n.name for n in tree.body
                       if isinstance(n, (ast.FunctionDef,))}
    ok('T6a set_main_entered是模块级函数', 'set_main_entered' in mod_level_funcs)

    # 不能误插进类体（那是"方法"，auto_diag 里调不到）
    in_class = set()
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            for c in n.body:
                if isinstance(c, ast.FunctionDef):
                    in_class.add(c.name)
    ok('T6b set_main_entered不在类体里', 'set_main_entered' not in in_class)

    main_fn = next((n for n in tree.body
                    if isinstance(n, ast.FunctionDef) and n.name == 'main'), None)
    order_ok, first_call_idx, set_idx = False, None, None
    if main_fn is not None:
        calls = []
        for i, st in enumerate(main_fn.body):
            for sub in ast.walk(st):
                if isinstance(sub, ast.Call):
                    f = sub.func
                    nm = getattr(f, 'id', None) or getattr(f, 'attr', None)
                    calls.append((i, nm))
        first_call_idx = next((i for i, nm in calls if nm == 'auto_diag'), None)
        set_idx = next((i for i, nm in calls
                        if nm in ('set_main_entered', '_mark_main_entered')), None)
        order_ok = (set_idx is not None and
                    (first_call_idx is None or set_idx <= first_call_idx))
    ok('T6c main里set_main_entered在首个auto_diag之前', order_ok,
       'set_idx=%s auto_diag_idx=%s' % (set_idx, first_call_idx))

    # ── T7 保役豁免两条分支 ─────────────────────────────────────
    src = _txt(SRC)
    ok('T7a 有真超线分支判据', '_yk_d >= _thr' in src)
    ok('T7b 有空操作分支文案', '本手为空操作' in src)

    print()
    print('汇总：PASS %d / FAIL %d' % (len(PASS), len(FAIL)))
    if FAIL:
        print('FAIL: ' + ', '.join(FAIL))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
