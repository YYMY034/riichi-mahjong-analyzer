# -*- coding: utf-8 -*-
"""
危险度引擎 · 离线重放校准(2026-10-21)

目的:回答"预测别人要什么牌准不准"。做法不是看日志里现成的少数几条预警,
而是把历史对局**每一张我打出的牌**都还原出当时的公开局面,喂回**真引擎**
(CompleteMahjongRecordEnhancedGUI._danger_against / _mc_get_tables),
得到"引擎当时会给出的危险度",再与**实际结果(有没有被荣和)**对账。

关键事实(决定了这套还原可行):
  · MC 采样表种子 = crc32(公开信息快照)  ⇒ 只要公开局面还原对,离线算出的
    表与线上**逐字节一致**(_mc_state_key 刻意不含我的手牌)。
  · 危险度 = round(MC荣和概率 × 形状偏差 × 33),或回落启发式。

必须先跑 --mode validate:用日志里已有的"危险度N/10"反查还原保真度。
还原不准 ⇒ 后面所有数字作废。
"""
import os
import re
import io
import sys
import json
import glob
import time
import argparse
import importlib.util
import collections

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
sys.path.insert(0, ROOT)

# 全角字符一律用 chr() 构造 —— 直接写字面量会被输入侧规范化吃掉
FW_COLON = chr(0xFF1A)
FW_BAR = chr(0xFF5C)
FW_LP = chr(0xFF08)
COLON_CLS = '[%s:]' % FW_COLON
BAR_CLS = '[%s|]' % FW_BAR
LP_CLS = '[%s(]' % FW_LP


def load_engine():
    path = os.path.join(ROOT, '日麻记牌器增强版.py')
    spec = importlib.util.spec_from_file_location('zsmj_src', path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['zsmj_src'] = mod
    spec.loader.exec_module(mod)
    # ⚠️ 必须立刻隔离,否则污染实盘 logs/auto_debug_*.log
    mod.auto_diag = lambda *a, **k: None
    return mod


MOD = load_engine()
GUI = MOD.CompleteMahjongRecordEnhancedGUI
MahjongTile = MOD.MahjongTile
MahjongTurnManager = MOD.MahjongTurnManager

SUIT_CN = {'万': 'man', '筒': 'pin', '条': 'sou'}
HONOR_CN = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}
SUIT_CODE = {'m': 'man', 'p': 'pin', 's': 'sou', 'z': 'honor'}
SEAT_CN = {0: '东', 1: '南', 2: '西', 3: '北'}
SEAT_POS = {0: 'east', 1: 'south', 2: 'west', 3: 'north'}
CN_SEAT = {'东': 0, '南': 1, '西': 2, '北': 3}
WIND_IDX = {'东': 0, '南': 1, '西': 2, '北': 3}
POS_BY_WIND = ['east', 'south', 'west', 'north']

# ★关键★ 雀魂绝对座位号**随庄家轮转**:abs seat 的方位 = (abs - dealer) 的
# 风序。实测 2026-10-21 09:06 局:`庄家: 座位2` 而自风[南] ⇒ 我=abs3
# (2→东、3→南、0→西、1→北)。按恒等映射(0=东)还原会把别家牌河塞进
# "我"的牌河 ⇒ 8条被误判现物、危险度 0(保真度只有 40% 的真凶)。


def pos_name_of(abs_seat, dealer, n=4):
    return POS_BY_WIND[(abs_seat - dealer) % n]


# ---------------------------------------------------------------- 日志正则

