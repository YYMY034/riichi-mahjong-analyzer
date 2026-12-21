# -*- coding: utf-8 -*-
"""r58.62：牌谱入库管道 —— 把拦截器已解析的事件落成结构化 mjai 牌谱。

★为什么必须做★（r5861 报告实测）
  路线图第 2 步「牌谱入库管道 → 两周攒银间池的立直待形条件表」现在卡死：
    · logs/mjai/*.mjson（1329 个）  **75% 手牌是 `?`**（抽样 40 文件 2080 张）
    · logs/replay_*_game_end.json   全是 system_log 文本
    · logs/mahjong_session_*.json   63310 事件全是 system_log
  三份源都拿不到真实手牌 ⇒ 条件表算不了。

  但拦截器**已经在解析 protobuf 并拿到真实手牌**（new_round.tiles /
  discard.tile / meld.tiles），只是没落盘。所以这不是"数据不够"，
  是"数据没存下来"。

★设计★
  · 挂在 `_on_ws_frame` 解析出 game_data 之后的同一点（与 _event_cache 同处），
    只读、不碰决策链、异常全吞。
  · 按「一局一个文件」落盘：`logs/mjai_live/mjai_<session>_gNN.mjson`
  · 每行一个 mjai 事件（JSONL），字段对齐 mjai 规范：
      start_kyoku / tsumo / dahai / chi / pon / daiminkan / ankan / kakan
      / reach / dora / hora / ryukyoku / end_kyoku
  · 座位号直接用服务器 seat（0=庄），不改写。
  · 只在 `ZSMJ_REPLAY_LOG=0` 时关闭（默认开）。

★与老转换器的区别★
  老转换器（产出 logs/mjai/*.mjson）会给同一时刻编出一副完全不同的手牌
  —— 已记录在 `逐手复盘_5场最差银间局` 的更正说明。本模块**不做任何推断**：
  手牌只来自 `new_round.tiles` 与 `deal.tile`，缺就写 `?`，绝不编。
"""
import io
import json
import os
import time

# 配置
REPLAY_ON = os.environ.get('ZSMJ_REPLAY_LOG', '1') != '0'
REPLAY_DIR = os.environ.get(
    'ZSMJ_REPLAY_DIR',
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), 'logs', 'mjai_live'))
REPLAY_MAX_GAMES = int(os.environ.get('ZSMJ_REPLAY_MAX_GAMES', '400'))

_SUIT2M = {'m': 'm', 'p': 'p', 's': 's', 'z': 'z'}


def _norm_tile(t):
    """统一牌面写法。

    服务器给的是 `'5m'` / `'1z'` / `'0m'(赤)` 这种；mjai 用同形。
    只做格式清洗，**不做任何推断**。
    """
    if not t or not isinstance(t, str):
        return '?'
    t = t.strip()
    if not t:
        return '?'
    if t in ('?', 'null'):
        return '?'
    # 已经是 mjai 形（1m / 1p / 1s / 1z）
    if len(t) == 2 and t[1] in _SUIT2M and t[0].isdigit():
        return t
    return '?'


