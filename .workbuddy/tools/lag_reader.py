import json
import os
import statistics
import time
from collections import Counter

HONOR_WIRE = {'1z': 'E', '2z': 'S', '3z': 'W', '4z': 'N',
              '5z': 'P', '6z': 'F', '7z': 'C'}
HONORS = ('E', 'S', 'W', 'N', 'P', 'F', 'C')
SUIT_CN = {'m': '万', 'p': '筒', 's': '条'}
HONOR_CN = {'E': '东', 'S': '南', 'W': '西', 'N': '北',
            'P': '白', 'F': '发', 'C': '中'}
OP_CALL_TYPES = (2, 3, 5, 9)


def norm_tile(code):
    s = str(code or '').strip()
    if not s:
        return ''
    if s in HONOR_WIRE:
        return HONOR_WIRE[s]
    if s in HONORS:
        return s
    if len(s) == 3 and s.endswith('r') and s[1] in SUIT_CN:
        return '5' + s[1]
    if len(s) == 2 and s[1] in SUIT_CN and s[0] in '0123456789':
        return ('5' if s[0] == '0' else s[0]) + s[1]
    return s


def is_honor(t):
    return t in HONORS


def is_suited(t):
    return len(t) == 2 and t[0] in '123456789' and t[1] in SUIT_CN


def tile_cn(t):
    t = norm_tile(t)
    if t in HONOR_CN:
        return HONOR_CN[t]
    if len(t) == 2 and t[1] in SUIT_CN:
        return t[0] + SUIT_CN[t[1]]
    return t


def chi_shapes(tile):
    rank = int(tile[0])
    suit = tile[1]
    shapes = []
    if 2 <= rank <= 8:
        shapes.append([str(rank - 1) + suit, str(rank + 1) + suit])
    if rank <= 7:
        shapes.append([str(rank + 1) + suit, str(rank + 2) + suit])
    if rank >= 3:
        shapes.append([str(rank - 2) + suit, str(rank - 1) + suit])
    return shapes


def analyze_discard(tile, seen_count, discard_seat,
                    my_seat=None, my_had_op=False):
    t = norm_tile(tile)
    info = {'kind': 'D', 'target_seat': None, 'inferred_shapes': [],
            'danger_tiles': []}
    if not t:
        return info
    if is_honor(t):
        if seen_count <= 1:
            info['kind'] = 'B1_pon_or_kan'
            info['inferred_shapes'] = [[t, t]]
            info['danger_tiles'] = [t]
        elif seen_count == 2:
            info['kind'] = 'B1_pon'
            info['inferred_shapes'] = [[t, t]]
            info['danger_tiles'] = [t]
        else:
            info['kind'] = 'C'
            info['danger_tiles'] = [t]
        return info
    if not is_suited(t):
        return info
    info['target_seat'] = (int(discard_seat) + 1) % 4
    rank = int(t[0])
    suit = t[1]
    kamicha = (my_seat is not None
               and (int(discard_seat) + 1) % 4 == int(my_seat) % 4)
    if kamicha and not my_had_op:
        if seen_count >= 3:
            info['kind'] = 'C'
            info['target_seat'] = None
            info['danger_tiles'] = [t]
        elif seen_count == 1:
            info['kind'] = 'B2_pon_or_kan'
            info['target_seat'] = None
            info['inferred_shapes'] = [[t, t]]
            info['danger_tiles'] = [t]
        elif seen_count == 2:
            info['kind'] = 'B2_pon'
            info['target_seat'] = None
            info['inferred_shapes'] = [[t, t]]
            info['danger_tiles'] = [t]
        return info
    if seen_count >= 3:
        info['kind'] = 'A'
        if rank == 1:
            shapes = [['2' + suit, '3' + suit]]
            danger = ['1' + suit, '4' + suit]
        elif rank == 9:
            shapes = [['7' + suit, '8' + suit]]
            danger = ['6' + suit, '9' + suit]
        elif rank == 2:
            shapes = [['1' + suit, '3' + suit], ['3' + suit, '4' + suit]]
            danger = ['2' + suit, '5' + suit]
        elif rank == 8:
            shapes = [['6' + suit, '7' + suit], ['7' + suit, '9' + suit]]
            danger = ['5' + suit, '8' + suit]
        else:
            shapes = chi_shapes(t)
            danger = []
            for v in (rank - 2, rank - 1, rank + 1, rank + 2):
                if 1 <= v <= 9:
                    danger.append(str(v) + suit)
        info['inferred_shapes'] = shapes
        info['danger_tiles'] = danger
    else:
        info['kind'] = 'D'
    return info


