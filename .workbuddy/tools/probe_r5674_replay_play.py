# -*- coding: utf-8 -*-
"""r56.74 行为探针：syncGame 回放钉不再误拦"重建后那一手"的自动出牌。

用户报障 2026-10-22 10:15：
  "最新这个北又没自动出"
日志实锤：
  [10:15:33.613] [雀魂状态] 已回放本局 35 个动作，状态推进到当前（手牌14张）
  [10:15:34.238] [PLAY] 排程检查：推荐=北 op=1 epoch=269 手牌=14张
  [10:15:34.238] [NOSCHED] 未排程自动动作：syncGame 回放重建期，禁止自动动作
  [10:15:44.000] 手牌 13 张（用户手点）
根因：`_auto_in_replay()` 把**整个 epoch** 全拦掉，可 sync 往往正是
"轮到我出牌"的通知 —— 重建后 0.6 秒的推荐被一枚陈旧钉拦掉，用户只能手点。
当天共 6 次被拦（00:36 / 00:53 / 02:21 / 09:21 / 09:28 / 10:15）。

本轮修的：
  · `_hand_applied_ts`        当前手牌的建立时刻（`_apply_majsoul_hand_to_ui` 打戳）
  · `_replay_play_fresh()`    回放后真实状态的放行判据（不复用 `_replay_window_fresh`：
                              那条要求 `_server_operations_ts > pin`，而出牌权限是在
                              同一条 sync 消息里、**pin 之前**吸收的，永远过不了）
  · `_maybe_auto_play` / `_fire_auto_play` 两处闸门都改成 fresh 才放行，
      并把放行标记 `post_replay` 从排程侧带给 fire 侧（沿用 r56.23 副露的模式）

r54.13 想防的"重复注入同一张出牌"不靠这枚钉：3n+2 张数不变式
（打过暗手就是 3n+1，排程与 fire 两处都拦）+ `_auto_injected_this_turn`
+ epoch 作废。探针 E 段专门验这三条还在。

隔离铁律：导入源码后**立刻**把**模块级** auto_diag 换成捕获器
（实例属性 g.auto_diag 拦不住 —— 源码里是裸名调用，查模块全局）。
"""
import importlib.util
import os
import sys
import time

SRC = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py'
P = F = 0
DIAG = []          # 模块级 auto_diag 捕获池