RE_HAND_CN = re.compile(r'^(\d)(万|筒|条)$')
RE_PAIR = re.compile(r'(\d+)([mpsz])')
RE_UPDATE = re.compile(r'手牌更新:\s*(\d+)张\s+(.*?)\s*[(（]回合')
RE_DISCARD = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌:\s*(\S+)')
RE_MELD = re.compile(r'🀄 \[雀魂\] 玩家(\d)副露:\s*(\S+)')
RE_RIICHI = re.compile(r'🎯 \[雀魂\]\s*([东南西北])家宣告立直')
RE_HULE = re.compile(r'🎉 玩家(\d)(荣和|自摸)')
# ★直接对账用的格式★ 实测日志为 `🎉 玩家2荣和(役种信息缺失,和牌 4m)` 与
# `🎉 我荣和(...和牌 4p)` —— 旧正则要求"玩家N荣和"紧邻,漏掉"我荣和"。
RE_RON = re.compile('🎉\\s*(?:玩家(\\d)|我)(荣和|自摸)')
RE_WIN_TILE = re.compile('[和]牌\\s*([0-9])([mpsz])')
RE_DANGER = re.compile(
    '🧠 智能分析完成\\s*-\\s*推荐:\\s*(\\S+?)%s🚨\\s*危险%s(上家|下家|对家)'
    '正等这张%s危险度(\\d+)/10' % (BAR_CLS, COLON_CLS, LP_CLS))
RE_NEWROUND = re.compile(r'ActionNewRound -> new_round')
RE_END = re.compile(r'ActionHule -> hule|ActionNoTile -> notile')
RE_MYSEAT_A = re.compile(r'新局状态:\s*my_seat=(\d)')
RE_MYSEAT_B = re.compile(r'座位兜底识别:\s*my_seat\s*=\s*(\d)')
RE_MYSEAT_C = re.compile(r'自风\s*[\[(]\s*([东南西北])\s*[\])]')
RE_SANMA = re.compile(r'场地类型:\s*(3|4)人麻将')
RE_DORA_STAR = re.compile(r'🌟 \[雀魂\] Dora指示牌:\s*(\S+)')
RE_PLAYERCNT = re.compile(r'对局初始化:\s*(3|4)人麻将')


def parse_cn_tile(s):
    if s in HONOR_CN:
        return MahjongTile('honor', HONOR_CN[s])
    m = RE_HAND_CN.match(s)
    if m:
        return MahjongTile(SUIT_CN[m.group(2)], int(m.group(1)))
    if len(s) == 2 and s[0] in '0123456789' and s[1] in 'mpsz':
        return MahjongTile(SUIT_CODE[s[1]], int(s[0]))
    return None


def parse_compact(s):
    out = []
    for digits, suf in RE_PAIR.findall(s or ''):
        suit = SUIT_CODE[suf]
        for d in digits:
            v = int(d)
            if suit == 'honor' and v == 0:
                continue
            out.append(MahjongTile(suit, v))
    return out


def meld_type_of(tiles):
    vals = sorted((t.value if t.value else 5) for t in tiles)
    if len(vals) >= 4:
        return 'kan'
    if len(set(vals)) == 1:
        return 'pon'
    return 'chi'


class Round(object):
    def __init__(self, my_seat, my_wind, is_sanma, dealer, dora):
        self.my_seat = my_seat          # 绝对座位号(与日志"玩家N"一致)
        self.my_wind = my_wind          # 自风(东/南/西/北)
        self.is_sanma = is_sanma
        self.dealer = dealer
        self.dora = list(dora)
        self.discards = collections.defaultdict(list)
        self.melds = collections.defaultdict(list)
        self.hand = []
        self.riichi = set()
        self.obs = []

    @property
    def np(self):
        return 3 if self.is_sanma else 4

    def pos_of(self, abs_seat):
        return pos_name_of(abs_seat, self.dealer, self.np)

    def snapshot(self):
        return {
            'my_seat': self.my_seat,
            'my_wind': self.my_wind,
            'is_sanma': self.is_sanma,
            'dealer': self.dealer,
            'discards': {s: list(v) for s, v in self.discards.items()},
            'melds': {s: [dict(m, tiles=list(m['tiles'])) for m in v]
                      for s, v in self.melds.items()},
            'hand': list(self.hand),
            'riichi': set(self.riichi),
            'dora': list(self.dora),
        }


