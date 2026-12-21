# -*- coding: utf-8 -*-
"""r57.3 · replay_*.json -> mjai 事件流转换器（终局模型复盘链第一步）

目的：把雀魂拦截器导出的对局日志转成 mjai 协议事件流，供 Mortal /
mjai-reviewer 做**赛后复盘**（离线分析每一手的推荐 vs 我们的实际选择）。
★只做复盘，不做实时接入★ —— 实时 sidecar 是下一阶段（路线 A）的事。

协议依据（2026-10-25 核实）：
  · 事件名小写下划线：start_kyoku / tsumo / dahai / chi / pon /
    daiminkan / ankan / kakan / dora / reach / reach_accepted /
    hora / ryukyoku / end_kyoku
  · 牌码 1m..9m / 1p..9p / 1s..9s；字牌 E(东) S(南) W(西) N(北)
    P(白) F(发) C(中)；★赤5 是 5mr/5pr/5sr★；他家不可见牌用 "?"
  · 鸣牌 consumed=暗手出的牌，被鸣牌在 pai，来源家 target
  · ankan 只有 actor+consumed[4]

★三个数据真相（2026-10-25 实测，全部推翻了初版假设）★
  1. "我的座位=待定（起手张数与庄家座位矛盾…）" —— 74/1267 局如此。
     初版正则硬要 (\\d+) ⇒ 这 74 局整局解析失败，手牌快照错位到下一局。
  2. 我方和牌写作 "🎉 我荣和/我自摸"（350 次），不是 "玩家N荣和"。
     初版只认 玩家(\\d+) ⇒ 我方和牌事件全丢。
  3. ★init 行的座位号本身常是错的★：日志里写 "我的座位=0"，
     而后续 "座位兜底识别: my_seat = 3" 才是真的（程序启动时座位未锁定）。
     ⇒ 座位不能信日志，改为**用数据反解**：4 个候选座位各回放一遍暗手，
        取"每次出牌都能在手里找到"的那个。座位错位 = 暗手必崩。

已知限制（全部写进 .meta.json，不静默）：
  1. 他家摸牌不可见 -> tsumo.pai = "?"（协议原生表达，不捏造）
  2. 副露类型由牌形推断（三同码=pon / 三连=chi / 四同码=杠），
     暗杠 vs 大明杠 用"本巡是否已摸牌"判
  3. 立直：日志只有"宣告立直"，reach 与 reach_accepted 连发
  4. 流局原因缺省 exhaustive（日志不区分九种九牌）
  5. 点数未知 -> scores 全 25000 占位
  6. 局号日志未给 -> 按文件内局序推定
  7. 岭上/抢杠/海底/换三张 不建模（1267 局全为四麻）

用法：
  python replay_to_mjai.py --check --limit 3   # 只体检
  python replay_to_mjai.py --limit 25          # 落盘
  python replay_to_mjai.py --game 5 --verbose
输出：<out>/mjai_<日期>_g<NN>.mjson（事件流）+ 同名 .meta.json（诊断）
"""
import argparse
import glob
import io
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

# ---------------- 编码表 ----------------
SUIT_CN = {'万': 'm', '筒': 'p', '条': 's'}
HONOR_CN = {'东': 'E', '南': 'S', '西': 'W', '北': 'N',
            '白': 'P', '发': 'F', '中': 'C'}
Z_TO_MJAI = {'1': 'E', '2': 'S', '3': 'W', '4': 'N',
             '5': 'P', '6': 'F', '7': 'C'}
BAKAZE = {'东': 'E', '南': 'S', '西': 'W', '北': 'N'}
WIND_OFF = {'东': 0, '南': 1, '西': 2, '北': 3}
HONOR_ORDER = ['E', 'S', 'W', 'N', 'P', 'F', 'C']


def mjai_idx(code):
    """mjai 牌码 -> 0..33；赤5 与普通5 同索引（同一张牌的身份）；非法 None。"""
    if not code or not isinstance(code, str):
        return None
    if code in HONOR_ORDER:
        return 27 + HONOR_ORDER.index(code)
    if len(code) == 3 and code[1] in 'mps' and code[2] == 'r' and code[0] == '5':
        code = '5' + code[1]
    if len(code) == 2 and code[1] in 'mps' and code[0].isdigit():
        n = int(code[0])
        if 1 <= n <= 9:
            return 'mps'.index(code[1]) * 9 + (n - 1)
    return None


def compact_codes(s):
    """'148m 24p 14568s 114z' -> ['1m','4m','8m','2p','4p','E',...]
    '0m'/'0p'/'0s' = 雀魂赤5（见主程序 r56.57）-> mjai '5mr'/'5pr'/'5sr'。
    ★不降级★：mjai 协议原生支持赤5 编码。"""
    out = []
    for tok in (s or '').split():
        tok = tok.strip()
        if not tok:
            continue
        suit = tok[-1]
        body = tok[:-1]
        if not body:
            raise ValueError('bad token %r' % tok)
        if suit == 'z':
            for ch in body:
                if ch not in Z_TO_MJAI:
                    raise ValueError('bad token %r' % tok)
                out.append(Z_TO_MJAI[ch])
        elif suit in ('m', 'p', 's'):
            for ch in body:
                if not ch.isdigit():
                    raise ValueError('bad token %r' % tok)
                out.append(('5' + suit + 'r') if ch == '0' else (ch + suit))
        else:
            raise ValueError('bad token %r' % tok)
    return out


def cn_tile(s):
    """'3万'->'3m' '5条'->'5s' '1筒'->'1p' '东'->'E' '白'->'P'；失败 None"""
    s = (s or '').strip()
    m = re.fullmatch(r'([1-9])([万筒条])', s)
    if m:
        return m.group(1) + SUIT_CN[m.group(2)]
    return HONOR_CN.get(s)


def count_red(s):
    n = 0
    for tok in (s or '').split():
        if tok[-1:] in ('m', 'p', 's'):
            n += tok[:-1].count('0')
    return n


# ---------------- 正则词典 ----------------
RE_INIT = re.compile(
    r'对局初始化:\s*(\d)人麻将\s*庄家=(\d+)\s*场风=([东南西北])\s*'
    r'本场=(\d+)\s*供托=(\d+)\s*我的座位=(待定|\d+)')
