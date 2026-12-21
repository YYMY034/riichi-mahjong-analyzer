# -*- coding: utf-8 -*-
"""r57.39 探针：立直护栏与自动代打白名单对齐（2026-10-28 实盘日志定案）

## 实盘证据（logs/auto_debug_20261028.log，同一局连出两次）

  [18:17:23.348] [AUTO] 🎲 立直判断 [✅推荐立直] 【听牌护栏】手牌已听牌、
                 和牌张 3 枚且非振听 —— 原判定是「⚠️谨慎立直」…
  [18:17:23.384] [NOSCHED] 未排程自动动作：立直行显示中但裁决 ✅推荐立直
                 （state=ok_guard）—— 只有 ✅推荐 才自动宣告
  [18:17:23.496] [PLAY] 排程检查：推荐=9万 op=1,7 epoch=11 手牌=14张
  [18:17:24.503] [PLAY] 注入出牌 9万 → 9m（摸切声明=False）

  18:17:38 同一形态再出现一次（推荐=8筒 op=1,7 → 打 8p）。

## 根因

`_riichi_tenpai_guard` 把 bad_shape/endgame 升成 `state='ok_guard'` +
`verdict='✅推荐立直'`；但 `_maybe_auto_riichi` 的白名单只认
`('noyaku','ok')` ⇒ 护栏升上来的 ✅ **在自动代打侧 100% 失效**。
第 2 行日志自己就自相矛盾：verdict 已经是 ✅，是 state 不在白名单。
`op=1,7` 说明服务器**给了立直权限(7)**，我们却只用了 op=1 打牌。

这也解释了"离线黑盒仿真 +16.7pt 和了率、实盘完全看不到"——
仿真读 verdict（护栏生效），实盘读 state 白名单（护栏失效）。

## 断言

  T1 bad_shape 经护栏 ⇒ ok_guard + ✅ + guard_from，且**必须排程**
  T2 endgame  经护栏 ⇒ ok_guard + ✅ + guard_from，且**必须排程**
  T3 big_hand 不再被护栏升级（skip 名单），verdict 保持 ⚠️，不排程
  T4 护栏不碰硬约束（zhenting/craft/already/no_perm…）
  T5 原 ✅ 通道（noyaku/ok）不回归
  T6 护栏产出必须带 guard_from（事后可分辨"真推荐"还是"护栏抬的"）
  T7 AST：_maybe_auto_riichi 的白名单字面量必须含 ok_guard

用法: python probe_r5739_guard_wire.py [变异文件路径]
  不带参数 ⇒ 测工程根目录的 日麻记牌器增强版.py
  带参数   ⇒ 测指定变异体（同一份断言必须 FAIL 才算被杀）
"""
import ast
import importlib
import importlib.util
import io
import os
import sys

SRC = '日麻记牌器增强版.py'
PROJ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print(f'  PASS {name}')
    else:
        print(f'  FAIL {name}  {detail}')
        FAILS.append(name)


