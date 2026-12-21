# -*- coding: utf-8 -*-
"""r56.88 探针：立直链误拦修复验证（2026-10-23 实盘三手牌）

实盘证据（logs/auto_debug_20261023.log + mahjong_session_20261023_225530_on_close.json）：
  ① 22:17:18「听9筒/7条」那一手：服务器 22:17:16 置振听标志，但该手
     22:15:52 才开牌、本地河里并没有 9筒/7条 ⇒ 标志陈旧，却被
     `_fire_auto_riichi` 的振听保险拦下，白等 30 秒（22:17:48 才立）。
  ② 22:17:31 同一手：14 秒后的新巡补排被 15 秒冷却静默吞掉 ——
     防重 key 是裸 ('riichi',) 不带 epoch（出牌路径 L18507 早带上了，
     立直路径漏改），又白等 17 秒。
  ③ 22:47:03/16/29「听5万/6万」那一手：连续三个听牌回合都不立，
     用户 22:47:32 手点立直；auto_debug 里连一条"为什么不立"都没有
     （跳过日志被 stale-epoch 静默 return 吃掉）。

断言（配变异测试，没变异过的断言等于没写）：
  T1 _maybe_auto_riichi：旧式 ('riichi',) key 不再压制跨巡补排（②修复）
  T2 _maybe_auto_riichi：同 epoch 仍防重且留痕（防呆，别修成永不防重）
  T3 _fire_auto_riichi：陈旧振听标志不拦、照常注入 reach=True（①修复）
  T4 _fire_auto_riichi：真振听（待牌在河里）仍拦 + 解除占用（防呆）
  T5 静默闸门留痕：开关关 / bd None / skip_log 过期分析 都写日志（③修复）
  T6 _zhenting_flag_stale 单测：四种输入
  T7 AST：新局处理里必须清 _my_zhenting（①治本）

用法: python probe_r5688_riichi_gates.py [变异文件路径]
  不带参数 ⇒ 测工程根目录的 日麻记牌器增强版.py
  带参数   ⇒ 测指定变异体（同一份断言必须 FAIL 才算被杀）
"""
import ast
import importlib
import importlib.util
import io
import os
import sys
import time

SRC = '日麻记牌器增强版.py'
# 探针在 <项目>/.workbuddy/tools/ 下 ⇒ 上溯三级才是项目根
PROJ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILS = []


def ck(name, cond, detail=''):
    if cond:
        print(f'  PASS {name}')
    else:
        print(f'  FAIL {name}  {detail}')
        FAILS.append(name)


def load_module(path=None):
    if path is None:
        sys.path.insert(0, PROJ)
        return importlib.import_module(SRC[:-3]), PROJ
    sys.path.insert(0, PROJ)
    spec = importlib.util.spec_from_file_location('mutant_r5688', path)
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
    inst._auto_epoch = 130
    inst._auto_play_last = None
    inst._auto_riichi_pending_epoch = None
    inst._auto_injected = {}
    inst._server_operations = {'types': [1, 7]}
    inst._last_drawn_tile = ''
    # 隔离副作用（模块级 auto_diag 是裸名调用）
    try:
        mod.auto_diag = lambda *a, **k: None
    except Exception:
        pass
    inst._update_work_log = lambda *a, **k: None

    # root.after 记录器：只攒不跑，由探针手动驱动整条链
    after_calls = []

    def _after(ms, fn=None, *a, **k):
        after_calls.append((ms, fn))
        return None
    inst.root.after = _after

    # 诊断日志记录器
    logs = []
    inst._auto_no_schedule_log = lambda msg: logs.append(str(msg))

    # 终检类依赖打桩
    inst._riichi_perm_ok = lambda: True
    inst._auto_in_replay = lambda: False
    inst._my_riichi_flag = lambda: False
    inst._schedule_auto_play_verify = lambda *a, **k: None

    # 待牌确定性打桩（引擎本身由其它探针覆盖，这里只测闸门逻辑）
    waits = [mod.MahjongTile('pin', 9), mod.MahjongTile('sou', 7)]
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
    inst._waits = waits
    return inst