RE_SEAT_FIX = re.compile(r'座位兜底识别:\s*my_seat\s*=\s*(\d+)')
RE_DRAW_ME = re.compile(r'\[雀魂\]\s*摸牌:\s*(\S+)')
RE_DISCARD = re.compile(r'\[雀魂\]\s*玩家(\d+)出牌:\s*(\S+)')
# ★赤5 的真实形态只在这一行★（r57.6 实锤 g40）：
#   "已排队出牌请求（seq=.. tile=0m moqie=False reach=False）
#    （按手牌真实形态发送：分析层 5m → wire 0m）"
# 日志文本 "玩家N出牌: 5万" **不带赤标记**（服务器回执只说 5万），
# 而副露行走 compact_codes 能拿到 '5mr' ⇒ 两处精度不一致：
#   河里 dahai=5m、副露 pai=5mr ⇒ akochan 从河取 5m 却被告知 5mr
#   ⇒ tehai_ana.cpp:194 assert(num<=15)。
# 所以必须把 wire 的 0m/0p/0s 记下来，给同点数的那次 dahai 回填赤形态。
RE_WIRE_WAKA = re.compile(r'tile=([0-9])([mps])')
RE_WIRE_RED = re.compile(r'wire\s*(0[mps])')
RE_MELD = re.compile(r'\[雀魂\]\s*玩家(\d+)副露:\s*([0-9mepsz]+)')
# ★暗杠是独立行格式，不在"副露"里★（实测 109 次 "玩家N暗杠: 东"）。
# 初版只认 "副露:" 和 "加杠:" ⇒ 暗杠整个丢失，暗手从那一刻起永久多 4 张。
RE_ANKAN = re.compile(r'\[雀魂\]\s*玩家(\d+)暗杠:\s*(\S+)')
RE_ADDGANG = re.compile(r'\[雀魂\]\s*玩家(\d+)加杠:\s*(\S+)')
RE_RIICHI_WIND = re.compile(r'\[雀魂\]\s*([东南西北])家宣告立直')
RE_RIICHI_ME = re.compile(r'\[雀魂\]\s*我已立直')
# 和牌：我方写作"我荣和/我自摸"（实测 350 次），不是"玩家N荣和"
# ★2026-10-26 日志有两代格式，和牌牌面只存在于旧格式：
#   旧 「🎉 玩家0荣和（役种信息缺失，和牌 6m）」          ← 有牌面
#   新 「🎉 玩家0荣和 5番30符：立直1 + 断幺九1（8000点）」← 无牌面
# 只认旧格式 ⇒ 197 局（44.8%）和牌事件丢失，被当成荒牌流局。
# 所以拆成 TILE（旧格式，能拿牌面）和裸（新格式，只标记局结束）两支。
RE_WIN_OTHER = re.compile(r'玩家(\d+)(荣和|自摸)')
RE_WIN_OTHER_TILE = re.compile(r'玩家(\d+)(荣和|自摸).*?和牌\s*([0-9mepsz]+)')
RE_WIN_ME = re.compile(r'我(荣和|自摸)')
RE_WIN_ME_TILE = re.compile(r'我(荣和|自摸).*?和牌\s*([0-9mepsz]+)')
RE_DORA = re.compile(r'Dora指示牌:\s*([0-9mepsz][0-9mepsz ]*)')
RE_GAME_END = re.compile(r'NotifyGameEndResult')
# ★断线重连会重放历史动作★（实测 90 次）。重连后程序按 syncGame 的 actions
# 从开局重建状态，这些"重建"动作会以同样的 "玩家N出牌" 行再打一遍 ⇒
# 不掐掉就会让同一局出现 8 张同名牌（"同一张牌超过 4 次"假红）。
# 判据：出现 synced 重放标记后，丢弃到下一个"对局初始化"为止。
RE_RESYNC = re.compile(r'已从服务器重新抓取|SyncGame 未带快照')
RE_HAND_SNAP = re.compile(r'手牌更新:\s*(\d+)张\s+([0-9mepsz ]+?)\s*\(回合=')
# 拦截器原样打印的当前手牌（"   手牌: 1233448m 4789p 47s 6z"）——
# 这是**最新**状态，用来判"指示牌是否与手里冲突"
RE_HAND_RAW = re.compile(r'\[雀魂拦截器\]\[INFO\]\s*手牌:\s*([0-9mepsz ]+)')


def classify_meld(codes):
    """副露牌码 -> 'pon' / 'chi' / 'quad' / None。
    ★牌形本身蕴含吃碰★，不依赖"服务器允许的操作"行（那是给我方看的提示）。
    赤5 已归一成 5mr，'034m' 仍是 3-4-5 顺子。
    ★判型必须按 mjai_idx（牌身份）比较，不能比字符串★：
      实测 '055m'（红5碰：5mr+5m+5m）被字符串比较判成 None 整个丢弃，
      随后 _ensure_drawn 给该巡合成幻影摸牌 ⇒ 该局多摸 1 张，
      akochan 末决策点 assert（45/405 局）、libriichi 中途 exhausted yama。"""
    if not codes or any(mjai_idx(x) is None for x in codes):
        return None
    c = sorted(codes, key=mjai_idx)
    ids = {mjai_idx(x) for x in c}
    if len(c) == 3:
        if len(ids) == 1:
            return 'pon'
        if len({x[1] for x in c}) == 1:
            nums = sorted(int(x[0]) for x in c)
            if nums == [nums[0], nums[0] + 1, nums[0] + 2]:
                return 'chi'
        return None
    if len(c) == 4 and len(ids) == 1:
        return 'quad'
    return None


def meld_hand_contrib(e):
    """一次副露从**暗手**取走的张数（被鸣那张来自河里，不算暗手）。"""
    ty = e['type']
    if ty in ('chi', 'pon'):
        return 2
    if ty == 'daiminkan':
        return 3
    if ty == 'ankan':
        return 4
    if ty == 'kakan':
        return 1
    return 0


def meld_all_tiles(e):
    out = [e['pai']] if e.get('pai') else []
    out.extend(e.get('consumed') or [])
    return out


def _take(allc, k):
    """从暗手扣哪几张：allc[0]=被鸣牌（来自河里），其余 k 张来自暗手。"""
    return allc[1:] if k in (2, 3) else allc[:k]


def take_from_hand(hand, code):
    """从暗手（Counter，键=mjai_idx）扣一张 code。
    ★赤5 兜底★：mjai 的赤5（5sr）与普通5（5s）在 mjai_idx 里同身份，
    让"手里有普通 5s 但日志写 5sr"的场景也能扣得动 —— 雀魂确实会用赤 5 去吃。
    返回 True=扣成功。"""
    j = mjai_idx(code)
    if hand[j] > 0:
        hand[j] -= 1
        return True
    return False


# ---------------- 一局的原始素材（与座位假设无关）----------------
class GameSpec(object):
    def __init__(self, n, dealer, bakaze, honba, kyotaku, seat_hint, kyoku,
                 scores=None):
        self.n = n
        self.dealer = dealer
        self.bakaze = bakaze
        self.honba = honba
        self.kyotaku = kyotaku
        self.seat_hint = seat_hint          # 日志自称的座位（多半不可信）
        self.kyoku = kyoku
        # ★r57.64★ 本局开局的**真实四家点数**（绝对座位序）。
        # 来源：`replay_*_game_end.json` 的 `score_history` 里 tag='new_round' 那一条。
        # 旧版一律写死 `[25000]*n`，导致 mjson 的 scores 444/444 全是 25000
        # ⇒ 所有"点数额"复盘只能退回 game_end json 反解座位，样本 294 而不是 444。
        self.scores = list(scores) if scores else None
        self.ops = []
        self.snap_raw = None
        self.snap_tiles = None
        self.notes = []
        self.kan_count = 0          # 本局杠数（= 允许的追加指示牌张数）
        self.ended = False          # 已见到和牌（之后出现的指示牌归下一局）
        self.dora_seen = []         # 本局已收下的指示牌（scan 阶段判定用）
        self.last_snap_codes = None  # 最近一次我方手牌快照（判指示牌冲突用）

    def add(self, kind, *args):
        self.ops.append((kind,) + args)
        if kind in ('ankan', 'kakan'):
            self.kan_count += 1
        elif kind == 'meld' and len(args) >= 2:
            try:
                if len(compact_codes(args[1])) == 4:
                    self.kan_count += 1
            except ValueError:
                pass
        elif kind == 'hora':
            self.ended = True
        elif kind == 'dora':
            self.dora_seen.extend(args[0])


