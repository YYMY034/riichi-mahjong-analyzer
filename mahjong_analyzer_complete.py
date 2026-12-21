#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日麻分析器核心模块 - 包含牌、役种分析和胜率计算
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional, Set, Tuple
from collections import Counter
import math


class Suit(Enum):
    """牌花色枚举"""
    MAN = 'man'      # 万
    PIN = 'pin'      # 筒  
    SOU = 'sou'      # 条
    HONOR = 'honor'  # 字牌


@dataclass
class MahjongTile:
    """麻将牌类

    【r56.57】is_red = 这张牌**物理上是赤宝牌**（雀魂 wire 的 '0m'/'0p'/'0s'）。

    用户 2026-10-20 口径：
      > "手牌里也应该给这个宝牌用红色字来区分，这样就是比如五筒（红色）刻，
      >  就代表这是有宝牌的5筒刻子，这样就不会乱，然后要出5筒就优先把
      >  不是宝牌的5筒出了"

    纪律（非常重要）：is_red **不参与任何比较/哈希**（compare=False）。
    MahjongTile 是 dataclass 且 eq/hash 由 suit+value 决定，牌效/向听/役种
    全部按"5筒就是5筒"算 —— 赤宝只多 1 番，牌型价值完全相同。若让 is_red
    参与 eq，手里 0p 与 5p 会被当成两种牌（七对子/刻子/顺子判据全线炸）。
    """
    suit: str
    value: int
    is_red: bool = field(default=False, compare=False)

    def __str__(self):
        if self.suit == 'man':
            return f"{self.value}万"
        elif self.suit == 'pin':
            return f"{self.value}筒"
        elif self.suit == 'sou':
            return f"{self.value}条"
        elif self.suit == 'honor':
            honor_map = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
            return honor_map.get(self.value, f"字{self.value}")
        else:
            return f"{self.suit}{self.value}"
    
    def __repr__(self):
        return self.__str__()
    
    def __eq__(self, other):
        if not isinstance(other, MahjongTile):
            return False
        return self.suit == other.suit and self.value == other.value
    
    def __hash__(self):
        return hash((self.suit, self.value))
    
    def is_yaochu(self) -> bool:
        """是否幺九牌（老头牌或字牌）"""
        return self.suit == 'honor' or self.value in [1, 9]
    
    def is_honor(self) -> bool:
        """是否字牌"""
        return self.suit == 'honor'
    
    def is_terminal(self) -> bool:
        """是否老头牌（1、9）"""
        return self.value in [1, 9]
    
    @staticmethod
    def from_str(s: str) -> Optional['MahjongTile']:
        """从字符串解析牌（如 '3万' -> MahjongTile('man', 3)）"""
        s = s.strip()
        if not s:
            return None
        for suit, suffix in [('man', '万'), ('pin', '筒'), ('sou', '条')]:
            if s.endswith(suffix):
                num_part = s[:-len(suffix)]
                try:
                    val = int(num_part)
                    if 1 <= val <= 9:
                        return MahjongTile(suit, val)
                except ValueError:
                    pass
        honor_map = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}
        if s in honor_map:
            return MahjongTile('honor', honor_map[s])
        return None


# ============================================================
# 役种表（**雀魂 / 立直麻将**规则）
# ------------------------------------------------------------
# 值 = (门清番数, 副露番数, 役满倍数)
#   副露番数 == 0  ⇒ 门清限定（副露后不成立，如立直/平和/一杯口/七对子）
#   副露番数 <  门清番数 ⇒ 食い下がり（三色/一气/混全/纯全/混一色/清一色）
#   役满倍数 == 0 ⇒ 普通役；1 = 单倍役满；2 = 双倍役满（雀魂把这几条翻倍）
# ------------------------------------------------------------
# 【第五十三轮】用户原话"役种库不全，番数也不知道"。这张表就是唯一真相：
# 检测层只产出"役名"，番数一律查表 ⇒ 改规则只改这张表，不会出现
# "检测里有、番数算不出"的两套口径。
# ============================================================

YAKU_TABLE: Dict[str, Tuple[int, int, int]] = {
    # ── 1 番 ──────────────────────────────────────────────
    '立直':          (1, 0, 0),   # 门清限定
    '一发':          (1, 0, 0),   # 门清限定（立直后一巡内和了）
    '门前清自摸和':  (1, 0, 0),   # 门清限定
    '平和':          (1, 0, 0),   # 门清限定
    '一杯口':        (1, 0, 0),   # 门清限定
    '断幺九':        (1, 1, 0),
    '役牌·白':       (1, 1, 0),
    '役牌·发':       (1, 1, 0),
    '役牌·中':       (1, 1, 0),
    '役牌·场风':     (1, 1, 0),
    '役牌·自风':     (1, 1, 0),
    '连风牌':        (2, 2, 0),   # 场风 == 自风（雀魂：2 番）
    '岭上开花':      (1, 1, 0),
    '抢杠':          (1, 1, 0),
    '海底捞月':      (1, 1, 0),
    '河底捞鱼':      (1, 1, 0),
    # ── 2 番 ──────────────────────────────────────────────
    '七对子':        (2, 0, 0),   # 门清限定
    '对对和':        (2, 2, 0),
    '三暗刻':        (2, 2, 0),
    '三色同刻':      (2, 2, 0),
    '三杠子':        (2, 2, 0),
    '小三元':        (2, 2, 0),
    '混老头':        (2, 2, 0),
    '三色同顺':      (2, 1, 0),   # 食い下がり
    '一气通贯':      (2, 1, 0),   # 食い下がり
    '混全带幺九':    (2, 1, 0),   # 食い下がり
    # ── 3 番 ──────────────────────────────────────────────
    '二杯口':        (3, 0, 0),   # 门清限定
    '纯全带幺九':    (3, 2, 0),   # 食い下がり
    '混一色':        (3, 2, 0),   # 食い下がり
    # ── 6 番 ──────────────────────────────────────────────
    '清一色':        (6, 5, 0),   # 食い下がり
    # ── 役满 ──────────────────────────────────────────────
    '国士无双':      (0, 0, 1),
    '国士十三面':    (0, 0, 2),   # 十三面待ち ⇒ 双倍
    '四暗刻':        (0, 0, 1),
    '四暗刻单骑':    (0, 0, 2),   # 单骑待ち ⇒ 双倍
    '大三元':        (0, 0, 1),
    '小四喜':        (0, 0, 1),
    '大四喜':        (0, 0, 2),   # 雀魂：大四喜双倍
    '字一色':        (0, 0, 1),
    '绿一色':        (0, 0, 1),
    '清老头':        (0, 0, 1),
    '九莲宝灯':      (0, 0, 1),
    '纯正九莲宝灯':  (0, 0, 2),   # 九面待ち ⇒ 双倍
    '四杠子':        (0, 0, 1),
    '天和':          (0, 0, 1),
    '地和':          (0, 0, 1),
}

# 旧名兼容：第三十八轮之前的三元/风位役统一叫"役牌"，外部若有按旧名的
# 判断（如测试/日志分析脚本）仍能命中。
YAKU_ALIAS = {'役牌': '役牌·白'}