class ReplayRecorder(object):
    """把一局的事件流写成 mjai JSONL。

    生命周期：
      new_round  → 开新文件（或续写当前局）
      deal/discard/meld/gang/reach/dora/hule  → 追加一行
      下一局 new_round 或 game_end → 关文件
    """

    def __init__(self, log_fn=None, out_dir=None, session_tag=None):
        self.log = log_fn or (lambda m, lv='INFO': None)
        self.dir = out_dir or REPLAY_DIR
        self.tag = session_tag or time.strftime('%Y%m%d_%H%M%S')
        self._fh = None
        self._path = None
        self._game_idx = 0
        self._n_events = 0
        self._n_tiles = 0
        self._n_unknown = 0
        self._closed = True

    # ── 内部 ──────────────────────────────────────────────
    def _open_game(self):
        self._close_game()
        try:
            if not os.path.isdir(self.dir):
                os.makedirs(self.dir)
        except Exception:
            pass
        self._game_idx += 1
        name = 'mjai_%s_g%02d.mjson' % (self.tag, self._game_idx)
        self._path = os.path.join(self.dir, name)
        try:
            self._fh = io.open(self._path, 'w', encoding='utf-8')
            self._n_events = 0
            self._n_tiles = 0
            self._n_unknown = 0
            self._closed = False
            self._prune()
        except Exception as e:
            self._fh = None
            self._closed = True
            try:
                self.log('牌谱落盘失败（忽略）: %r' % (e,), 'WARNING')
            except Exception:
                pass

    def _close_game(self):
        if self._fh is not None:
            try:
                self._fh.close()
            except Exception:
                pass
        if not self._closed and self._path:
            try:
                self.log('牌谱已落盘 %s：%d 事件（真实牌面 %d / 未知 %d）'
                         % (os.path.basename(self._path), self._n_events,
                            self._n_tiles, self._n_unknown), 'INFO')
            except Exception:
                pass
        self._fh = None
        self._closed = True

    def _prune(self):
        """只保留最近 REPLAY_MAX_GAMES 个文件，防无限增长。"""
        try:
            fs = [os.path.join(self.dir, f) for f in os.listdir(self.dir)
                  if f.endswith('.mjson')]
            if len(fs) <= REPLAY_MAX_GAMES:
                return
            fs.sort(key=lambda p: os.path.getmtime(p))
            for p in fs[:len(fs) - REPLAY_MAX_GAMES]:
                try:
                    os.remove(p)
                except Exception:
                    pass
        except Exception:
            pass

    def _w(self, obj):
        if self._fh is None:
            return
        try:
            self._fh.write(json.dumps(obj, ensure_ascii=False) + '\n')
            self._fh.flush()
            self._n_events += 1
        except Exception:
            pass

    def _count(self, tiles):
        for t in tiles:
            if t == '?':
                self._n_unknown += 1
            else:
                self._n_tiles += 1

    # ── 对外：喂一个 game_data ──────────────────────────────
    def feed(self, gd):
        """gd = 拦截器解析出的 game_data（与 _event_cache 同一对象）。"""
        if not REPLAY_ON or not isinstance(gd, dict):
            return
        try:
            t = gd.get('type')
            if t == 'new_round':
                self._on_new_round(gd)
            elif t == 'deal':
                self._on_deal(gd)
            elif t == 'discard':
                self._on_discard(gd)
            elif t in ('meld', 'gang'):
                self._on_meld(gd)
            elif t == 'hule':
                self._on_hule(gd)
            elif t == 'liuju':
                self._on_liuju(gd)
            elif t == 'game_end':
                self._close_game()
        except Exception:
            pass

    # ── 各事件 ────────────────────────────────────────────
    def _on_new_round(self, gd):
        self._open_game()
        tiles = [_norm_tile(x) for x in (gd.get('tiles') or [])]
        self._count(tiles)
        dora = [_norm_tile(x) for x in (gd.get('doras') or [])]
        if not dora and gd.get('dora'):
            dora = [_norm_tile(gd.get('dora'))]
        self._w({
            'type': 'start_kyoku',
            'bakaze': _norm_wind(gd.get('round_wind')),
            'kyoku': int(gd.get('ju') or 0) + 1,
            'honba': int(gd.get('ben') or 0),
            'kyotaku': int(gd.get('liqibang') or 0) // 1000,
            'oya': int(gd.get('dealer') or 0),
            'scores': [int(x) for x in (gd.get('scores') or [])],
            'dora_marker': dora[0] if dora else '?',
            'tehais': list(tiles),
            # ★tehais 的语义★ mjai 原版是"四家各自的 13 张"数组；服务器
            # 只下发**我自己**的手牌（14 张），不下发他家。
            # ⇒ 这里写成一维「自家 14 张」，字段名保留 `tehais` 便于下游兼容，
            #   但**语义是一维**。下游读法：`hand = ev['tehais']`。
            # 绝不"补三家"—— 那正是老转换器把 75% 手牌写成 `?` 的来源。
            'note': 'tehais 只含自家（服务器不下发他家手牌）',
        })

    def _on_deal(self, gd):
        tile = _norm_tile(gd.get('tile'))
        self._count([tile])
        self._w({'type': 'tsumo',
                 'actor': int(gd.get('seat') or 0),
                 'pai': tile})

    def _on_discard(self, gd):
        tile = _norm_tile(gd.get('tile'))
        self._count([tile])
        ev = {'type': 'dahai',
              'actor': int(gd.get('seat') or 0),
              'pai': tile,
              'tsumogiri': bool(gd.get('tsumogiri', False))}
        if gd.get('moqie') is not None:
            ev['tsumogiri'] = bool(gd.get('moqie'))
        self._w(ev)

    def _on_meld(self, gd):
        kind = str(gd.get('meld_type') or gd.get('type') or '')
        tiles = [_norm_tile(x) for x in (gd.get('tiles') or [])]
        self._count(tiles)
        if not tiles and gd.get('tile'):
            tiles = [_norm_tile(gd.get('tile'))]
        # 服务器 meld_type：0=吃 1=碰 2=大明杠 3=加杠 4=暗杠（liqi 口径）
        _map = {'chi': 'chi', 'pon': 'pon', 'kan': 'daiminkan',
                'ankan': 'ankan', 'kakan': 'kakan'}
        typ = _map.get(kind)
        if typ is None:
            try:
                typ = {0: 'chi', 1: 'pon', 2: 'daiminkan',
                       3: 'kakan', 4: 'ankan'}.get(int(kind), 'pon')
            except Exception:
                typ = 'pon'
        ev = {'type': typ,
              'actor': int(gd.get('seat') or 0),
              'pai': tiles[0] if tiles else '?',
              'consumed': tiles}
        if typ in ('chi', 'pon', 'daiminkan'):
            ev['target'] = int(gd.get('from_seat') or gd.get('target') or 0)
        self._w(ev)

    def _on_hule(self, gd):
        self._w({'type': 'hora',
                 'actor': int(gd.get('seat') or 0),
                 'pai': _norm_tile(gd.get('tile')),
                 'deltas': [int(x) for x in (gd.get('scores') or [])]})
        self._close_game()

    def _on_liuju(self, gd):
        self._w({'type': 'ryukyoku'})
        self._close_game()

    # ── 收尾 ──────────────────────────────────────────────
    def close(self):
        self._close_game()


def _norm_wind(w):
    m = {'东': 'E', '南': 'S', '西': 'W', '北': 'N',
         'E': 'E', 'S': 'S', 'W': 'W', 'N': 'N'}
    return m.get(str(w or '').strip(), 'E')
