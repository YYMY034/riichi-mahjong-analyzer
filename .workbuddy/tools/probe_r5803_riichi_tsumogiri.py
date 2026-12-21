# -*- coding: utf-8 -*-
"""r58.3 探针：立直后也要注入「摸切」（不许整局不出牌）

用户原话（2026-11-02 12:50）：
    "不是，是打着打着就不自动出了"

replay 对账（`.workbuddy/tools/_recon_reason.py`，10:05~12:54）：
    我出牌 571 张 / 程序注入 503 张 = 88.1%
    没注入的 68 张：立直后 **56 张（82%）**、杠窗口 3、其他 9（含杠死锁 5）
单局样例（第 25 局 11:37:28 开）：前 6 巡全自动 → 11:39:06 宣告立直 →
**后面 12 巡一张都没自动**。

断言：
  A `_maybe_auto_play`：立直后 ⇒ 排程的是**刚摸的那张**（不是推荐那张）
  B 立直后但不知道摸了哪张 ⇒ 不排程，留痕
  C `_fire_auto_play` 闸门：立直 + 打的是摸切 ⇒ 放行；不是摸切 ⇒ 拦下
  D 开关关掉（ZSMJ_RIICHI_TSUMOGIRI=0）⇒ 回到旧行为（立直后完全不代打）
  E `_schedule_riichi_tsumogiri`：本巡已注入过 ⇒ 不重复排程
  F 默认值 = 开
"""
import io
import os
import sys
import importlib.util

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)
GUI_FILE = os.environ.get('ZSMJ_GUI_FILE') or os.path.join(
    ROOT, '日麻记牌器增强版.py')