class GameBuilder(object):
    """把 GameSpec 在**给定座位假设**下回放成 mjai 事件流。"""

    def __init__(self, spec, my_seat):
        self.spec = spec
        self.n = spec.n
        self.dealer_no = spec.dealer
        self.my_seat_no = my_seat
        self.bakaze = spec.bakaze
        self.honba = spec.honba
        self.kyotaku = spec.kyotaku
        self.kyoku = spec.kyoku
        # r57.64：本局真实点数（绝对座位序）；None ⇒ 退回 25000 占位
        self.scores = list(spec.scores) if spec.scores else None
        self.events = []
        self.warnings = []
        self.hand_snap = None
        self.hand_tiles = None
        self.tehais_me = None
        self.dora_seen = []
        self.resolved_dora = []
        self.start_index = None
        self.ended = False
        self.riichi = [False] * spec.n
        self.drew_this_turn = [False] * spec.n
        self.no_draw_turn = [False] * spec.n
        self.my_last_tsumo = None
        self.synth_tsumo = None

    # ---- 基础 ----
    def _emit(self, d):
        self.events.append(d)

    def warn(self, msg):
        if msg not in self.warnings:
            self.warnings.append(msg)

    @property
    def me(self):
        return self.my_seat_no

    def emit_start(self):
        self.start_index = len(self.events)
        # r57.64：有真实点数就用真实点数。长度必须等于人数，否则宁可占位 ——
        # akochan/mortal 侧按 scores 长度判人数（3 人场），写错长度比写错值更危险。
        _sc = self.scores if (self.scores and len(self.scores) == self.n) \
            else [25000] * self.n
        self._emit({'type': 'start_kyoku', 'bakaze': self.bakaze,
                    'dora_marker': '1m',        # 占位，finalize 回填
                    'kyoku': self.kyoku, 'honba': self.honba,
                    'kyotaku': self.kyotaku, 'oya': self.dealer_no,
                    'scores': list(_sc),
                    'tehais': [['?'] * 13 for _ in range(self.n)]})

    # ---- 摸牌 ----
    def on_tsumo_me(self, code):
        pos = self.me
        self.drew_this_turn[pos] = True
        self.my_last_tsumo = code
        if self.synth_tsumo is None:
            self.synth_tsumo = ('real', code)
        self._emit({'type': 'tsumo', 'actor': pos, 'pai': code})

    def _ensure_drawn(self, pos, fallback=None):
        """出牌前保证本巡有 tsumo。摸牌不可见 -> "?"（协议原生表达）。

        ★两条旧坑（都踩过）★
        ① 拿"河头那张"反推摸牌 = 把打出的牌当成摸到的牌，是捏造数据。
        ② `my_last_tsumo or fallback` 的 fallback 分支：日志缺"摸牌"这行时
           用**他即将打出的牌**补一条 tsumo。手切时同一张牌被算两次：
           tehais 里有 2 张 5p，合成又摸到 5p，打 1 张后别家再碰 2 张
           ⇒ 5 张 5p。libriichi 按牌池精确记账，直接报
           `attempt to witness the fifth 5p`（r57.6 实锤 3 局）。
           正确做法：**不知道就写 `?`**。协议原生支持 `?`（他家 tsumo 一直
           就是 `?`），不该为了"看起来完整"去猜；`tsumogiri` 也随之落
           False（保守默认：视为手切）。
        """
        if self.drew_this_turn[pos]:
            return
        self.drew_this_turn[pos] = True
        if pos != self.me:
            self._emit({'type': 'tsumo', 'actor': pos, 'pai': '?'})
            return
        code = self.my_last_tsumo or fallback
        if code:
            # ★为什么这里必须"猜"★（r57.6 结论，别再改回 `?`）
            # ① libriichi 只允许**别家** tsumo 是 `?`；自家 tsumo 写 `?`
            #    直接报 `attempt to witness an unknown tile`（实测 4 局）。
            # ② 张数不变式要求暗手 13+1，缺这条 tsumo 会连带把后面每一步
            #    的暗手都算少一张。
            # ⇒ 只能给一个确定牌面。用"他即将打出的那张"是**最接近真相**
            #    的猜测（本巡真摸切时 100% 正确；手切时只是标注错）。
            # 副作用：手切且该牌手里另有同种时，牌池会多算 1 张，libriichi
            # 可能报 `fifth X`。这是**数据缺失的代价，不是转换器能消掉的** ——
            # 因此必须记进 meta.warnings，报告里作为已知偏差披露。
            self.synth_tsumo = ('synth', code)
            self.warn('我方本巡摸牌日志缺失，用其打出的 %s 补 tsumo'
                      '（摸切时准确；手切时仅 tsumogiri 标注错，'
                      '极端情况下牌池会多算 1 张）' % code)
            self._emit({'type': 'tsumo', 'actor': pos, 'pai': code})
        else:
            self._emit({'type': 'tsumo', 'actor': pos, 'pai': '?'})

    # ---- 出牌 ----
    def on_dahai(self, pno, code):
        if self.no_draw_turn[pno]:
            self.no_draw_turn[pno] = False        # 副露巡不摸牌
            tg = False
        else:
            self._ensure_drawn(pno, fallback=code)
            tg = (pno == self.me and self.my_last_tsumo == code)
        self._emit({'type': 'dahai', 'actor': pno, 'pai': code,
                    'tsumogiri': bool(tg)})
        self.drew_this_turn[pno] = False
        if pno == self.me:
            self.my_last_tsumo = None

    # ---- 副露 ----
    def _call_source(self, pos):
        """回溯找鸣牌来源：紧邻的上一条 dahai（中间可夹 reach/dora）。"""
        for e in reversed(self.events):
            t = e['type']
            if t == 'dahai':
                return (e['actor'], e.get('pai')) if e['actor'] != pos \
                    else (None, None)
            if t == 'tsumo':
                return None, None
            if t in ('reach', 'reach_accepted', 'dora'):
                continue
        return None, None

    def _after_meld(self, pos):
        self.no_draw_turn[pos] = True
        self.drew_this_turn[pos] = False
        if pos == self.me:
            self.my_last_tsumo = None

    def on_meld(self, pno, raw):
        pos = pno
        try:
            codes = compact_codes(raw)
        except ValueError as ex:
            self.warn('副露码无法解析(%s): %r' % (ex, raw))
            return
        kind = classify_meld(codes)
        if kind is None:
            self.warn('副露牌形无法判型，丢弃: 玩家%d %s' % (pno, raw))
            return
        if kind == 'quad':
            if self.drew_this_turn[pos]:
                self._emit({'type': 'ankan', 'actor': pos, 'consumed': codes})
                self._after_meld(pos)
                return
            target, call = self._call_source(pos)
            if target is None:
                target = (pos + 1) % self.n
                self.warn('大明杠来源不可知: 玩家%d %s，target 占位 %d'
                          % (pno, raw, target))
            if call not in codes:
                call = codes[0]
            rest = list(codes)
            rest.remove(call)
            self._emit({'type': 'daiminkan', 'actor': pos, 'target': target,
                        'pai': call, 'consumed': rest})
            self._after_meld(pos)
            return
        target, call = self._call_source(pos)
        if target is None:
            target = (pos + 1) % self.n
            self.warn('%s 来源不可知: 玩家%d %s，target 占位 %d'
                      % (kind, pno, raw, target))
        if call is None:
            call = codes[1] if len(codes) == 3 else codes[0]
        elif call not in codes:
            # ---- 赤5 形态错配（r57.6 实锤：20/440 局）----
            # 河里打出的那张（`_call_source` 返回，是服务器明文）与副露行里
            # 同一张牌，**赤/非赤形态可能不同**：河里是 5s（普通），雀魂
            # 副露行写作 0s ⇒ compact_codes 展开成 '5sr'。
            # 旧口径直接 fallback 到 codes[1] ⇒ **把河里那张换成别的牌**，
            # 于是河里少一张、手里多一张，牌池出现第 5 张同种牌：
            #   · libriichi 报 `attempt to witness the fifth X` /
            #     `attempt to consume 5sr from void`（mortal 9 局崩）
            #   · akochan 报 tehai_ana.cpp num<=15（21 局 assert）
            # 实锤（120200 会话 046s）：河里 5条，副露 046s={5sr,4s,6s}
            #   组里只有一张 5 且是赤 ⇒ 河里那张就是赤5
            # ⇒ 旧写法 pai='4s'、consumed=['5sr','6s']（4s 被伪装成河里牌，
            #    5sr 又被重复计入 ⇒ 34 种口径下 5s 出现 2 次）
            #    正确 pai='5sr'、consumed=['4s','6s']。
            # 修法：按**牌身份**（mjai_idx）找副露行里同身份那张。赤5 与
            # 普通5 在 mjai_idx 里同身份，所以必然命中；命中后 `call` 取
            # 副露行里的那个形态（赤/非赤以副露行为准，因为它是这一组
            # 牌的完整真值），`consumed` 里就只剩真正来自手牌的牌。
            _ci = mjai_idx(call)
            _hit = next((c for c in codes if mjai_idx(c) == _ci), None)
            if _hit is not None:
                call = _hit
            else:
                self.warn('%s 河里 %r 与副露 %r 无同身份牌，退 codes 占位'
                          % (kind, call, codes))
                call = codes[1] if len(codes) == 3 else codes[0]
        rest = list(codes)
        rest.remove(call)
        self._emit({'type': kind, 'actor': pos, 'target': target,
                    'pai': call, 'consumed': rest})
        self._after_meld(pos)

    def on_kakan(self, pno, code):
        """加杠事件。

        ★`consumed` 必须是 **2 张**（= 原刻子里来自碰的那两张），不是 3 张★
        mjai 语义：`pai` 是从手里新加进去的那张，`consumed` 是**已有的刻子**。
        加杠必然来自"碰"（碰时已记 consumed 2 张），所以这里只补记 2 张——
        否则同一种牌被记 2(碰) + 3(加杠) = 5 张，牌池直接爆掉：
          · akochan 报 tehai_ana.cpp:194 assert(num<=15)
          · libriichi 报 attempt to witness the fifth X
        实锤（r57.6，21365_g21）：`pon S consumed[S,S]` + `kakan S
        consumed[S,S,S]` ⇒ S 记 6 张 ⇒ 该局 assert、覆盖率 29.8%；
        改 2 张后牌池回到 4 张。
        """
        pos = pno
        if mjai_idx(code) is None:
            return
        self._emit({'type': 'kakan', 'actor': pos, 'pai': code,
                    'consumed': [code, code]})
        self._after_meld(pos)
        self.warn('加杠 consumed 记 2 张（原碰刻子）；原张是否含赤5 不可知，用普通5 占位')

    def on_ankan(self, pno, code):
        """★暗杠是独立行（"玩家N暗杠: 东"），不走 on_meld★
        暗杠四张概率上全是同一种牌，若非赤5 则 consumed = [code]×4；
        若杠的是 5，可能含赤5，用普通5 占位并记账。"""
        pos = pno
        if mjai_idx(code) is None:
            return
        self._emit({'type': 'ankan', 'actor': pos,
                    'consumed': [code, code, code, code]})
        self._after_meld(pos)
        if mjai_idx(code) in (4, 13, 22):     # 5万/5筒/5条
            self.warn('暗杠的是5，原张是否含赤5 不可知，用普通5 占位')

    # ---- 立直 ----
    def on_reach(self, pno):
        pos = pno
        if self.riichi[pno]:
            return
        self.riichi[pno] = True
        self._emit({'type': 'reach', 'actor': pos})
        self._emit({'type': 'reach_accepted', 'actor': pos})
        self.warn('reach 与 reach_accepted 连发（日志只记"宣告立直"）')

    def on_reach_wind(self, wind_cn):
        off = WIND_OFF.get(wind_cn)
        if off is None:
            return
        for pno in sorted(range(self.n)):
            if (pno - self.dealer_no) % self.n == off:
                self.on_reach(pno)
                return
        self.warn('立直风位 %s家 无法映射到玩家号' % wind_cn)

    # ---- 宝牌 ----
    def on_dora(self, codes):
        for c in codes:
            if c in self.dora_seen:
                continue
            self.dora_seen.append(c)
            if len(self.dora_seen) > 1:
                self._emit({'type': 'dora', 'dora_marker': c})

    # ---- 和了 ----
    def on_hora(self, pno, way, code):
        pos = pno
        if way == '自摸':
            target = pos
            if not self.drew_this_turn[pos]:
                self.drew_this_turn[pos] = True
                self._emit({'type': 'tsumo', 'actor': pos, 'pai': code})
        else:
            target, _ = self._call_source(pos)
            if target is None:
                target = (pos + 1) % self.n
                self.warn('荣和炮手不可知: 玩家%d %s，target 占位 %d'
                          % (pno, code, target))
        self._emit({'type': 'hora', 'actor': pos, 'target': target, 'pai': code})
        self.warn('hora 缺 yakus/fu/点数（日志无役种信息），打点复盘失真')
        self.ended = True

    # ---- 收尾 ----
    def finalize(self):
        if not self.ended:
            self._emit({'type': 'ryukyoku', 'reason': 'exhaustive'})
            self.warn('未见和牌标记，按荒牌流局收尾（日志不区分九种九牌）')
        self._emit({'type': 'end_kyoku'})
        st = self.events[self.start_index]
        st['dora_marker'] = (self.dora_seen[0] if self.dora_seen else '1m')
        if not self.dora_seen:
            self.warn('开局宝牌指示牌未知，dora_marker 占位 1m')
        # ---- 手牌：13 张直接用；14 张（我做庄已摸牌）需扣掉那张 ----
        if not self.hand_tiles:
            self.warn('无首帧手牌快照，tehais 全为 ?（对我方建议影响最大）')
            return
        t = list(self.hand_tiles)
        if len(t) == 14:
            extra = None
            if self.synth_tsumo:
                extra = self.synth_tsumo[1]
            if extra and extra in t:
                t.remove(extra)
            elif extra and mjai_idx(extra) is not None:
                for x in t:                    # 赤5 归一后匹配
                    if mjai_idx(x) == mjai_idx(extra):
                        t.remove(x)
                        break
                else:
                    t = t[:13]
                    self.warn('首帧 14 张且扣不出摸牌张，截前 13 张')
            else:
                t = t[:13]
                self.warn('首帧 14 张且无摸牌记录，截前 13 张')
        if len(t) == 13:
            self.tehais_me = t
            st['tehais'][self.me] = t
        else:
            self.warn('首帧手牌 %d 张，tehais 仍为 ?' % len(t))