def format_message(rec):
    dt = float(rec.get('dt') or 0.0)
    tile = tile_cn(rec.get('tile'))
    seen = rec.get('seen')
    kind = rec.get('kind')
    if kind == 'A':
        shapes = []
        for sh in (rec.get('inferred_shapes') or []):
            if isinstance(sh, list) and len(sh) == 2:
                shapes.append(''.join(str(x)[0] for x in sh) + SUIT_CN.get(sh[0][-1], ''))
        danger = '/'.join(tile_cn(x) for x in (rec.get('danger_tiles') or []))
        return ('⏱ 卡顿%.1fs：%s已见%s ⇒ 疑似下家持有%s（防%s）'
                % (dt, tile, seen, '或'.join(shapes) or '吃牌搭子', danger))
    if kind == 'B1_pon_or_kan':
        return ('⏱ 卡顿%.1fs：%s已见%s ⇒ 疑似对手藏 2~3 张'
                '（保门清/雀头/暗刻，山内活张极薄），疑似字牌碰/大明杠'
                % (dt, tile, seen))
    if kind == 'B1_pon':
        return ('⏱ 卡顿%.1fs：%s已见%s ⇒ 疑似对手藏 2 张'
                '（保门清/雀头/暗刻，山内活张极薄），疑似字牌碰'
                % (dt, tile, seen))
    if kind == 'B2_pon_or_kan':
        return ('⏱ 卡顿%.1fs：%s已见%s ⇒ 上家切牌排除吃，疑似对手藏 2~3 张'
                '（保门清/雀头/暗刻，山内活张极薄），疑似对家/下家碰或暗刻'
                % (dt, tile, seen))
    if kind == 'B2_pon':
        return ('⏱ 卡顿%.1fs：%s已见%s ⇒ 上家切牌排除吃，疑似对手藏 2 张'
                '（保门清/雀头/暗刻，山内活张极薄），疑似对家/下家碰'
                % (dt, tile, seen))
    if kind == 'C':
        if is_honor(norm_tile(rec.get('tile'))):
            return ('⏱ 卡顿%.1fs：%s已见%s ⇒ 绝张字牌，疑似某家过水荣和（极危）'
                    % (dt, tile, seen))
        return ('⏱ 卡顿%.1fs：%s已见%s ⇒ 绝张数牌且吃碰杠全排除，疑似某家过水荣和（极危）'
                % (dt, tile, seen))
    return '⏱ 卡顿%.1fs：%s已见%s ⇒ 普通数牌卡顿（ambiguous，仅记录）' % (
        dt, tile, seen)