def iter_segments(msgs, pad=8):
    """按 ActionNewRound..(ActionHule|ActionNoTile) 切局。

    ⚠️ 结算日志(`🎉 玩家N荣和(和牌 4m)`)出现在 `ActionHule -> hule`
    **之后** —— 若一到终止行就封段,结算行全在段外(待牌对账 0 事件)。
    所以终止后再多收 pad 条尾巴。
    """
    segs, cur, close_at = [], None, None
    for i, m in enumerate(msgs):
        if RE_NEWROUND.search(m):
            if cur:
                segs.append(cur)
            cur = [i]
            close_at = None
            continue
        if cur is None:
            continue
        cur.append(i)
        if close_at is None and RE_END.search(m):
            close_at = i + pad
        elif close_at is not None and i >= close_at:
            segs.append(cur)
            cur = None
            close_at = None
    if cur:
        segs.append(cur)
    return segs


def parse_rounds(path, want=('warn', 'mine')):
    ev = json.load(io.open(path, encoding='utf-8'))['events']
    msgs = [((e.get('details') or {}).get('message') or '') for e in ev]
    stamps = [e.get('timestamp', '') for e in ev]
    rounds = []
    for seg in iter_segments(msgs):
        head = [msgs[i] for i in seg[:40]]
        is_sanma = False
        dealer = 0
        my_wind = None
        for h in head:
            mm = RE_SANMA.search(h) or RE_PLAYERCNT.search(h)
            if mm:
                is_sanma = (mm.group(1) == '3')
            if '庄家: 座位' in h:
                try:
                    dealer = int(h.split('座位')[-1].strip()[:1])
                except Exception:
                    pass
            mc = RE_MYSEAT_C.search(h)
            if mc:
                my_wind = mc.group(1)
        if my_wind is None:
            # 兜底:直接从"新局状态 my_seat"拿绝对座位,再反推自风
            for h in head:
                ma = RE_MYSEAT_A.search(h)
                if ma:
                    abs_seat = int(ma.group(1))
                    np0 = 3 if is_sanma else 4
                    my_wind = SEAT_CN[(abs_seat - dealer) % np0]
                    break
        if my_wind is None:
            continue
        np0 = 3 if is_sanma else 4
        my_seat = (dealer + WIND_IDX[my_wind]) % np0
        rd = Round(my_seat, my_wind, is_sanma, dealer, [])
        pending_throw = None
        for k in seg:
            m = msgs[k]
            mt = RE_DORA_STAR.search(m)
            if mt:
                t = parse_cn_tile(mt.group(1)) or (
                    parse_compact(mt.group(1))[:1] or [None])[0]
                if t is not None:
                    rd.dora.append(t)
                continue
            m2 = RE_MYSEAT_B.search(m)
            if m2:
                # 座位锁定修正:同步绝对座位与自风(wind 是方位命名的唯一真相)
                rd.my_seat = int(m2.group(1))
                rd.my_wind = SEAT_CN[(rd.my_seat - rd.dealer) % rd.np]
                continue
            mu = RE_UPDATE.search(m)
            if mu:
                rd.hand = parse_compact(mu.group(2))
                continue
            mm = RE_MELD.search(m)
            if mm:
                seat = int(mm.group(1))
                tiles = parse_compact(mm.group(2))
                if tiles:
                    rd.melds[seat].append({
                        'tiles': tiles, 'type': meld_type_of(tiles),
                        'is_ankan': False,
                        'turn': len(rd.discards.get(seat, [])),
                    })
                continue
            md = RE_DISCARD.search(m)
            if md:
                seat = int(md.group(1))
                t = parse_cn_tile(md.group(2))
                if t is None:
                    continue
                if seat == rd.my_seat and 'mine' in want and len(rd.hand) >= 13:
                    rd.obs.append({'kind': 'mine', 'k': k, 'stamp': stamps[k],
                                   'tile': t, 'snap': rd.snapshot()})
                # ★荣和对账★ 记下"这张牌被切出之前"的局面 —— 引擎给出
                # 推荐时看到的就是它(荣和的那张牌尚未进任何人的牌河)。
                pending_throw = (seat, t, rd.snapshot())
                rd.discards[seat].append(t)
                continue
            mz = RE_RON.search(m)
            if mz:
                win_tile = None
                mw = RE_WIN_TILE.search(m)
                if mw:
                    win_tile = MahjongTile(SUIT_CODE[mw.group(2)],
                                           int(mw.group(1)))
                if win_tile is None and pending_throw is not None:
                    win_tile = pending_throw[1]
                if win_tile is not None:
                    winner = int(mz.group(1)) if mz.group(1) else rd.my_seat
                    src = pending_throw[0] if pending_throw else -1
                    if 'ron' in want:
                        rd.obs.append({
                            'kind': 'ron', 'k': k, 'stamp': stamps[k],
                            'tile': win_tile, 'winner': winner, 'src': src,
                            'is_tsumo': (mz.group(2) == '自摸'),
                            'snap': pending_throw[2] if pending_throw
                            else rd.snapshot(),
                        })
                pending_throw = None
                continue
            mr = RE_RIICHI.search(m)
            if mr:
                # ⚠️"西家"是**风位名**(position name),不是绝对座位号!
                # 必须按庄家轮转换成绝对座位,否则立直集合整体错位。
                rd.riichi.add((rd.dealer + WIND_IDX[mr.group(1)]) % rd.np)
                continue
            mdg = RE_DANGER.search(m)
            if mdg and 'warn' in want:
                t = parse_cn_tile(mdg.group(1))
                if t is not None:
                    rd.obs.append({'kind': 'warn', 'k': k, 'stamp': stamps[k],
                                   'tile': t, 'snap': rd.snapshot(),
                                   'pos_cn': mdg.group(2),
                                   'level': int(mdg.group(3))})
        rd.msgs = msgs
        rd.seg = seg
        for o in rd.obs:
            o['_rd'] = rd
        rounds.append(rd)
    return rounds