# ---------------- 扫描：日志 -> [GameSpec] ----------------
def scan_replay(path):
    try:
        d = json.load(io.open(path, encoding='utf-8'))
    except Exception as e:
        print('[skip] %s 读取失败: %s' % (os.path.basename(path), e))
        return []
    ev = d.get('events') or []
    # ★r57.64★ 真实点数来源：score_history 的 new_round 条目（按时间序）。
    # 与 RE_INIT 一一对应（实测 10 spec / 10 new_round，且 honba 逐局对齐）。
    _nr = [x for x in (d.get('score_history') or [])
           if isinstance(x, dict) and x.get('tag') == 'new_round']
    _nr_used = set()

    def _take_nr(idx, honba):
        """取第 idx 局对应的 new_round，**必须 honba 相等**才算数。

        允许 ±1 的偏移容忍：实测有两种残局
          · session 从半局开始 ⇒ score_history 多一条（如 nr 首个 honba=1）
          · 最后一局没有 hule ⇒ score_history 少一条
        严格按序号取会让整个 session 全部错位（而且看不出来）；
        加 ±1 窗口后这两种情况都能救回来，且 honba 相等仍是硬校验。
        优先级：正位 → 前一条 → 后一条；都不行就返回 None（宁可占位）。
        """
        for off in (0, -1, 1):
            j = idx + off
            if (0 <= j < len(_nr) and j not in _nr_used
                    and int(_nr[j].get('honba', -1)) == int(honba)):
                _nr_used.add(j)
                return _nr[j]
        return None

    specs = []
    cur = None
    # ★宝牌指示牌必须**每局清空**★：日志里 "Dora指示牌: X" 有两种形态
    #   · ActionNewRound 时的新局指示牌（在"对局初始化"之前出现）
    #   · 杠后翻出的追加指示牌（在"对局初始化"之后）
    # 初版用 prev_dora_set + pending 跨局携带 ⇒ 上一局的牌漏进下一局，
    # 直接造成"同一张牌出现 5 次"的假红。改为：初始化时清空，只认本局内。
    pending_dora = []
    resync_skip = False        # 断线重连后的重放窗口：丢弃牌事件直到下一局
    _pending_red = None        # wire 层声明的赤5（等下一次同点数 dahai 回填）

    for e in ev:
        det = e.get('details')
        msg = det.get('message') if isinstance(det, dict) else str(det)
        if not isinstance(msg, str):
            msg = str(msg)

        if RE_RESYNC.search(msg):
            resync_skip = True
            if cur is not None:
                cur.notes.append('本局含断线重连重放，已丢弃重放段的事件')
            continue

        m = RE_INIT.search(msg)
        if m:
            resync_skip = False          # 新局开始，重放窗口结束
            npg = int(m.group(1))
            seat_raw = m.group(6)
            hint = int(seat_raw) if seat_raw.isdigit() else None
            # 取本局对应的 new_round 点数（honba 相等才认，见 _take_nr）
            _rec = _take_nr(len(specs), m.group(4))
            _sc = _rec.get('scores') if _rec else None
            cur = GameSpec(npg, int(m.group(2)), BAKAZE.get(m.group(3), 'E'),
                           int(m.group(4)), int(m.group(5)), hint,
                           len(specs) + 1, scores=_sc)
            specs.append(cur)
            if _sc is None:
                cur.notes.append('scores 占位 25000（score_history 未对上）')
            if hint is None:
                cur.notes.append('init 行座位=待定')
            else:
                cur.notes.append('init 行自称座位=%d（可能不可信）' % hint)
            if pending_dora:
                cur.add('dora', list(pending_dora))     # 本局起始指示牌
                pending_dora = []
            _pending_red = None          # 新局：清掉跨局残留的赤5 待回填
            continue

        if cur is None:
            # 尚未进入任何一局（对局开始前）——只可能有本局起始指示牌
            md = RE_DORA.search(msg)
            if md:
                try:
                    pending_dora = compact_codes(md.group(1))
                except ValueError:
                    pass
            continue

        # ★重放窗口：断线重连后程序会按 syncGame 的 actions 把历史动作再打一遍，
        # 这些行格式与真实动作完全一样 ⇒ 必须在入口处整体丢弃，否则一局里
        # 会出现 8 张同名牌（"超过 4 次"假红，且暗手回放必崩）。★
        if resync_skip:
            continue

        # 记住最近一次手牌（判"指示牌与手里冲突"用）
        mhr = RE_HAND_RAW.search(msg)
        if mhr:
            try:
                cur.last_snap_codes = compact_codes(mhr.group(1))
            except ValueError:
                pass

        mh = RE_HAND_SNAP.search(msg)
        if mh and cur.snap_raw is None:
            raw = mh.group(2)
            try:
                codes = compact_codes(raw)
            except ValueError as ex:
                cur.notes.append('首帧手牌无法解析(%s): %r' % (ex, raw))
                codes = None
            if codes is not None:
                cur.snap_raw = raw
                cur.snap_tiles = codes
                if count_red(raw):
                    cur.notes.append('首帧手牌含赤5 %d 张' % count_red(raw))
            continue

        # ★2026-10-26：先试带牌面的旧格式；命中即走，不再看裸格式。
        # 四个和牌分支共用同一条 ended 守卫：断线重连会把上一局的和牌行按
        # syncGame 的 actions 再打一遍（实测 20261025_003204_g18/g16），
        # 此时 cur 已 ended —— 再收一条就是「同一局两个和牌事件」。
        mw = RE_WIN_OTHER_TILE.search(msg)
        if mw:
            if cur.ended:
                cur.notes.append('重复/迟到和牌（本局已收尾，丢弃）: %r' % msg[:60])
            else:
                try:
                    cs = compact_codes(mw.group(3))
                except ValueError:
                    cs = []
                if len(cs) == 1:
                    cur.add('hora', int(mw.group(1)), mw.group(2), cs[0])
                else:
                    cur.notes.append('和牌牌面无法解析: %r' % msg[:60])
            continue

        mw = RE_WIN_ME_TILE.search(msg)
        if mw:
            if cur.ended:
                cur.notes.append('重复/迟到和牌（本局已收尾，丢弃）: %r' % msg[:60])
            else:
                try:
                    cs = compact_codes(mw.group(2))
                except ValueError:
                    cs = []
                if len(cs) == 1:
                    cur.add('hora', -1, mw.group(1), cs[0])   # -1 = 我
                else:
                    cur.notes.append('我方和牌牌面无法解析: %r' % msg[:60])
            continue

        # 新格式（无牌面）：只标记「本局已和牌」，牌面留 ?。
        # 为什么不能省：省了就是把 197 局和牌当荒牌流局， regret 评估
        # 会把「赢的局」当成没打完，结论全错。
        # ★必须挡在 ended 之后★：断线重连会把上一局的和牌行再打一遍，
        # 此时 cur 已 ended，再放一条 hora 进来就是「同一局两个和牌事件」，
        # 位置还是错的（实测 20261025_003204_g16）。
        mw = RE_WIN_OTHER.search(msg)
        if mw:
            if cur.ended:
                cur.notes.append('重复/迟到和牌（已流局，丢弃）: %r' % msg[:60])
            else:
                cur.add('hora', int(mw.group(1)), mw.group(2), '?')
                cur.notes.append('新格式和牌（无牌面）: %r' % msg[:60])
            continue

        mw = RE_WIN_ME.search(msg)
        if mw:
            if cur.ended:
                cur.notes.append('重复/迟到和牌（已流局，丢弃）: %r' % msg[:60])
            else:
                cur.add('hora', -1, mw.group(1), '?')   # -1 = 我
                cur.notes.append('新格式我方和牌（无牌面）: %r' % msg[:60])
            continue

        md = RE_DRAW_ME.search(msg)
        if md:
            c = cn_tile(md.group(1))
            if c:
                cur.add('draw', c)
            continue

        # ★wire 层的赤5 形态（必须抢在 RE_DISCARD 之前记下来）★
        # 例：「已排队出牌请求（seq=65304 tile=0m moqie=False reach=False）
        #      （按手牌真实形态发送：分析层 5m → wire 0m）」
        # → 记 '5mr'，等下一条同点数的 "玩家N出牌: 5万" 用它回填。
        _wr = RE_WIRE_WAKA.search(msg)
        if _wr and _wr.group(1) == '0':
            _pending_red = '5' + _wr.group(2) + 'r'
            continue

        mo = RE_DISCARD.search(msg)
        if mo:
            c = cn_tile(mo.group(2))
            if c:
                # 赤5 回填：wire 说这张是 0m/0p/0s，且点数一致 ⇒ 用赤形态。
                # 只在「同点数」时替换，绝不跨点数乱套。
                if (_pending_red and c == _pending_red[:2]
                        and c[0] == '5'):
                    c = _pending_red
                _pending_red = None
                cur.add('dahai', int(mo.group(1)), c)
            continue

        mm = RE_MELD.search(msg)
        if mm:
            cur.add('meld', int(mm.group(1)), mm.group(2))
            continue

        mag = RE_ADDGANG.search(msg)
        if mag:
            c = cn_tile(mag.group(2))
            if c:
                cur.add('kakan', int(mag.group(1)), c)
            continue

        man = RE_ANKAN.search(msg)
        if man:
            c = cn_tile(man.group(2))
            if c:
                cur.add('ankan', int(man.group(1)), c)
            continue

        mrw = RE_RIICHI_WIND.search(msg)
        if mrw:
            cur.add('reach_wind', mrw.group(1))
            continue

        if RE_RIICHI_ME.search(msg):
            cur.add('reach_me')
            continue

        mdd = RE_DORA.search(msg)
        if mdd:
            try:
                cs = compact_codes(mdd.group(1))
            except ValueError:
                cur.notes.append('Dora 指示牌无法解析: %r' % mdd.group(1))
                cs = []
            if cs:
                # ★归属判据（实测踩坑，硬证据在 20261025 那局）★
                # 日志里 "Dora指示牌: X" 出现在 "对局初始化" **之前**约 9 行，
                # 它属于**下一局**，不属于当前这一局。
                # 硬证据：6394 "手牌: …6z"（我方末手牌含发）与
                #         6395 "Dora指示牌: 6z" 在同局并存 ——
                #         同一张实体牌既在我手上又是指示牌，物理不可能。
                #
                # 判据（三重，按可靠性排序）：
                #   ① 已和牌/流局 ⇒ 之后的不归本局
                #   ② 本局指示牌数已达 1+杠数 ⇒ 不归本局
                #   ③ ★该牌此刻出现在我方最近的手牌快照里 ⇒ 不归本局★
                #      ③ 是最硬的一条（物理冲突），且能覆盖"无杠无和牌"的情况。
                conflict = (cur.last_snap_codes is not None
                            and phys_key(cs[0]) in
                            {phys_key(x) for x in cur.last_snap_codes})
                if (not cur.ended) and \
                        len(cur.dora_seen) < 1 + cur.kan_count and \
                        not conflict:
                    cur.add('dora', cs)
                else:
                    pending_dora = cs
                    if conflict:
                        cur.notes.append(
                            '指示牌 %s 与末手牌冲突 ⇒ 判为下一局的' % cs[0])
            continue

        if RE_GAME_END.search(msg):
            cur.add('end')
            cur = None
            continue

    reassign_kyoku(specs)
    return specs