def load_module(path=None):
    sys.path.insert(0, PROJ)
    if path is None:
        return importlib.import_module(SRC[:-3]), PROJ
    spec = importlib.util.spec_from_file_location('mutant_r5739', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, path


def build_instance(mod):
    gui_class = None
    for name in dir(mod):
        obj = getattr(mod, name)
        if isinstance(obj, type) and hasattr(obj, '_evaluate_riichi'):
            gui_class = obj
            break
    if gui_class is None:
        raise RuntimeError('找不到含 _evaluate_riichi 的类')
    inst = gui_class.__new__(gui_class)

    import tkinter as tk
    inst.root = tk.Tk()
    inst.root.withdraw()

    class MockTM:
        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.round_wind_var = tk.StringVar(value='东')
    inst.player_wind_var = tk.StringVar(value='东')
    inst.is_dealer_var = tk.BooleanVar(value=False)
    inst.riichi_players = set()
    inst.is_sanma = False
    inst._my_zhenting = False
    inst._zhenting_forbidden = []
    inst._server_tingpais = []
    inst.current_dora_indicators = []
    inst._auto_play_enabled = False
    inst._auto_epoch = 11
    inst._auto_play_last = None
    inst._auto_riichi_pending_epoch = None
    inst._auto_injected = {}
    inst._server_operations = {'types': [1, 7]}
    inst._server_operations_ts = 1.0
    inst._last_drawn_tile = ''
    inst._fold_mode_now = False
    try:
        mod.auto_diag = lambda *a, **k: None
    except Exception:
        pass
    inst._update_work_log = lambda *a, **k: None

    after_calls = []

    def _after(ms, fn=None, *a, **k):
        after_calls.append((ms, fn))
        return None
    inst.root.after = _after

    logs = []
    inst._auto_no_schedule_log = lambda msg: logs.append(str(msg))

    inst._riichi_perm_ok = lambda: True
    inst._auto_in_replay = lambda: False
    inst._my_riichi_flag = lambda: False
    inst._schedule_auto_play_verify = lambda *a, **k: None
    # 宣言牌危险度：探针只测白名单，读牌引擎另有覆盖
    inst._evaluate_tile_danger_by_opponent = lambda t: {}

    waits = [mod.MahjongTile('sou', 7)]
    inst._find_winning_tiles = lambda hand, locked_groups=None: list(waits)

    class FakeIC:
        def __init__(self):
            self.calls = []

        def request_input_operation(self, code, moqie=False, reach=False):
            self.calls.append({'code': code, 'moqie': moqie, 'reach': reach})
            return 99999
    inst.majsoul_interceptor = FakeIC()

    inst._after_calls = after_calls
    inst._logs = logs
    return inst


def drain(inst, cap=12):
    n = 0
    while inst._after_calls and n < cap:
        ms, fn = inst._after_calls.pop(0)
        if fn is not None:
            fn()
        n += 1
    return n


def hand_14(mod):
    """18:16 那一局的 14 张（听 7条 单骑，和牌张 3 枚）"""
    T = mod.MahjongTile
    return [T('man', 1), T('man', 5), T('man', 9), T('pin', 4), T('pin', 8),
            T('pin', 9), T('sou', 5), T('sou', 5), T('sou', 6),
            T('honor', 3), T('honor', 7), T('honor', 5), T('honor', 6),
            T('honor', 6)]


def raw_out(state, verdict, wc=3, furi=False):
    return {'state': state, 'verdict': verdict, 'reasons': [],
            'wait_count': wc, 'wait_furiten': furi,
            'best_discard': None}


def drive_auto(inst, mod, res):
    """把裁决喂给自动代打链，返回 (是否排程, 日志, 立直注入数)

    注意：`_auto_riichi_skip_log` 也是经 root.after 调度的 ⇒ 只看
    after_calls 是否非空会把"跳过日志"误判成"已排程"。真正的判据是
    drain 之后有没有 reach=True 的注入。
    """
    inst._auto_play_enabled = True
    inst._auto_epoch = 11
    inst.player_hands['east'] = hand_14(mod)
    res = dict(res)
    if res.get('best_discard') is None:
        res['best_discard'] = mod.MahjongTile('pin', 8)
    inst._maybe_auto_riichi(res)
    had_after = bool(inst._after_calls)
    drain(inst)
    inj = [c for c in inst.majsoul_interceptor.calls if c.get('reach')]
    return had_after, list(inst._logs), len(inj)


def main():
    mut = sys.argv[1] if len(sys.argv) > 1 else None
    mod, where = load_module(mut)
    print('=== 被测对象: %s ===' % where)

    # ---------- T1 bad_shape 经护栏 ⇒ 必须排程 ----------
    print('\n[T1] bad_shape（愚形听牌）经护栏后必须真的自动立直')
    inst = build_instance(mod)
    g = inst._riichi_tenpai_guard(raw_out('bad_shape', '⚠️谨慎立直'))
    ck('T1a state 升为 ok_guard', g.get('state') == 'ok_guard',
       f"state={g.get('state')}")
    ck('T1b verdict 升为 ✅', str(g.get('verdict', '')).startswith('✅'),
       f"verdict={g.get('verdict')}")
    ck('T1c 记下 guard_from=bad_shape', g.get('guard_from') == 'bad_shape',
       f"guard_from={g.get('guard_from')}")
    ck('T1d 理由里带【听牌护栏】',
       any('听牌护栏' in r for r in (g.get('reasons') or [])),
       f"reasons={g.get('reasons')}")
    sched, logs, ninj = drive_auto(inst, mod, g)
    ck('T1e ★必须排程★（本轮 bug 就在这）', ninj == 1,
       f'ninj={ninj} logs={logs}')

    # ---------- T2 endgame 经护栏 ⇒ 必须排程 ----------
    print('\n[T2] endgame（牌山<=18）经护栏后必须真的自动立直')
    inst = build_instance(mod)
    g = inst._riichi_tenpai_guard(raw_out('endgame', '⚠️谨慎立直'))
    ck('T2a state 升为 ok_guard', g.get('state') == 'ok_guard')
    ck('T2b guard_from=endgame', g.get('guard_from') == 'endgame',
       f"guard_from={g.get('guard_from')}")
    sched, logs, ninj = drive_auto(inst, mod, g)
    ck('T2c ★必须排程★', ninj == 1, f'ninj={ninj} logs={logs}')

    # ---------- T3 big_hand 不再被升级 ----------
    print('\n[T3] big_hand（大番路线）不得被护栏升级，也不得代打')
    inst = build_instance(mod)
    g = inst._riichi_tenpai_guard(raw_out('big_hand', '⚠️谨慎立直'))
    ck('T3a state 保持 big_hand', g.get('state') == 'big_hand',
       f"state={g.get('state')}")
    ck('T3b verdict 保持 ⚠️', str(g.get('verdict', '')).startswith('⚠️'),
       f"verdict={g.get('verdict')}")
    sched, logs, ninj = drive_auto(inst, mod, g)
    ck('T3c 不得代打（无 reach 注入）', ninj == 0, f'ninj={ninj} logs={logs}')
    ck('T3d 留痕说明为什么没立',
       any('谨慎' in m or '非 ✅' in m for m in logs), f'logs={logs}')

    # ---------- T4 护栏不碰硬约束 ----------
    print('\n[T4] 硬约束 / 用户口径分支一律不升级')
    inst = build_instance(mod)
    for st, vd in (('zhenting', '⚠️谨慎立直'),
                   ('craft', '⚠️谨慎立直'),
                   ('noyaku_furiten', '⚠️谨慎立直'),
                   ('already', '❌已立直'),
                   ('open_hand', '❌副露手不能立直'),
                   ('not_tenpai', '📌未听牌（打一张后仍不是听牌形）'),
                   ('no_perm', '❌没有立直权限'),
                   ('agari', '🎉可以和了'),
                   ('no_points', '❌点数不足'),
                   ('window_closed', '❌立直窗口已关')):
        g = inst._riichi_tenpai_guard(raw_out(st, vd))
        ck(f'T4 {st} 不升级', g.get('state') == st and g.get('verdict') == vd,
           f"got state={g.get('state')} verdict={g.get('verdict')}")

    # ---------- T5 原 ✅ 通道不回归 ----------
    print('\n[T5] noyaku / ok 原通道仍照常排程')
    for st in ('noyaku', 'ok'):
        inst = build_instance(mod)
        sched, logs, ninj = drive_auto(inst, mod, raw_out(st, '✅推荐立直'))
        ck(f'T5 {st} 仍排程', ninj == 1, f'ninj={ninj} logs={logs}')

    # ---------- T6 护栏产出必须带 guard_from ----------
    print('\n[T6] 护栏产出必须可追溯（guard_from 非空）')
    inst = build_instance(mod)
    for st in ('bad_shape', 'endgame'):
        g = inst._riichi_tenpai_guard(raw_out(st, '⚠️谨慎立直'))
        ck(f'T6 {st} 带 guard_from', g.get('guard_from') == st,
           f"guard_from={g.get('guard_from')}")

    # ---------- T7 AST 白名单含 ok_guard ----------
    print('\n[T7] AST：_maybe_auto_riichi 的白名单必须含 ok_guard')
    src_path = mut if mut else os.path.join(where, SRC)
    tree = ast.parse(io.open(src_path, encoding='utf-8').read())
    ok = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == '_maybe_auto_riichi':
            for sub in ast.walk(node):
                if isinstance(sub, (ast.Tuple, ast.List)):
                    vals = [e.value for e in sub.elts
                            if isinstance(e, ast.Constant)
                            and isinstance(e.value, str)]
                    if 'ok_guard' in vals:
                        ok = True
    ck('T7 白名单字面量含 ok_guard', ok)

    print('\n=== 汇总: %d FAIL ===' % len(FAILS))
    if FAILS:
        print('FAILED:', ', '.join(FAILS))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
