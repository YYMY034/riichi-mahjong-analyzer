# -*- coding: utf-8 -*-
"""【r56.90】风位唯一权威源 + 回放闸门冷启动修复 探针

实盘依据（2026-10-24 上午）：
 A. 风位两套源分裂：10:17:41 换局 my_seat 3→0（自风应变东），
    10:22:33 推荐链仍打"单张北(自风)"（turn_manager 陈旧），
    副露裁决链读 player_wind_var=东 ⇒ 同手两链风位相反。
 B. 回放闸门冷启动失效：`_auto_replay_epoch` 初值 -1 ≠ `_auto_epoch`
    初值 0 ⇒ 冷启动第一段回放期 `_auto_in_replay()` 恒 False；
    00:25 seq=65089 加杠×15 / seq=65121 出牌×18 同秒重复注入
    （op_ts=0.000 是陈旧帧铁证）。

断言（每条都可被变异体杀死）：
 A1 var=东 + turn_manager=北（实盘分裂态）⇒ _sync_seat_winds 后两边都=东
 A2 分裂修正后 routes 与推荐链读到同一自风（北不再是役牌）
 A3 座位不变时不动日志级数据（幂等：再调一次无变化）
 A4 三人家偏移：(my_seat-dealer)%4 四人场口径正确（南场轮转）
 B1 冷启动（_auto_epoch=0, _auto_replay_epoch=0）⇒ _auto_in_replay()=True
 B2 op_ts=0 ⇒ _maybe_auto_play / _maybe_auto_meld / _maybe_auto_gang_my_turn
    全部不排程（留痕）
 B3 op_ts>0 ⇒ 三条链正常放行（不误伤真实窗口）
 B4 荣和链不因 op_ts=0 被拦（能胡不胡只会亏，差异化设计）
 B5 源码结构：三条链都含 stale_op 判据；_auto_replay_epoch 初值=0
"""
import io, os, sys, importlib.util, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 【变异纪律】argv[1] 可指定主模块路径（变异体与源码同目录运行）
SRC = (sys.argv[1] if len(sys.argv) > 1
       else os.path.join(ROOT, '日麻记牌器增强版.py'))
sys.path.insert(0, ROOT)
from mahjong_analyzer_complete import MahjongTile as Tile  # noqa

CUR = importlib.util.module_from_spec(importlib.util.spec_from_file_location(
    'zsmj_cur_r5690', SRC))
CUR.__file__ = SRC
CUR.auto_diag = lambda *a, **k: None
src_text = io.open(SRC, encoding='utf-8').read()
exec(compile(src_text, SRC, 'exec'), CUR.__dict__)

PASS = [0]
FAIL = [0]


def ck(name, cond, extra=''):
    if cond:
        PASS[0] += 1
        print('  PASS %s' % name)
    else:
        FAIL[0] += 1
        print('  FAIL %s  %s' % (name, extra))


def parse(s):
    out, i = [], 0
    sm = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
    while i < len(s):
        j = i
        while j < len(s) and s[j].isdigit():
            j += 1
        for ch in s[i:j]:
            out.append(Tile(sm[s[j]], int(ch)))
        i = j + 1
    return out


class _TM:
    """最小 turn_manager：带 wind_names 与 set_player_wind 语义"""
    wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}

    def __init__(self):
        self.player_wind = '北'      # 实盘陈旧态
        self._my_pos = 'north'

    def get_my_position(self):
        return {'东': 'east', '南': 'south', '西': 'west', '北': 'north'}[
            self.player_wind]

    def set_player_wind(self, w):
        self.player_wind = w

    def set_dealer_status(self, d):
        pass


class _Var:
    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v

    def set(self, v):
        self._v = v


def mkinst():
    g = CUR.CompleteMahjongRecordEnhancedGUI.__new__(
        CUR.CompleteMahjongRecordEnhancedGUI)
    g.is_sanma = False
    g.turn_manager = _TM()
    g.round_wind_var = _Var('东')
    g.player_wind_var = _Var('东')      # 实盘：var 已新
    g.public_discards = {0: [], 1: [], 2: [], 3: []}
    g.player_melds = {0: [], 1: [], 2: [], 3: []}
    g.tiles_left = 44
    g.game_scores = [25000, 25000, 25000, 25000]
    g.game_chang = 0
    g.game_ju = 0
    g.majsoul_game_state = None
    g._auto_play_enabled = True
    g._auto_epoch = 0
    g._auto_replay_epoch = 0
    g._server_operations_ts = 0.0
    g._server_operations = None
    g._auto_play_last = None
    g._logged = []
    g._update_work_log = lambda m: g._logged.append(m)
    g._auto_diag_throttle = lambda key, msg, seconds=5.0, tag='': \
        g._logged.append('[%s] %s' % (tag, msg))
    return g