def reassign_kyoku(specs):
    """★Bug-1 修复★：kyoku 必须是「巡内局号 1-4」，不能是会话内全局局号。
    akochan selector.cpp 算 kyoku_mod = kyoku_first + bakaze*4 + kyoku - 1 后
    断言 oyaid - kyoku_mod + 12 >= 0，全局局号 >9 必 abort（219/405 局崩在这）。
    从每局 已知的 场风/绝对庄家/本场 推导，规则：
      1. 新 match 起点（任一）：会话首局；场风倒退；庄家回跳到本 match 起始庄
         且 honba=0
      2. 场风前进（东→南）= 同一 match 进下一轮，kyoku 重置 1
      3. honba>0 = 上一局的重复（连庄），kyoku 与上局相同
      4. 同场风 honba=0 正常轮转 = kyoku+1；轮转超 4 / 庄家异常跳变 ⇒ 新 match
    与 .workbuddy/tools/patch_kyoku.py 同一套状态机（那份管存量，这份管增量）。"""
    order = ['E', 'S', 'W', 'N']
    match_start_dealer = None
    prev = None
    for i, spec in enumerate(specs):
        bakaze, dealer, honba = spec.bakaze, spec.dealer, spec.honba
        if prev is None:
            kind = 'new_match'
        elif bakaze != prev.bakaze:
            step = (order.index(bakaze) - order.index(prev.bakaze)) % 4
            kind = 'next_round' if step == 1 else 'new_match'
            if kind == 'new_match' and honba > 0:
                spec.notes.append('kyoku推导: 场风倒退但 honba=%d>0，按新 match' % honba)
        elif honba > 0:
            kind = 'renchan'
            if dealer != prev.dealer:
                spec.notes.append('kyoku推导: honba=%d>0 但庄家 %d != 上局庄家 %d'
                                  % (honba, dealer, prev.dealer))
        elif dealer == match_start_dealer and dealer != prev.dealer:
            kind = 'new_match'
        elif dealer == (prev.dealer + 1) % 4 and prev.kyoku < 4:
            kind = 'next_kyoku'
        else:
            kind = 'new_match'
            spec.notes.append('kyoku推导: 同场风庄家 %d→%d 跳变且 honba=0，判新 match'
                              % (prev.dealer, dealer))
        if kind == 'new_match':
            match_start_dealer = dealer
            spec.kyoku = 1
        elif kind == 'next_round':
            spec.kyoku = 1
            if dealer != match_start_dealer:
                spec.notes.append('kyoku推导: 场风前进但庄家 %d != match 起始庄 %d'
                                  % (dealer, match_start_dealer))
        elif kind == 'renchan':
            spec.kyoku = prev.kyoku
        else:
            spec.kyoku = prev.kyoku + 1
        prev = spec