def ronned_after(rd, k):
    """这张牌打出去后,是否被别家荣和(同一巡窗口内)。"""
    msgs, seg = rd.msgs, rd.seg
    try:
        pos = seg.index(k)
    except ValueError:
        return False
    for j in range(pos + 1, min(pos + 12, len(seg))):
        m = msgs[seg[j]]
        mh = RE_HULE.search(m)
        if mh:
            return (mh.group(2) == '荣和' and int(mh.group(1)) != rd.my_seat)
        if RE_DISCARD.search(m) or RE_MELD.search(m) or RE_NEWROUND.search(m):
            return False
    return False


# ---------------------------------------------------------------- 引擎侧
def build_engine(snap):
    g = GUI.__new__(GUI)
    g.turn_manager = MahjongTurnManager()
    g.turn_manager.set_player_wind(snap['my_wind'])
    npos = 3 if snap['is_sanma'] else 4
    my_pos = pos_name_of(snap['my_seat'], snap['dealer'], npos)
    g.public_discards = {pos_name_of(s, snap['dealer'], npos): list(v)
                         for s, v in snap['discards'].items()}
    g.public_discards.setdefault(my_pos, [])
    g.player_melds = {pos_name_of(s, snap['dealer'], npos): [dict(m) for m in v]
                      for s, v in snap['melds'].items()}
    g.player_hands = {my_pos: list(snap['hand'])}
    g.riichi_players = set(snap['riichi'])
    g._riichi_turn = {}
    g.current_dora_indicators = list(snap['dora'])
    g.is_sanma = snap['is_sanma']
    g.player_count = 3 if snap['is_sanma'] else 4
    g._win_tiles_cache = {}

    class _MS(object):
        my_seat = snap['my_seat']
    g.majsoul_game_state = _MS()
    return g


def compute_danger(snap, tile, use_mc=True):
    g = build_engine(snap)
    my_pos = g.turn_manager.get_my_position()
    if use_mc:
        try:
            g._mc_get_tables(force=True)
        except Exception:
            pass
    kc = g._get_known_used_counter(my_pos)
    try:
        per = g._evaluate_tile_danger_by_opponent(tile, kc)
    except Exception:
        per = {}
    if not per:
        return 0, '', {}
    best = max(per, key=lambda p: per[p])
    return per[best], g._rel_pos_cn(best), per


def _all_kinds(g):
    try:
        return list(g._all_tile_kinds())
    except Exception:
        out = []
        for suit in ('man', 'pin', 'sou'):
            for v in range(1, 10):
                out.append(MahjongTile(suit, v))
        for v in range(1, 8):
            out.append(MahjongTile('honor', v))
        return out