spec = importlib.util.spec_from_file_location('zsmj_r583', GUI_FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

FAILS = []
DIAGS = []


def ck(name, cond, detail=''):
    print(('  ✅ ' if cond else '  ❌ ') + name
          + (('  ' + detail) if detail else ''))
    if not cond:
        FAILS.append(name)


# 抓 auto_diag 输出（被测代码里到处在调它）
_orig_diag = mod.auto_diag


def _fake_diag(msg, tag=''):
    DIAGS.append(str(msg))
    return None


mod.auto_diag = _fake_diag


class Tile:
    def __init__(self, suit, value):
        self.suit = suit
        self.value = value

    def __str__(self):
        return '%d%s' % (self.value, self.suit)


class IC:
    def __init__(self, seq=99):
        self.seq = seq
        self.calls = []

    def request_input_operation(self, code, moqie=False):
        self.calls.append((code, moqie))
        return self.seq


class Stub:
    """只镜像被测分支真正会读的属性。★跟着真类走，不抄数值★（纪律 #22）"""
    _maybe_auto_play = mod.CompleteMahjongRecordEnhancedGUI._maybe_auto_play
    _schedule_riichi_tsumogiri = \
        mod.CompleteMahjongRecordEnhancedGUI._schedule_riichi_tsumogiri
    _fire_auto_play = mod.CompleteMahjongRecordEnhancedGUI._fire_auto_play

    def __init__(self, riichi=True, drawn='5条', hand=14, ops=(1,),
                 ic_seq=99):
        self._auto_play_enabled = True
        self._auto_epoch = 100
        self._auto_riichi_noplay_logged = False
        self._riichi = riichi
        self._last_drawn_tile = drawn
        self._server_operations_ts = 1.0
        self._server_operations = {'types': list(ops)}
        self._meld_failed_epoch = None
        self._last_can_win = False
        self._zhenting_forbidden = []
        self._auto_riichi_pending_epoch = None
        self.player_hands = {0: [Tile('sou', 5) for _ in range(hand)]}
        self.turn_manager = self
        self.majsoul_interceptor = IC(ic_seq)
        self.scheduled = []          # _schedule_riichi_tsumogiri 的调用
        self.afters = []             # root.after 的回调
        self.work_logs = []
        self.injected = []
        self.root = self
        self.logs = []

    # --- 被调用方 ---
    def get_my_position(self):
        return 0

    def _my_riichi_flag(self):
        return self._riichi

    def _auto_injected_this_turn(self, kind):
        return False

    def _auto_no_schedule_log(self, msg):
        self.logs.append(msg)

    def _auto_diag_throttle(self, key, msg, seconds=10.0, tag=''):
        DIAGS.append(str(msg))

    def _schedule_riichi_tsumogiri(self, tile_cn, epoch=None):
        self.scheduled.append((tile_cn, epoch))

    def after(self, ms, fn):
        self.afters.append((ms, fn))

    def _auto_in_replay(self):
        return False

    def _cn_to_code(self, cn):
        return {'5条': 26, '3筒': 10}.get(str(cn), 0)

    def _tile_cn(self, code):
        return {26: '5条', 10: '3筒'}.get(code, '?')

    def _auto_mark_injected(self, kind, op_type=None):
        self.injected.append(kind)

    def _update_work_log(self, msg):
        self.work_logs.append(str(msg))

    def _schedule_auto_play_verify(self, *a, **kw):
        pass

    def _my_discard_count(self):
        return 0


# 手牌校验用：majsoul_tile_to_mahjong(26) → ('sou', 5)
_orig_mt = mod.majsoul_tile_to_mahjong
mod.majsoul_tile_to_mahjong = lambda c: ('sou', 5)

try:
    print('=== A 立直后 ⇒ 排程的是"刚摸的那张"，不是推荐那张 ===')
    s = Stub(riichi=True, drawn='5条')
    s._maybe_auto_play('3筒', fresh=True)      # 推荐 3筒，刚摸 5条
    ck('A1 走立直摸切链路', len(s.scheduled) == 1, str(s.scheduled))
    ck('A2 排的是摸到的 5条 而不是推荐 3筒',
       s.scheduled and s.scheduled[0][0] == '5条', str(s.scheduled))
    ck('A3 带上了当前 epoch',
       s.scheduled and s.scheduled[0][1] == 100, str(s.scheduled))
    ck('A4 没有再写"本程序不再代打出牌"',
       not any('不再代打出牌' in m for m in s.work_logs), str(s.work_logs))

    print('=== B 立直后但不知道摸了哪张 ⇒ 不排程 ===')
    s = Stub(riichi=True, drawn='')
    s._maybe_auto_play('3筒', fresh=True)
    ck('B1 不排程', s.scheduled == [], str(s.scheduled))
    ck('B2 留痕 riichi_nodraw',
       any('不知道刚摸到哪张' in d for d in DIAGS), '')

    print('=== C `_fire_auto_play` 闸门 ===')
    DIAGS.clear()
    s = Stub(riichi=True, drawn='5条')
    s._fire_auto_play('5条', 100)            # 摸切 ⇒ 应放行
    ck('C1 摸切放行（没有"不是刚摸的那张"）',
       not any('不是刚摸的那张' in d for d in DIAGS), str(DIAGS[-3:]))
    ck('C2 放行后有注入痕迹',
       any('立直后摸切放行' in d for d in DIAGS), str(DIAGS[-3:]))

    DIAGS.clear()
    s = Stub(riichi=True, drawn='5条')
    s._fire_auto_play('3筒', 100)            # 非摸切 ⇒ 必须拦
    ck('C3 非摸切被拦下',
       any('不是刚摸的那张' in d for d in DIAGS), str(DIAGS[-3:]))
    ck('C4 拦下时没有调用拦截器',
       s.majsoul_interceptor.calls == [], str(s.majsoul_interceptor.calls))

    print('=== C2 非立直时行为不变（推荐照打）===')
    DIAGS.clear()
    s = Stub(riichi=False, drawn='5条')
    s._fire_auto_play('3筒', 100)
    ck('C5 非立直 ⇒ 推荐 3筒 照常注入',
       s.majsoul_interceptor.calls
       and s.majsoul_interceptor.calls[0][0] == 10,
       str(s.majsoul_interceptor.calls))

    print('=== D 开关关掉 ⇒ 旧行为 ===')
    _old = mod.RIICHI_TSUMOGIRI
    try:
        mod.RIICHI_TSUMOGIRI = False
        s = Stub(riichi=True, drawn='5条')
        s._maybe_auto_play('3筒', fresh=True)
        ck('D1 关掉后立直不排程', s.scheduled == [], str(s.scheduled))

        DIAGS.clear()
        s = Stub(riichi=True, drawn='5条')
        s._fire_auto_play('5条', 100)
        ck('D2 关掉后连摸切也拦',
           s.majsoul_interceptor.calls == [], str(s.majsoul_interceptor.calls))
    finally:
        mod.RIICHI_TSUMOGIRI = _old

    print('=== E `_schedule_riichi_tsumogiri` 本巡防重 ===')
    # ★不能直接用 Stub：Stub 自己重定义了同名方法做替身（会遮蔽真实现）★
    class SchedStub:
        _real = mod.CompleteMahjongRecordEnhancedGUI._schedule_riichi_tsumogiri

        def __init__(self, injected=False):
            self._auto_epoch = 100
            self.afters = []
            self.root = self
            self._inj = injected

        def _auto_injected_this_turn(self, kind):
            return self._inj

        def after(self, ms, fn):
            self.afters.append((ms, fn))

    s = SchedStub(injected=True)
    s._real('5条', 100)
    ck('E1 已注入过 ⇒ 不再排程', s.afters == [], str(s.afters))

    s = SchedStub()
    s._real('5条', 100)
    ck('E2 正常情况排了一次 root.after', len(s.afters) == 1, str(s.afters))
    ck('E3 延迟用的是 _AUTO_DELAY_MS',
       s.afters and s.afters[0][0] == mod._AUTO_DELAY_MS, str(s.afters[:1]))
    ck('E3b 排程时把摸切牌钉在 `_riichi_moqie_tile`',
       getattr(s, '_riichi_moqie_tile', None) == '5条',
       '实际=%r' % (getattr(s, '_riichi_moqie_tile', None),))
    ck('E3c 同时钉下 epoch',
       getattr(s, '_riichi_moqie_epoch', None) == 100,
       '实际=%r' % (getattr(s, '_riichi_moqie_epoch', None),))
    # 同一 epoch 再排一次 ⇒ 防重（15 秒内不重复）
    s._real('5条', 100)
    ck('E4 同一 epoch 重复调用不重排', len(s.afters) == 1, str(s.afters))

    # ══════════════════════════════════════════════════════════════
    # G ★r58.3b 回归：`_last_drawn_tile` 会被**任何一张舍牌**清空★
    #
    # 实测（auto_debug_20261102.log）：排程 5 次 / 放行 **0 次** /
    # "摸切=未知" **5 次** —— 13:08:45 1万 / 13:08:53 白 /
    # 13:10:47 5万 / 13:20:27 7条 / 14:26:58 6万，全部在排程后
    # 整 1.0 秒被拒（`_last_drawn_tile` 在 L28383 被任何舍牌清空，
    # 包括别家的）⇒ r58.3 等于没上线。
    # ══════════════════════════════════════════════════════════════
    print('=== G `_last_drawn_tile` 被别家舍牌清空后仍要放行（r58.3b）===')
    DIAGS.clear()
    s = Stub(riichi=True, drawn='')          # ← 已被清空，复现现场
    s._riichi_moqie_tile = '5条'
    s._riichi_moqie_epoch = 100              # 同一巡
    s._fire_auto_play('5条', 100)
    ck('G1 ★钉住的摸切牌仍在 ⇒ 放行★',
       not any('不是刚摸的那张' in d for d in DIAGS), str(DIAGS[-3:]))
    ck('G2 真的注入出去了',
       s.majsoul_interceptor.calls and s.majsoul_interceptor.calls[0][0] == 26,
       str(s.majsoul_interceptor.calls))

    DIAGS.clear()
    s = Stub(riichi=True, drawn='')
    s._riichi_moqie_tile = '5条'
    s._riichi_moqie_epoch = 99               # ← 上一巡的，不许认
    s._fire_auto_play('5条', 100)
    ck('G3 ★上一巡的摸切牌不许放行这一巡★',
       any('不是刚摸的那张' in d for d in DIAGS), str(DIAGS[-3:]))

    DIAGS.clear()
    s = Stub(riichi=True, drawn='')
    s._riichi_moqie_tile = '3筒'             # 钉的是 3筒
    s._riichi_moqie_epoch = 100
    s._fire_auto_play('5条', 100)
    ck('G4 打的不是钉住的那张 ⇒ 仍然拦（不许代选）',
       any('不是刚摸的那张' in d for d in DIAGS), str(DIAGS[-3:]))

    print('=== F 默认值 ===')
    ck('F1 RIICHI_TSUMOGIRI 默认开', mod.RIICHI_TSUMOGIRI is True,
       '实际=%r' % (mod.RIICHI_TSUMOGIRI,))
finally:
    mod.auto_diag = _orig_diag
    mod.majsoul_tile_to_mahjong = _orig_mt

print()
if FAILS:
    print('❌ %d 项失败：%s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('✅ 全部通过')