print('===== A. 风位唯一权威源 =====')
# A1 实盘分裂态：var=东（新）+ turn_manager=北（旧）
g = mkinst()
assert g.player_wind_var.get() == '东' and g.turn_manager.player_wind == '北'
sw = g._sync_seat_winds(my_seat=0, dealer=0, source='测试')
ck('A1 对齐后自风=东', sw == '东', 'got %r' % sw)
ck('A1 turn_manager 被同步为东', g.turn_manager.player_wind == '东',
   'got %r' % g.turn_manager.player_wind)
ck('A1 var 仍为东（幂等不破坏）', g.player_wind_var.get() == '东')
ck('A1 打了一条对齐日志', any('风位对齐' in m for m in g._logged),
   str(g._logged[:3]))

# A2 对齐后推荐链与 routes 读同一自风
g2 = mkinst()
g2._sync_seat_winds(my_seat=0, dealer=0, source='测试')
pw_rec = g2.turn_manager.wind_names.get(g2.turn_manager.get_my_position(), '')
pw_var = g2.player_wind_var.get()
ck('A2 推荐链自风 == var 自风', pw_rec == pw_var == '东',
   'rec=%r var=%r' % (pw_rec, pw_var))
# 北不再是役牌 ⇒ 碰北应判无役
sim_hand = parse('69m12555p267s14z')
sim_melds = [{'tiles': [Tile('honor', 4)] * 3, 'type': 'pon', 'is_ankan': False}]
r = g2._open_hand_yaku_routes(sim_hand, sim_melds, known_used=None)
ck('A2 北非役 ⇒ 碰北 routes 无役牌', r.get('dead') is True,
   'routes=%s' % r.get('routes'))

# A3 幂等：第二次调用无新日志、无变化
n_before = len(g._logged)
g._sync_seat_winds(my_seat=0, dealer=0, source='测试')
ck('A3 幂等（无重复日志）', len(g._logged) == n_before)

# A4 轮转口径：场风南 + my_seat=dealer ⇒ 自风南；my_seat=dealer+1 ⇒ 西
g3 = mkinst()
g3.round_wind_var = _Var('南')
sw2 = g3._sync_seat_winds(my_seat=2, dealer=2, source='测试')
ck('A4 南场坐庄位 ⇒ 自风南', sw2 == '南', 'got %r' % sw2)
sw3 = g3._sync_seat_winds(my_seat=3, dealer=2, source='测试')
ck('A4 南场 dealer+1 位 ⇒ 自风西', sw3 == '西', 'got %r' % sw3)

print('\n===== B. 回放闸门冷启动 =====')
# B1 冷启动态
g4 = mkinst()
ck('B1 冷启动即回放期', g4._auto_in_replay() is True,
   'epoch=%r replay=%r' % (g4._auto_epoch, g4._auto_replay_epoch))
ck('B1 源码初值=0', 'self._auto_replay_epoch = 0' in src_text
   and 'self._auto_replay_epoch = -1' not in src_text)
# B1b 裸实例（未跑 __init__）的 getattr 默认口径：两个 getattr 默认必须
# 相等 ⇒ 冷启动第一帧就已被识别为回放期（旧默认 -1 vs 0 是漏洞本体）
g_bare = CUR.CompleteMahjongRecordEnhancedGUI.__new__(
    CUR.CompleteMahjongRecordEnhancedGUI)
ck('B1b 裸实例默认口径即回放期', g_bare._auto_in_replay() is True)

