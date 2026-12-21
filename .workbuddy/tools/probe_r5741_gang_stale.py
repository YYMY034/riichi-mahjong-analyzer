# -*- coding: utf-8 -*-
"""r57.41 探针：杠链陈旧帧拦截（epoch=0 补丁）

## 现场（logs/auto_debug_20261028.log，18:32:09 启动后 1.5 分钟）

  [18:33:44.158] [NOSCHED] 未排程自动动作：服务器没给打牌权限(type=1)（当前允许: 4）
  [18:33:44.159] [AUTO] 排程自动杠 type=6（epoch=0 op_ts=0.000）        ← 陈旧帧穿透
  [18:33:44.161] [AUTO] 排程自动杠 type=6（epoch=0 op_ts=1793183624.161）

同一秒排两次，且第一次的 `op_ts=0.000`。`epoch=0` 说明这一局还没开始
（`_auto_epoch` 初值 0，只有 `_auto_bump_epoch` 才 +1）。

r56.90 的拦截条件是「op_ts<=0 **且** 无 types」，而 r56.8 的兜底是
「有 types 就认」⇒ op_ts=0 但 types=[4] 的陈旧帧被放行了。

r57.41 加一道：`epoch<=0` 时即使有 types 也拦。

## 断言

  T1 op_ts=0 + 无 types                    ⇒ 拦（原有行为，防回归）
  T2 op_ts=0 + 有 types + epoch=0          ⇒ 拦（r57.41 新增，复现 18:33:44）
  T3 op_ts=0 + 有 types + epoch=5          ⇒ **放行**（r56.8 兜底必须保留）
  T4 op_ts 正常 + epoch>0                  ⇒ 放行（正常对局不能被误伤）
  T5 全弃中                                 ⇒ 拦（r57.18，防回归）
  T6 回放期                                 ⇒ 拦（r54.13，防回归）

用法: python probe_r5741_gang_stale.py [变异文件路径]
"""
import importlib
import importlib.util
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
        return importlib.import_module(SRC[:-3])
    spec = importlib.util.spec_from_file_location('mutant_r5741', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build(mod, *, op_ts, types, epoch, fold=False, replay=False):
    gui_class = None
    for name in dir(mod):
        obj = getattr(mod, name)
        if isinstance(obj, type) and hasattr(obj, '_maybe_auto_gang_my_turn'):
            gui_class = obj
            break
    if gui_class is None:
        raise RuntimeError('找不到 GUI 类')
    inst = gui_class.__new__(gui_class)

    import tkinter as tk
    inst.root = tk.Tk()
    inst.root.withdraw()

    class MockTM:
        def get_my_position(self):
            return 'south'

        def get_relative_positions(self):
            return {'self': 'south', 'next': 'west',
                    'opposite': 'north', 'prev': 'east'}

    inst.turn_manager = MockTM()
    inst.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    inst.round_wind_var = tk.StringVar(value='东')
    inst.player_wind_var = tk.StringVar(value='南')
    inst.riichi_players = set()
    inst.is_sanma = False
    inst.player_count = 4
    inst._opp_tsumogiri = {}
    inst._riichi_turn = {}

    inst._auto_play_enabled = True
    inst._fold_mode_now = fold
    inst._server_operations_ts = op_ts
    inst._server_operations = {'types': list(types)} if types else None
    inst._auto_epoch = epoch
    inst._auto_play_last = None
    inst._auto_injected = {}
    inst._auto_injected_optype = {}
    inst._auto_riichi_pending_epoch = None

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
    inst._after_calls = after_calls

    logs = []
    inst._auto_diag_throttle = lambda key, msg, seconds=10.0, tag='AUTO': \
        logs.append(str(msg))
    inst._auto_no_schedule_log = lambda msg: logs.append(str(msg))
    inst._logs = logs

    inst._auto_in_replay = lambda: replay
    inst._auto_injected_this_turn = lambda k: False
    inst._op_signature = lambda ops: 'sig'
    return inst


def main():
    mut = sys.argv[1] if len(sys.argv) > 1 else None
    mod = load_module(mut)
    print('=== 被测对象: %s ===' % (mut or PROJ))

    def run(tag, **kw):
        inst = build(mod, **kw)
        inst._maybe_auto_gang_my_turn(6)
        return bool(inst._after_calls), inst._logs

    # ---------- T1 ----------
    print('\n[T1] op_ts=0 + 无 types ⇒ 拦（原有行为）')
    sched, logs = run('t1', op_ts=0.0, types=None, epoch=0)
    ck('T1a 不排程', not sched, f'logs={logs}')
    ck('T1b 留痕', any('陈旧' in m or '回放' in m for m in logs), f'logs={logs}')

    # ---------- T2 ----------
    print('\n[T2] op_ts=0 + 有 types + epoch=0 ⇒ 拦（r57.41 新增）')
    sched, logs = run('t2', op_ts=0.0, types=[4], epoch=0)
    ck('T2a 不排程（复现 18:33:44 陈旧帧）', not sched, f'logs={logs}')
    ck('T2b 留痕点名"局面未初始化"',
       any('epoch=0' in m or '未初始化' in m for m in logs), f'logs={logs}')

    # ---------- T3 ----------
    print('\n[T3] op_ts=0 + 有 types + epoch=5 ⇒ 放行（r56.8 兜底必须保留）')
    sched, logs = run('t3', op_ts=0.0, types=[4], epoch=5)
    ck('T3a 排程', sched, f'logs={logs}')

    # ---------- T4 ----------
    print('\n[T4] op_ts 正常 + epoch>0 ⇒ 放行（正常对局）')
    sched, logs = run('t4', op_ts=1793183624.161, types=[4], epoch=65)
    ck('T4a 排程', sched, f'logs={logs}')

    # ---------- T5 ----------
    print('\n[T5] 全弃中 ⇒ 拦（r57.18）')
    sched, logs = run('t5', op_ts=1793183624.161, types=[4], epoch=65, fold=True)
    ck('T5a 不排程', not sched, f'logs={logs}')
    ck('T5b 留痕', any('全弃' in m for m in logs), f'logs={logs}')

    # ---------- T6 ----------
    print('\n[T6] 回放期 ⇒ 拦（r54.13）')
    sched, logs = run('t6', op_ts=1793183624.161, types=[4], epoch=65,
                      replay=True)
    ck('T6a 不排程', not sched, f'logs={logs}')
    ck('T6b 留痕', any('回放' in m for m in logs), f'logs={logs}')

    print('\n=== 汇总: %d FAIL ===' % len(FAILS))
    if FAILS:
        print('FAILED:', ', '.join(FAILS))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