class LagReader:
    def __init__(self, log_dir=None, notify=None, my_seat=None,
                 lag_min_s=None, lag_delta_s=None, max_dt_s=None,
                 base_window=10, base_max_dt=1.5, base_default=0.45):
        if log_dir is None:
            root = os.path.abspath(os.path.join(
                os.path.dirname(os.path.abspath(__file__)), '..', '..'))
            log_dir = os.path.join(root, 'logs')
        self.log_dir = log_dir
        self.notify = notify
        self.my_seat = -1 if my_seat is None else int(my_seat)
        env_min = os.environ.get('ZSMJ_LAG_MIN_S')
        env_delta = os.environ.get('ZSMJ_LAG_DELTA_S')
        env_max = os.environ.get('ZSMJ_LAG_MAX_S')
        self.lag_min_s = (float(env_min) if env_min else 1.8) if lag_min_s is None else float(lag_min_s)
        self.lag_delta_s = (float(env_delta) if env_delta else 1.3) if lag_delta_s is None else float(lag_delta_s)
        self.max_dt_s = (float(env_max) if env_max else 7.0) if max_dt_s is None else float(max_dt_s)
        self.base_window = int(base_window)
        self.base_max_dt = float(base_max_dt)
        self.base_default = float(base_default)
        self.game_uuid = ''
        self.bakaze = 'E'
        self.kyoku = 1
        self.honba = 0
        self.tiles_left = 0
        self.seen = Counter()
        self.pending = None
        self.dt_history = []
        self.meld_count = [0, 0, 0, 0]
        self.riichi = [False, False, False, False]
        self._dora_list = []
        self._assist_dangers = {}
        self.records = []
        self._shadow_pending = None
        self._shadow_discard_idx = 0

    def set_game_uuid(self, u):
        if u:
            self.game_uuid = str(u)

    def set_my_seat(self, seat):
        try:
            if seat is not None and int(seat) >= 0:
                self.my_seat = int(seat)
        except Exception:
            pass

    def reset(self):
        self.seen = Counter()
        self.pending = None
        self.dt_history = []
        self.meld_count = [0, 0, 0, 0]
        self.riichi = [False, False, False, False]
        self._dora_list = []
        self._assist_dangers = {}
        self._shadow_pending = None
        self._shadow_discard_idx = 0

    def _t_base(self):
        if not self.dt_history:
            return self.base_default
        try:
            return float(statistics.median(self.dt_history))
        except Exception:
            return self.base_default

    def _add_seen(self, tile):
        t = norm_tile(tile)
        if t:
            self.seen[t] += 1

    def _sync_doras(self, ev):
        dl = ev.get('doras')
        if dl is None:
            return
        if isinstance(dl, str):
            dl = [dl]
        try:
            new = [norm_tile(x) for x in dl if x]
        except Exception:
            return
        new = [x for x in new if x]
        if not new:
            return
        old = list(self._dora_list or [])
        if new == old:
            return
        if len(new) > len(old) and new[:len(old)] == old:
            for t in new[len(old):]:
                self._add_seen(t)
            self._dora_list = new
        elif not old:
            for t in new:
                self._add_seen(t)
            self._dora_list = new

    def feed(self, ev):
        try:
            if not isinstance(ev, dict):
                return None
            t = ev.get('type')
            if ev.get('game_uuid'):
                self.set_game_uuid(ev.get('game_uuid'))
            if ev.get('my_seat') is not None:
                self.set_my_seat(ev.get('my_seat'))
            if t == 'new_round':
                return self.on_new_round(ev)
            if t == 'deal':
                return self.on_deal(ev)
            if t == 'discard':
                return self.on_discard(ev)
            if t == 'meld':
                return self.on_meld(ev)
            if t == 'gang':
                return self.on_gang(ev)
            if t == 'hule':
                self.pending = None
                self._dt_shadow_close(ev, 'hule')
                return None
            if t in ('sync', 'game_restore'):
                self.on_sync(ev)
                return None
            if t == 'liqi_success':
                seat = ev.get('seat')
                if seat is not None:
                    try:
                        self.riichi[int(seat) % 4] = True
                    except Exception:
                        pass
                return None
        except Exception:
            return None
        return None

    def on_sync(self, ev):
        self.reset()
        if ev:
            if ev.get('my_seat') is not None:
                self.set_my_seat(ev.get('my_seat'))
            if ev.get('game_uuid'):
                self.set_game_uuid(ev.get('game_uuid'))

    def on_new_round(self, ev):
        self.reset()
        self.bakaze = str(ev.get('bakaze') or 'E')
        try:
            self.kyoku = int(ev.get('kyoku') or 1)
        except Exception:
            self.kyoku = 1
        try:
            self.honba = int(ev.get('honba') or 0)
        except Exception:
            self.honba = 0
        if ev.get('left_tile_count') is not None:
            try:
                self.tiles_left = int(ev.get('left_tile_count') or 0)
            except Exception:
                pass
        self._sync_doras(ev)
        for x in (ev.get('tiles') or []):
            self._add_seen(x)
        return None

    def on_deal(self, ev):
        self._sync_doras(ev)
        if ev.get('left_tile_count') is not None:
            try:
                self.tiles_left = int(ev.get('left_tile_count') or 0)
            except Exception:
                pass
        tile = norm_tile(ev.get('tile'))
        is_rep = bool(ev.get('is_replay'))
        pend = self.pending
        self.pending = None
        hit = None
        ws = ev.get('ws_ts')
        self._dt_shadow_deal(ev, is_rep, ws)
        if not is_rep and pend is not None and ws is not None:
            try:
                dt = float(ws) - float(pend['ws_ts'])
            except Exception:
                dt = None
            if dt is not None and 0.0 <= dt <= self.max_dt_s:
                dseat = pend.get('discard_seat')
                evseat = ev.get('seat')
                if evseat is None or dseat is None or \
                        int(evseat) == (int(dseat) + 1) % 4:
                    if dt < self.base_max_dt:
                        self.dt_history.append(dt)
                        self.dt_history = self.dt_history[-self.base_window:]
                    elif not pend.get('my_had_op'):
                        t_base = self._t_base()
                        thr = min(self.max_dt_s,
                                  max(self.lag_min_s, t_base + self.lag_delta_s))
                        if dt >= thr:
                            hit = self._emit_lag(pend, dt, t_base)
        if tile:
            self._add_seen(tile)
        return hit

    def on_discard(self, ev):
        self._sync_doras(ev)
        self.pending = None
        seat = ev.get('seat')
        tile = norm_tile(ev.get('tile'))
        if not tile or seat is None:
            return None
        try:
            seat = int(seat)
        except Exception:
            return None
        is_rep = bool(ev.get('is_replay'))
        if seat != self.my_seat:
            self._add_seen(tile)
        if ev.get('is_liqi') or ev.get('is_wliqi'):
            self.riichi[seat % 4] = True
        if is_rep:
            return None
        self._shadow_discard_idx += 1
        ws_sh = ev.get('ws_ts')
        if ws_sh is not None and os.environ.get('ZSMJ_DT_SHADOW', '1') != '0':
            ops_sh = ev.get('op_types') or []
            had_op_sh = any(int(x) in OP_CALL_TYPES for x in ops_sh
                            if isinstance(x, (int, float)))
            self._shadow_pending = {
                'discard_idx': int(self._shadow_discard_idx),
                'discard_seat': int(seat),
                'is_self': bool(seat == self.my_seat),
                'tile': tile,
                'raw_tile': ev.get('tile'),
                'ws_ts': float(ws_sh),
                'my_had_op': bool(had_op_sh),
                'seen': int(self.seen.get(tile, 0)) + (1 if seat == self.my_seat else 0),
                'tiles_left': int(self.tiles_left or 0),
                'riichi_mask': [1 if self.riichi[i] else 0 for i in range(4)],
                'meld_counts': list(self.meld_count),
                'is_liqi_decl': bool(ev.get('is_liqi') or ev.get('is_wliqi')),
            }
        else:
            self._shadow_pending = None
        if seat == self.my_seat:
            return None
        ws = ev.get('ws_ts')
        if ws is None:
            return None
        ops = ev.get('op_types') or []
        my_had_op = any(int(x) in OP_CALL_TYPES for x in ops if isinstance(x, (int, float)))
        info = analyze_discard(tile, int(self.seen.get(tile, 0)), seat,
                               my_seat=self.my_seat, my_had_op=my_had_op)
        self.pending = {
            'discard_seat': seat,
            'tile': tile,
            'ws_ts': float(ws),
            'my_had_op': bool(my_had_op),
            'seen': int(self.seen.get(tile, 0)),
            'tiles_left': int(self.tiles_left or 0),
            'info': info,
        }
        return None

    def on_meld(self, ev):
        self._sync_doras(ev)
        self._dt_shadow_close(ev, 'meld')
        self.pending = None
        seat = ev.get('seat')
        tiles = list(ev.get('tiles') or [])
        froms = list(ev.get('froms') or [])
        if seat is None:
            return None
        try:
            seat = int(seat)
        except Exception:
            return None
        self.meld_count[seat % 4] += 1
        if seat != self.my_seat:
            for i, x in enumerate(tiles):
                fc = froms[i] if i < len(froms) else None
                try:
                    fc = int(fc) if fc is not None else None
                except Exception:
                    fc = None
                if fc is None or fc == seat:
                    self._add_seen(x)
        return None

    def on_gang(self, ev):
        self._sync_doras(ev)
        self._dt_shadow_close(ev, 'gang')
        self.pending = None
        seat = ev.get('seat')
        tile = norm_tile(ev.get('tile'))
        kind = ev.get('meld_type')
        if seat is None:
            return None
        try:
            seat = int(seat)
        except Exception:
            return None
        self.meld_count[seat % 4] += 1
        if seat != self.my_seat and tile:
            try:
                k = int(kind)
            except Exception:
                k = 0
            n = 4 if k == 3 else 1
            for _ in range(n):
                self._add_seen(tile)
        return None

    def _dt_shadow_deal(self, ev, is_rep, ws):
        sp = self._shadow_pending
        self._shadow_pending = None
        if sp is None or is_rep or ws is None:
            return
        sp_ws = sp.get('ws_ts')
        if sp_ws is None:
            return
        try:
            dt = float(ws) - float(sp_ws)
        except Exception:
            return
        if not (0.0 <= dt <= 15.0):
            return
        dseat = sp.get('discard_seat')
        evseat = ev.get('seat')
        if evseat is not None and dseat is not None:
            try:
                if int(evseat) != (int(dseat) + 1) % 4:
                    return
            except Exception:
                return
        self._dt_shadow_write(sp, 'deal', dt)

    def _dt_shadow_close(self, ev, next_ev):
        sp = self._shadow_pending
        self._shadow_pending = None
        if sp is None:
            return
        if bool(ev.get('is_replay')):
            return
        dt = None
        ws = ev.get('ws_ts')
        if ws is not None and sp.get('ws_ts') is not None:
            try:
                dt = float(ws) - float(sp['ws_ts'])
            except Exception:
                dt = None
        self._dt_shadow_write(sp, next_ev, dt)

    def _dt_shadow_write(self, sp, next_ev, dt):
        if os.environ.get('ZSMJ_DT_SHADOW', '1') == '0':
            return
        try:
            ts = time.time()
            rec = {
                'ts': ts,
                'game_uuid': self.game_uuid,
                'bakaze': self.bakaze,
                'kyoku': int(self.kyoku),
                'honba': int(self.honba),
                'my_seat': int(self.my_seat),
                'discard_idx': int(sp.get('discard_idx') or 0),
                'discard_seat': int(sp.get('discard_seat')),
                'is_self': bool(sp.get('is_self')),
                'tile': sp.get('tile'),
                'raw_tile': sp.get('raw_tile'),
                'ws_ts': sp.get('ws_ts'),
                'my_had_op': bool(sp.get('my_had_op')),
                'seen': int(sp.get('seen') or 0),
                'tiles_left': int(sp.get('tiles_left') or 0),
                'riichi_mask': list(sp.get('riichi_mask') or [0, 0, 0, 0]),
                'meld_counts': list(sp.get('meld_counts') or [0, 0, 0, 0]),
                'is_liqi_decl': bool(sp.get('is_liqi_decl')),
                'next_ev': str(next_ev),
                'dt': (round(float(dt), 4) if dt is not None else None),
                't_base': round(float(self._t_base()), 4),
            }
            day = time.strftime('%Y%m%d', time.localtime(ts))
            os.makedirs(self.log_dir, exist_ok=True)
            with open(os.path.join(self.log_dir,
                                   'dt_shadow_%s.jsonl' % day),
                      'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        except Exception:
            pass

    def _emit_lag(self, pend, dt, t_base):
        info = pend.get('info') or {}
        kind = info.get('kind') or 'D'
        dtv = float(dt)
        if kind == 'D':
            conf = 'none'
        elif kind == 'C':
            conf = 'low_conf'
        elif kind in ('B1_pon', 'B2_pon'):
            conf = 'low_conf'
        elif dtv >= 3.5:
            conf = 'high'
        elif dtv < 2.5 and kind in ('A', 'B1_pon_or_kan', 'B2_pon_or_kan'):
            conf = 'high'
        else:
            conf = 'low_conf'
        low_conf = conf == 'low_conf'
        rec = {
            'ts': time.time(),
            'game_uuid': self.game_uuid,
            'bakaze': self.bakaze,
            'kyoku': int(self.kyoku),
            'honba': int(self.honba),
            'tiles_left': int(pend.get('tiles_left') or self.tiles_left or 0),
            'discard_seat': int(pend.get('discard_seat')),
            'my_seat': int(self.my_seat),
            'tile': str(pend.get('tile')),
            'seen': int(pend.get('seen') or 0),
            'dt': round(float(dt), 3),
            't_base': round(float(t_base), 3),
            'kind': kind,
            'conf': conf,
            'low_conf': bool(low_conf),
            'target_seat': info.get('target_seat'),
            'inferred_shapes': info.get('inferred_shapes') or [],
            'danger_tiles': info.get('danger_tiles') or [],
        }
        try:
            day = time.strftime('%Y%m%d', time.localtime(rec['ts']))
            os.makedirs(self.log_dir, exist_ok=True)
            with open(os.path.join(self.log_dir, 'lag_reads_%s.jsonl' % day),
                      'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        except Exception:
            pass
        if kind == 'A' and conf == 'high':
            tgt = info.get('target_seat')
            eligible = False
            try:
                if tgt is not None:
                    tgt = int(tgt) % 4
                    eligible = bool(self.riichi[tgt] or self.meld_count[tgt] > 0)
            except Exception:
                eligible = False
            if eligible:
                reason = 'A:下家有%s搭子(已%s)' % (
                    self._shapes_cn(info.get('inferred_shapes')),
                    '立直' if (tgt is not None and self.riichi[int(tgt) % 4]) else '副露')
                for d in (info.get('danger_tiles') or []):
                    self._assist_dangers[norm_tile(d)] = reason
        elif kind == 'C' and conf == 'high':
            reason = 'C:字牌%s过水荣和警报' % tile_cn(rec['tile'])
            for d in (info.get('danger_tiles') or []):
                self._assist_dangers[norm_tile(d)] = reason
        elif kind.startswith('B') and conf == 'high':
            _tag = '字牌' if kind.startswith('B1') else '数牌'
            _act = '碰/杠' if kind.endswith('or_kan') else '碰'
            reason = '%s:%s%s疑似%s' % (kind, _tag, tile_cn(rec['tile']), _act)
            for d in (info.get('danger_tiles') or []):
                self._assist_dangers[norm_tile(d)] = reason
        msg = format_message(rec)
        if conf == 'low_conf':
            msg = '⚠️低置信 ' + msg
        self.records.append(rec)
        if self.notify is not None:
            try:
                self.notify(rec, msg, (conf == 'high')
                            and (kind in ('A', 'C')
                                 or kind.startswith('B')))
            except Exception:
                pass
        return rec

    @staticmethod
    def _shapes_cn(shapes):
        out = []
        for sh in (shapes or []):
            if isinstance(sh, list) and len(sh) == 2:
                out.append(''.join(str(x)[0] for x in sh) +
                           SUIT_CN.get(str(sh[0])[-1], ''))
        return '或'.join(out) or '吃牌'

    def assist_dangers(self):
        return dict(self._assist_dangers)