def build_game(spec, my_seat):
    """在给定座位假设下回放。my_seat = 绝对玩家号。"""
    g = GameBuilder(spec, my_seat)
    g.emit_start()
    g.hand_snap = spec.snap_raw
    g.hand_tiles = spec.snap_tiles
    for op in spec.ops:
        k = op[0]
        if k == 'draw':
            g.on_tsumo_me(op[1])
        elif k == 'dahai':
            g.on_dahai(op[1], op[2])
        elif k == 'meld':
            g.on_meld(op[1], op[2])
        elif k == 'kakan':
            g.on_kakan(op[1], op[2])
        elif k == 'ankan':
            g.on_ankan(op[1], op[2])
        elif k == 'reach_wind':
            g.on_reach_wind(op[1])
        elif k == 'reach_me':
            g.on_reach(g.my_seat_no)
        elif k == 'hora':
            pno = g.my_seat_no if op[1] == -1 else op[1]
            g.on_hora(pno, op[2], op[3])
        elif k == 'dora':
            g.on_dora(op[1])
        elif k == 'seat_fix':
            pass          # 只作诊断，不参与（座位由数据反解）
        elif k == 'end':
            g.finalize()
    if not g.events or g.events[-1]['type'] != 'end_kyoku':
        g.finalize()
    return g