def ck(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  PASS', name)
    else:
        F += 1
        print('  FAIL', name, ('| ' + str(extra)[:170]) if extra else '')


def _load(path):
    d = os.path.dirname(os.path.abspath(path))
    if d not in sys.path:
        sys.path.insert(0, d)
    spec = importlib.util.spec_from_file_location('probe_r5674_%d' % time.time_ns(),
                                                  path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class FakeTM:
    def __init__(self, pos=0):
        self.pos = pos

    def get_my_position(self):
        return self.pos


class FakeRoot:
    """同步 after —— 探针要能立刻跑到回调。"""

    def __init__(self):
        self.jobs = []

    def after(self, ms, fn):
        self.jobs.append((ms, fn))
        return len(self.jobs)

    def run_all(self):
        jobs, self.jobs = self.jobs, []
        for _ms, fn in jobs:
            fn()


class FakeIC:
    """只记出牌注入；副露方法留着占位。"""

    def __init__(self, seq=9001):
        self.seq = seq
        self.plays = []

    def request_input_operation(self, code, moqie=False):
        self.plays.append((code, moqie))
        self.seq += 1
        return self.seq

    def request_input_chi_peng_gang(self, op_type, index=0):
        self.seq += 1
        return self.seq


def _mk(gui, hand=14, pos=0, epoch=7, melds=0):
    """造一个够跑被测方法的假实例。"""
    g = gui.__new__(gui)
    g._wlog = []
    g._update_work_log = lambda m: g._wlog.append(m)
    g._auto_no_schedule_log = lambda m: g._wlog.append('NOSCH:' + m)
    g._throttled = []
    g._auto_diag_throttle = lambda k, m, **kw: g._throttled.append((k, m))
    g._auto_diag_switch_off = lambda: None
    g.turn_manager = FakeTM(pos)
    g.player_melds = {pos: [[] for _ in range(melds)]}
    g.player_hands = {pos: None}       # 由各段自己塞真牌
    g._auto_epoch = epoch
    g._auto_replay_epoch = -1          # 默认不在回放期
    g._auto_play_enabled = True
    g._server_operations = {'types': [1]}
    g._meld_failed_epoch = None
    g._auto_riichi_pending_epoch = None
    g._last_can_win = False
    g._zhenting_forbidden = []
    g._last_drawn_tile = ''
    g.majsoul_interceptor = FakeIC()
    g.root = FakeRoot()
    g._replay_pin_ts = 0.0
    g._hand_applied_ts = 0.0
    g._auto_injected = {}
    g._auto_play_last = None
    g._my_riichi_flag = lambda: False
    g._find_kita_offer = lambda op: None
    g._cn_to_code = lambda cn: '4z' if cn == '北' else None
    g._tile_cn = lambda c: c
    g._schedule_auto_play_verify = lambda *a, **k: None
    return g


def _set_hand(g, n, pos=0, tile='北'):
    """塞 n 张真牌（含一张 北，让 fire 的"手牌里得有这张"通过）。"""
    Tile = g.__class__.__mro__ and None      # 占位，真 MahjongTile 由调用方给
    return Tile


def run(path):
    global P, F, DIAG
    P = F = 0
    CUR = _load(path)
    # 隔离铁律：换掉**模块级** auto_diag，防止污染实盘 logs/auto_debug_*.log
    DIAG = []
    CUR.auto_diag = lambda msg, tag='AUTO': DIAG.append((tag, msg))
    GUI = CUR.CompleteMahjongRecordEnhancedGUI
    Tile = CUR.MahjongTile

    def mkhand(n, with_kita=True):
        """塞 n 张真牌。注意：字牌的真 suit 是 'honor'（majsoul_tile_to_mahjong
        的返回值），不是 'z' —— 用错 suit 会踩到 fire 层"手牌里得有这张"的
        检查，测出来的失败是假的。"""
        tiles = [Tile(*CUR.majsoul_tile_to_mahjong('4z'))] if with_kita else []
        tiles += [Tile(*CUR.majsoul_tile_to_mahjong('1m'))] * max(0, n - len(tiles))
        return tiles

    print('== A. _replay_play_fresh 放行判据 ==')
    # A1 全满足 ⇒ True
    g = _mk(GUI, epoch=269)
    g._replay_pin_ts = 1000.0
    g._hand_applied_ts = 1000.5
    ck('A1 钉+非回放中+手牌更新 ⇒ 放行', g._replay_play_fresh() is True)
    # A2 手牌早于钉（回放中途的半成品）⇒ False
    g._hand_applied_ts = 999.0
    ck('A2 手牌早于回放钉(回放中途) ⇒ 不放行', g._replay_play_fresh() is False)
    # A3 恰好同一时刻（边界）⇒ False（严格大于）
    g._hand_applied_ts = 1000.0
    ck('A3 手牌时刻==钉时刻(边界) ⇒ 不放行', g._replay_play_fresh() is False)
    # A4 没有钉 ⇒ False（没钉就不该走这条判据）
    g._hand_applied_ts = 2000.0
    g._replay_pin_ts = 0.0
    ck('A4 无回放钉 ⇒ 不放行(不走这条)', g._replay_play_fresh() is False)
    # A5 回放仍在进行 ⇒ False（即使手牌很新）
    g._replay_pin_ts = 1000.0
    g._hand_applied_ts = 1000.5

    class RestoreIC:
        _in_restore = True
    g.majsoul_interceptor = RestoreIC()
    ck('A5 拦截器仍在 restore 回放中 ⇒ 不放行', g._replay_play_fresh() is False)
    # A6 老实例没这两个属性 ⇒ False 且不抛
    g2 = _mk(GUI)
    del g2._replay_pin_ts
    del g2._hand_applied_ts
    try:
        r6 = g2._replay_play_fresh()
        ck('A6 属性缺失 ⇒ False 不抛异常', r6 is False, r6)
    except Exception as e:
        ck('A6 属性缺失 ⇒ False 不抛异常', False, repr(e))

    print('== B. _maybe_auto_play 排程侧 ==')

    def replay_state(g, fresh=True, in_restore=False):
        g._auto_epoch = 269
        g._auto_replay_epoch = 269          # 正在回放期
        g._replay_pin_ts = 1000.0
        g._hand_applied_ts = 1000.5 if fresh else 999.0
        if in_restore:
            class RI:
                _in_restore = True
            g.majsoul_interceptor = RI()
        else:
            g.majsoul_interceptor = FakeIC()
        g.player_hands = {0: mkhand(14)}
        g._auto_play_last = None
        return g

    # B1 用户实况：sync 重建后 0.6 秒推荐北 ⇒ 必须排程
    g = replay_state(_mk(GUI), fresh=True)
    g._maybe_auto_play('北')
    ck('B1 回放期+重建后手牌 ⇒ 排程(北不再被吞)', len(g.root.jobs) == 1,
       (len(g.root.jobs), g._wlog, g._throttled))
    if g.root.jobs:
        _ms, fn = g.root.jobs[0]
        fired = []
        # 用包装函数捕获 post_replay 实参
        real_fire = g._fire_auto_play

        def cap(t, e, pr=False, _rf=real_fire, _f=fired):
            _f.append((t, e, pr))
        g._fire_auto_play = cap
        fn()
        ck('B1b 排程把 post_replay=True 带给 fire',
           fired and fired[0][2] is True, fired)
    # B2 回放期+手牌是半成品 ⇒ 仍拦
    g = replay_state(_mk(GUI), fresh=False)
    g._maybe_auto_play('北')
    ck('B2 回放期+半成品手牌 ⇒ 不排程',
       len(g.root.jobs) == 0 and
       any('syncGame 回放重建期' in m for m in g._wlog),
       (len(g.root.jobs), g._wlog))
    # B3 回放仍在进行 ⇒ 拦
    g = replay_state(_mk(GUI), fresh=True, in_restore=True)
    g._maybe_auto_play('北')
    ck('B3 拦截器仍在回放中 ⇒ 不排程', len(g.root.jobs) == 0,
       (len(g.root.jobs), g._wlog))
    # B4 不在回放期 ⇒ 照常排程，post_replay=False
    g = _mk(GUI, epoch=271)
    g._auto_replay_epoch = 268            # 已经不是回放 epoch
    g.player_hands = {0: mkhand(14)}
    g._maybe_auto_play('北')
    ck('B4 不在回放期 ⇒ 照常排程', len(g.root.jobs) == 1,
       (len(g.root.jobs), g._wlog, g._throttled))

    print('== C. _fire_auto_play fire 侧 ==')

    def fire_state(g, in_replay=True, post_replay=False, epoch=269):
        g._auto_epoch = epoch
        g._auto_replay_epoch = epoch if in_replay else (epoch - 1)
        g._replay_pin_ts = 1000.0
        g._hand_applied_ts = 1000.5
        g.player_hands = {0: mkhand(14)}
        g._server_operations = {'types': [1]}
        return g

    # C1 用户实况：排程侧放行 ⇒ fire 必须真的注入
    g = fire_state(_mk(GUI), in_replay=True, post_replay=True)
    g._fire_auto_play('北', 269, True)
    ck('C1 回放期+post_replay ⇒ 注入北(修好用户报障)',
       g.majsoul_interceptor.plays and
       g.majsoul_interceptor.plays[0][0] == '4z',
       (g.majsoul_interceptor.plays, DIAG[-3:]))
    # C2 post_replay=False（老调用方/未放行）⇒ 仍拦
    g = fire_state(_mk(GUI), in_replay=True, post_replay=False)
    g._fire_auto_play('北', 269, False)
    ck('C2 回放期+未放行 ⇒ 不注入(向后兼容)',
       not g.majsoul_interceptor.plays, g.majsoul_interceptor.plays)
    # C2b 两个位置参数的老式调用（第三、第四个调用点）默认不放行
    g = fire_state(_mk(GUI), in_replay=True)
    g._fire_auto_play('北', 269)
    ck('C2b 省略 post_replay ⇒ 默认不放行', not g.majsoul_interceptor.plays)
    # C3 不在回放期 ⇒ 照常注入
    g = fire_state(_mk(GUI), in_replay=False, post_replay=False, epoch=270)
    g._fire_auto_play('北', 270, False)
    ck('C3 不在回放期 ⇒ 照常注入', bool(g.majsoul_interceptor.plays),
       (g.majsoul_interceptor.plays, DIAG[-3:]))
    # C4 放行了但 epoch 已变（排程后局面推进）⇒ 仍作废
    g = fire_state(_mk(GUI), in_replay=True, post_replay=True, epoch=268)
    g._auto_epoch = 269                   # 排程时 268，现在 269
    g._auto_replay_epoch = 269
    g._fire_auto_play('北', 268, True)
    ck('C4 post_replay 但 epoch 已变 ⇒ 仍作废(r54.13 旧排程防护)',
       not g.majsoul_interceptor.plays, g.majsoul_interceptor.plays)

    print('== D. _apply_majsoul_hand_to_ui 打时刻戳 ==')

    def ui_state(g):
        g._last_hand_snapshot = None
        g._update_hand_display = lambda: None
        g._update_discard_combo = lambda: None
        g._update_meld_display = lambda: None
        g._update_other_players_display = lambda: None
        g._update_work_log = lambda m: g._wlog.append(m)
        g.mini_overlay = None
        g._my_red_counts = {'man': 0, 'pin': 0, 'sou': 0}
        g._analysis_signature = lambda t, p: 'sig'
        g._analysis_thread = None
        g._try_analysis_if_needed = lambda t: g._wlog.append('ANALYSIS')
        g._analyze_meld_suggestions = lambda *a, **k: None
        g._maybe_set_static_kan_alert = lambda *a, **k: None
        g._smart_discard_analysis = lambda *a, **k: g._wlog.append('ANALYSIS')
        return g

    g = ui_state(_mk(GUI))
    g._hand_applied_ts = 0.0
    g._apply_majsoul_hand_to_ui({'hand': ['1m', '1m', '1m', '4z'],
                                 'hand_str': '111m4z', 'melds': []})
    ck('D1 有手牌 ⇒ 打建立时刻戳', g._hand_applied_ts > 0, g._hand_applied_ts)
    t1 = g._hand_applied_ts
    time.sleep(0.01)
    g._apply_majsoul_hand_to_ui({'hand': ['2m'], 'hand_str': '2m', 'melds': []})
    ck('D2 再次应用 ⇒ 戳被刷新', g._hand_applied_ts > t1,
       (t1, g._hand_applied_ts))
    t2 = g._hand_applied_ts
    g._apply_majsoul_hand_to_ui({'hand': [], 'hand_str': '', 'melds': []})
    ck('D3 空手牌分支也打戳', g._hand_applied_ts > t2, (t2, g._hand_applied_ts))

    print('== E. r54.13 三道防线仍在 ==')
    # E1 打过牌后暗手 13 张（3n+1）⇒ 张数不变式拦住，绝不重复注入
    g = _mk(GUI, epoch=269)
    g._auto_replay_epoch = 269
    g._replay_pin_ts = 1000.0
    g._hand_applied_ts = 1000.5           # 即使 fresh 放行
    g.player_hands = {0: mkhand(13)}
    g._maybe_auto_play('北')
    ck('E1 暗手13张(3n+1) ⇒ 不排程(张数不变式优先于放行)',
       len(g.root.jobs) == 0 and
       any('不是我出牌回合' in m for _k, m in g._throttled),
       (len(g.root.jobs), g._throttled, g._wlog))
    # E2 同一巡已注入过出牌 ⇒ 不重复
    g = _mk(GUI, epoch=269)
    g._auto_replay_epoch = 269
    g._replay_pin_ts = 1000.0
    g._hand_applied_ts = 1000.5
    g.player_hands = {0: mkhand(14)}
    g._auto_injected = {'play': 269}
    g._maybe_auto_play('北')
    ck('E2 本巡已注入过出牌 ⇒ 不重复排程', len(g.root.jobs) == 0,
       (len(g.root.jobs), g._wlog))
    # E3 fire 层：暗手 13 张时即使 post_replay 也不注入
    g = _mk(GUI, epoch=269)
    g._auto_replay_epoch = 269
    g._replay_pin_ts = 1000.0
    g._hand_applied_ts = 1000.5
    g.player_hands = {0: mkhand(13)}
    g._server_operations = {'types': [1]}
    g._fire_auto_play('北', 269, True)
    ck('E3 fire 层暗手13张 ⇒ 不注入', not g.majsoul_interceptor.plays,
       g.majsoul_interceptor.plays)

    print('== F. 源码级结构断言 ==')
    import ast
    src = io_open(path)
    tree = ast.parse(src)
    names = {'_replay_play_fresh', '_fire_auto_play', '_maybe_auto_play',
             '_apply_majsoul_hand_to_ui'}
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for b in node.body:
                if isinstance(b, ast.FunctionDef) and b.name in names:
                    found[b.name] = node.name
    ck('F1 新方法是类体直接子节点(没误插进函数体)',
       set(found) == names and set(found.values()) == {
           'CompleteMahjongRecordEnhancedGUI'}, found)
    # F2 排程侧用 _replay_play_fresh 放行；fire 侧沿用 r56.23 的 post_replay
    #    形参（不重复调用判据 —— 判据在排程时已经做过了）
    i_sched = src.find('def _maybe_auto_play')
    seg_sched = src[i_sched:src.find('\n    def ', i_sched + 10)]
    ck('F2 排程侧(_maybe_auto_play)用 _replay_play_fresh 放行',
       '_replay_play_fresh()' in seg_sched, seg_sched[:0])
    i_fire = src.find('def _fire_auto_play')
    seg_fire = src[i_fire:src.find('\n    def ', i_fire + 10)]
    ck('F2b fire 侧用 post_replay 形承载放行(与 r56.23 副露同模式)',
       'post_replay' in seg_fire and 'if not post_replay:' in seg_fire)
    # F2c 别类路径（副露/荣和/杠/拔北）的回放闸门没被顺手改掉
    n_other = src.count('if self._auto_in_replay():') + \
        src.count("getattr(self, '_auto_in_replay', lambda: False)():")
    ck('F2c 副露/荣和/杠/拔北的回放闸门仍在', n_other >= 6, n_other)
    # F3 fire 签名带 post_replay 且默认 False
    ck('F3 _fire_auto_play 形参含 post_replay 且默认 False',
       'def _fire_auto_play(self, tile_cn, epoch=None, post_replay=False):'
       in src)
    # F4 手牌打戳两处
    n_stamp = src.count('self._hand_applied_ts = time.time()')
    ck('F4 _apply_majsoul_hand_to_ui 两处分支都打戳', n_stamp == 2, n_stamp)
    # F5 __init__ 有初始值
    ck('F5 _hand_applied_ts 有初始化', 'self._hand_applied_ts = 0.0' in src)
    # F6 不复用 _replay_window_fresh（出牌权限在 pin 之前吸收，那条判据过不了）
    seg = src[src.find('def _replay_play_fresh'):]
    seg = seg[:seg.find('\n    def ')]
    ck('F6 _replay_play_fresh 是独立判据(不要求 _server_operations_ts>pin)',
       '_server_operations_ts' not in seg)
    return P, F


def io_open(path):
    import io
    return io.open(path, encoding='utf-8').read()


if __name__ == '__main__':
    _p = sys.argv[1] if len(sys.argv) > 1 else SRC
    _pp, _ff = run(_p)
    print('结果: PASS=%d FAIL=%d' % (_pp, _ff))
    sys.exit(0 if _ff == 0 else 1)