# B2 op_ts=0 且**无权限内容** ⇒ 三条链不排程（00:25 实锤形态）。
# 区分度关键：实例必须**不在**回放期（_auto_replay_epoch != _auto_epoch），
# 否则先被回放期闸门拦下 ⇒ 测不到 stale_op 判据本身（变异体会假幸存）。
for fn, arg, tag in (('_maybe_auto_play', ('6m',), 'play'),
                     ('_maybe_auto_meld', (5, True, 'x'), 'meld'),
                     ('_maybe_auto_gang_my_turn', (6,), 'gang')):
    g5 = mkinst()
    g5._auto_replay_epoch = 5        # 非回放期
    g5._server_operations_ts = 0.0
    g5._server_operations = None     # 从没吸收过权限（实锤形态）
    g5._auto_injected_this_turn = lambda k: False
    getattr(g5, fn)(*arg)
    hit = any(('无时间戳且无权限内容' in m) for m in g5._logged)
    ck('B2 op_ts=0 且无权限内容 ⇒ %s 拦下并留痕（非回放期）' % tag, hit,
       str(g5._logged[:3]))

# B2b r56.8 兼容：op_ts=0 但 operations 里有 types（权限内容在）⇒ 放行
# （probe_r5413 D1b 既定口径"权限还在就继续"不能被本修复推翻）
for fn, arg, tag in (('_maybe_auto_play', ('6m',), 'play'),
                     ('_maybe_auto_gang_my_turn', (6,), 'gang')):
    g5b = mkinst()
    g5b._auto_replay_epoch = 5
    g5b._server_operations_ts = 0.0
    g5b._server_operations = {'types': [4]}
    g5b._auto_injected_this_turn = lambda k: False
    getattr(g5b, fn)(*arg)
    hit = any('无时间戳且无权限内容' in m for m in g5b._logged)
    ck('B2b op_ts=0 但有 types ⇒ %s 不拦（r56.8 兼容）' % tag, not hit,
       str(g5b._logged[:3]))

# B3 op_ts>0 ⇒ 不被 stale_op 拦（真实窗口放行）
for fn, arg, tag in (('_maybe_auto_play', ('6m',), 'play'),
                     ('_maybe_auto_meld', (5, True, 'x'), 'meld'),
                     ('_maybe_auto_gang_my_turn', (6,), 'gang')):
    g6 = mkinst()
    g6._server_operations_ts = time.time()
    g6._auto_in_replay = lambda: False       # 非回放期
    g6._auto_injected_this_turn = lambda k: False
    g6._server_operations = {'types': [2, 3, 5, 1]}
    getattr(g6, fn)(*arg)
    hit = any('stale_op' in m for m in g6._logged)
    ck('B3 op_ts>0 ⇒ %s 不被陈旧判据误拦' % tag, not hit,
       str(g6._logged[:3]))

# B4 荣和链无 op_ts 判据（差异化：能胡不胡只会亏）
import inspect as _insp
_hu_src = _insp.getsource(CUR.CompleteMahjongRecordEnhancedGUI._maybe_auto_hu)
ck('B4 荣和链函数体无 stale_op', 'stale_op' not in _hu_src)
_play_src = _insp.getsource(
    CUR.CompleteMahjongRecordEnhancedGUI._maybe_auto_play)
ck('B5 出牌链函数体含 stale_op', 'stale_op' in _play_src)
_meld_src = _insp.getsource(
    CUR.CompleteMahjongRecordEnhancedGUI._maybe_auto_meld)
ck('B5 副露链函数体含 stale_op', 'stale_op' in _meld_src)
_gang_src = _insp.getsource(
    CUR.CompleteMahjongRecordEnhancedGUI._maybe_auto_gang_my_turn)
ck('B5 杠链函数体含 stale_op', 'stale_op' in _gang_src)

# B6 源码结构：_sync_seat_winds 是 ClassDef 直接子节点（非嵌套死代码）
import ast
tree = ast.parse(src_text)
cls = [n for n in tree.body if isinstance(n, ast.ClassDef)
       and n.name == 'CompleteMahjongRecordEnhancedGUI'][0]
meth = {m.name for m in cls.body if isinstance(m, ast.FunctionDef)}
ck('B6 _sync_seat_winds 是类直接子节点', '_sync_seat_winds' in meth)
# 且在 _absorb_wire_intel 内被调用
abs_src = _insp.getsource(
    CUR.CompleteMahjongRecordEnhancedGUI._absorb_wire_intel)
ck('B6 _absorb_wire_intel 调用了 _sync_seat_winds',
   '_sync_seat_winds' in abs_src)

print('\n===== 结果：%d PASS / %d FAIL =====' % (PASS[0], FAIL[0]))
sys.exit(1 if FAIL[0] else 0)
