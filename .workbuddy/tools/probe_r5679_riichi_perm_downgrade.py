"""【r56.79 #84 探针】立直权限快照防降级保护

验证：
1. 同一巡内收到 op=[1,7] 后，若中间消息送来降级的 op=[1]，防降级机制保持立直权限有效（7 不丢失）。
2. 局面代数推进（_auto_bump_epoch）后，旧巡的立直权限锁正常重置，不发生跨巡权限泄露。
3. 原本就没有 7 的局面（如海底牌山摸空），正常判定为无权限（False），不误伤防守。
4. 静态断言：防降级关键属性与逻辑在位。
"""

import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, '日麻记牌器增强版.py')

_SRC_DIR = os.path.dirname(os.path.abspath(SRC))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

spec = importlib.util.spec_from_file_location('mj_probe_r5679_ri', SRC)
CUR = importlib.util.module_from_spec(spec)
sys.modules['mj_probe_r5679_ri'] = CUR
spec.loader.exec_module(CUR)

CUR.auto_diag = lambda msg, tag='AUTO': None
if hasattr(CUR.CompleteMahjongRecordEnhancedGUI, '_update_work_log'):
    CUR.CompleteMahjongRecordEnhancedGUI._update_work_log = lambda *a, **k: None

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


def mk_app():
    g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(CUR.CompleteMahjongRecordEnhancedGUI)
    g._auto_epoch = 0
    g._server_operations = None
    g._turn_riichi_allowed = False
    g._turn_riichi_epoch = -1
    g._get_my_abs_seat_num = lambda: 0
    return g


print('=' * 66)
print(' A. 同巡防降级：中间消息冲不掉摸牌给的立直权限')
print('=' * 66)

app = mk_app()

# 1. 模拟摸牌下发立直权限 [1, 7]
deal_msg = {
    'operation': {
        'operations': [{'type': 1}, {'type': 7}],
        'types': [1, 7],
    },
    'tile': '2m',
}
app._absorb_wire_intel(deal_msg, {})

ck('A1 摸牌下发 [1,7] 后 _riichi_perm_ok 为 True', app._riichi_perm_ok() is True)
ck('A2 置位了 _turn_riichi_allowed 锁', app._turn_riichi_allowed is True)
ck('A3 记录了当前的 epoch', app._turn_riichi_epoch == 0)

# 2. 模拟 1 秒内收到降级的中间消息（仅含 [1]）
intermediate_msg = {
    'operation': {
        'operations': [{'type': 1}],
        'types': [1],
    },
    'tile': '2m',
}
app._absorb_wire_intel(intermediate_msg, {})

ck('A4 降级消息送来后 _riichi_perm_ok 依然为 True（防降级生效）',
   app._riichi_perm_ok() is True)
ck('A5 _server_operations 中的 types 补回了 7',
   7 in (app._server_operations.get('types') or []))

# 3. 模拟底层快照字典被外部直接降级为 [1]
app._server_operations['types'] = [1]
ck('A6 即使快照底层被直接改成 [1]，_riichi_perm_ok 依靠本巡锁依然保住权限',
   app._riichi_perm_ok() is True)


print('=' * 66)
print(' B. 跨巡重置：出牌推进后不发生陈旧立直权限泄露')
print('=' * 66)

# 推进到下一巡
app._auto_bump_epoch()

ck('B1 epoch 推进后 _turn_riichi_allowed 被重置',
   getattr(app, '_turn_riichi_allowed', None) is False)

# 下一巡服务器只给打牌权限 [1]
next_turn_msg = {
    'operation': {
        'operations': [{'type': 1}],
        'types': [1],
    },
    'tile': '3m',
}
app._absorb_wire_intel(next_turn_msg, {})

ck('B2 新一巡没有立直权限时 _riichi_perm_ok 恢复为 False',
   app._riichi_perm_ok() is False)


print('=' * 66)
print(' C. 海底摸空原本无 7 场景不误判')
print('=' * 66)

app3 = mk_app()
empty_mountain_msg = {
    'operation': {
        'operations': [{'type': 1}],
        'types': [1],
    },
    'tile': '9m',
}
app3._absorb_wire_intel(empty_mountain_msg, {})

ck('C1 本巡从未给过 7 时 _riichi_perm_ok 正常为 False',
   app3._riichi_perm_ok() is False)


print('=' * 66)
print(' D. 源码静态结构断言')
print('=' * 66)

with open(SRC, encoding='utf-8') as f:
    src_text = f.read()

ck('D1 _absorb_wire_intel 包含立直防降级逻辑',
   '7 in _op_types' in src_text and 'self._turn_riichi_allowed = True' in src_text)
ck('D2 _riichi_perm_ok 包含防降级检查',
   'getattr(self, \'_turn_riichi_allowed\', False)' in src_text)
ck('D3 _auto_bump_epoch 包含权限锁重置',
   'self._turn_riichi_allowed = False' in src_text)


print('=' * 66)
print(f' 汇总: {N_PASS} 通过, {len(FAILS)} 失败')
print('=' * 66)
if FAILS:
    print('FAIL LIST:', FAILS)
    sys.exit(1)
print('ALL PASS')
sys.exit(0)