# ---------------- 不变式体检 ----------------
def hand_replay_errors(g):
    """★暗手回放★：从 tehais 沿事件流推进我方暗手。
    返回 dict：
      hard_take  副露/出牌时**张数**都对不上（真错，说明转换丢了事件）
      hard_count 张数不变式破坏次数（真错）
      soft_take  牌**身份**对不上但张数守恒（数据采样缺陷，仅 WARN）
      first_hard / first_soft 首条描述

    判据（与主程序同口径，见项目记忆"张数不变式＝唯一真相"）：
      · 摸牌 concealed +1
      · 副露：被鸣那张来自河里不进暗手，其余从暗手扣
      · 出牌必须能在手里找到
      · ★出牌后 concealed + Σ副露牌数 == 13 + 杠数★

    ★这里踩过四个坑，全记下来★
      1. 别用 "concealed == 13 - 2×副露数"：那只对吃/碰成立，杠是 3/4 张。
         正确形式必须把**副露自己的牌数**加回去。
      2. 别在"副露扣手"之后再比"出牌后张数"——副露那一步已经改过 concealed，
         期望值必须用**出牌这一刻**的累计副露。
      3. ★赤5 必须独立记账★：日志里 5s 与 5sr 是**两张不同的实体牌**，同一局
         可以同时出现（实测：连吃两次 4s，一次用 5sr 一次用 5s）。只按
         mjai_idx（34 种）做 Counter 会扣不动第二张 ⇒ 改用 phys_key。
      4. ★身份 ≠ 张数，必须分级★：实测有局副露"用 5sr+6s 吃 4s"，而当时手牌
         快照是 `...446s...`（有 4s 有两个、6s、**没有 5s**）——数量对、身份不对。
         这是**日志采样缺陷**（副露瞬间手牌快照没刷新），不是转换错误。
         若一律判 ERR，会把"数据本身的瑕疵"记到转换器头上 ⇒ 降级为 WARN。
    """
    res = {'hard_take': 0, 'hard_count': 0, 'soft_take': 0,
           'first_hard': None, 'first_soft': None}
    if not g.tehais_me:
        return res
    me = g.me
    hand = Counter(phys_key(x) for x in g.tehais_me)
    meld_tiles = 0
    kans = 0

    # ★未知摸牌的占位键★：`tsumo.pai == '?'` 表示"确实摸了一张，但不知道
    # 是什么"。张数不变式要求暗手 +1，而牌池守恒要求不能凭空指定具体牌
    # （否则同一张牌在 tehais 里已有、又被"摸到"一次 ⇒ libriichi 报第五张）。
    # 折中：用一个只在本函数内存在的占位键记账，绝不写进事件流。
    UNKNOWN = '\x00unknown'

    def _consume(code, ctx):
        """从暗手扣一张。返回 'ok' / 'soft'（身份不符但扣了别的）/ 'hard'。

        扣牌优先级：① 同实体身份 ② 同 34 种身份（赤/非赤互换）
        ③ **未知摸牌占位**（这是"刚摸进来的那张"，出掉它最合理，且
           不会误伤已验证的手牌身份）④ 任意一张（soft）。
        """
        key = phys_key(code)
        if hand[key] > 0:
            hand[key] -= 1
            return 'ok'
        j = mjai_idx(code)
        alt = [x for x in hand if x != key and mjai_idx(x) == j and hand[x] > 0]
        if alt:
            hand[alt[0]] -= 1
            return 'ok'
        if hand[UNKNOWN] > 0:
            hand[UNKNOWN] -= 1
            return 'ok'          # 身份未知的那张，扣掉不算 soft
        # 身份完全对不上 —— 看还有没有"任意一张"可扣（张数是硬约束）
        others = [x for x in hand if hand[x] > 0]
        if others:
            hand[others[0]] -= 1
            if res['first_soft'] is None:
                res['first_soft'] = '%s 需 %s，手里没有（扣了 %s，张数守恒）' \
                    % (ctx, code, others[0])
            res['soft_take'] += 1
            return 'soft'
        if res['first_hard'] is None:
            res['first_hard'] = '%s 需 %s，但手里已空' % (ctx, code)
        res['hard_take'] += 1
        return 'hard'

    for e in g.events:
        ty = e['type']
        if e.get('actor') != me:
            continue
        if ty == 'tsumo':
            p = e.get('pai')
            if p in (None, '?'):
                hand[UNKNOWN] += 1          # 张数要算，身份不知道
            else:
                hand[phys_key(p)] += 1
        elif ty in ('chi', 'pon', 'kan', 'daiminkan', 'ankan', 'kakan'):
            allt = meld_all_tiles(e)
            k = meld_hand_contrib(e)
            for c in _take(allt, k):
                _consume(c, '副露 %s' % ty)
            if ty in ('chi', 'pon'):
                meld_tiles += 3
            elif ty in ('daiminkan', 'ankan'):
                meld_tiles += 4
                kans += 1
            elif ty == 'kakan':
                meld_tiles += 1
                kans += 1
        elif ty == 'dahai':
            st = _consume(e['pai'], '出牌')
            got = sum(hand.values()) + meld_tiles
            want = 13 + kans
            if got != want:
                res['hard_count'] += 1
                if res['first_hard'] is None:
                    res['first_hard'] = ('出牌后 暗手%d+副露%d=%d，应为 %d(13+杠%d)'
                                         % (sum(hand.values()), meld_tiles,
                                            got, want, kans))
    return res


def phys_key(code):
    """★实体牌身份（37 种）★：用于牌山守恒计数。

    项目里 mjai_idx() 把赤5 归并到普通5 的 34 种身份——那是给"牌效/向听"用的。
    但**牌山守恒必须按实体牌算**：日麻是 34 种 × 4 = 136 张，其中 5万/5筒/5条
    里各有一张是赤5，所以实体上共 37 种着色。拿 34 种口径做守恒会得出
    "5筒出现 5 张" 的假红（实测：4 张普通5筒打出 + 1 张赤5筒被吃 = 5）。
    """
    if len(code) == 3 and code[1] in 'mps' and code[2] == 'r':
        return code                     # 5mr/5pr/5sr：赤5 独立身份
    return code