def drain(inst, cap=12):
    """把 root.after 攒下的回调按顺序驱动完（模拟主循环）"""
    n = 0
    while inst._after_calls and n < cap:
        ms, fn = inst._after_calls.pop(0)
        if fn is not None:
            fn()
        n += 1
    return n


def hand_14(mod):
    """22:16:57 真实手牌 111567m 599p 45677s（切5筒 ⇒ 听9筒/7条）"""
    T = mod.MahjongTile
    return [T('man', 1), T('man', 1), T('man', 1), T('man', 5), T('man', 6),
            T('man', 7), T('pin', 5), T('pin', 9), T('pin', 9),
            T('sou', 4), T('sou', 5), T('sou', 6), T('sou', 7), T('sou', 7)]


def main():
    mut = sys.argv[1] if len(sys.argv) > 1 else None
    mod, where = load_module(mut)
    print('=== 被测对象: %s ===' % where)

    # ---------- T1 跨巡补排不再被冷却吞（②修复） ----------
    print('\n[T1] 旧式 (\'riichi\',) key 不得压制跨巡补排')
    inst = build_instance(mod)
    inst._auto_play_enabled = True
    inst._auto_play_last = (('riichi',), time.time() - 14)   # 22:17:18 被拦那次留下的
    inst.player_hands['east'] = hand_14(mod)
    inst._maybe_auto_riichi({'verdict': '✅推荐立直', 'state': 'noyaku',
                             'best_discard': mod.MahjongTile('pin', 5)})
    ck('T1a 排程已发生（after 被调用）', len(inst._after_calls) >= 1,
       f'after_calls={inst._after_calls}')
    drain(inst)
    inj = [c for c in inst.majsoul_interceptor.calls if c.get('reach')]
    ck('T1b 立直帧已注入（reach=True）', len(inj) == 1,
       f'calls={inst.majsoul_interceptor.calls}')

    # ---------- T2 同 epoch 仍防重且留痕（防呆） ----------
    print('\n[T2] 同巡（同 epoch）仍防重，并写明原因')
    inst = build_instance(mod)
    inst._auto_play_enabled = True
    inst._auto_epoch = 130
    inst._auto_play_last = ((130, 'riichi'), time.time() - 2)
    inst.player_hands['east'] = hand_14(mod)
    inst._maybe_auto_riichi({'verdict': '✅推荐立直', 'state': 'noyaku',
                             'best_discard': mod.MahjongTile('pin', 5)})
    ck('T2a 未重复排程', len(inst._after_calls) == 0,
       f'after_calls={inst._after_calls}')
    ck('T2b 留痕（同巡防重）',
       any('同巡防重' in m for m in inst._logs), f'logs={inst._logs}')

    # ---------- T3 陈旧振听标志不拦（①修复） ----------
    print('\n[T3] 振听标志与本地河矛盾 ⇒ 照常立直')
    inst = build_instance(mod)
    inst._auto_play_enabled = True
    inst._my_zhenting = True                       # 服务器 22:17:16 置的陈旧标志
    inst._auto_riichi_pending_epoch = 130
    inst.player_hands['east'] = hand_14(mod)
    inst.public_discards['east'] = []              # 新局河里没有 9筒/7条
    inst._fire_auto_riichi('pin|5', 130)
    inj = [c for c in inst.majsoul_interceptor.calls if c.get('reach')]
    ck('T3a 立直帧已注入', len(inj) == 1,
       f'calls={inst.majsoul_interceptor.calls}')
    ck('T3b 日志说明"标志陈旧"',
       any('矛盾' in m for m in inst._logs), f'logs={inst._logs}')

    # ---------- T4 真振听仍拦（防呆） ----------
    print('\n[T4] 待牌真在河里 ⇒ 仍然拦 + 解除占用')
    inst = build_instance(mod)
    inst._auto_play_enabled = True
    inst._my_zhenting = True
    inst._auto_riichi_pending_epoch = 130
    inst.player_hands['east'] = hand_14(mod)
    inst.public_discards['east'] = [mod.MahjongTile('pin', 9)]   # 9筒真在河里
    inst._fire_auto_riichi('pin|5', 130)
    ck('T4a 未注入立直帧', len(inst.majsoul_interceptor.calls) == 0,
       f'calls={inst.majsoul_interceptor.calls}')
    ck('T4b 占用已解除', inst._auto_riichi_pending_epoch is None,
       f'pending={inst._auto_riichi_pending_epoch}')
    ck('T4c 日志写明"振听中不立"',
       any('振听中不立' in m for m in inst._logs), f'logs={inst._logs}')

    # ---------- T5 静默闸门留痕（③修复） ----------
    print('\n[T5] 原来静默的闸门现在都写日志')
    inst = build_instance(mod)
    inst._auto_play_enabled = False                # 开关关（重启后默认关）
    inst._maybe_auto_riichi({'verdict': '✅推荐立直', 'state': 'noyaku',
                             'best_discard': mod.MahjongTile('pin', 5)})
    ck('T5a 开关关时留痕',
       any('开关=关' in m for m in inst._logs), f'logs={inst._logs}')

    inst = build_instance(mod)
    inst._auto_play_enabled = True
    inst._maybe_auto_riichi({'verdict': '✅推荐立直', 'state': 'noyaku',
                             'best_discard': None})
    ck('T5b 无宣言牌时留痕',
       any('宣言牌' in m for m in inst._logs), f'logs={inst._logs}')

    inst = build_instance(mod)
    inst._auto_play_enabled = True
    inst._auto_epoch = 200                        # 分析是 epoch=130 的旧货
    inst._auto_riichi_skip_log('⚠️谨慎立直', 'zhenting', 130)
    ck('T5c 过期分析的裁决也留痕',
       any('已过期' in m for m in inst._logs), f'logs={inst._logs}')

    # ---------- T6 _zhenting_flag_stale 单测 ----------
    print('\n[T6] _zhenting_flag_stale 四种输入')
    inst = build_instance(mod)
    inst.player_hands['east'] = hand_14(mod)
    inst.public_discards['east'] = []
    ck('T6a 待牌不在河里 ⇒ True（陈旧）',
       inst._zhenting_flag_stale('pin|5') is True)
    inst.public_discards['east'] = [mod.MahjongTile('sou', 7)]
    ck('T6b 待牌在河里 ⇒ False（真振听）',
       inst._zhenting_flag_stale('pin|5') is False)
    inst.public_discards['east'] = []
    ck('T6c 宣言牌不在手牌 ⇒ False（保守）',
       inst._zhenting_flag_stale('honor|1') is False)
    inst._find_winning_tiles = lambda hand, locked_groups=None: []
    ck('T6d 算不出待牌 ⇒ False（保守）',
       inst._zhenting_flag_stale('pin|5') is False)

    # ---------- T7 AST：新局清振听标志 ----------
    print('\n[T7] 新局处理必须清 _my_zhenting（结构性）')
    src_path = mut if mut else os.path.join(where, SRC)
    tree = ast.parse(io.open(src_path, encoding='utf-8').read())
    found = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            src = ast.unparse(node)
            if '新局开始，已清空舍牌记录' in src:
                # 同一函数体内必须有 self._my_zhenting = False
                for sub in ast.walk(node):
                    if (isinstance(sub, ast.Assign)
                            and any(isinstance(t, ast.Attribute)
                                    and t.attr == '_my_zhenting' for t in sub.targets)
                            and isinstance(sub.value, ast.Constant)
                            and sub.value.value is False):
                        found = True
    ck('T7 新局函数内含 _my_zhenting = False', found)

    print('\n=== 汇总: %d FAIL ===' % len(FAILS))
    if FAILS:
        print('FAILED:', ', '.join(FAILS))
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