def measure_ron_ranking(snap, winner_pos, use_mc=True):
    """对**某个对手**把 34 种牌全过一遍,返回 {(suit,value): danger}。

    这是"预测他要什么牌"的正面检验:只看这家的画像 + 全场公开牌计数,
    与我的手牌无关(_danger_against 本就不吃我的手牌)。
    """
    g = build_engine(snap)
    if use_mc:
        try:
            g._mc_get_tables(force=True)
        except Exception:
            pass
    my_pos = g.turn_manager.get_my_position()
    kc = g._get_known_used_counter(my_pos)
    prof = g._read_opponent_profile(winner_pos)
    out = {}
    for t in _all_kinds(g):
        try:
            out[(t.suit, t.value)] = g._danger_against(t, prof, kc,
                                                       use_mc=use_mc)
        except Exception:
            out[(t.suit, t.value)] = -1
    return out


def rank_of(dangers, kind):
    """1-based 名次(并列按"更危险的严格多于几张"+1,即对被测最有利口径)。"""
    d = dangers.get(kind)
    if d is None:
        return 0, 0
    return 1 + sum(1 for v in dangers.values() if v > d), d


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / float(n)
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return ((c - r) / d, (c + r) / d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', default='validate',
                    choices=['validate', 'calibrate', 'ron_hit'])
    ap.add_argument('--replay', default='logs/replay_2026*.json')
    ap.add_argument('--limit-files', type=int, default=0)
    ap.add_argument('--max-obs', type=int, default=0)
    ap.add_argument('--no-mc', action='store_true')
    ap.add_argument('--out', default='')
    a = ap.parse_args()

    WANT = ('warn', 'mine', 'ron')
    paths = sorted(glob.glob(os.path.join(ROOT, a.replay)))
    if a.limit_files:
        paths = paths[:a.limit_files]
    print('[i] replay 文件 %d 个' % len(paths))

    t0 = time.time()
    all_rounds = []
    for p in paths:
        try:
            all_rounds.extend(parse_rounds(p, want=WANT))
        except Exception as e:
            print('[!] %s 解析失败: %s' % (os.path.basename(p), e))
    warns = [o for r in all_rounds for o in r.obs if o['kind'] == 'warn']
    mines = [o for r in all_rounds for o in r.obs if o['kind'] == 'mine']
    rons = [o for r in all_rounds for o in r.obs if o['kind'] == 'ron']
    print('[i] 局数 %d | 预警 %d | 我方舍牌 %d | 和了事件 %d (解析 %.0fs)'
          % (len(all_rounds), len(warns), len(mines), len(rons),
             time.time() - t0))

    if a.mode == 'validate':
        rows = warns[:a.max_obs] if a.max_obs else warns
        ok = bad = err = near = 0
        bads = []
        t1 = time.time()
        for idx, ob in enumerate(rows):
            try:
                got, gotpos, per = compute_danger(ob['snap'], ob['tile'],
                                                  use_mc=not a.no_mc)
            except Exception as e:
                err += 1
                if len(bads) < 40:
                    bads.append(('ERR', ob['stamp'], str(e)[:90], ''))
                continue
            if got == ob['level']:
                ok += 1
            else:
                bad += 1
                if abs(got - ob['level']) <= 1:
                    near += 1
                if len(bads) < 40:
                    bads.append(('MISS', ob['stamp'],
                                 '%s got=%s log=%s pos=%s/%s'
                                 % (ob['tile'], got, ob['level'], gotpos,
                                    ob['pos_cn']), ''))
            if (idx + 1) % 25 == 0:
                print('   .. %d/%d ok=%d bad=%d err=%d (%.0fs)'
                      % (idx + 1, len(rows), ok, bad, err, time.time() - t1))
        n = ok + bad
        print('=' * 62)
        print('[验证 %s] 完全命中 %d/%d = %.1f%% | 误差<=1 档 %d/%d = %.1f%%'
              ' (err=%d)'
              % ('启发式' if a.no_mc else 'MC', ok, n,
                 (100.0 * ok / n if n else 0.0), ok + near, n,
                 (100.0 * (ok + near) / n if n else 0.0), err))
        for b in bads[:25]:
            print('   ', b)
        return

    if a.mode == 'ron_hit':
        # ★正面检验"预测他等什么牌"★:每一次真实的荣和(别家赢),把 34 种
        # 牌对**赢家**全过一遍,看真正和的那张牌排第几。
        # 随机基线 ≈ 1/34 ≈ 2.9%(实际待牌种类随局面 3~8 种,实用基线略高)。
        rows = [o for o in rons if not o['is_tsumo']]
        # ⚠️ 同一场对局被 dump 成多个 replay_*.json(会话内多次 game_end),
        # 会造成同一事件重复计。按 (时刻, 赢家, 牌) 去重。
        seen = set()
        ded = []
        for o in rows:
            k = (o['stamp'], o['winner'], o['tile'].suit, o['tile'].value)
            if k in seen:
                continue
            seen.add(k)
            ded.append(o)
        rows = ded
        if a.max_obs:
            rows = rows[:a.max_obs]
        n_all = len(rows)
        usable = 0
        ranks = []
        top = {1: 0, 2: 0, 3: 0, 5: 0, 8: 0}
        sub = collections.defaultdict(lambda: [0, 0, 0])   # key -> [usable, top1, top3]
        lvl_at_win = []
        skipped = collections.Counter()
        t1 = time.time()
        for idx, ob in enumerate(rows):
            snap = ob['snap']
            npos = 3 if snap['is_sanma'] else 4
            if ob['winner'] == snap['my_seat']:
                skipped['我荣和(不预测自己)'] += 1
                continue
            wpos = pos_name_of(ob['winner'], snap['dealer'], npos)
            if wpos == pos_name_of(snap['my_seat'], snap['dealer'], npos):
                skipped['方位重合'] += 1
                continue
            try:
                dg = measure_ron_ranking(snap, wpos, use_mc=not a.no_mc)
            except Exception as e:
                skipped['异常:%s' % str(e)[:30]] += 1
                continue
            kind = (ob['tile'].suit, ob['tile'].value)
            rk, dv = rank_of(dg, kind)
            if rk <= 0:
                skipped['牌型不在34种内'] += 1
                continue
            usable += 1
            ranks.append(rk)
            lvl_at_win.append(dv)
            for k in top:
                if rk <= k:
                    top[k] += 1
            key = '立直' if ob['winner'] in snap['riichi'] else (
                '副露' if snap['melds'].get(ob['winner']) else '门清未立直')
            sub[key][0] += 1
            if rk <= 1:
                sub[key][1] += 1
            if rk <= 3:
                sub[key][2] += 1
            if (idx + 1) % 25 == 0:
                print('   .. %d/%d 可用=%d (%.0fs)'
                      % (idx + 1, n_all, usable, time.time() - t1))
        print('=' * 62)
        print('[待牌命中 · 模式=%s] 荣和事件 %d,可用 %d'
              % ('启发式' if a.no_mc else 'MC', n_all, usable))
        for k, v in skipped.most_common():
            print('   [跳过] %s: %d' % (k, v))
        if usable:
            ranks.sort()
            med = ranks[len(ranks) // 2]
            print('   真正和的那张牌,在引擎危险度排序里的名次(1=最危险):')
            print('     中位名次 = %d / 34   平均 = %.1f'
                  % (med, sum(ranks) / float(len(ranks))))
            for k in (1, 2, 3, 5, 8):
                lo, hi = wilson(top[k], usable)
                print('     Top-%-2d 命中 %3d/%3d = %5.1f%%   (95%%CI %.1f%%~%.1f%%)'
                      % (k, top[k], usable, 100.0 * top[k] / usable,
                         100 * lo, 100 * hi))
            print('     随机基线: Top-1 2.9% / Top-3 8.8% / Top-5 14.7% / Top-8 23.5%')
            print('     赢家和牌张的引擎危险度均值 = %.2f/10'
                  % (sum(lvl_at_win) / float(len(lvl_at_win))))
            print('   分组(赢家画像):')
            for k in sorted(sub):
                u, t1_, t3_ = sub[k]
                print('     %-10s 可用%3d  Top-1 %5.1f%%  Top-3 %5.1f%%'
                      % (k, u, 100.0 * t1_ / u, 100.0 * t3_ / u))
        if a.out:
            io.open(a.out, 'w', encoding='utf-8').write(json.dumps(
                {'usable': usable, 'top': top, 'ranks': ranks},
                ensure_ascii=False, indent=1))
        return

    rows = mines
    # 同一场对局被 dump 成多份 replay(会话内多次 game_end)⇒ 去重,否则
    # 同一个决策点被重复计几十次,置信区间虚假收窄。
    # ⚠️ 必须**先去重再截断** —— 反过来先取前 N 条会把样本砍到零头。
    seen = set()
    ded = []
    for o in rows:
        k = (o['stamp'], o['tile'].suit, o['tile'].value)
        if k in seen:
            continue
        seen.add(k)
        ded.append(o)
    rows = ded
    if a.max_obs:
        rows = rows[:a.max_obs]
    buckets = collections.defaultdict(lambda: {'n': 0, 'ron': 0})
    ron_levels = []
    t1 = time.time()
    for idx, ob in enumerate(rows):
        try:
            lvl = compute_danger(ob['snap'], ob['tile'],
                                 use_mc=not a.no_mc)[0]
        except Exception:
            continue
        b = buckets[lvl]
        b['n'] += 1
        if ronned_after(ob['_rd'], ob['k']):
            b['ron'] += 1
            ron_levels.append((lvl, str(ob['tile']), ob['stamp']))
        if (idx + 1) % 40 == 0:
            print('   .. %d/%d (%.0fs) (%.1fs/样本)'
                  % (idx + 1, len(rows), time.time() - t1,
                     (time.time() - t1) / (idx + 1)))
    print('=' * 62)
    print('[点炮校准 · %s] 样本 %d(已去重)' % ('启发式' if a.no_mc else 'MC',
                                              len(rows)))
    print('危险度档 | 样本 | 被荣和 | 实际点炮率 | 95%%置信区间')
    tot_n = tot_r = 0
    for lvl in sorted(buckets):
        b = buckets[lvl]
        lo, hi = wilson(b['ron'], b['n'])
        tot_n += b['n']
        tot_r += b['ron']
        print('   %2d     | %4d | %4d   | %6.1f%%    | %.1f%% ~ %.1f%%'
              % (lvl, b['n'], b['ron'], 100.0 * b['ron'] / b['n'],
                 100 * lo, 100 * hi))
    if tot_n:
        print('   合计   | %4d | %4d   | %6.1f%%' % (tot_n, tot_r,
                                                    100.0 * tot_r / tot_n))
    # 高危险 vs 低危险的分层对比(最直接的"准不准"结论)
    for cut in (5, 6, 7):
        hi_n = sum(v['n'] for k, v in buckets.items() if k >= cut)
        hi_r = sum(v['ron'] for k, v in buckets.items() if k >= cut)
        lo_n = sum(v['n'] for k, v in buckets.items() if k < cut)
        lo_r = sum(v['ron'] for k, v in buckets.items() if k < cut)
        if hi_n and lo_n:
            ph, pl = hi_r / float(hi_n), lo_r / float(lo_n)
            print('   阈值%d: 高危(>=%d) %d/%d=%.1f%%  vs 低危 %d/%d=%.1f%%'
                  '  ⇒ 提升 %.1f 倍'
                  % (cut, cut, hi_r, hi_n, 100 * ph, lo_r, lo_n, 100 * pl,
                     (ph / pl if pl else float('inf'))))
    if ron_levels:
        print('   实际被荣和的 %d 张牌,引擎危险度: %s'
              % (len(ron_levels), sorted(l for l, _, _ in ron_levels)))
    if a.out:
        io.open(a.out, 'w', encoding='utf-8').write(json.dumps(
            {str(k): v for k, v in buckets.items()}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()