class YakuAnalyzer:
    """役种分析器（雀魂/立直麻将 全役种）"""
    
    # ============================================================
    # 面子拆解辅助方法
    # ============================================================
    
    # 拆解缓存（避免对同一手牌重复递归）
    _decompose_cache = {}
    
    @staticmethod
    def _decompose_4m1p(tile_counts: Counter) -> List[Tuple]:
        """将14张牌拆解为4面子+1雀头的所有可能方式
        
        返回: [(mentsu_list, pair_tile), ...]
        mentsu_list: [(type, tile), ...] type='shuntsu'/'koutsu'
                     shuntsu的tile是顺子最小牌, koutsu的tile是刻子牌
        pair_tile: 雀头牌
        """
        if sum(tile_counts.values()) != 14:
            return []
        
        # 缓存键：将Counter转为可哈希的元组
        cache_key = tuple(sorted((t.suit, t.value, c) for t, c in tile_counts.items()))
        if cache_key in YakuAnalyzer._decompose_cache:
            return YakuAnalyzer._decompose_cache[cache_key]
        
        results = []
        # 尝试每种对子作为雀头
        for pair_tile in list(tile_counts.keys()):
            if tile_counts[pair_tile] >= 2:
                remaining = Counter(tile_counts)
                remaining[pair_tile] -= 2
                if remaining[pair_tile] == 0:
                    del remaining[pair_tile]
                
                for mentsu_list in YakuAnalyzer._decompose_4mentsu(remaining):
                    results.append((mentsu_list, pair_tile))
        
        YakuAnalyzer._decompose_cache[cache_key] = results
        return results
    
    @staticmethod
    def _decompose_4mentsu(tile_counts: Counter) -> List[List[Tuple]]:
        """将12张牌拆解为4个面子的所有可能方式
        
        返回: [mentsu_list, ...]
        mentsu_list: [(type, tile), ...] type='shuntsu'/'koutsu'
        """
        if not tile_counts or sum(tile_counts.values()) == 0:
            return [[]]
        
        if sum(tile_counts.values()) % 3 != 0:
            return []
        
        # 缓存键
        cache_key = tuple(sorted((t.suit, t.value, c) for t, c in tile_counts.items()))
        if cache_key in YakuAnalyzer._decompose_cache:
            return YakuAnalyzer._decompose_cache[cache_key]
        
        results = []
        sorted_tiles = sorted(tile_counts.keys(), key=lambda t: (t.suit, t.value))
        min_tile = sorted_tiles[0]
        
        # 尝试1：刻子
        if tile_counts[min_tile] >= 3:
            remaining = Counter(tile_counts)
            remaining[min_tile] -= 3
            if remaining[min_tile] == 0:
                del remaining[min_tile]
            for sub in YakuAnalyzer._decompose_4mentsu(remaining):
                results.append([('koutsu', min_tile)] + sub)
        
        # 尝试2：顺子（数牌，min_tile.value <= 7）
        if min_tile.suit != 'honor' and min_tile.value <= 7:
            t2 = MahjongTile(min_tile.suit, min_tile.value + 1)
            t3 = MahjongTile(min_tile.suit, min_tile.value + 2)
            if tile_counts.get(t2, 0) >= 1 and tile_counts.get(t3, 0) >= 1:
                remaining = Counter(tile_counts)
                remaining[min_tile] -= 1
                remaining[t2] -= 1
                remaining[t3] -= 1
                if remaining[min_tile] == 0:
                    del remaining[min_tile]
                if remaining[t2] == 0:
                    del remaining[t2]
                if remaining[t3] == 0:
                    del remaining[t3]
                for sub in YakuAnalyzer._decompose_4mentsu(remaining):
                    results.append([('shuntsu', min_tile)] + sub)
        
        YakuAnalyzer._decompose_cache[cache_key] = results
        return results
    
    @staticmethod
    def _can_decompose(tile_counts: Counter) -> bool:
        """检查14张牌能否拆成4面子+1雀头"""
        return len(YakuAnalyzer._decompose_4m1p(tile_counts)) > 0
    
    @staticmethod
    def _get_all_mentsu(tile_counts: Counter) -> List[List[Tuple]]:
        """获取所有面子+雀头拆解方式（含雀头信息）
        返回: [(mentsu_list, pair_tile), ...]
        """
        return YakuAnalyzer._decompose_4m1p(tile_counts)
    
    # ============================================================
    # 主分析入口
    # ============================================================

    @staticmethod
    def analyze_yaku(hand_tiles: List[MahjongTile], winning_tile: Optional[MahjongTile] = None,
                     is_menzen: bool = True, is_richi: bool = False,
                     is_tsumo: bool = False, round_wind: int = None,
                     seat_wind: int = None, is_sanma: bool = False,
                     melds: List = None, context: Dict = None) -> List[str]:
        """分析手牌可能的役种 —— **兼容接口，只返回役名列表**。

        参数:
            hand_tiles: 手牌列表(14张=4面子+雀头；13张时按"潜力"给名称)
            winning_tile: 和牌张（决定平和/单骑/嵌张/边张、四暗刻单骑、国士十三面）
            is_menzen: 是否门清（暗杠**不算**破门清）
            is_richi: 是否已立直
            is_tsumo: 是否自摸
            round_wind: 场风(1=东,2=南,3=西,4=北)
            seat_wind: 自风(1=东,2=南,3=西,4=北)
            is_sanma: 是否3人麻将
            melds: 副露列表，元素为 {'tiles':[...], 'type':'chi'/'pon'/'kan',
                   'is_ankan':bool} 或纯牌列表。**只用来识别明刻/杠**，
                   牌面本身仍从 hand_tiles 读（调用方喂的是等效手牌）。
            context: 外部状态（这些没法从牌面看出来）：
                   is_ippatsu / is_rinshan / is_chankan / is_haitei /
                   is_houtei / is_tenhou / is_chiihou / kan_count / is_dealer

        需要番数/符数/点数请用 analyze_yaku_detail()（本方法就是它的薄包装）。
        """
        detail = YakuAnalyzer.analyze_yaku_detail(
            hand_tiles, winning_tile=winning_tile, is_menzen=is_menzen,
            is_richi=is_richi, is_tsumo=is_tsumo, round_wind=round_wind,
            seat_wind=seat_wind, is_sanma=is_sanma, melds=melds, context=context)
        return list(detail.get('names') or [])

    @staticmethod
    def analyze_yaku_detail(hand_tiles: List[MahjongTile],
                            winning_tile: Optional[MahjongTile] = None,
                            is_menzen: bool = True, is_richi: bool = False,
                            is_tsumo: bool = False, round_wind: int = None,
                            seat_wind: int = None, is_sanma: bool = False,
                            melds: List = None,
                            context: Dict = None) -> Dict:
        """【第五十三轮】役种 + 番数 + 符数 + 打点 一次算完。

        返回 dict:
            yaku      : [{'name','han','yakuman','label'}, ...]
            names     : [役名, ...]（与旧 analyze_yaku 完全一致）
            total_han : 合计番数（役满时为 0，另见 yakuman）
            yakuman   : 役满倍数（0=非役满）
            fu        : 符数（和了形才算；潜力态为 None）
            fu_detail : [(说明, 符), ...]
            score     : {'limit','base','ron','tsumo_dealer','tsumo_non','total'}
            is_win_form: 这 14 张是否真的是和了形
            warn      : 提示文案（无役 / 非和了形等）

        设计要点（为什么不是一个巨大的函数体）：
          · **牌面型役**（断幺九/混一色/役满…）在一整手牌上判定一次；
          · **结构型役**（平和/一杯口/三色/一气/全带/暗刻数/对对和）必须
            逐种"4面子1雀头"拆法分别判定，再**取打点最高**的那种拆法
            —— 同一手牌可能拆成平和也可能拆成对对和，报哪个要看分。
        """
        out = {'yaku': [], 'names': [], 'total_han': 0, 'yakuman': 0,
               'fu': None, 'fu_detail': [], 'score': None,
               'is_win_form': False, 'warn': ''}
        if not hand_tiles:
            return out

        ctx = dict(context or {})
        YakuAnalyzer._decompose_cache.clear()

        tiles = list(hand_tiles)
        tc = Counter(tiles)
        n = len(tiles)

        # ---- 副露解析：明刻集合 / 杠信息 ----
        open_koutsu, kan_map, kan_from_melds = YakuAnalyzer._parse_melds(melds)
        kan_count = max(int(ctx.get('kan_count') or 0), kan_from_melds)

        kokushi = YakuAnalyzer._is_kokushi(tiles, tc)
        chiitoi = bool(is_menzen) and YakuAnalyzer._is_chiitoitsu(tiles, tc)
        decomps = YakuAnalyzer._decompose_4m1p(tc) if n == 14 else []
        is_win_form = bool(kokushi or chiitoi or decomps)
        out['is_win_form'] = is_win_form

        # ================= 牌面型役（与拆法无关） =================
        hand_yaku = []
        if is_richi and is_menzen:
            hand_yaku.append('立直')
            if ctx.get('is_ippatsu'):
                hand_yaku.append('一发')
        if is_menzen and is_tsumo:
            hand_yaku.append('门前清自摸和')
        if ctx.get('is_rinshan'):
            hand_yaku.append('岭上开花')
        if ctx.get('is_chankan'):
            hand_yaku.append('抢杠')
        if ctx.get('is_haitei'):
            hand_yaku.append('海底捞月')
        if ctx.get('is_houtei'):
            hand_yaku.append('河底捞鱼')
        if ctx.get('is_tenhou'):
            hand_yaku.append('天和')
        if ctx.get('is_chiihou'):
            hand_yaku.append('地和')

        if YakuAnalyzer._is_tanyao(tiles, tc):
            hand_yaku.append('断幺九')
        hand_yaku.extend(YakuAnalyzer._get_yakuhai(tc, round_wind, seat_wind))
        if YakuAnalyzer._is_honiisou(tiles, tc):
            hand_yaku.append('混一色')
        if YakuAnalyzer._is_chiniisou(tiles, tc):
            hand_yaku.append('清一色')
        if YakuAnalyzer._is_honroutou(tiles, tc, is_chiitoi=chiitoi):
            hand_yaku.append('混老头')
        if YakuAnalyzer._is_chinroutou(tiles, tc):
            hand_yaku.append('清老头')
        if YakuAnalyzer._is_tsuiisou(tiles, tc, is_chiitoi=chiitoi):
            hand_yaku.append('字一色')
        if YakuAnalyzer._is_ryuuiisou(tiles, tc):
            hand_yaku.append('绿一色')
        # 九莲宝灯：门清专属，且"纯正（九面待ち）"要双倍 ⇒ 靠和牌张分档
        if is_menzen:
            _ch = YakuAnalyzer._chuuren_kind(tiles, tc, winning_tile)
            if _ch == 2:
                hand_yaku.append('纯正九莲宝灯')
            elif _ch == 1:
                hand_yaku.append('九莲宝灯')
        if YakuAnalyzer._is_daisangen(tiles, tc):
            hand_yaku.append('大三元')
        # 【第五十三轮】三麻**也能**做四喜（北只是"可拔"不是"不存在"，
        # 手里攒够 3 张北就能成刻），原 `not is_sanma` 会漏报役满。
        if YakuAnalyzer._is_daisuushii(tiles, tc):
            hand_yaku.append('大四喜')
        elif YakuAnalyzer._is_shousuushii(tiles, tc):
            hand_yaku.append('小四喜')
        if kan_count >= 4:
            hand_yaku.append('四杠子')
        elif kan_count >= 3:
            hand_yaku.append('三杠子')

        # ================= 和了形：结构型役逐拆法比打点 =================
        best = None      # (总分, names, fu, fu_detail, han, yakuman, score)

        if kokushi:
            pair_tile = None
            for t, c in tc.items():
                if c >= 2:
                    pair_tile = t
                    break
            # 十三面待ち：和了张正是那个对子 ⇒ 和牌前手里是"13 种各一张"
            _is_13 = (winning_tile is not None and pair_tile is not None
                      and winning_tile == pair_tile and tc.get(pair_tile, 0) == 2)
            names = list(dict.fromkeys(hand_yaku +
                                       ['国士十三面' if _is_13 else '国士无双']))
            names, han, ym = YakuAnalyzer._collapse_yakuman(names, is_menzen,
                                                           is_tsumo, ctx)
            sc = YakuAnalyzer.score(han, 0, bool(ctx.get('is_dealer')),
                                    is_tsumo, ym)
            best = (sc.get('total', 0), names, None, [], han, ym, sc)

        elif chiitoi:
            names = list(dict.fromkeys(hand_yaku + ['七对子']))
            names, han, ym = YakuAnalyzer._collapse_yakuman(names, is_menzen,
                                                           is_tsumo, ctx)
            fu = 25
            sc = YakuAnalyzer.score(han, fu, bool(ctx.get('is_dealer')),
                                    is_tsumo, ym)
            best = (sc.get('total', 0), names, fu, [('七对子固定', 25)], han, ym, sc)

        elif decomps:
            for mentsu_list, pair_tile in decomps:
                struct = YakuAnalyzer._struct_yaku(
                    mentsu_list, pair_tile,
                    is_menzen=is_menzen, round_wind=round_wind,
                    seat_wind=seat_wind, winning_tile=winning_tile,
                    is_tsumo=is_tsumo, open_koutsu=open_koutsu)
                names = list(dict.fromkeys(hand_yaku + struct['names']))
                if '二杯口' in names and '一杯口' in names:
                    names.remove('一杯口')      # 二杯口吃掉一杯口
                names, han, ym = YakuAnalyzer._collapse_yakuman(
                    names, is_menzen, is_tsumo, ctx)
                fu, fu_detail = YakuAnalyzer._calc_fu(
                    mentsu_list, pair_tile, struct['wait'], is_menzen, is_tsumo,
                    round_wind, seat_wind, open_koutsu, kan_map,
                    winning_tile=winning_tile)
                fu = YakuAnalyzer._finalize_fu(fu, names, is_tsumo, is_menzen)
                sc = YakuAnalyzer.score(han, fu, bool(ctx.get('is_dealer')),
                                        is_tsumo, ym)
                key = (sc.get('total', 0), han, fu)
                if best is None or key > best[0]:
                    best = (key, names, fu, fu_detail, han, ym, sc)

        if best is None:
            # 非和了形（13 张/散牌）：只能给"役种潜力"，不给番符
            names = list(dict.fromkeys(hand_yaku))
            out['names'] = names
            out['yaku'] = [YakuAnalyzer.yaku_entry(nm, is_menzen) for nm in names]
            if not names:
                out['warn'] = '无确定役种，注意保证有役'
            return out

        _, names, fu, fu_detail, han, ym, sc = best
        out['names'] = names
        out['yaku'] = [YakuAnalyzer.yaku_entry(nm, is_menzen) for nm in names]
        out['total_han'] = han
        out['yakuman'] = ym
        if ym:
            # 役满不数符（雀魂只看役满倍数），符/明细留空免得展示层误读
            out['fu'] = None
            out['fu_detail'] = []
        else:
            out['fu'] = fu
            out['fu_detail'] = fu_detail
        out['score'] = sc
        if not names:
            out['warn'] = '无确定役种，注意保证有役'
        return out

    # ============================================================
    # 番数 / 符数 / 打点
    # ============================================================

    @staticmethod
    def _parse_melds(melds):
        """把副露列表归一化成 (明刻牌集合, {牌: 是否暗杠}, 杠数)。

        兼容三种形状：dict / 纯牌列表 / None。**不要假设元素一定是 dict**
        —— 第四十四轮拦截器给的是 list，历史上已经因此静默丢过一次提醒。
        """
        open_koutsu, kan_map, kan_count = set(), {}, 0
        for m in (melds or []):
            try:
                if isinstance(m, dict):
                    mt = list(m.get('tiles') or [])
                    mtype = m.get('type') or ''
                    is_ankan = bool(m.get('is_ankan'))
                elif isinstance(m, (list, tuple)):
                    mt, mtype, is_ankan = list(m), '', False
                else:
                    continue
            except Exception:
                continue
            if not mt:
                continue
            if mtype == 'kan' or len(mt) >= 4:
                kan_count += 1
                kan_map[mt[0]] = is_ankan
                if not is_ankan:
                    open_koutsu.add(mt[0])
            elif mtype == 'pon':
                open_koutsu.add(mt[0])
        return open_koutsu, kan_map, kan_count

    @staticmethod
    def _wait_type(mentsu_list, pair_tile, winning_tile) -> Optional[str]:
        """判定和牌张的**待ち形**：tanki/shanpon/kanchan/penchan/ryanmen。

        返回 None = 没给和牌张（无法判断，平和按"两面"乐观处理，
        因为调用方看到的是"现在这 14 张"，本来就没有待ち形可言）。
        """
        if winning_tile is None:
            return None
        if pair_tile is not None and winning_tile == pair_tile:
            return 'tanki'
        for mtype, mv in mentsu_list:
            if mtype == 'koutsu':
                if mv == winning_tile:
                    return 'shanpon'
            elif getattr(mv, 'suit', None) == getattr(winning_tile, 'suit', None):
                d = winning_tile.value - mv.value
                if d < 0 or d > 2:
                    continue
                if d == 1:
                    return 'kanchan'
                if d == 2 and mv.value == 1:
                    return 'penchan'      # 12 听 3
                if d == 0 and mv.value == 7:
                    return 'penchan'      # 89 听 7
                return 'ryanmen'
        return None

    @staticmethod
    def _is_yakuhai_pair(pair_tile, round_wind=None, seat_wind=None) -> bool:
        if pair_tile is None or not pair_tile.is_honor():
            return False
        if pair_tile.value in (5, 6, 7):
            return True
        if round_wind and pair_tile.value == round_wind:
            return True
        if seat_wind and pair_tile.value == seat_wind:
            return True
        return False

    @staticmethod
    def _struct_yaku(mentsu_list, pair_tile, is_menzen=True, round_wind=None,
                     seat_wind=None, winning_tile=None, is_tsumo=False,
                     open_koutsu=None) -> Dict:
        """**单种拆法**下能成立的"结构型役"。

        这些役换个拆法就没/有了，必须逐拆法算（再由调用方取打点最高的）。
        """
        open_koutsu = open_koutsu or set()
        names = []
        wait = YakuAnalyzer._wait_type(mentsu_list, pair_tile, winning_tile)
        all_shuntsu = all(t == 'shuntsu' for t, _ in mentsu_list)
        all_koutsu = all(t == 'koutsu' for t, _ in mentsu_list)

        # ---- 平和：4顺子 + 非役牌雀头 + 两面听 ----
        if (is_menzen and all_shuntsu and wait in ('ryanmen', None)
                and not YakuAnalyzer._is_yakuhai_pair(pair_tile, round_wind,
                                                      seat_wind)):
            names.append('平和')

        # ---- 一杯口 / 二杯口 ----
        if is_menzen:
            sc = Counter((v.suit, v.value) for t, v in mentsu_list
                         if t == 'shuntsu')
            dup_pairs = sum(c // 2 for c in sc.values())
            if dup_pairs >= 2:
                names.append('二杯口')
            elif dup_pairs == 1:
                names.append('一杯口')

        # ---- 三色同顺 ----
        shuntsu_by_suit = {}
        for t, v in mentsu_list:
            if t == 'shuntsu':
                shuntsu_by_suit.setdefault(v.suit, set()).add(v.value)
        if len(shuntsu_by_suit) == 3:
            for v in range(1, 8):
                if all(v in vals for vals in shuntsu_by_suit.values()):
                    names.append('三色同顺')
                    break

        # ---- 一气通贯 ----
        for vals in shuntsu_by_suit.values():
            if {1, 4, 7}.issubset(vals):
                names.append('一气通贯')
                break

        # ---- 三色同刻 ----
        koutsu_by_suit = {}
        for t, v in mentsu_list:
            if t == 'koutsu':
                koutsu_by_suit[v.suit] = v.value
        if len(koutsu_by_suit) == 3 and len(set(koutsu_by_suit.values())) == 1:
            names.append('三色同刻')

        # ---- 全带幺九（混/纯）----
        if YakuAnalyzer._is_chantai_struct(mentsu_list, pair_tile):
            has_honor = any(v.suit == 'honor' for t, v in mentsu_list
                            if t == 'koutsu') or (
                pair_tile is not None and pair_tile.suit == 'honor')
            names.append('混全带幺九' if has_honor else '纯全带幺九')

        # ---- 对对和 ----
        if all_koutsu:
            names.append('对对和')

        # ---- 小三元（三元牌两种刻子 + 一种雀头）----
        _sangen = [v for t, v in mentsu_list
                   if t == 'koutsu' and v.suit == 'honor' and v.value in (5, 6, 7)]
        if (len(_sangen) == 2 and pair_tile is not None
                and pair_tile.suit == 'honor' and pair_tile.value in (5, 6, 7)):
            names.append('小三元')

        # ---- 暗刻数（三暗刻 / 四暗刻 / 四暗刻单骑）----
        ankou = 0
        for t, v in mentsu_list:
            if t != 'koutsu' or v in open_koutsu:
                continue
            # 双碰荣和：和牌张补的那个刻子是明刻
            if (wait == 'shanpon' and not is_tsumo
                    and winning_tile is not None and v == winning_tile):
                continue
            ankou += 1
        if ankou >= 4:
            names.append('四暗刻单骑' if wait == 'tanki' else '四暗刻')
        elif ankou == 3:
            names.append('三暗刻')

        return {'names': names, 'wait': wait}

    @staticmethod
    def _is_chantai_struct(mentsu_list, pair_tile) -> bool:
        """全带幺九（结构判定）：每个面子和雀头都含幺九牌。"""
        if pair_tile is None or not pair_tile.is_yaochu():
            return False
        for t, v in mentsu_list:
            if t == 'shuntsu':
                if v.value not in (1, 7):
                    return False
            else:
                if not v.is_yaochu():
                    return False
        return True

    @staticmethod
    def _calc_fu(mentsu_list, pair_tile, wait, is_menzen, is_tsumo,
                 round_wind, seat_wind, open_koutsu, kan_map,
                 winning_tile=None):
        """符数计算（雀魂口径）。返回 (原始符合计, [(说明,符), ...])。

        **原始符合计还要过 _finalize_fu()**：七对子 25 固定、平和自摸 20 固定、
        其余向上取整到 10 且不足 30 补到 30。
        """
        open_koutsu = open_koutsu or set()
        kan_map = kan_map or {}
        fu = 20
        detail = [('底符', 20)]

        if is_menzen and not is_tsumo:
            fu += 10
            detail.append(('门清荣和', 10))
        if is_tsumo:
            fu += 2
            detail.append(('自摸', 2))

        pf = 0
        if pair_tile is not None and pair_tile.is_honor():
            if pair_tile.value in (5, 6, 7):
                pf += 2
            if round_wind and pair_tile.value == round_wind:
                pf += 2
            if seat_wind and pair_tile.value == seat_wind:
                pf += 2
            if pf:
                detail.append((f'雀头{pair_tile}(役牌)', pf))
        fu += pf

        for t, v in mentsu_list:
            if t != 'koutsu':
                continue
            yaochu = v.is_yaochu()
            is_kan = v in kan_map
            # 暗刻判定：不在明刻集合里，且（有杠信息时）杠是暗杠
            if v in open_koutsu:
                is_an = False                      # 碰/明杠来的
            elif is_kan:
                is_an = bool(kan_map.get(v, False))
            elif (wait == 'shanpon' and not is_tsumo
                  and winning_tile is not None and v == winning_tile):
                is_an = False                      # 双碰荣和补出来的刻子是明刻
            else:
                is_an = True
            if is_kan:
                add = (16 if yaochu else 8) * (2 if is_an else 1)
                detail.append((f"{'暗' if is_an else '明'}杠{v}", add))
            else:
                if yaochu:
                    add = 8 if is_an else 4
                else:
                    add = 4 if is_an else 2
                detail.append((f"{'暗' if is_an else '明'}刻{v}", add))
            fu += add

        if wait in ('tanki', 'kanchan', 'penchan'):
            add = 2
            fu += add
            detail.append(({'tanki': '单骑', 'kanchan': '嵌张',
                            'penchan': '边张'}[wait], add))

        return fu, detail

    @staticmethod
    def _finalize_fu(raw_fu, names, is_tsumo, is_menzen) -> int:
        """把原始符合计收成"实际符数"。"""
        if '七对子' in (names or []):
            return 25
        if '平和' in (names or []) and is_tsumo:
            return 20                    # 平和自摸固定 20 符
        fu = int(math.ceil(raw_fu / 10.0) * 10)
        if fu < 30:
            fu = 30                      # 雀魂：不足 30 符（含喰い平和形荣和）按 30
        return fu

    @staticmethod
    def _collapse_yakuman(names, is_menzen, is_tsumo, ctx) -> Tuple[List[str], int, int]:
        """汇总番数；**役满在场时普通役全部让位**（雀魂只结算役满）。"""
        han, ym = 0, 0
        for nm in names:
            info = YAKU_TABLE.get(nm) or YAKU_TABLE.get(YAKU_ALIAS.get(nm, ''))
            if not info:
                continue
            closed, open_, y = info
            if y:
                ym += y
                continue
            h = closed if is_menzen else open_
            if h <= 0:
                continue
            han += h
        if ym > 0:
            kept = [nm for nm in names
                    if (YAKU_TABLE.get(nm) or (0, 0, 0))[2] > 0]
            return list(dict.fromkeys(kept)), 0, ym
        return list(dict.fromkeys(names)), han, 0

    @staticmethod
    def score(han: int, fu: int, is_dealer: bool = False,
              is_tsumo: bool = False, yakuman: int = 0) -> Dict:
        """番符 → 打点（雀魂段位场：**无切上满贯**、13 番以上累计役满）。

        【r57.39 修正】原实现把 `base >= 1920` 判成满贯（切上满贯），
        与雀魂不符。雀魂段位场沿用天凤规则，**不启用切上满贯**：
          · 4 番 30 符 base=1920 ⇒ 闲家荣和 **7700**（不是满贯 8000）
          · 3 番 60 符 base=1920 ⇒ 闲家荣和 **7700**
          · 3 番 70 符 base=2240 / 4 番 40 符 base=2560 ⇒ 才封顶满贯 8000
        证据：雀魂实战与攻略普遍写「30符4番7700，立直后才变 5 番满贯8000」。
        """
        out = {'limit': '', 'base': 0, 'ron': None,
               'tsumo_dealer': None, 'tsumo_non': None, 'total': 0}
        fu = max(0, int(fu or 0))
        han = max(0, int(han or 0))
        if yakuman > 0:
            base = 8000 * yakuman
            out['limit'] = '役满' if yakuman == 1 else f'{yakuman}倍役满'
        elif han >= 13:
            base, out['limit'] = 8000, '累计役满'
        elif han >= 11:
            base, out['limit'] = 6000, '三倍满'
        elif han >= 8:
            base, out['limit'] = 4000, '倍满'
        elif han >= 6:
            base, out['limit'] = 3000, '跳满'
        elif han >= 5:
            base, out['limit'] = 2000, '满贯'
        elif han <= 0 or fu <= 0:
            return out
        else:
            base = fu * (2 ** (han + 2))
            # 【r57.39】雀魂无切上满贯：只有 base 真的 > 2000 才封顶。
            # 1920（4番30符 / 3番60符）照实算 ⇒ 7700，不进满贯。
            if base > 2000:
                base, out['limit'] = 2000, '满贯'
        out['base'] = base

        def _c100(x):
            return int(math.ceil(x / 100.0)) * 100

        # 【第五十三轮】荣和/自摸**两条都算**（展示层要一起给"荣和 X / 自摸 Y-Z"），
        # 'total' 只用于拆法比大小，取调用方关心的那一条。
        out['ron'] = _c100(base * (6 if is_dealer else 4))
        if is_dealer:
            out['tsumo_dealer'] = _c100(base * 2)     # 三家各付这么多
            out['total'] = (out['tsumo_dealer'] * 3) if is_tsumo else out['ron']
        else:
            out['tsumo_dealer'] = _c100(base * 2)     # 庄家付
            out['tsumo_non'] = _c100(base)            # 闲家各付
            out['total'] = ((out['tsumo_dealer'] + out['tsumo_non'] * 2)
                            if is_tsumo else out['ron'])
        return out

    @staticmethod
    def yaku_entry(name: str, is_menzen: bool = True) -> Dict:
        """单个役 → {'name','han','yakuman','label'}（label 可直接显示）。"""
        info = YAKU_TABLE.get(name)
        if not info:
            return {'name': name, 'han': 0, 'yakuman': 0, 'label': name}
        closed, open_, y = info
        if y:
            lbl = f"{name}({'双倍役满' if y >= 2 else '役满'})"
            return {'name': name, 'han': 0, 'yakuman': y, 'label': lbl}
        h = closed if is_menzen else open_
        if h <= 0:
            return {'name': name, 'han': 0, 'yakuman': 0,
                    'label': f"{name}(门清限定)"}
        if not is_menzen and open_ < closed:
            lbl = f"{name}({h}番·副露降)"
        else:
            lbl = f"{name}({h}番)"
        return {'name': name, 'han': h, 'yakuman': 0, 'label': lbl}

    @staticmethod
    def format_detail(detail: Dict, is_dealer: bool = False,
                      is_tsumo: bool = False) -> List[str]:
        """把 analyze_yaku_detail 的结果排成**给人看的几行**。

        第一行固定是"合计"（打点结论前置，用户偏好），后面跟符的明细
        （只在真的算出打点时才给，否则一行都不给，避免"潜力态"出现假打点）。
        """
        lines = []
        d = detail or {}
        yk = d.get('yaku') or []
        if not yk:
            return lines
        names = [e['label'] for e in yk]
        lines.append('✅ ' + ' + '.join(names))
        sc = d.get('score') or {}
        ym = d.get('yakuman') or 0
        han = d.get('total_han') or 0
        fu = d.get('fu')
        if not sc or (han <= 0 and ym <= 0):
            return lines
        if ym > 0:
            head = sc.get('limit') or '役满'
        else:
            head = f"{han}番"
            if fu:
                head += f"{fu}符"
            if sc.get('limit'):
                head += f"·{sc['limit']}"
        pay = ''
        if is_tsumo:
            if sc.get('tsumo_dealer') and sc.get('tsumo_non'):
                pay = f"自摸 {sc['tsumo_non']}-{sc['tsumo_dealer']}"
            elif sc.get('tsumo_dealer'):
                pay = f"自摸 {sc['tsumo_dealer']}∀"
        elif sc.get('ron'):
            pay = f"荣和 {sc['ron']}"
        if not pay and not ym:
            return lines
        lines.append(f"💰 {head}" + (f" → {pay}" if pay else ''))
        return lines

    # ============================================================
    # 1番役种
    # ============================================================
    
    @staticmethod
    def _is_pinfu(tiles: List[MahjongTile], tile_counts: Counter = None, 
                  round_wind: int = None, seat_wind: int = None) -> bool:
        """检查平和（4顺子+1对子，雀头非役牌，全部两面听）
        
        规则：
        1. 4个顺子+1个对子
        2. 雀头不是役牌（三元牌、场风、自风）
        3. 所有面子都是顺子（无刻子）
        4. 全部两面听（非边张、非坎张）
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        decompositions = YakuAnalyzer._decompose_4m1p(tile_counts)
        if not decompositions:
            return False
        
        for mentsu_list, pair_tile in decompositions:
            # 全部必须是顺子（无刻子）
            if any(mtype == 'koutsu' for mtype, _ in mentsu_list):
                continue
            
            # 雀头不能是役牌
            if pair_tile.is_honor():
                # 三元牌
                if pair_tile.value in [5, 6, 7]:
                    continue
                # 场风
                if round_wind and pair_tile.value == round_wind:
                    continue
                # 自风
                if seat_wind and pair_tile.value == seat_wind:
                    continue
                # 其他字牌做雀头可以（非役牌）
            elif pair_tile.is_terminal():
                # 老头牌做雀头可以（非役牌，但平和要求两面听）
                pass
            
            # 检查所有顺子不能是边张或坎张听
            # 平和的顺子本身没有限制（234、345、456、567、678都可以）
            # 关键是听牌时全部两面听，但这里检查手牌结构
            # 只要有一种拆法全是顺子+非役牌雀头，就算平和
            return True
        
        return False
    
    @staticmethod
    def _is_tanyao(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查断幺九（无老头牌和字牌）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        return all(not tile.is_yaochu() for tile in tile_counts.keys())
    
    @staticmethod
    def _is_iipeikou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查一杯口（同一花色两组完全相同的顺子）
        
        如234m、234m
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            # 统计同花色同位置的顺子
            shuntsu_count = Counter()
            for mtype, tile in mentsu_list:
                if mtype == 'shuntsu':
                    shuntsu_count[(tile.suit, tile.value)] += 1
            # 有至少一对相同的顺子
            if any(c >= 2 for c in shuntsu_count.values()):
                return True
        return False
    
    @staticmethod
    def _get_yakuhai(tile_counts: Counter, round_wind: int = None, seat_wind: int = None) -> List[str]:
        """检查役牌（三元牌+场风+自风），返回役种列表。

        【第五十三轮】原来三处都 append 同一个"役牌"、还有 `break` 只报一次：
        雀魂里 **白/发/中 各自 1 番**（三暗刻的三元牌就是 3 番），场风与自风
        也各自成役，**连风牌（场风==自风）是 2 番**。番数靠名字查表，
        所以这里必须报成各自独立的名字，不能合并。
        """
        result = []
        for val, name in ((5, '役牌·白'), (6, '役牌·发'), (7, '役牌·中')):
            if tile_counts.get(MahjongTile('honor', val), 0) >= 3:
                result.append(name)
        _rw = round_wind if round_wind in (1, 2, 3, 4) else None
        _sw = seat_wind if seat_wind in (1, 2, 3, 4) else None
        if _rw and tile_counts.get(MahjongTile('honor', _rw), 0) >= 3:
            result.append('役牌·场风')
        if _sw and tile_counts.get(MahjongTile('honor', _sw), 0) >= 3:
            if _rw and _sw == _rw:
                # 连风牌：场风=自风，两番（不能和上面的场风重复计成 1+1=2）
                if '役牌·场风' in result:
                    result.remove('役牌·场风')
                result.append('连风牌')
            else:
                result.append('役牌·自风')
        return result
    
    # ============================================================
    # 2番役种
    # ============================================================
    
    @staticmethod
    def _is_chiitoitsu(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查七对子（7个不同的对子）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        # 7个对子
        pairs = sum(1 for c in tile_counts.values() if c == 2)
        # 不能有刻子（3张相同）
        has_triplet = any(c >= 3 for c in tile_counts.values())
        return pairs == 7 and not has_triplet
    
    @staticmethod
    def _is_toitoihou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查对对和（4组刻子+1对子）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        # 4个刻子+1个对子
        triplets = sum(1 for c in tile_counts.values() if c >= 3)
        pairs = sum(1 for c in tile_counts.values() if c == 2)
        # 刻子+对子=5, 且总共14张
        if triplets == 4 and pairs == 1:
            return True
        # 也可能有4刻+雀头其中雀头是刻子中拆出
        # 更精确检查
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            if all(mtype == 'koutsu' for mtype, _ in mentsu_list):
                return True
        return False
    
    @staticmethod
    def _is_chantai(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查混全带幺九
        
        规则：所有面子（顺子/刻子）和雀头都必须包含至少一张幺九牌（1或9或字牌）。
        - 顺子只能是123或789（含1或9），不能是234/345/456/567/678
        - 刻子必须是幺九牌的刻子
        - 雀头必须是幺九牌
        - 至少有1张字牌（否则为纯全带幺九）
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        has_honor = any(t.suit == 'honor' for t in tile_counts.keys())
        if not has_honor:
            return False  # 无字牌则非"混"全带幺九
        
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            # 雀头必须是幺九牌
            if not pair_tile.is_yaochu():
                continue
            
            all_ok = True
            for mtype, tile in mentsu_list:
                if mtype == 'shuntsu':
                    # 顺子必须是123或789
                    if tile.value not in [1, 7]:
                        all_ok = False
                        break
                elif mtype == 'koutsu':
                    # 刻子必须是幺九牌
                    if not tile.is_yaochu():
                        all_ok = False
                        break
            
            if all_ok:
                return True
        
        return False
    
    @staticmethod
    def _is_sanshoku(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查三色同顺（万筒条同数顺子）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            # 同花色可能有多条顺子，用list存储
            shuntsu_by_suit = {}  # suit -> list of starting values
            for mtype, tile in mentsu_list:
                if mtype == 'shuntsu':
                    if tile.suit not in shuntsu_by_suit:
                        shuntsu_by_suit[tile.suit] = []
                    shuntsu_by_suit[tile.suit].append(tile.value)
            # 检查3花色各取1条同数顺子
            if len(shuntsu_by_suit) == 3:
                for v in range(1, 8):
                    if all(v in vals for vals in shuntsu_by_suit.values()):
                        return True
        return False
    
    @staticmethod
    def _is_ittsu(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查一气通贯（同花色123+456+789）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            # 按花色收集顺子
            shuntsu_by_suit = {}  # suit -> set of starting values
            for mtype, tile in mentsu_list:
                if mtype == 'shuntsu':
                    if tile.suit not in shuntsu_by_suit:
                        shuntsu_by_suit[tile.suit] = set()
                    shuntsu_by_suit[tile.suit].add(tile.value)
            # 检查是否有花色包含1,4,7
            for suit, vals in shuntsu_by_suit.items():
                if {1, 4, 7}.issubset(vals):
                    return True
        return False
    
    @staticmethod
    def _is_sanshoku_doukou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查三色同刻（万筒条同数刻子）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            koutsu_by_suit = {}
            for mtype, tile in mentsu_list:
                if mtype == 'koutsu':
                    koutsu_by_suit[tile.suit] = tile.value
            if len(koutsu_by_suit) == 3:
                vals = list(koutsu_by_suit.values())
                if vals[0] == vals[1] == vals[2]:
                    return True
        return False
    
    @staticmethod
    def _is_sanankou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查三暗刻（3组暗刻）
        
        注意：这里只检测手牌中的刻子，不区分暗刻/明刻
        实际需要副露信息才能区分，这里简化为手牌中3组刻子
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            koutsu_count = sum(1 for mtype, _ in mentsu_list if mtype == 'koutsu')
            if koutsu_count >= 3:
                return True
        return False
    
    @staticmethod
    def _is_shousangen(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查小三元（中发白两个刻子+一个对子）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        
        # 统计三元牌
        sangen_triplets = 0
        sangen_pairs = 0
        for val in [5, 6, 7]:  # 白发中
            c = tile_counts.get(MahjongTile('honor', val), 0)
            if c >= 3:
                sangen_triplets += 1
            elif c == 2:
                sangen_pairs += 1
        
        return sangen_triplets == 2 and sangen_pairs == 1
    
    # ============================================================
    # 3-6番役种
    # ============================================================
    
    @staticmethod
    def _is_honiisou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查混一色（一种数牌+字牌）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        
        suits_present = set(t.suit for t in tile_counts.keys() if t.suit != 'honor')
        honors_present = any(t.suit == 'honor' for t in tile_counts.keys())
        
        # 恰好1种数牌+字牌
        return len(suits_present) == 1 and honors_present
    
    @staticmethod
    def _is_junchantai(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查纯全带幺九
        
        规则：所有面子和雀头都带数字1或9，不含字牌
        - 顺子只能是123或789
        - 刻子必须是1或9的刻子
        - 雀头必须是1或9
        - 无字牌
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        # 不能有字牌
        if any(t.suit == 'honor' for t in tile_counts.keys()):
            return False
        
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            # 雀头必须是1或9
            if not pair_tile.is_terminal():
                continue
            
            all_ok = True
            for mtype, tile in mentsu_list:
                if mtype == 'shuntsu':
                    if tile.value not in [1, 7]:
                        all_ok = False
                        break
                elif mtype == 'koutsu':
                    if not tile.is_terminal():
                        all_ok = False
                        break
            
            if all_ok:
                return True
        
        return False
    
    @staticmethod
    def _is_ryanpeikou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查二杯口（两组一杯口=同一花色4张相同顺子×2）
        
        如234m234m 567p567p
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            shuntsu_count = Counter()
            for mtype, tile in mentsu_list:
                if mtype == 'shuntsu':
                    shuntsu_count[(tile.suit, tile.value)] += 1
            # 两组各2个相同顺子
            pairs_count = sum(1 for c in shuntsu_count.values() if c == 2)
            if pairs_count == 2:
                return True
        return False
    
    @staticmethod
    def _is_chiniisou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查清一色（只有万/筒/条其中一种花色）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        
        suits_present = set(t.suit for t in tile_counts.keys())
        return len(suits_present) == 1 and 'honor' not in suits_present
    
    # ============================================================
    # 役满
    # ============================================================
    
    @staticmethod
    def _is_kokushi(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查国士无双（十三幺）
        
        13种幺九牌各1张+其中1种做对子
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        
        # 13种幺九牌
        yaochu_set = set()
        for suit in ['man', 'pin', 'sou']:
            yaochu_set.add(MahjongTile(suit, 1))
            yaochu_set.add(MahjongTile(suit, 9))
        for val in [1, 2, 3, 4, 5, 6, 7]:
            yaochu_set.add(MahjongTile('honor', val))
        
        # 所有牌都是幺九牌
        if not all(t.is_yaochu() for t in tile_counts.keys()):
            return False
        
        # 检查每种幺九牌都有
        for yt in yaochu_set:
            if tile_counts.get(yt, 0) < 1:
                return False
        
        # 恰好1种有2张（对子）
        pair_count = sum(1 for c in tile_counts.values() if c == 2)
        single_count = sum(1 for c in tile_counts.values() if c == 1)
        
        return pair_count == 1 and single_count == 12
    
    @staticmethod
    def _is_daisangen(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查大三元（中发白全部刻/杠）

        【第五十三轮】原来只数 `count>=3`、不看张数也不看能不能成和 ——
        手里 9 张（中中中发发发白白白）就会被报成大三元。现在要求 14 张
        且能拆成"4 面子 + 1 雀头"。
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        for val in [5, 6, 7]:  # 白发中
            if tile_counts.get(MahjongTile('honor', val), 0) < 3:
                return False
        return YakuAnalyzer._can_decompose(tile_counts)

    @staticmethod
    def _is_daisuushii(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查大四喜（东南西北全部刻/杠）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        for val in [1, 2, 3, 4]:  # 东南西北
            if tile_counts.get(MahjongTile('honor', val), 0) < 3:
                return False
        return YakuAnalyzer._can_decompose(tile_counts)

    @staticmethod
    def _is_shousuushii(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查小四喜（东南西北3组刻子+1个对子做雀头）"""
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False

        wind_triplets = 0
        wind_pairs = 0
        for val in [1, 2, 3, 4]:  # 东南西北
            c = tile_counts.get(MahjongTile('honor', val), 0)
            if c >= 3:
                wind_triplets += 1
            elif c == 2:
                wind_pairs += 1

        return (wind_triplets == 3 and wind_pairs == 1
                and YakuAnalyzer._can_decompose(tile_counts))

    @staticmethod
    def _is_chinroutou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查清老头（**全部**由数牌 1/9 的刻子组成，无字牌）

        【第五十三轮】原来只判"每张都是 1/9"，13 张散牌、甚至不成和形的牌
        都会被报成清老头。现在要求 14 张 + 能拆成 4 面子 1 雀头
        （全是 1/9 ⇒ 面子只能是刻子，所以这条同时保证了结构是 4 刻+雀头）。
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        if any(t.suit == 'honor' for t in tile_counts.keys()):
            return False
        if not all(t.value in (1, 9) for t in tile_counts.keys()):
            return False
        return YakuAnalyzer._can_decompose(tile_counts)

    @staticmethod
    def _is_tsuiisou(tiles: List[MahjongTile],
                     tile_counts: Counter = None, is_chiitoi: bool = False) -> bool:
        """检查字一色（**全部**由字牌组成）

        字一色可以是 4 刻+雀头，也可以是 7 对子（7 种字牌各一对），
        所以 is_chiitoi 为真时不必再要求面子拆解。
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        if not all(t.suit == 'honor' for t in tile_counts.keys()):
            return False
        return bool(is_chiitoi) or YakuAnalyzer._can_decompose(tile_counts)

    @staticmethod
    def _is_ryuuiisou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查绿一色（只有 2/3/4/6/8 条和发组成）

        【第五十三轮】加 14 张 + 和形校验：绿一色只有 6 种牌，凑不出形状
        的散牌不算。
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False

        green_tiles = set()
        # 条子：2,3,4,6,8
        for val in [2, 3, 4, 6, 8]:
            green_tiles.add(MahjongTile('sou', val))
        # 发
        green_tiles.add(MahjongTile('honor', 6))

        for tile in tile_counts.keys():
            if tile not in green_tiles:
                return False
        return YakuAnalyzer._can_decompose(tile_counts)

    @staticmethod
    def _chuuren_kind(tiles: List[MahjongTile], tile_counts: Counter = None,
                      winning_tile: Optional[MahjongTile] = None) -> int:
        """九莲宝灯分档：0=不是，1=普通九莲，2=纯正九莲（九面待ち）。

        纯正判据：和了张正好是"多出来的那一种"（即和牌前手里是
        1112345678999 这 13 张，1~9 全听）。只数"是不是九莲"而不看和牌张，
        会把所有九莲都当纯正（因为 14 张减去任意一张都能还原成 13 张基准形）。
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return 0

        # 只能有一种花色
        suits_present = set(t.suit for t in tile_counts.keys())
        if len(suits_present) != 1 or 'honor' in suits_present:
            return 0

        suit = list(suits_present)[0]
        standard = {1: 3, 2: 1, 3: 1, 4: 1, 5: 1, 6: 1, 7: 1, 8: 1, 9: 3}
        actual = {v: tile_counts.get(MahjongTile(suit, v), 0) for v in range(1, 10)}

        extra = 0
        extra_val = 0
        for val in range(1, 10):
            diff = actual[val] - standard[val]
            if diff < 0:
                return 0
            extra += diff
            if diff == 1:
                extra_val = val
        if extra != 1:
            return 0
        if (winning_tile is not None and winning_tile.suit == suit
                and winning_tile.value == extra_val):
            return 2
        return 1

    @staticmethod
    def _is_chuurenpoutou(tiles: List[MahjongTile], tile_counts: Counter = None) -> bool:
        """检查九莲宝灯（同花色1112345678999+同花色任意1张）"""
        return YakuAnalyzer._chuuren_kind(tiles, tile_counts) > 0

    @staticmethod
    def _is_suuankou(tiles: List[MahjongTile], tile_counts: Counter = None,
                     open_koutsu=None, is_tsumo: bool = False,
                     winning_tile: Optional[MahjongTile] = None) -> bool:
        """检查四暗刻（**4 个暗刻**+1 对子）

        【第五十三轮】原来注释自承"不区分暗刻/明刻"，于是**碰出来的刻子**
        也会被报成四暗刻。现在：明刻（碰/明杠）不算；双碰荣和补出来的那一
        个刻子也不算（所以四暗刻荣和必然是单骑待ち）。
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        open_koutsu = open_koutsu or set()

        for mentsu_list, pair_tile in YakuAnalyzer._decompose_4m1p(tile_counts):
            ankou = 0
            for mtype, mv in mentsu_list:
                if mtype != 'koutsu' or mv in open_koutsu:
                    continue
                if (not is_tsumo and winning_tile is not None
                        and mv == winning_tile and mv != pair_tile):
                    continue      # 双碰荣和补出来的刻子是明刻
                ankou += 1
            if ankou == 4:
                return True
        return False

    # ============================================================
    # 混老头
    # ============================================================

    @staticmethod
    def _is_honroutou(tiles: List[MahjongTile], tile_counts: Counter = None,
                      is_chiitoi: bool = False) -> bool:
        """检查混老头（**全部**由幺九牌组成，且含字牌）

        【第五十三轮】原来一句 `all(tile.is_yaochu())` 了事 ——
        ①任何国士无双/清老头都会**同时**被报成混老头；
        ②13 张散牌也会被报。
        现在要求：14 张 + 含字牌 + （能拆成 4 面子 1 雀头 或 是七对子）。
        国士 13 种各一张 + 一对是**拆不出面子的**，所以自动排除。
        """
        if tile_counts is None:
            tile_counts = Counter(tiles)
        if len(tiles) != 14:
            return False
        if not all(t.is_yaochu() for t in tile_counts.keys()):
            return False
        if not any(t.suit == 'honor' for t in tile_counts.keys()):
            return False        # 无字牌 ⇒ 那是清老头
        return bool(is_chiitoi) or YakuAnalyzer._can_decompose(tile_counts)


class WinProbabilityCalculator:
    """胜率计算器"""
    
    @staticmethod
    def calculate_shanten(hand_tiles: List[MahjongTile]) -> int:
        """计算向听数"""
        if len(hand_tiles) == 0:
            return 6  # 空手牌
        
        # 简化的向听数计算
        unique_tiles = len(set(hand_tiles))
        pairs = sum(1 for count in Counter(hand_tiles).values() if count >= 2)
        
        # 基于牌数和配对数估算向听数
        base_shanten = max(0, 8 - unique_tiles - pairs)
        
        # 手牌太少时的调整
        if len(hand_tiles) < 13:
            return max(base_shanten, 14 - len(hand_tiles) - 1)
        
        return max(0, base_shanten)
    
    @staticmethod
    def estimate_win_probability(hand_tiles: List[MahjongTile], remaining_tiles: int = 70) -> float:
        """估算和牌概率

        注意：内部用的 calculate_shanten 是**粗略**估算（8 - 种类数 - 对子数），
        与精确向听引擎可能差 2~3 档。调用方若已经算好精确向听，请改用
        estimate_win_probability_by_shanten()，避免"界面写 0 向听、
        胜率却按 2 向听算"的口径矛盾。
        """
        shanten = WinProbabilityCalculator.calculate_shanten(hand_tiles)
        return WinProbabilityCalculator.estimate_win_probability_by_shanten(
            shanten, remaining_tiles)

    @staticmethod
    def estimate_win_probability_by_shanten(shanten: int, remaining_tiles: int = 70) -> float:
        """按**已知的向听数**估算和牌概率（供精确向听引擎调用）。

        【2026-10-15 新增】把概率模型和向听来源解耦：模型只有一份（就在这里），
        向听由调用方提供，从而保证"界面显示的向听"和"胜率用的向听"永远一致。
        """
        if shanten <= 0:
            # 听牌状态 - 较高概率
            return min(0.8, remaining_tiles / 100)
        elif shanten == 1:
            # 一向听 - 中等概率
            return min(0.6, remaining_tiles / 120)
        elif shanten == 2:
            # 二向听 - 较低概率
            return min(0.3, remaining_tiles / 200)
        else:
            # 多向听 - 很低概率
            return min(0.1, remaining_tiles / 300)
    
    @staticmethod
    def calculate_tile_efficiency(hand_tiles: List[MahjongTile]) -> Dict[MahjongTile, float]:
        """计算各牌的进张效率"""
        efficiency = {}
        
        for tile in hand_tiles:
            # 简化的效率计算
            if tile.is_honor() or tile.is_terminal():
                efficiency[tile] = 0.3  # 字牌和老头牌效率较低
            else:
                efficiency[tile] = 0.8  # 中张数牌效率较高
        
        return efficiency


__all__ = ['MahjongTile', 'Suit', 'YakuAnalyzer', 'WinProbabilityCalculator']