def check_invariants(g):
    issues = []
    me = g.me
    # A 牌山守恒（★按实体牌 phys_key 计数，见上面的说明★）
    seen = Counter(phys_key(c) for c in g.dora_seen)
    for e in g.events:
        ty = e['type']
        if ty == 'dahai':
            seen[phys_key(e['pai'])] += 1
        elif ty in ('chi', 'pon', 'kan', 'daiminkan', 'ankan', 'kakan'):
            for c in _take(meld_all_tiles(e), meld_hand_contrib(e)):
                seen[phys_key(c)] += 1
        elif ty == 'hora' and e.get('target') == e.get('actor'):
            seen[phys_key(e['pai'])] += 1
    over = {k: v for k, v in seen.items() if v > 4}
    if over:
        issues.append(('ERR', '同一张实体牌出现超过 4 次: %s' % over))
    # B 暗手回放
    if not g.tehais_me:
        issues.append(('WARN', '无可用首帧手牌，跳过暗手回放'))
    else:
        hr = hand_replay_errors(g)
        if hr['hard_take']:
            issues.append(('ERR', '暗手回放失败 %d 处：%s'
                           % (hr['hard_take'], hr['first_hard'])))
        if hr['hard_count']:
            issues.append(('ERR', '张数不变式破坏 %d 处：%s'
                           % (hr['hard_count'], hr['first_hard'])))
        if hr['soft_take']:
            issues.append(('WARN', '暗手牌身份不符 %d 处（张数守恒，属日志'
                                   '副露瞬间快照未刷新）: %s'
                           % (hr['soft_take'], hr['first_soft'])))
    # C 巡次方向
    acts = [e['actor'] for e in g.events if e['type'] == 'dahai']
    if len(acts) >= 6:
        fwd = sum(1 for a, b in zip(acts, acts[1:]) if b == (a + 1) % g.n)
        tot = len(acts) - 1
        rate = fwd / tot * 100
        issues.append((('INFO' if rate >= 55 else 'WARN'),
                       '出牌顺时针吻合 %d/%d = %.0f%%%s'
                       % (fwd, tot, rate, '' if rate >= 55
                          else '（座位/朝向可疑）')))
    hidden = sum(1 for e in g.events
                 if e['type'] == 'tsumo' and e.get('pai') == '?')
    if hidden:
        issues.append(('INFO', '他家暗摸(pai="?") %d 次（日志无他家摸牌）' % hidden))
    return issues


def pick_seat(spec):
    """★用数据反解座位★：4 个候选各回放一遍，取暗手回放错误最少的。
    座位错位必然导致"出牌不在手里" ⇒ 这个判据非常硬。
    平票时优先 init 行的自称座位（再退化为 0）。"""
    cands = list(range(spec.n))
    if spec.seat_hint in cands:
        cands.remove(spec.seat_hint)
        cands.insert(0, spec.seat_hint)
    best = None
    for seat in cands:
        g = build_game(spec, seat)
        hr = hand_replay_errors(g)
        # 座位判据：硬错（张数/取不到）权重最高；软错（身份不符）只作次级排序
        score = hr['hard_take'] * 100 + hr['hard_count'] * 100 + hr['soft_take']
        if best is None or score < best[0]:
            best = (score, seat, g)
        if score == 0:
            break
    return best          # (score, seat, game)


# ---------------- 去重 ----------------
def dedup_sessions(paths):
    """replay 是**累积快照**：同一 session_start 的多个文件是逐渐延长的导出。
    按 session_start 取事件数最大那份，否则同一手被统计多次。"""
    by_sess = {}
    for f in paths:
        try:
            d = json.load(io.open(f, encoding='utf-8'))
        except Exception:
            continue
        sess = d.get('session_start') or f
        nev = len(d.get('events') or [])
        prev = by_sess.get(sess)
        if prev is None or nev > prev[1]:
            by_sess[sess] = (f, nev)
    return sorted(v[0] for v in by_sess.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--game', type=int, default=0, help='只跑第 N 场（1 起）')
    ap.add_argument('--check', action='store_true', help='只体检不落盘')
    ap.add_argument('--out', default=os.path.join(ROOT, 'logs', 'mjai'))
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()

    reps = dedup_sessions(sorted(glob.glob(os.path.join(LOGS, 'replay_*.json'))))
    print('去重场次: %d' % len(reps))
    if args.game:
        if not (1 <= args.game <= len(reps)):
            print('--game 超范围（1..%d）' % len(reps))
            return 2
        reps = [reps[args.game - 1]]
    elif args.limit:
        reps = reps[-args.limit:]

    tot_specs = tot_events = 0
    err_total = warn_total = ok_games = 0
    seat_stat = Counter()
    for si, path in enumerate(reps, 1):
        base = os.path.basename(path)
        # ★tag 必须全局唯一★：同一天往往有好几份 replay 文件（每个 session 一份），
        # 只按"日期_g局号"命名会互相覆盖（实测 405 局只落出 90 个文件）。
        # 用 replay 文件名里的 HHMMSS 段把它区分开。
        if base.startswith('replay_') and len(base) >= 20:
            stamp = base[7:21]                  # 20261021_092138
        else:
            stamp = os.path.splitext(base)[0]
        specs = scan_replay(path)
        if not specs:
            print('  [%2d/%2d] %-14s 无对局初始化行' % (si, len(reps), base))
        for gi, spec in enumerate(specs, 1):
            tot_specs += 1
            score, seat, g = pick_seat(spec)
            tot_events += len(g.events)
            issues = check_invariants(g)
            errs = [m for lv, m in issues if lv == 'ERR']
            warns = [m for lv, m in issues if lv == 'WARN']
            infos = [m for lv, m in issues if lv == 'INFO']
            err_total += len(errs)
            warn_total += len(warns) + len(g.warnings)
            if not errs:
                ok_games += 1
            seat_stat['hint=%s->用%d' % (spec.seat_hint, seat)] += 1
            tag = '%s_g%02d' % (stamp, gi)
            print('  [%2d/%2d] %-14s 事件=%-4d 座位 %s->%d %s'
                  % (si, len(reps), tag, len(g.events),
                     spec.seat_hint, seat,
                     ('ERR(%d)' % len(errs)) if errs else 'OK'))
            for m in errs:
                print('      !! %s' % m)
            if args.verbose:
                for m in g.warnings:
                    print('      ~ %s' % m)
                for m in warns:
                    print('      ~ [inv] %s' % m)
                for m in infos:
                    print('      i %s' % m)
            if not args.check:
                os.makedirs(args.out, exist_ok=True)
                fp = os.path.join(args.out, 'mjai_%s.mjson' % tag)
                with io.open(fp, 'w', encoding='utf-8') as fh:
                    for e in g.events:
                        fh.write(json.dumps(e, ensure_ascii=False) + '\n')
                meta = {
                    'source': base, 'game': gi,
                    'num_events': len(g.events),
                    'seat_hint_from_log': spec.seat_hint,
                    'seat_resolved': seat,
                    'my_mjai_pos': g.me,
                    'my_seat_no': g.my_seat_no,
                    'dealer_no': g.dealer_no,
                    'bakaze': g.bakaze, 'kyoku': g.kyoku,
                    'honba': g.honba, 'kyotaku': g.kyotaku,
                    'dora_indicators': g.dora_seen,
                    'hand_snapshot_raw': g.hand_snap,
                    'tehais_me': g.tehais_me,
                    'warnings': g.warnings,
                    'invariant_errors': errs,
                    'invariant_warnings': warns,
                    'invariant_info': infos,
                    'parse_notes': spec.notes,
                }
                with io.open(fp[:-6] + '.meta.json', 'w',
                             encoding='utf-8') as mf:
                    json.dump(meta, mf, ensure_ascii=False, indent=2)
    print()
    print('合计: %d 场 / %d 局 / %d 事件 | 无错局 %d | ERR=%d WARN=%d'
          % (len(reps), tot_specs, tot_events, ok_games, err_total, warn_total))
    if seat_stat:
        moved = sum(v for k, v in seat_stat.items()
                    if k.split('->用')[0] != 'hint=' + k.split('->用')[1])
        print('座位反解: %d 局中 %d 局与日志自称不同（日志座位不可信的直接证据）'
              % (tot_specs, moved))
    print('(体检模式，未落盘)' if args.check else ('输出目录: %s' % args.out))
    return 0 if err_total == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
