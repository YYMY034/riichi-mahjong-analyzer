#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
雀魂 WebSocket 数据拦截器

参考 https://github.com/Apricot-S/majsoulrpa 的实现方式：
1. 使用 Playwright Python 库启动 Chromium 浏览器
2. 通过 page.on("websocket") 事件拦截 WebSocket 连接
3. 通过 websocket.on("framesent") / websocket.on("framereceived") 获取原始二进制帧
4. 解析 Protobuf 编码的消息（liqi 协议），提取手牌等游戏数据

使用方法：
1. 调用 MajsoulClientLauncher.launch_with_debug() 通过 Playwright 打开雀魂网页版
2. 在浏览器中登录雀魂账号并进入对局
3. 调用 MajsoulInterceptor.start() 开始监听
4. 通过回调函数接收手牌数据

依赖：playwright
"""

import struct
import re
import logging
import threading
import time
import json
import os
import queue
from pathlib import Path
from typing import Callable, Optional, List, Dict, Any, Tuple
from collections import defaultdict

logger = logging.getLogger(__name__)

# 【r68】人机/AI 对手审计：解码 ResAuthGame.players/robots/ready_id_list 并判定
try:
    import bot_audit as _bot_audit
except Exception as _bot_audit_err:  # pragma: no cover
    _bot_audit = None
    logger.warning("bot_audit 模块加载失败: %s", _bot_audit_err)

# ==========================================
# 雀魂牌编码转换
# ==========================================
# 雀魂内部牌编码为字符串格式：
# "1m"~"9m"  万子, "0m" = 红5万
# "1p"~"9p"  筒子, "0p" = 红5筒
# "1s"~"9s"  索子, "0s" = 红5索
# "1z"~"7z"  字牌 (东南西北白发中)

def majsoul_tile_to_mahjong(tile_str: str) -> Tuple[str, int]:
    """将雀魂牌字符串转换为 (suit, value) 格式"""
    # 防御：个别消息的 tile 字段可能被解析成数字而非字符串
    if isinstance(tile_str, (int, float)):
        logging.warning(f"牌编码类型异常(str 期望): {tile_str!r}")
        return ('man', 1)
    if not tile_str or len(tile_str) < 2:
        logging.warning(f"未知牌编码: {tile_str}")
        return ('man', 1)

    num = tile_str[0]
    suit = tile_str[-1]

    # 红5处理
    if num == '0':
        num = '5'

    val = int(num)

    if suit == 'm':
        return ('man', val)
    elif suit == 'p':
        return ('pin', val)
    elif suit == 's':
        return ('sou', val)
    elif suit == 'z':
        return ('honor', val)

    logging.warning(f"未知牌编码: {tile_str}")
    return ('man', 1)


def majsoul_tiles_to_str(tiles: List[str]) -> str:
    """将雀魂牌字符串列表转为天凤牌理格式字符串

    例如 ["1m","1m","3m","4m","5m","1p","2p","1s","2s","3s","1z","1z","0m"]
    -> "11345m 12p 123s 5z" (红5万显示为0m)
    """
    if not tiles:
        return ""

    groups = defaultdict(list)
    for tile in tiles:
        if not tile or len(tile) < 2:
            continue
        suit = tile[-1]
        num = tile[0]
        groups[suit].append(num)

    result = []
    for suit in ['m', 'p', 's', 'z']:
        if suit in groups:
            nums = groups[suit]
            nums.sort()
            result.append(''.join(nums) + suit)

    return ' '.join(result)


# ==========================================
# 牌编码归一化与匹配
# ==========================================
# 字牌中文名（1z~7z），用于日志显示。原先字牌被渲染成裸数字（2z 显示为 "2"），
# 与万子编码撞脸，极易误读。
HONOR_NAMES = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}


def tile_to_readable(code: str) -> str:
    """把雀魂牌编码转成人类可读的中文，如 2z -> 南，5p -> 5筒"""
    suit, value = majsoul_tile_to_mahjong(code)
    if suit == 'honor':
        return HONOR_NAMES.get(value, f'{value}z')
    suffix_map = {'man': '万', 'pin': '筒', 'sou': '条'}
    return f'{value}{suffix_map.get(suit, "")}'


def normalize_tile_code(code: str) -> str:
    """牌编码归一化：红宝牌(0m/0p/0s)当作普通 5，统一小写。

    用于比较两个来源的同一张牌（如手牌里的 '0m' 与消息里的 '5m'）。
    """
    if not isinstance(code, str) or len(code) < 2:
        return str(code) if code is not None else ''
    num = code[0]
    suit = code[-1].lower()
    if num == '0':
        num = '5'
    return f'{num}{suit}'


def find_tile_in_hand(code: str, hand_codes: List[str]) -> Optional[int]:
    """在牌编码列表中定位 code，返回下标；找不到返回 None。

    先做精确匹配，再做归一化匹配（红5 / 大小写差异），避免因编码形态
    不同而误判"出牌移除失败"。
    """
    if not hand_codes:
        return None
    if code in hand_codes:
        return hand_codes.index(code)
    target = normalize_tile_code(code)
    for i, c in enumerate(hand_codes):
        if normalize_tile_code(c) == target:
            return i
    return None


# ==========================================
# Protobuf 简易解析器
# ==========================================

def _parse_varint(data: bytes, offset: int) -> Tuple[int, int]:
    """解析 Protobuf varint，返回 (value, new_offset)"""
    result = 0
    shift = 0
    while offset < len(data):
        b = data[offset]
        offset += 1
        result |= (b & 0x7f) << shift
        if not (b & 0x80):
            break
        shift += 7
    return result, offset


# 【r57.14】wire 帧字段号审计：method → 出现过的字段号集合。
# 用途：验证协议是否下发未解码字段（如用户观察到的"对手出牌抽牌位置"——
# 怀疑服务器直接下发位置信息；若 ActionDiscardTile 出现 1/2/3/5/8 以外的
# 字段号，就可能是位置）。每解析满 _WIRE_FIELD_AUDIT_MAX 条落盘一次。
_WIRE_FIELD_AUDIT: Dict[str, set] = defaultdict(set)
_WIRE_FIELD_AUDIT_CNT = 0
_WIRE_FIELD_AUDIT_MAX = 200


def _dump_wire_field_audit():
    """把字段号审计结果落盘 logs/wire_field_audit.json（method → 字段号列表）"""
    try:
        out = {m: sorted(s) for m, s in sorted(_WIRE_FIELD_AUDIT.items())}
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         'logs', 'wire_field_audit.json')
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
    except Exception:
        pass


def _parse_protobuf_fields(data: bytes) -> Dict[int, Any]:
    """解析 Protobuf 字段，返回 {field_number: value} 字典

    对于 repeated 字段，返回 list
    wire_type 0: varint
    wire_type 2: length-delimited (bytes/string/embedded message)
    wire_type 5: 32-bit
    wire_type 1: 64-bit
    """
    offset = 0
    fields: Dict[int, Any] = {}

    while offset < len(data):
        try:
            tag, offset = _parse_varint(data, offset)
            field_number = tag >> 3
            wire_type = tag & 0x07

            if wire_type == 0:  # varint
                value, offset = _parse_varint(data, offset)
            elif wire_type == 2:  # length-delimited
                length, offset = _parse_varint(data, offset)
                value = data[offset:offset + length]
                offset += length
            elif wire_type == 5:  # 32-bit
                value = data[offset:offset + 4]
                offset += 4
            elif wire_type == 1:  # 64-bit
                value = data[offset:offset + 8]
                offset += 8
            else:
                break

            # 处理 repeated 字段
            if field_number in fields:
                if not isinstance(fields[field_number], list):
                    fields[field_number] = [fields[field_number]]
                fields[field_number].append(value)
            else:
                fields[field_number] = value
        except Exception:
            break

    return fields


def _unwrap_wrapper(data: bytes) -> Tuple[Optional[str], Optional[bytes]]:
    """解析 Protobuf Wrapper 消息

    message Wrapper {
        string name = 1;
        bytes data = 2;
    }
    """
    fields = _parse_protobuf_fields(data)

    name = None
    msg_data = None

    if 1 in fields:
        try:
            name = fields[1].decode('utf-8') if isinstance(fields[1], bytes) else str(fields[1])
        except Exception:
            name = str(fields[1])

    if 2 in fields:
        msg_data = fields[2] if isinstance(fields[2], bytes) else None

    return name, msg_data


# ==========================================
# 雀魂 Action 消息解密（参考 mj_helper parse_majsoul_har.py）
# ==========================================
# 雀魂对 ActionPrototype 内部的 action_data 进行了 XOR 加密
# 需要在解析前先解密

ACTION_KEYS = [0x84, 0x5E, 0x4E, 0x42, 0x39, 0xA2, 0x1F, 0x60, 0x1C]


def decode_action_bytes(data: bytes) -> bytes:
    """对 Action 消息的 action_data 进行 XOR 解密

    雀魂使用以下算法对 action_data 加密：
    mask = ((23 ^ len(data)) + 5 * i + ACTION_KEYS[i % len(ACTION_KEYS)]) & 0xFF
    data[i] ^= mask

    此函数执行逆操作（XOR 是对称的）。
    """
    raw = bytearray(data)
    for i in range(len(raw)):
        mask = ((23 ^ len(raw)) + 5 * i + ACTION_KEYS[i % len(ACTION_KEYS)]) & 0xFF
        raw[i] ^= mask
    return bytes(raw)


# ==========================================
# 雀魂 WebSocket 消息解析（参考 majsoulrpa envelope.py）
# ==========================================

# 消息类型
MSG_KIND_NOTICE = 0x01   # 通知（服务器推送）
MSG_KIND_REQUEST = 0x02  # 请求（客户端发送）
MSG_KIND_RESPONSE = 0x03 # 响应（服务器返回）

# 需要缓存以便回放的事件类型（用于"启动抓取"之前补齐状态）
CACHEABLE_EVENT_TYPES = (
    'new_round', 'deal', 'discard', 'meld', 'gang', 'babei', 'sync',
    # liqi_success 也要缓存：它可能发生在 new_round 之后，回放时用于恢复立直状态
    'liqi_success',
)
# 说明：new_round / sync 是"状态基线"事件（前者带完整起手牌，后者带全量快照），
# 出现时会清空此前缓存 —— 所以早于它们的 AuthGame 等事件不会保留，也无需保留。


# ==========================================
# 主动同步请求（「刷新手牌」真正重新抓取）
# ==========================================
# 雀魂客户端在"断线重连 / 重新进入进行中的对局"时就是发这个请求向服务器要一份
# 全量快照（自己手牌 / 座位 / 各家舍牌与副露 / 宝牌）：
#     .lq.FastTest.syncGame    ReqSyncGame{ round_id: "-1", step: 1000000 }
# 服务器回 ResSyncGame（含 GameRestore.snapshot），由 extract_game_data 解析成
# type='sync'，走 MajsoulGameStateExtractor._restore_from_snapshot 重建状态。
#
# 这里手工编码这一帧请求，注入到页面已经建立的 WebSocket 上 —— 于是"刷新"不再是
# 读本地缓存，而是真的向服务器重新抓取一次。哨兵值取自 majsoulrpa 的实测记录
# （restore 用的 syncGame 即 round_id == "-1"、step == 1000000）。
SYNC_GAME_METHOD = ".lq.FastTest.syncGame"
SYNC_GAME_ROUND_ID = "-1"      # 哨兵：表示"给我当前进行中的对局"
SYNC_GAME_STEP = 1000000       # 哨兵：大的 step 表示"要最新状态"
SYNC_GAME_REQ_SEQ = 0xFEED     # 请求编号基址，刻意避开客户端自增序号，降低撞号概率

# 【r56】录制的"匹配流程"落盘文件：录一次，重启程序之后还能复用
# （否则每次更新/重启都要重录一遍，用户受不了）。
#
# 【r58.52】★按房间档位分文件★ —— 用户 2026-11-04：
#   「你这个切到对应的铜之间或银之间挡位就要把牌局结束后的自动匹配
#     点击流程切换过去」
#
# 根因：`match_flow.json` 只有一份，而 lobby 段那几个点击（段位场 →
# 房间 → 四人东 → 匹配）**点的是固定相对坐标**。铜之间和银之间在
# 大厅里的位置不同、结算确认屏数量也不同（代码注释实测：银间要 6 连点，
# 铜间 20 秒够）⇒ 切档位后沿用旧录制，必然点偏 ⇒ 匹配失败。
#   实测记录：`_AUTO_MATCH_RECORD_S=40` 的注释里就写着
#   "银之间结算确认屏更多（19:04 两次录制都在窗口内没点到「匹配」）"。
#
# ⇒ 每个档位一份文件：`match_flow_silver.json` / `match_flow_gold.json` /
#   `match_flow_bronze.json`。`MATCH_FLOW_FILE` 保留为"默认/回退"，
#   没有对应档位文件时读它（保证老用户的录制不失效）。
MATCH_FLOW_DIR = os.path.dirname(os.path.abspath(__file__))
MATCH_FLOW_FILE = os.path.join(MATCH_FLOW_DIR, 'match_flow.json')


def match_flow_file_for(mode=None):
    """【r58.52】按房间档位返回**要读**的匹配流程文件路径。

    参数 mode 为 'bronze' / 'silver' / 'gold' / None。
    规则（只用于**读**）：
      · mode 合法且文件存在 ⇒ `match_flow_<mode>.json`
      · 该文件不存在 ⇒ **回退**到通用 `match_flow.json`（老录制仍可用）
      · mode 为 None/非法 ⇒ 通用文件
    这样切档位后自动用对应录制；没录过的档位仍能靠旧的跑（可能点偏，
    但至少不是完全不可用），并在调用处写一条提示。

    ★写文件请用 `match_flow_write_path`★ —— 本函数的回退会让
    "第一次保存"永远建不出专用文件（见 r58.60 注释）。
    """
    try:
        m = str(mode or '').strip().lower()
        if m in ('bronze', 'silver', 'gold', 'jade'):
            p = os.path.join(MATCH_FLOW_DIR, 'match_flow_%s.json' % m)
            if os.path.exists(p):
                return p
            return MATCH_FLOW_FILE
    except Exception:
        pass
    return MATCH_FLOW_FILE


def match_flow_write_path(mode=None):
    """【r58.60】按房间档位返回**要写**的匹配流程文件路径 —— **不回退**。

    ★为什么必须与读分开★
      `match_flow_file_for` 的存在性回退对"读"是对的（老录制仍可用），
      但"写"如果也回退就形成死锁：
        银间第一次保存 → match_flow_silver.json 不存在 → 回退通用文件
        → 专用文件永远建不出来 → 下次仍回退 → 永远在点铜间的坐标。

      实锤（11-05 工作日志三次保存全在银间）：
        [20:22:32] 匹配流程已保存到 match_flow.json（档位=silver）
        [20:36:08] 匹配流程已保存到 match_flow.json（档位=silver）
        [20:51:46] 匹配流程已保存到 match_flow.json（档位=silver）

    mode 合法 ⇒ 直接用 `match_flow_<mode>.json`（不存在就新建）；
    mode 为 None/非法 ⇒ 通用文件。
    """
    try:
        m = str(mode or '').strip().lower()
        if m in ('bronze', 'silver', 'gold', 'jade'):
            return os.path.join(MATCH_FLOW_DIR, 'match_flow_%s.json' % m)
    except Exception:
        pass
    return MATCH_FLOW_FILE


# 【r67.69】学到的"匹配请求帧"落盘：键是 match_mode_id（2=铜间 5=银间 8=金间）。
# 帧里带 match_sid / client_version_string，整帧原样重放，绝不自己拼参数。
MATCH_FRAMES_FILE = os.path.join(MATCH_FLOW_DIR, 'match_frames.json')

# 【r56.5】公告弹窗自动识别（用户："那如果有公告怎么办" ⇒ 让程序自己看）
#   雀魂的公告是"整屏压暗遮罩 + 中央亮面板"，画布渲染没有 DOM 可查，只能截图看像素。
#   判据刻意做成"多重门槛全过才算有"：宁可漏判（退回原来的回放）也不要误判
#   （误判会在右上角乱点，可能点进设置）。
NOTICE_CLOSE_DEFAULT = (0.94, 0.06)   # 兜底关闭点（画布相对坐标）
NOTICE_BG_MAX_L = 100.0               # 四周遮罩亮度中位数上限（压暗）
NOTICE_BG_MAX_STD = 40.0              # 四周必须"平"（遮罩会抹平细节）
NOTICE_MIN_W_FRAC = 0.30              # 面板宽度占比下限
NOTICE_MAX_W_FRAC = 0.90              # 面板宽度占比上限
NOTICE_MIN_H_FRAC = 0.20              # 面板高度占比下限
# 上限刻意压低到 0.78：对局结算/牌谱那种"整屏大面板"不是公告，
# 若判成公告就会去点它的右上角（可能正好是按钮）⇒ 宁可不认。
NOTICE_MAX_H_FRAC = 0.78              # 面板高度占比上限
NOTICE_PANEL_MIN_STEP = 20.0          # 面板比背景亮多少
NOTICE_PANEL_MIN_STD = 6.0            # 面板内部至少要有内容（不是纯色块）
# 阈值别设高：分析前会把截图缩小，高频细节被平均掉（探针实测：合成公告
# 整图 std 22 → 缩到 220 宽后 ~15 → 缩到 160 宽只剩 8）。纯色块 std≈0，仍然拦得住。
NOTICE_MAX_TRIES = 8                  # 最多点几次 ✕（每次点完都重新截图确认；【r57.86】候选扩到右上/左上/底部确认，8 次全覆盖）
NOTICE_GRAB_W = 220                   # 截图缩到多宽再分析（太小会把面板细节抹平）

# 【r54.7】自动出牌：出牌操作走 .lq.FastTest.inputOperation（ReqSelfOperation）
#   type=1 即 E_PlayOperation_Discard（与服务器 operation 列表里"打牌"同枚举）
#   tile   = 雀魂牌编码字符串（'1m'/'5z' 风格）
#   moqie  = 刚摸的牌原样打出（摸切）必须为 true，否则客户端渲染/服务器
#            校验可能对不上（majsoul-api 实测注释：请勿随便传）
#   timeuse= 本手用时（秒），传 0 服务器接受
INPUT_OPERATION_METHOD = ".lq.FastTest.inputOperation"
E_PLAY_OPERATION_DISCARD = 1


def _pb_varint(value: int) -> bytes:
    """Protobuf varint 编码（非负整数）"""
    if value < 0:
        raise ValueError("varint 不支持负数")
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _pb_bytes_field(field_number: int, payload: bytes) -> bytes:
    """Protobuf 长度分隔字段（wire type 2）"""
    return _pb_varint((field_number << 3) | 2) + _pb_varint(len(payload)) + payload


def _pb_uint_field(field_number: int, value: int) -> bytes:
    """Protobuf varint 整数字段（wire type 0）"""
    return _pb_varint((field_number << 3) | 0) + _pb_varint(value)


def build_sync_game_frame(seq: int = SYNC_GAME_REQ_SEQ) -> bytes:
    """构造一帧 .lq.FastTest.syncGame 请求（可直接注入浏览器的 WebSocket）

    外层信封与 parse_majsoul_websocket_message() 完全对称：
        [0x02] + uint16_le(request_number) + Wrapper{name, data}
    """
    req = (_pb_bytes_field(1, SYNC_GAME_ROUND_ID.encode('utf-8'))
           + _pb_uint_field(2, SYNC_GAME_STEP))
    wrapper = (_pb_bytes_field(1, SYNC_GAME_METHOD.encode('utf-8'))
               + _pb_bytes_field(2, req))
    return bytes([MSG_KIND_REQUEST]) + struct.pack('<H', seq & 0xFFFF) + wrapper


def build_input_operation_frame(tile_code: str, moqie: bool = False,
                                timeuse: int = 0, reach: bool = False,
                                seq: int = SYNC_GAME_REQ_SEQ) -> bytes:
    """构造一帧 .lq.FastTest.inputOperation 请求（r54.7/54.8 自动操作）

    ReqSelfOperation（liqi.proto 4244）：
        type  = field 1（E_PlayOperation 客户端枚举）
        tile  = 雀魂牌编码（field 3, string）
        moqie = field 5 (bool), timeuse = field 6 (uint32)

    【r54.13e 修正——立直帧 wire 口径】立直是**独立操作 LiQi(7)**：
    type=7 + tile（立直要打的那张牌），**不是** type=1(打牌)+index=1。
    旧实现（r54.8，依据 zhangjk95/MahjongAI 的 Discard.nextReach 猜测）
    服务器把它当普通出牌 —— 立直棒不上、立直不生效（用户实测：程序
    报"立直已注入"但棒没放，手动点牌才立直）。依据 majsoul_wrapper
    Operation 枚举：1=Discard, 2=Chi, 3=Peng, 5=MingGang, 6=JiaGang,
    **7=Liqi**, 8=Zimo, 9=Hu（7 就是立直，与吃碰杠同一套枚举）。
    外层信封与 syncGame 完全一致：[0x02] + uint16_le(seq) + Wrapper{name, data}
    """
    tile_code = str(tile_code or '')
    if not tile_code:
        raise ValueError('tile_code 不能为空')
    if reach:
        # 立直宣告：LiQi(7) + tile。index 不上 wire（proto3 缺省）
        req = (_pb_uint_field(1, E_PLAY_OPERATION_LIQI)
               + _pb_bytes_field(3, tile_code.encode('utf-8'))
               + _pb_uint_field(5, 1 if moqie else 0)
               + _pb_uint_field(6, max(0, int(timeuse))))
    else:
        req = (_pb_uint_field(1, E_PLAY_OPERATION_DISCARD)
               + _pb_uint_field(2, 0)
               + _pb_bytes_field(3, tile_code.encode('utf-8'))
               + _pb_uint_field(5, 1 if moqie else 0)
               + _pb_uint_field(6, max(0, int(timeuse))))
    wrapper = (_pb_bytes_field(1, INPUT_OPERATION_METHOD.encode('utf-8'))
               + _pb_bytes_field(2, req))
    return bytes([MSG_KIND_REQUEST]) + struct.pack('<H', seq & 0xFFFF) + wrapper


def build_kyuushu_frame(timeuse: int = 0,
                        seq: int = SYNC_GAME_REQ_SEQ) -> bytes:
    """构造一帧 .lq.FastTest.inputOperation 请求：type=10 九种九牌（r57.7）

    Q1 法医根因的执行层修复：recommend_fold 此前只进显示链路，而执行层
    只有 出牌(1)/立直(7) 两种帧 ⇒ "✅ 推荐流局" 之后程序照样自动打牌，
    等于替用户按了"跳过"（用户原话："为什么刚刚推荐流局，但是程序点了
    跳过没点流局"）。这里补上流局帧。

    与 build_input_operation_frame 的差异只有两点：
      · type=E_PLAY_OPERATION_KYUUSHU(10)，且**不带 tile**（field 3）——
        流局宣告不指定牌，多带 tile 反而可能被服务器判参数非法；
      · 不涉及赤5/摸切形态（没有牌可错）。

    ReqSelfOperation 字段号已对照 Akagi 4.0.47 提取版 liqi.proto：
        type=1, index=2, tile=3, cancel_operation=4, moqie=5, timeuse=6
    外层信封同出牌帧：[0x02] + uint16_le(seq) + Wrapper{name, data}。

    ★type=10 的依据与风险★：服务器 advertise 九种九牌时给的是
    OptionalOperation.type=10；客户端回传用的是同一个 type 值（拔北
    type=11 已实战验证"原样回传"）。若该值与服务器不符，表现为**静默
    丢弃**（无 error、无动作）—— 与修复前"完全无法执行流局"相比不会
    更糟，且主程序有 2500ms 宽限核对 + 明确日志，首次实战即可定案。
    """
    req = (_pb_uint_field(1, E_PLAY_OPERATION_KYUUSHU)
           + _pb_uint_field(6, max(0, int(timeuse))))
    wrapper = (_pb_bytes_field(1, INPUT_OPERATION_METHOD.encode('utf-8'))
               + _pb_bytes_field(2, req))
    return bytes([MSG_KIND_REQUEST]) + struct.pack('<H', seq & 0xFFFF) + wrapper


# 【r54.8】吃/碰/大明杠走独立 RPC（ReqChiPengGang，liqi.proto 4256）：
#   type = 1, index = 2, cancel_operation = 3, timeuse = 6
# 注意 type 用 **E_PlayOperation 枚举**（与服务器 operationList 一致），
# 不是 ActionChiPengGang 广播的 0吃/1碰/2大明杠：
#   Chi=2, Peng=3, AnKan=4, MingGang=5, KaKan=6, LiQi=7, Zimo=8, Ron=9
# index = 所选组合在 operationList 该项 combination 数组中的下标
#（碰/杠 combination 通常只有 1 项 ⇒ index=0）。
CHI_PENG_GANG_INPUT_METHOD = ".lq.FastTest.inputChiPengGang"
E_PLAY_OPERATION_CHI = 2
E_PLAY_OPERATION_PENG = 3
E_PLAY_OPERATION_MING_GANG = 5
E_PLAY_OPERATION_LIQI = 7
E_PLAY_OPERATION_ZIMO = 8    # 【r54.9】自摸和了
E_PLAY_OPERATION_RON = 9     # 【r54.9】荣和（振听时服务器不会给 9）
# 【r57.7】九种九牌（途中流局）。服务器 advertise 时给的是
# OptionalOperation.type=10（OPERATION_TYPE_NAMES 'kyuushu'，majsoulrpa
# 权威口径），而客户端回传用的就是**同一个 type 值** —— 拔北（type=11）
# 已按"原样回传"实战验证过（_find_kita_offer 自识别 + request_input_chi_peng_gang(ktype)）。
E_PLAY_OPERATION_KYUUSHU = 10


def build_input_chi_peng_gang_frame(op_type: int, index: int = 0,
                                    timeuse: int = 0,
                                    seq: int = SYNC_GAME_REQ_SEQ,
                                    cancel: bool = False) -> bytes:
    """构造一帧 .lq.FastTest.inputChiPengGang 请求（吃/碰/大明杠/跳过）

    cancel=False：type=op_type（E_PlayOperation 枚举）+ index=组合下标。
    cancel=True ：只带 cancel_operation（field 3 bool）+ timeuse，即"跳过"
    —— majsoul-api demo 口径 {CancelOperation: true, Timeuse}，type/index
    省略（proto3 缺省值 0 不上 wire）。【r54.10】
    """
    if cancel:
        req = _pb_uint_field(3, 1) + _pb_uint_field(6, max(0, int(timeuse)))
    else:
        req = (_pb_uint_field(1, int(op_type))
               + _pb_uint_field(2, max(0, int(index)))
               + _pb_uint_field(6, max(0, int(timeuse))))
    wrapper = (_pb_bytes_field(1, CHI_PENG_GANG_INPUT_METHOD.encode('utf-8'))
               + _pb_bytes_field(2, req))
    return bytes([MSG_KIND_REQUEST]) + struct.pack('<H', seq & 0xFFFF) + wrapper


def analyze_notice_panel(gray) -> dict:
    """判断一张灰度图里有没有"压暗遮罩 + 中央亮面板"的公告弹窗（【r56.5】纯函数）

    刻意做成**纯函数**（只吃 numpy 数组），这样探针可以用合成图验证判据，
    不需要真的开雀魂、也不需要真的等公告出现。

    判据（全部满足才算 present，任一不满足都返回 False，避免误判乱点）：
      1. 四周暗带亮度低（被遮罩压暗）
      2. 四周"平"（遮罩会抹平背景细节，标准差小）
      3. 中央亮块：宽度/高度占比合理，且不贴边（四周都留有暗带）
      4. 亮块比背景亮出明显一截，且内部有内容（不是纯色）

    返回 {'present': bool, 'bbox': (x1,y1,x2,y2) 相对 0..1 或 None, 'metrics': {...}}
    """
    try:
        import numpy as np
    except Exception as e:      # numpy 不在就"判不了"，让上层退回原逻辑
        return {'present': False, 'bbox': None, 'metrics': {'err': f'no_numpy:{e}'}}
    g = np.asarray(gray, dtype=np.float32)
    if g.ndim != 2 or g.size < 64:
        return {'present': False, 'bbox': None, 'metrics': {'err': 'bad_shape'}}
    h, w = int(g.shape[0]), int(g.shape[1])
    by = max(2, int(round(h * 0.06)))
    bx = max(2, int(round(w * 0.06)))
    band = np.concatenate([g[:by, :].ravel(), g[h - by:, :].ravel(),
                           g[:, :bx].ravel(), g[:, w - bx:].ravel()])
    band = band[np.isfinite(band)]
    if band.size == 0:
        return {'present': False, 'bbox': None, 'metrics': {'err': 'empty_band'}}
    bg_med = float(np.median(band))
    bg_std = float(np.std(band))

    # 亮像素阈值：至少 90，且比背景亮 30 —— 遮罩下阈值会自适应抬高
    thr = max(90.0, bg_med + 30.0)
    bright = g > thr
    rp = bright.mean(axis=1)   # 每行亮像素占比
    cp = bright.mean(axis=0)   # 每列亮像素占比

    def _longest_run(prof, min_frac=0.35, bridge=2):
        """找最长的"占比达标"连续段（允许 bridge 个像素的断裂，抗文字镂空）"""
        idx = np.where(prof >= min_frac)[0]
        if idx.size == 0:
            return None
        start = prev = int(idx[0])
        best = (start, prev)
        for i in idx[1:]:
            i = int(i)
            if i - prev <= bridge + 1:
                prev = i
                continue
            if prev - start > best[1] - best[0]:
                best = (start, prev)
            start = prev = i
        if prev - start > best[1] - best[0]:
            best = (start, prev)
        return best

    ry_r = _longest_run(rp)
    rx_r = _longest_run(cp)
    m = {'bg_l': round(bg_med, 1), 'bg_std': round(bg_std, 1),
         'thr': round(thr, 1), 'w': w, 'h': h}
    if not ry_r or not rx_r:
        m['fail'] = 'no_block'
        return {'present': False, 'bbox': None, 'metrics': m}

    y1, y2 = ry_r
    x1, x2 = rx_r
    bw = (x2 - x1 + 1) / float(w)
    bh = (y2 - y1 + 1) / float(h)
    panel = g[y1:y2 + 1, x1:x2 + 1]
    p_mean = float(panel.mean())
    p_std = float(panel.std())
    step = p_mean - bg_med
    inset = (y1 / float(h) > 0.02 and (h - 1 - y2) / float(h) > 0.02
             and x1 / float(w) > 0.02 and (w - 1 - x2) / float(w) > 0.02)
    checks = {
        'bg_dark': bg_med <= NOTICE_BG_MAX_L,
        'bg_flat': bg_std <= NOTICE_BG_MAX_STD,
        'w_ok': NOTICE_MIN_W_FRAC <= bw <= NOTICE_MAX_W_FRAC,
        'h_ok': NOTICE_MIN_H_FRAC <= bh <= NOTICE_MAX_H_FRAC,
        'step_ok': step >= NOTICE_PANEL_MIN_STEP,
        'rich': p_std >= NOTICE_PANEL_MIN_STD,
        'inset': inset,
    }
    m.update({'bw': round(bw, 3), 'bh': round(bh, 3),
              'p_mean': round(p_mean, 1), 'p_std': round(p_std, 1),
              'step': round(step, 1)})
    bad = [k for k, v in checks.items() if not v]
    if bad:
        m['fail'] = ','.join(bad)
        return {'present': False, 'bbox': None, 'metrics': m}
    bbox = (x1 / float(w), y1 / float(h), x2 / float(w), y2 / float(h))
    m['bbox'] = [round(v, 3) for v in bbox]
    return {'present': True, 'bbox': bbox, 'metrics': m}


# 注入页面用的 JS：
#   1) 包装 window.WebSocket，把客户端之后建立的连接都登记到 __mjWsSockets
#   2) 暴露 __mjWsSend(hex, urls) —— 把 hex 帧发给匹配 url 的（或全部）已连接 socket
#   3) 【r56】点击录制/回放支撑：__mjClickStart/Stop/Get + __mjCanvasRect
#      雀魂大厅是 Laya 画布渲染，没有 DOM 选择器可点，只能按"画布内相对
#      坐标"录制再按比例回放。相对坐标（而不是绝对像素）= 改窗口大小也能对上。
# 必须是"导航前"注册（add_init_script），才能覆盖雀魂客户端自己建立的连接。
WS_SEND_INIT_SCRIPT = r"""
(() => {
  // ---------- 【r56】点击录制器 ----------
  // 刻意放在 WebSocket 的幂等闸门**之前**：老页面里已经打过 WS 补丁时
  // （__mjWsHooked=true），重新 evaluate 本脚本也能补上录制器。
  if (!window.__mjClickHooked) {
    window.__mjClickHooked = true;
    window.__mjRecClick = false;
    window.__mjClickBuf = [];
    window.__mjClickTarget = function () {
      const list = document.querySelectorAll('canvas');
      // 雀魂主画布通常是最大的那个；取面积最大的，避免点到小图标画布
      let best = null, bestArea = 0;
      for (const c of list) {
        const r = c.getBoundingClientRect();
        const a = r.width * r.height;
        if (a > bestArea) { best = c; bestArea = a; }
      }
      return best;
    };
    window.__mjClickStart = function () {
      window.__mjClickBuf = [];
      window.__mjRecClick = true;
      return true;
    };
    window.__mjClickGet = function () {
      const c = window.__mjClickTarget();
      const r = c ? c.getBoundingClientRect() : null;
      return {
        recording: !!window.__mjRecClick,
        canvas: r ? { w: r.width, h: r.height, x: r.x, y: r.y } : null,
        window: { w: window.innerWidth, h: window.innerHeight },
        clicks: (window.__mjClickBuf || []).slice()
      };
    };
    window.__mjClickStop = function () {
      window.__mjRecClick = false;
      return window.__mjClickGet();
    };
    window.__mjCanvasRect = function () {
      const c = window.__mjClickTarget();
      if (!c) { return null; }
      const r = c.getBoundingClientRect();
      return { x: r.x, y: r.y, w: r.width, h: r.height,
               iw: window.innerWidth, ih: window.innerHeight };
    };
    window.addEventListener('click', function (ev) {
      if (!window.__mjRecClick) { return; }
      const buf = window.__mjClickBuf;
      if (buf.length >= 40) { return; }
      const c = window.__mjClickTarget();
      if (!c) { return; }
      const r = c.getBoundingClientRect();
      if (!r.width || !r.height) { return; }
      const now = Date.now();
      const prev = buf.length ? buf[buf.length - 1].t : now;
      buf.push({
        rx: (ev.clientX - r.x) / r.width,   // 画布内相对坐标 0..1
        ry: (ev.clientY - r.y) / r.height,
        dt: Math.max(0, now - prev),
        t: now,
        cw: r.width, ch: r.height,
        ww: window.innerWidth, wh: window.innerHeight
      });
    }, true);
  }

  const Native = window.WebSocket;
  if (!Native) { return; }
  if (window.__mjWsHooked) { return; }
  window.__mjWsHooked = true;
  window.__mjWsSockets = [];
  function Patched(url, protocols) {
    const ws = (protocols === undefined) ? new Native(url) : new Native(url, protocols);
    try {
      if (window.__mjWsSockets.length >= 24) { window.__mjWsSockets.shift(); }
      window.__mjWsSockets.push(ws);
    } catch (e) {}
    return ws;
  }
  Patched.prototype = Native.prototype;
  try { Object.setPrototypeOf(Patched, Native); } catch (e) {}
  try {
    Patched.CONNECTING = Native.CONNECTING;
    Patched.OPEN = Native.OPEN;
    Patched.CLOSING = Native.CLOSING;
    Patched.CLOSED = Native.CLOSED;
  } catch (e) {}
  window.WebSocket = Patched;
  window.__mjWsSend = function (hex, urls) {
    const len = hex.length >> 1;
    const bytes = new Uint8Array(len);
    for (let i = 0; i < len; i++) { bytes[i] = parseInt(hex.substr(i * 2, 2), 16); }
    const allow = (urls && urls.length) ? urls : null;
    // 未知"对局连接"时，退而只在雀魂自己的域（同根域）上发，避免误伤聊天等旁路连接
    const host = location.hostname || '';
    const parts = host.split('.');
    const root = parts.length >= 2 ? parts.slice(-2).join('.') : host;
    const targets = [];
    for (const ws of window.__mjWsSockets) {
      if (ws.readyState !== Native.OPEN) { continue; }
      if (allow) {
        if (allow.indexOf(ws.url) >= 0) { targets.push(ws); }
      } else if (root && ws.url.indexOf(root) >= 0) {
        targets.push(ws);
      }
    }
    // 兜底：雀魂的对局网关域名不一定和页面同根域，同根域没命中时
    // 就把请求发往所有已打开的连接（游戏网关那条必然在里面）
    if (!targets.length && !allow) {
      for (const ws of window.__mjWsSockets) {
        if (ws.readyState === Native.OPEN) { targets.push(ws); }
      }
    }
    let sent = 0;
    for (const ws of targets) {
      try { ws.send(bytes); sent++; } catch (e) {}
    }
    return sent;
  };
    window.__mjWsProbe = function () {
    const list = window.__mjWsSockets || [];
    return {
      total: list.length,
      opened: list.filter(function (s) { return s.readyState === Native.OPEN; }).length,
      urls: list.map(function (s) { return s.url; })
    };
  };
  // 【r67.71】发帧嗅探：Playwright 的 framesent 对大厅连接不生效时
  // （2026-12-14 实盘：只有 lq.Lobby.* 的回包，sent 帧一条抓不到，
  //  startUnifiedMatch 学不到 ⇒ match_frames.json 永不生成），
  // 靠在 Patched.prototype.send 末尾把发出去的请求帧留一份给 Python。
  // 只留 [0x02] 请求信封、体积上限 8KB，缓冲 64 条滚动；Python 侧
  // 0.5s 轮询 __mjSentDrain 取走（无补位需求，取走即清）。
  window.__mjSentBuf = window.__mjSentBuf || [];
  if (!window.__mjSendHooked) {
    window.__mjSendHooked = true;
    const _origSend = Patched.prototype.send;
    Patched.prototype.send = function (data) {
      try {
        if (data instanceof Uint8Array && data.length >= 3
            && data.length <= 8192 && data[0] === 2) {
          let h = '';
          for (let i = 0; i < data.length; i++) {
            const b = data[i].toString(16);
            h += (b.length === 1 ? '0' + b : b);
          }
          const buf = window.__mjSentBuf;
          buf.push({ u: this.url || '', h: h });
          if (buf.length > 64) { buf.splice(0, buf.length - 64); }
        }
      } catch (e) {}
      return _origSend.apply(this, arguments);
    };
    window.__mjSentDrain = function () {
      const out = window.__mjSentBuf || [];
      window.__mjSentBuf = [];
      return out;
    };
  }
})();
"""


# 【r68】本地外观解锁脚本：只改“服务器→客户端”的响应帧，不改服务器。
# 通过 page.add_init_script 在导航前注入，等价于启动器内的“页面扩展”
#（Playwright 默认 --disable-extensions，CRX 扩展装不进去）。
# 开关：环境变量 ZSMJ_LOCAL_UNLOCK=0 关闭；auto_config.json 里 "local_unlock": false 也关闭。
def _load_local_unlock_script() -> str:
    try:
        _p = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          'majsoul_local_unlock.js')
        with open(_p, 'r', encoding='utf-8') as _fh:
            return _fh.read()
    except Exception:
        return ''


def _local_unlock_enabled() -> bool:
    """本地外观解锁的启动默认值（默认关）。

    优先级：
      1. 环境变量 ZSMJ_LOCAL_UNLOCK（1/0 强制开/关）
      2. auto_config.json 的 "local_unlock"（浮窗「解锁」开关写入）
      3. 默认 False
    运行中切换由 MajsoulInterceptor.set_local_unlock() 调页面里的
    window.__msUnlockEnable(bool) 立即生效，不需要重启。
    """
    try:
        _env = os.environ.get('ZSMJ_LOCAL_UNLOCK')
        if _env is not None:
            return _env.strip().lower() not in ('0', 'false', 'off', '')
        _cfg = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            'auto_config.json')
        if os.path.exists(_cfg):
            with open(_cfg, 'r', encoding='utf-8') as _fh:
                _j = json.load(_fh)
            if isinstance(_j, dict):
                return bool(_j.get('local_unlock', False))
    except Exception:
        pass
    return False


LOCAL_UNLOCK_SCRIPT = _load_local_unlock_script()


def parse_majsoul_websocket_message(data: bytes) -> Optional[dict]:
    """解析雀魂 WebSocket 消息（参考 majsoulrpa 的 envelope.py）

    消息格式：
    - Notice(0x01):  [1] + Wrapper{name, data}
    - Request(0x02): [2] + uint16_le(request_number) + Wrapper{name, data}
    - Response(0x03): [3] + uint16_le(request_number) + Wrapper{name='', data}

    返回:
    {
        'msg_type': 1/2/3,
        'method': str,       # 方法名（通知和请求有，响应通过匹配请求获取）
        'data': bytes,       # 消息体
        'msg_index': int,    # 请求/响应的消息编号
    }
    """
    if not data or len(data) < 2:
        return None

    try:
        msg_type = data[0]
        offset = 1
        msg_index = None

        # 请求(2)和响应(3)有 2 字节小端序的 request_number
        if msg_type in (MSG_KIND_REQUEST, MSG_KIND_RESPONSE):
            if len(data) < 3:
                return None
            msg_index = struct.unpack('<H', data[1:3])[0]
            offset = 3

        remaining = data[offset:]

        if msg_type == MSG_KIND_NOTICE:
            # Notice: 用 Wrapper 解包
            name, msg_data = _unwrap_wrapper(remaining)
            if name:
                if name.startswith('.'):
                    name = name[1:]
                return {
                    'msg_type': msg_type,
                    'method': name,
                    'data': msg_data,
                    'msg_index': None,
                }
        elif msg_type == MSG_KIND_REQUEST:
            # Request: 用 Wrapper 解包
            name, msg_data = _unwrap_wrapper(remaining)
            if name:
                if name.startswith('.'):
                    name = name[1:]
                return {
                    'msg_type': msg_type,
                    'method': name,
                    'data': msg_data,
                    'msg_index': msg_index,
                }
        elif msg_type == MSG_KIND_RESPONSE:
            # Response: 可能使用 Wrapper 格式（name='', data），也可能直接是 Protobuf 数据
            # 先尝试 Wrapper 解包，如果 data 为 None 则直接使用 remaining
            _, msg_data = _unwrap_wrapper(remaining)
            if msg_data is None:
                # 不是 Wrapper 格式，直接使用 remaining 作为消息数据
                msg_data = remaining
            return {
                'msg_type': msg_type,
                'method': None,  # 需要通过请求匹配
                'data': msg_data,
                'msg_index': msg_index,
            }

        return None
    except Exception as e:
        logging.debug(f"解析 WebSocket 消息失败: {e}")
        return None


# ==========================================
# Protobuf 字段解码辅助
# ==========================================

def _decode_string(val) -> str:
    """解码 Protobuf 字符串字段"""
    if isinstance(val, bytes):
        try:
            return val.decode('utf-8')
        except Exception:
            return str(val)
    return str(val)


def _decode_string_list(val) -> List[str]:
    """解码 Protobuf repeated string 字段"""
    if isinstance(val, list):
        return [_decode_string(v) for v in val]
    return [_decode_string(val)]


def _parse_res_common_error(fields: dict) -> dict:
    """从 ResCommon{ error = lq.Error } 里取错误详情（【r54.13f】）

    返回 {} 表示成功（空 ResCommon）。字段号按 liqi.proto：
    1=code、2=message、4=json（个别版本 message 在 6，一并兜住）。
    """
    raw = fields.get(1) if isinstance(fields, dict) else None
    if not isinstance(raw, (bytes, bytearray)) or not bytes(raw):
        return {}
    try:
        ef = _parse_protobuf_fields(bytes(raw))
        code = _decode_uint32(ef.get(1, 0))
        if not code:
            return {}
        return {
            'code': code,
            'message': _decode_string(ef.get(2, ef.get(6, b''))),
            'json': _decode_string(ef.get(4, b'')),
        }
    except Exception:
        return {}


def _decode_uint32(val) -> int:
    """解码 Protobuf uint32 字段

    【2026-10-16 实测修正】val 可能是 **list** —— _parse_protobuf_fields 对
    同一字段号重复出现时会收集成 list。旧实现直接 int(val) ⇒
    "int() argument must be ... not 'list'" ⇒ 整个 syncGame actions 回放
    被外层 try 拦下、重建彻底放弃（用户实战：碰中消息漏收后点刷新，
    回放每次都炸在这条上，状态永远修不回来）。现在 list 取第一个
    有效元素，解析异常一律按 0 兜底 —— 回放宁可靠续，不许整条炸。
    """
    if isinstance(val, list):
        for v in val:
            if v is None:
                continue
            try:
                return _decode_uint32(v)
            except Exception:
                continue
        return 0
    if isinstance(val, bytes):
        if len(val) == 4:
            return struct.unpack('<I', val)[0]
        elif len(val) == 8:
            return struct.unpack('<Q', val)[0]
        else:
            v, _ = _parse_varint(val, 0)
            return v
    try:
        return int(val) if val is not None else 0
    except (TypeError, ValueError):
        return 0


def _unpack_int32_varints(data: bytes) -> List[int]:
    """拆开 packed repeated varint —— 一个 length-delimited 字段里塞了多个数

    例：field 6 = 0x32 0x0c + 25000 的 varint ×4（雀魂的 ActionNewRound.scores
    就是这么编码的）。旧实现把这段 bytes 整体交给 _decode_uint32，
    只会解出第一个 25000。
    """
    out: List[int] = []
    cur = 0
    shift = 0
    for b in data:
        cur |= (b & 0x7F) << shift
        if b & 0x80:
            shift += 7
            continue
        out.append(_decode_int32(cur))       # 分数可能为负，按 int32 还原
        cur = 0
        shift = 0
    return out


def _decode_int32_list(val) -> List[int]:
    """解码 Protobuf repeated int32 字段 —— 打包与非打包两种编码都要认

    2026-10-15 实测修正（真机响应复现）：ActionNewRound.scores 线上走的是
    **packed** 编码（field6 = 32 0c + 4 个 varint 25000）。旧实现只取第一个数，
    于是 scores=[25000] → player_count=1 → 座位 1/2/3 的舍牌/副露回放全部 KeyError，
    表现为回放出来的手牌一直涨（打出的牌删不掉）。

    非打包（同一字段号重复出现）由 _parse_protobuf_fields 收集成 list，也要认。
    """
    if isinstance(val, list):
        out: List[int] = []
        for v in val:
            if isinstance(v, (bytes, bytearray)):
                out.extend(_unpack_int32_varints(bytes(v)))
            elif v is None:
                out.append(0)
            else:
                out.append(_decode_int32(int(v)))
        return out
    if isinstance(val, (bytes, bytearray)):
        if not val:
            return []                      # 空字段 = 没有元素（别退化成 [0]）
        packed = _unpack_int32_varints(bytes(val))
        return packed if packed else [_decode_int32(_decode_uint32(val))]
    return [_decode_int32(_decode_uint32(val))]


def _unpack_uint32_varints(data: bytes) -> List[int]:
    """拆开 packed repeated varint（无符号版）

    `_unpack_int32_varints` 会把每个数按 int32 还原符号（分数可能为负），
    座位号 / tile_states 这类永不为负的字段需要原样保留。
    """
    out: List[int] = []
    cur = 0
    shift = 0
    for b in data:
        cur |= (b & 0x7F) << shift
        if b & 0x80:
            shift += 7
            continue
        out.append(cur)
        cur = 0
        shift = 0
    return out


def _decode_uint32_list(val) -> List[int]:
    """解码 Protobuf repeated uint32 字段 —— 打包与非打包两种编码都要认

    【r56.44 实锤】liqi.proto 是 proto3，repeated uint32 默认 **packed**：
    ActionChiPengGang.froms（field 4）线上编码为 0x22 <len> + 多个 varint，
    `_parse_protobuf_fields` 对 length-delimited 字段原样返回 bytes。旧实现
    `[_decode_uint32(froms)]` 只解出第一个 varint ⇒ froms=[2]（长度 1 ≠
    tiles 长度 3）⇒ 副露手牌移除永远走兜底分支（局06 00:30:23 实锤：
    暗手 244668m 吃 678m，兜底分支两轮都从头扫 tiles、两轮都命中 6万
    ⇒ 删出 2448m，与服务器持续差一张，后续自动出牌全不落地、张数对账
    雪崩）。同一坑 2026-10-15 在 scores（_decode_int32_list）上修过一次，
    froms / Fulu.from 漏修——proto3 语义一致，两类字段都要覆盖。

    三种输入形态都要认：
      · list（同字段号重复出现 = 非打包）：逐元素解，元素本身还可能是
        一小段 packed bytes（合法：repeated packed 可拆成多个 chunk）；
      · bytes/bytearray（packed 整块）：拆 varints；空 = 没有元素；
      · int / None（单值或缺失）：包成单元素列表 / 空列表。
    """
    if isinstance(val, list):
        out: List[int] = []
        for v in val:
            if v is None:
                continue
            if isinstance(v, (bytes, bytearray)):
                out.extend(_unpack_uint32_varints(bytes(v)))
            else:
                out.append(_decode_uint32(v))
        return out
    if isinstance(val, (bytes, bytearray)):
        if not val:
            return []                      # 空字段 = 没有元素（别退化成 [0]）
        packed = _unpack_uint32_varints(bytes(val))
        return packed if packed else [_decode_uint32(val)]
    if val is None:
        return []
    return [_decode_uint32(val)]


def _decode_int32(val) -> int:
    """解码 Protobuf int32（负数按补码还原，用于分数等字段）"""
    v = _decode_uint32(val)
    if v >= (1 << 63):
        v -= (1 << 64)
    elif v > 0x7FFFFFFF:
        v -= (1 << 32)
    return v


# ==========================================
# 断线重连快照解析（ResSyncGame -> GameRestore -> GameSnapshot）
# ==========================================
# 场景："重新进游戏"、掉线重连、刷新页面后回到进行中的对局。
# 此时服务器不会重发 ActionNewRound，而是下发一份完整快照。
# 修复前这里完全没有解析，导致状态机永远停在"未初始化"，刷新手牌取不到数据。

def _parse_player_snapshot(data: bytes) -> dict:
    """解析 GameSnapshot.PlayerSnapshot

    1: score(int32)  2: liqiposition(立直巡目, 0=未立直)
    3: tilenum       4: qipais(舍牌, repeated string)
    5: mings(副露, repeated Fulu{1:type, 2:tile, 3:from})
    """
    fields = _parse_protobuf_fields(data)

    mings = []
    if 5 in fields:
        raw_mings = fields[5] if isinstance(fields[5], list) else [fields[5]]
        for raw in raw_mings:
            if not isinstance(raw, (bytes, bytearray)):
                continue
            mf = _parse_protobuf_fields(bytes(raw))
            # 【r56.44】Fulu.from 同样是 proto3 packed repeated uint32
            # （旧实现只解第一个 varint ⇒ 快照副露来源全错）。与
            # ActionChiPengGang.froms 同一坑、同一修法。
            froms = _decode_uint32_list(mf.get(3, []))
            mings.append({
                'type': _decode_uint32(mf.get(1, 0)),
                'tiles': _decode_string_list(mf[2]) if 2 in mf else [],
                'froms': froms,
            })

    return {
        'score': _decode_int32(fields.get(1, 0)),
        'liqiposition': _decode_uint32(fields.get(2, 0)),
        'tilenum': _decode_uint32(fields.get(3, 0)),
        'qipais': _decode_string_list(fields[4]) if 4 in fields else [],
        'mings': mings,
    }


def _parse_game_snapshot(data: bytes) -> dict:
    """解析 GameSnapshot

    1: chang  2: ju  3: ben  4: index_player(自己座号)  5: left_tile_count
    6: hands(自己手牌)  7: doras  8: liqibang  9: players  10: zhenting
    """
    fields = _parse_protobuf_fields(data)

    players = []
    if 9 in fields:
        raw_players = fields[9] if isinstance(fields[9], list) else [fields[9]]
        for raw in raw_players:
            if isinstance(raw, (bytes, bytearray)):
                players.append(_parse_player_snapshot(bytes(raw)))

    return {
        'chang': _decode_uint32(fields.get(1, 0)),
        'ju': _decode_uint32(fields.get(2, 0)),
        'ben': _decode_uint32(fields.get(3, 0)),
        'index_player': _decode_uint32(fields.get(4, 0)),
        'left_tile_count': _decode_uint32(fields.get(5, 0)),
        'hands': _decode_string_list(fields[6]) if 6 in fields else [],
        'doras': _decode_string_list(fields[7]) if 7 in fields else [],
        'liqibang': _decode_uint32(fields.get(8, 0)),
        'players': players,
        'zhenting': bool(_decode_uint32(fields.get(10, 0))),
    }


def _parse_game_restore(data: bytes) -> dict:
    """解析 GameRestore

    1: snapshot(GameSnapshot)  2: actions(repeated ActionPrototype)
    3: passed_waiting_time     4: game_state

    注意：actions 也要带出去 —— 它是"本局从开局到当前"的完整动作序列，
    光靠 snapshot 只能拿到某一时刻的切片，按 actions 回放才能把手牌/舍牌推进到"现在"。
    """
    fields = _parse_protobuf_fields(data)
    out: Dict[str, Any] = {}
    if 1 in fields and isinstance(fields[1], (bytes, bytearray)):
        out['snapshot'] = _parse_game_snapshot(bytes(fields[1]))
    if 2 in fields:
        raw_actions = fields[2] if isinstance(fields[2], list) else [fields[2]]
        out['actions'] = [bytes(a) for a in raw_actions if isinstance(a, (bytes, bytearray))]
        out['action_count'] = len(out['actions'])
    if 4 in fields:
        out['game_state'] = _decode_uint32(fields[4])
    return out


# ==========================================
# 【2026-10-16 第十六轮】对局内"能抓到但一直没让算法知道"的字段
# ==========================================
# 用户原话："直接把在对局中能抓到的东西直接都让算法知道"。
# 这些字段线上每条动作消息都带着，但此前 extract_game_data 一行都没解，
# 于是状态机/算法层完全看不到它们：
#   zhenting  振听   —— 影响"能不能荣和"（振听时只能自摸），攻守评价的关键
#   tingpais  听牌信息 —— 服务器算好的听牌与进张枚数（可作权威对照）
#   operation 可执行操作 —— 服务器亲口说"你此刻能吃/碰/杠/立直/自摸/荣和"
#   scores/liqibang    —— 实时点数（此前只在开局拿得到）
# 全部按"纯新增键"处理，不改动任何既有键，避免影响现有回归。

# OptionalOperation.type 语义（权威来源：majsoulrpa screens/match/operation/_decode.py）
OPERATION_TYPE_NAMES = {
    1: 'discard',    # 打牌（combination = 【禁打的振听牌】）
    2: 'chi',        # 吃（2 张）
    3: 'pon',        # 碰（2 张）
    4: 'ankan',      # 暗杠（4 张）
    5: 'daiminkan',  # 大明杠（3 张）
    6: 'kakan',      # 加杠（4 张）
    7: 'riichi',     # 立直（combination = 可立直的那张）
    8: 'tsumo',      # 自摸
    9: 'ron',        # 荣和
    10: 'kyuushu',   # 九种九牌
    11: 'babei',     # 拔北（仅 3 人场）
}


def _parse_tingpai_info(data: bytes) -> dict:
    """解析 TingPaiInfo（1=tile 2=haveyi 3=yiman 4=count 5=fu 6=biao_dora_count）"""
    f = _parse_protobuf_fields(bytes(data))
    return {
        'tile': _decode_string(f.get(1, b'')),
        'haveyi': bool(_decode_uint32(f.get(2, 0))),
        'yiman': bool(_decode_uint32(f.get(3, 0))),
        'count': _decode_uint32(f.get(4, 0)),
        'fu': _decode_uint32(f.get(5, 0)),
        'biao_dora_count': _decode_uint32(f.get(6, 0)),
    }


def _parse_tingpai_list(val) -> List[dict]:
    """repeated TingPaiInfo（单元素时 _parse_protobuf_fields 给的是裸 bytes）"""
    raw = val if isinstance(val, list) else [val]
    return [_parse_tingpai_info(bytes(x)) for x in raw
            if isinstance(x, (bytes, bytearray))]


def _parse_hule_info(data: bytes) -> dict:
    """解析 HuleInfo（和牌信息）里对算法有用的那几项

    【r56.34】新增 fans（field 12, repeated FanInfo {1:name 2:val 3:id}）——
    服务器**权威**役种+番数列表，一发/岭上开花/抢杠/海底捞月/河底捞鱼/
    天和/地和这些"条件役"都在其中（本地推旗标是重复造轮子且易错），
    里宝牌/红宝牌/宝牌计番也一并带出。役满时 yiman=True，fans 里是役满名。
    """
    f = _parse_protobuf_fields(bytes(data))
    # field 12: repeated FanInfo —— 单元素时给的是裸 bytes
    _fans = []
    if 12 in f:
        _raw = f.get(12) if isinstance(f.get(12), list) else [f.get(12)]
        for _x in _raw:
            if not isinstance(_x, (bytes, bytearray)):
                continue
            _ff = _parse_protobuf_fields(bytes(_x))
            _nm = _decode_string(_ff.get(1, b''))
            if _nm:
                _fans.append([_nm, _decode_uint32(_ff.get(2, 0))])
    return {
        'seat': _decode_uint32(f.get(4, 0)),
        'hu_tile': _decode_string(f.get(3, b'')),
        'zimo': bool(_decode_uint32(f.get(5, 0))),
        'liqi': bool(_decode_uint32(f.get(7, 0))),
        'yiman': bool(_decode_uint32(f.get(10, 0))),
        'count': _decode_uint32(f.get(11, 0)),
        'fans': _fans,
        'fu': _decode_uint32(f.get(13, 0)),
        'point_sum': _decode_uint32(f.get(19, 0)),
        'point_rong': _decode_uint32(f.get(15, 0)),
        'hand': _decode_string_list(f.get(1)) if 1 in f else [],
        'ming': _decode_string_list(f.get(2)) if 2 in f else [],
        'doras': _decode_string_list(f.get(8)) if 8 in f else [],
    }


def _parse_optional_operation(data: bytes) -> dict:
    """解析 OptionalOperation（1=type 2=combination 3=change_tiles 5=gap_type）

    combination 是 "|" 分隔的牌字符串：吃/碰=2张、大明杠=3张、暗杠/加杠=4张、
    立直=可立直的那张、打牌(type=1)=【禁打的振听牌】。
    """
    f = _parse_protobuf_fields(bytes(data))
    op_type = _decode_uint32(f.get(1, 0))
    combos = _decode_string_list(f.get(2)) if 2 in f else []
    return {
        'type': op_type,
        'name': OPERATION_TYPE_NAMES.get(op_type, f'op{op_type}'),
        'combination': [c.split('|') for c in combos],
        'raw_combination': combos,
    }


def _parse_optional_operation_list(val) -> dict:
    """解析 OptionalOperationList → 归一化的"我此刻能做什么"

    1=seat 2=repeated OptionalOperation 4=time_add 5=time_fixed
    """
    f = _parse_protobuf_fields(bytes(val))
    ops_raw = f.get(2, [])
    if not isinstance(ops_raw, list):
        ops_raw = [ops_raw]
    ops = [_parse_optional_operation(bytes(o)) for o in ops_raw
           if isinstance(o, (bytes, bytearray))]
    return {
        'seat': _decode_uint32(f.get(1, 0)),
        'operations': ops,
        'types': [o['type'] for o in ops],
        'names': [o['name'] for o in ops],
        'time_add': _decode_uint32(f.get(4, 0)),
        'time_fixed': _decode_uint32(f.get(5, 0)),
    }


# ==========================================
# 游戏数据提取
# ==========================================

def _sniff_my_seat_from_actions(actions) -> Optional[int]:
    """从 GameRestore.actions（本局完整动作日志）里推断"我"坐几号位

    判据：实时流里只有**自己的**摸牌会带 tile —— 别家的 ActionDealTile.tile 为空
    （这是雀魂给"只告诉你自己的手牌"留下的口子）。所以日志里第一条带牌的
    ActionDealTile 的 seat，就是我的座位。

    价值：不依赖 AuthGame。页面刚重载、只抓到 syncGame 的时候也能把座位定下来，
    否则 my_seat 会停在默认 0，开局第一次出牌会被误判成"我出的"而错删手牌。

    Returns:
        座位号；日志里还没有带牌的摸牌（无法判定）时返回 None
    """
    for raw in actions or []:
        if not isinstance(raw, (bytes, bytearray)):
            continue
        f = _parse_protobuf_fields(bytes(raw))
        name = _decode_string(f.get(2, b''))
        if 'ActionDealTile' not in name:
            continue
        data = f.get(3)
        if not isinstance(data, (bytes, bytearray)):
            continue
        inner = _parse_protobuf_fields(bytes(data))
        if _decode_string(inner.get(2, b'')):
            return _decode_uint32(inner.get(1, 0))
    return None


def extract_game_data(parsed_data: dict, action_data_obfuscated: bool = True) -> Optional[dict]:
    """从解析后的消息中提取游戏数据

    Args:
        parsed_data: parse_majsoul_websocket_message() 的解析结果
        action_data_obfuscated: ActionPrototype 内部的 action_data 是否被 XOR 加密。
            实时帧是加密的（True）；而 GameRestore.actions 里回放的 action_data
            是明文（False）—— 参考 majsoulrpa 的 decode_restore_action(obfuscated=False)。

    雀魂关键消息方法名（参考 liqi.proto / liqi.json）:
    - ActionNewRound: 新局开始（含手牌、场风、庄家、dora）
    - ActionDealTile: 摸牌
    - ActionDiscardTile: 出牌
    - ActionChiPengGang: 吃碰杠
    - ActionAnGangAddGang: 暗杠加杠
    - ActionBaBei: 拔北
    - ActionHule: 和牌
    - ActionLiuJu: 流局
    - ActionNoTile: 无牌
    - LiQiSuccess: 立直成功

    消息体字段定义（来自 liqi.proto）:

    ActionNewRound:
      1: chang (uint32) - 场风 0=东 1=南 2=西 3=北
      2: ju (uint32) - 局（也就是庄家座位号）
      3: ben (uint32) - 本场
      4: tiles (repeated string) - 手牌
      5: dora (string) - dora 指示牌（旧版）
      6: scores (repeated int32) - 分数
      8: liqibang (uint32) - 立直棒数
      13: left_tile_count (uint32) - 剩余牌数
      14: doras (repeated string) - dora 指示牌列表

    ActionDealTile:
      1: seat (uint32)
      2: tile (string)
      3: left_tile_count (uint32)
      6: doras (repeated string)

    ActionDiscardTile:
      1: seat (uint32)
      2: tile (string)
      3: is_liqi (bool)
      5: moqie (bool)
      8: doras (repeated string)

    ActionChiPengGang:
      1: seat (uint32)
      2: type (uint32)
      3: tiles (repeated string)
      4: froms (repeated uint32)
    """
    if not parsed_data or not parsed_data.get('method'):
        return None

    method = parsed_data['method']
    msg_data = parsed_data.get('data')

    # 允许空消息体（某些消息如 ActionLiuJu 可能没有 data）
    if msg_data is None:
        msg_data = b''
    if not isinstance(msg_data, (bytes, bytearray)):
        return None

    # 雀魂的游戏动作消息包裹在 lq.ActionPrototype 中：
    # field 1 = step (uint32)
    # field 2 = action_name (string, 如 "ActionNewRound")
    # field 3 = action_data (bytes, 实际的 Protobuf 消息体)
    if 'ActionPrototype' in method:
        proto_fields = _parse_protobuf_fields(bytes(msg_data)) if msg_data else {}
        # 取出真正的动作名
        if 2 in proto_fields:
            action_name = _decode_string(proto_fields[2])
            method = action_name
        # 取出动作数据
        if 3 in proto_fields:
            raw_action_data = proto_fields[3] if isinstance(proto_fields[3], (bytes, bytearray)) else b''
            # 实时帧里雀魂对 action_data 做了 XOR 加密，需要先解密；
            # 而 GameRestore.actions 里回放的 action_data 是明文，不能重复解密。
            if raw_action_data:
                if action_data_obfuscated:
                    msg_data = decode_action_bytes(bytes(raw_action_data))
                    logging.debug(f"ActionPrototype action_data 解密: raw={raw_action_data.hex()}, decoded={bytes(msg_data).hex()}")
                else:
                    msg_data = bytes(raw_action_data)
            else:
                msg_data = b''
        else:
            msg_data = b''

    fields = _parse_protobuf_fields(bytes(msg_data)) if msg_data else {}
    _ws_ts = time.time()
    result: Dict[str, Any] = {'method': method, 'type': None,
                              'ws_ts': _ws_ts,
                              'is_replay': bool(parsed_data.get('__replay__') or
                                                parsed_data.get('is_replay'))}

    # 【r57.14】字段号审计：每次解析累积全部字段号，满额落盘。
    # 用于探测协议里是否有未解码字段（如"出牌位置"）。
    try:
        global _WIRE_FIELD_AUDIT_CNT
        if fields:
            _WIRE_FIELD_AUDIT[method].update(fields.keys())
        _WIRE_FIELD_AUDIT_CNT += 1
        if _WIRE_FIELD_AUDIT_CNT >= _WIRE_FIELD_AUDIT_MAX:
            _WIRE_FIELD_AUDIT_CNT = 0
            _dump_wire_field_audit()
    except Exception:
        pass

    # ---- ActionNewRound: 新局开始 ----
    if 'ActionNewRound' in method:
        result['type'] = 'new_round'
        result['chang'] = _decode_uint32(fields.get(1, 0))
        result['ju'] = _decode_uint32(fields.get(2, 0))
        result['ben'] = _decode_uint32(fields.get(3, 0))

        if 4 in fields:
            result['tiles'] = _decode_string_list(fields[4])

        if 5 in fields:
            result['dora'] = _decode_string(fields[5])

        if 6 in fields:
            result['scores'] = _decode_int32_list(fields[6])

        if 8 in fields:
            result['liqibang'] = _decode_uint32(fields[8])

        if 11 in fields:
            result['al'] = bool(_decode_uint32(fields[11]))

        if 13 in fields:
            result['left_tile_count'] = _decode_uint32(fields[13])

        if 14 in fields:
            result['doras'] = _decode_string_list(fields[14])

        # 【2026-10-16 第十六轮】开局就能拿到的"能做什么"与"听牌信息"
        if 7 in fields and isinstance(fields[7], (bytes, bytearray)):
            result['operation'] = _parse_optional_operation_list(bytes(fields[7]))
        if 9 in fields:
            result['tingpais0'] = _parse_tingpai_list(fields[9])
        if 10 in fields:
            result['tingpais1'] = _parse_tingpai_list(fields[10])

        # 庄家 = ju
        result['dealer'] = result.get('ju', 0)

        # 场风映射
        chang_map = {0: '东', 1: '南', 2: '西', 3: '北'}
        result['round_wind'] = chang_map.get(result['chang'], '东')

        # 场地类型识别（3人/4人）
        # 方法1：通过 scores 数组长度判断（3人场=3个分数，4人场=4个分数）
        scores = result.get('scores', [])
        if isinstance(scores, list) and len(scores) > 0:
            result['player_count'] = len(scores)
        else:
            result['player_count'] = 4  # 默认4人
        result['is_sanma'] = (result['player_count'] == 3)

        # 方法2：通过 left_tile_count 进一步验证
        # 3人场初始牌山约84张（拔北后），4人场约122张
        # 此信息仅用于辅助验证，主要靠 scores 长度

    # ---- ActionDealTile: 摸牌 ----
    elif 'ActionDealTile' in method:
        result['type'] = 'deal'
        result['seat'] = _decode_uint32(fields.get(1, 0))
        result['tile'] = _decode_string(fields.get(2, ''))
        result['left_tile_count'] = _decode_uint32(fields.get(3, 0))

        # 【2026-10-16 第十六轮】摸牌时服务器给的"我能做什么"+振听+听牌
        if 4 in fields and isinstance(fields[4], (bytes, bytearray)):
            result['operation'] = _parse_optional_operation_list(bytes(fields[4]))
        if 6 in fields:
            result['doras'] = _decode_string_list(fields[6])
        if 7 in fields:
            result['zhenting'] = bool(_decode_uint32(fields[7]))
        if 8 in fields:
            result['tingpais'] = _parse_tingpai_list(fields[8])

    # ---- ActionDiscardTile: 出牌 ----
    elif 'ActionDiscardTile' in method:
        result['type'] = 'discard'
        result['seat'] = _decode_uint32(fields.get(1, 0))
        result['tile'] = _decode_string(fields.get(2, ''))

        if 3 in fields:
            result['is_liqi'] = bool(_decode_uint32(fields[3]))

        # 【2026-10-16 第十六轮】出牌消息里带的可执行操作 / 振听 / 听牌 / 点数
        if 4 in fields and isinstance(fields[4], (bytes, bytearray)):
            result['operation'] = _parse_optional_operation_list(bytes(fields[4]))

        if 5 in fields:
            result['moqie'] = bool(_decode_uint32(fields[5]))

        if 6 in fields:
            result['zhenting'] = bool(_decode_uint32(fields[6]))

        if 7 in fields:
            result['tingpais'] = _parse_tingpai_list(fields[7])

        if 8 in fields:
            result['doras'] = _decode_string_list(fields[8])

        if 9 in fields:
            result['is_wliqi'] = bool(_decode_uint32(fields[9]))

        if 12 in fields:
            result['revealed'] = bool(_decode_uint32(fields[12]))

        if 13 in fields:
            result['scores'] = _decode_int32_list(fields[13])

        if 14 in fields:
            result['liqibang'] = _decode_uint32(fields[14])

    # ---- ActionChiPengGang: 吃碰杠 ----
    elif 'ActionChiPengGang' in method:
        result['type'] = 'meld'
        result['seat'] = _decode_uint32(fields.get(1, 0))
        result['meld_type'] = _decode_uint32(fields.get(2, 0))

        if 3 in fields:
            result['tiles'] = _decode_string_list(fields[3])

        if 4 in fields:
            # 【r56.44】froms 是 proto3 packed repeated uint32，必须整块拆
            # （旧实现只解第一个 varint ⇒ len=1 ⇒ 副露移除走兜底分支 ⇒
            # 局06 吃 678m 重复删 6万雪崩）。_decode_uint32_list 同时认
            # packed bytes / 非打包 list / 单值三种形态。
            result['froms'] = _decode_uint32_list(fields[4])

        # 【2026-10-16 第十六轮】副露消息里同样带 operation / 振听 / 听牌 / 点数
        if 6 in fields and isinstance(fields[6], (bytes, bytearray)):
            result['operation'] = _parse_optional_operation_list(bytes(fields[6]))
        if 7 in fields:
            result['zhenting'] = bool(_decode_uint32(fields[7]))
        if 8 in fields:
            result['tingpais'] = _parse_tingpai_list(fields[8])
        if 11 in fields:
            result['scores'] = _decode_int32_list(fields[11])
        if 12 in fields:
            result['liqibang'] = _decode_uint32(fields[12])

    # ---- ActionAnGangAddGang: 暗杠/加杠 ----
    elif 'ActionAnGangAddGang' in method:
        result['type'] = 'gang'
        result['seat'] = _decode_uint32(fields.get(1, 0))
        result['meld_type'] = _decode_uint32(fields.get(2, 0))
        if 3 in fields:
            result['tile'] = _decode_string(fields[3])
        # 【2026-10-16 第十六轮】
        if 4 in fields and isinstance(fields[4], (bytes, bytearray)):
            result['operation'] = _parse_optional_operation_list(bytes(fields[4]))
        if 6 in fields:
            result['doras'] = _decode_string_list(fields[6])
        if 7 in fields:
            result['zhenting'] = bool(_decode_uint32(fields[7]))
        if 8 in fields:
            result['tingpais'] = _parse_tingpai_list(fields[8])

    # ---- ActionBaBei: 拔北（仅3人麻将） ----
    elif 'ActionBaBei' in method:
        result['type'] = 'babei'
        result['seat'] = _decode_uint32(fields.get(1, 0))
        result['is_sanma'] = True  # 拔北只出现在3人场
        result['player_count'] = 3
        # 【2026-10-16 第十六轮】
        if 4 in fields and isinstance(fields[4], (bytes, bytearray)):
            result['operation'] = _parse_optional_operation_list(bytes(fields[4]))
        if 6 in fields:
            result['doras'] = _decode_string_list(fields[6])
        if 7 in fields:
            result['zhenting'] = bool(_decode_uint32(fields[7]))
        if 8 in fields:
            result['tingpais'] = _parse_tingpai_list(fields[8])
        if 9 in fields:
            result['moqie'] = bool(_decode_uint32(fields[9]))

    # ---- ActionHule: 和牌 ----
    elif 'ActionHule' in method:
        result['type'] = 'hule'
        # 【2026-10-16 第十六轮】和牌结果：谁和了、和了什么、得点、终局点数
        if 1 in fields:
            raw_hules = fields[1] if isinstance(fields[1], list) else [fields[1]]
            result['hules'] = [_parse_hule_info(bytes(h))
                               for h in raw_hules
                               if isinstance(h, (bytes, bytearray))]
        if 2 in fields:
            result['old_scores'] = _decode_int32_list(fields[2])
        if 3 in fields:
            result['delta_scores'] = _decode_int32_list(fields[3])
        if 5 in fields:
            result['scores'] = _decode_int32_list(fields[5])
        if 7 in fields:
            result['doras'] = _decode_string_list(fields[7])
        if 9 in fields:
            result['baopai'] = _decode_int32(fields[9])

    # ---- ActionLiuJu: 流局 ----
    elif 'ActionLiuJu' in method:
        result['type'] = 'liuju'
        # 【2026-10-16 第十六轮】流局类型 + （九种九牌时）当事人手牌 +
        # allplayertiles（四家手牌全公开）—— 后者可用于事后核对我们的追踪。
        if 1 in fields:
            result['liuju_type'] = _decode_uint32(fields[1])
        if 3 in fields:
            result['seat'] = _decode_uint32(fields[3])
        if 4 in fields:
            result['tiles'] = _decode_string_list(fields[4])
        if 6 in fields:
            result['allplayertiles'] = _decode_string_list(fields[6])

    # ---- ActionNoTile: 无牌 ----
    elif 'ActionNoTile' in method:
        result['type'] = 'notile'

    # ---- AuthGame 请求（客户端发送，包含 account_id + game_uuid） ----
    elif method and 'authGame' in method and parsed_data.get('msg_type') == MSG_KIND_REQUEST:
        result['type'] = 'auth_game_request'
        result['account_id'] = _decode_uint32(fields.get(1, 0))
        if 3 in fields:
            result['game_uuid'] = _decode_string(fields.get(3, b''))

    # ---- AuthGame 响应（r68 完整解码：players / seat_list / ready_id_list / robots / game_config） ----
    elif method and 'authGame' in method and parsed_data.get('msg_type') == MSG_KIND_RESPONSE:
        result['type'] = 'auth_game_response'
        # field 3 = seat_list (repeated uint32, proto3 packed) —— 必须用 _decode_uint32_list
        # 旧实现用 _decode_uint32(bytes) 只解出第一个 varint，4 人桌日志里永远只有 1 个 id，
        # 自己不在 0 号位时就报"seat_list 中找不到自己"。
        if 3 in fields:
            result['seat_list'] = _decode_uint32_list(fields.get(3))
        # field 2 = players (repeated PlayerGameView) —— 真人玩家
        if 2 in fields:
            if _bot_audit is not None:
                result['players'] = _bot_audit.decode_player_views(fields.get(2))
            else:
                players_raw = fields[2]
                if isinstance(players_raw, list):
                    result['players'] = [p if isinstance(p, (bytes, bytearray)) else p for p in players_raw]
                else:
                    result['players'] = [players_raw]
        # field 4 = is_game_start
        if 4 in fields:
            result['is_game_start'] = bool(_decode_uint32(fields[4]))
        # field 5 = game_config (GameConfig{category=1, mode=2, meta=3})
        if 5 in fields and _bot_audit is not None:
            result['game_config'] = _bot_audit.decode_game_config(fields.get(5))
        # field 6 = ready_id_list (repeated uint32, packed) —— VS_AI 时 = CPU 座位 id
        if 6 in fields:
            result['ready_id_list'] = _decode_uint32_list(fields.get(6))
        # field 7 = robots (repeated PlayerGameView) —— 显式机器人（nickname 为空）
        if 7 in fields:
            result['robots'] = (_bot_audit.decode_player_views(fields.get(7))
                                if _bot_audit is not None else [])

    # ---- inputOperation / inputChiPengGang 的响应（【r54.13f】） ----
    # 这两个接口成功时回空的 ResCommon，失败时回 ResCommon{ error = lq.Error }。
    # 旧实现不解析 ⇒ 自动出牌被服务器拒绝时日志里只有"已注入"，
    # 用户等到超时手动点牌（182927 会话 730/763 秒两次实锤）。
    elif method and ('inputOperation' in method or 'inputChiPengGang' in method):
        if parsed_data.get('msg_type') == MSG_KIND_RESPONSE:
            result['type'] = 'op_result'
            result['error_code'] = 0
            raw_err = fields.get(1)
            if isinstance(raw_err, (bytes, bytearray)) and bytes(raw_err):
                ef = _parse_protobuf_fields(bytes(raw_err))
                result['error_code'] = _decode_uint32(ef.get(1, 0))
                # lq.Error: 1=code, 2=message, 4=json（个别版本 message 在 6）
                result['error_message'] = _decode_string(ef.get(2, ef.get(6, b'')))
                result['error_json'] = _decode_string(ef.get(4, b''))

    # ---- 【r55】匹配成功通知：服务器分配对局连接 + 回显 match_mode_id ----
    # NotifyMatchGameStart{1=game_url, 2=connect_token, 3=game_uuid,
    #                      4=match_mode_id, 5=location}
    # 必须排在 matchGame 分支前面：低配写法 'matchgame' 也会命中它。
    elif method and 'notifymatchgamestart' in method.lower():
        result['type'] = 'match_start'
        result['game_url'] = _decode_string(fields.get(1, b''))
        if 3 in fields:
            result['game_uuid'] = _decode_string(fields.get(3, b''))
        result['match_mode_id'] = _decode_uint32(fields.get(4, 0))

    # ---- 【r55】matchGame / cancelMatchGame 的响应（大厅连接） ----
    # liqi.proto: matchGame 的入参是 ReqJoinMatchQueue{match_mode, client_version_string}，
    # 回包是 ResCommon{error}。**注意**：match_mode 的取值（铜之间四人东/南…）
    # 我们没有权威枚举表，所以这里只解析"成功/被拒"，绝不去猜房间号。
    elif method and ('matchgame' in method.lower()
                     or 'startunifiedmatch' in method.lower()):
        if parsed_data.get('msg_type') == MSG_KIND_RESPONSE:
            err = _parse_res_common_error(fields)
            result['type'] = 'matchgame_result'
            result['cancel'] = 'cancelmatchgame' in method.lower()
            result['unified'] = 'startunifiedmatch' in method.lower()
            result['error_code'] = err.get('code', 0)
            result['error_message'] = err.get('message', '')
            result['error_json'] = err.get('json', '')

    # ---- SyncGame 同步游戏（断线重连 / 重新进入进行中的对局） ----
    elif method and 'syncGame' in method:
        # 只处理服务器响应（带 game_restore）；客户端请求不带快照，忽略即可
        if parsed_data.get('msg_type') == MSG_KIND_RESPONSE:
            result['type'] = 'sync'
            # ResSyncGame: 1=error, 2=is_end, 3=step, 4=game_restore
            if 4 in fields and isinstance(fields[4], (bytes, bytearray)):
                result['game_restore'] = _parse_game_restore(bytes(fields[4]))
            if 2 in fields:
                result['is_end'] = bool(_decode_uint32(fields[2]))
            if 3 in fields:
                result['step'] = _decode_uint32(fields[3])
            # 服务器拒绝时只回 error、不带 game_restore。以前这里不解析 error，
            # 于是"被拒绝"被上层当成了"已拿到快照"（假成功）。现在把错误码带出来。
            if 1 in fields and isinstance(fields[1], (bytes, bytearray)) and bytes(fields[1]):
                ef = _parse_protobuf_fields(bytes(fields[1]))
                err_code = _decode_uint32(ef.get(1, 0))
                if err_code:
                    result['error_code'] = err_code
                    result['error_message'] = _decode_string(ef.get(6, b''))
                    result['error_json'] = _decode_string(ef.get(4, b''))
                    if 'game_restore' not in result:
                        result['type'] = 'sync_error'

    # ---- 游戏结束 ----
    elif 'GameEnd' in method or 'terminateGame' in method:
        result['type'] = 'game_end'

    # ---- 立直成功 ----
    elif 'LiQiSuccess' in method:
        result['type'] = 'liqi_success'
        result['seat'] = _decode_uint32(fields.get(1, 0))
        result['score'] = _decode_uint32(fields.get(2, 0))
        result['liqibang'] = _decode_uint32(fields.get(3, 0))

    return result if result.get('type') else None


# ==========================================
# 雀魂网页版 URL
# ==========================================

MAJSOUL_WEB_URL = "https://game.maj-soul.com/"

# 浏览器用户数据目录（持久化登录状态）
BROWSER_USER_DATA_DIR = str(Path(__file__).parent / "browser_data")

# ==========================================
# 【r57.86】打开雀魂网页版一律直连，不走系统代理（Clash 等）
# ==========================================
# 用户 2026-10-30 拍板：「打开这个网页版雀魂不要用 clash 做代理」。
#
# 背景：Playwright 启动的 Chromium 默认继承 Windows 系统代理。
# 只要 Clash Verge / v2rayN 之类开着「系统代理」，浏览器所有请求都先
# 绕到本地代理端口再出网：
#   · 实测直连雀魂 0.31~0.41s，经 Clash(7897) 要 3.07s —— 慢 10 倍；
#   · 代理软件换端口而注册表没跟上 ⇒ ERR_PROXY_CONNECTION_FAILED，
#     页面根本打不开，表现成「找不到雀魂画布」，极易误判成识别/注入问题；
#   · 雀魂是国内站点，本来就不需要翻墙，绕代理纯属自找麻烦。
#
# 因此：**默认一律直连**（--no-proxy-server，Chromium 完全忽略系统代理）。
# 万一将来必须走代理（例如在墙外连不上国服），设环境变量
#   ZSMJ_MAJSOUL_PROXY=1
# 即可恢复「继承系统代理」的老行为。
MAJSOUL_FORCE_DIRECT = os.environ.get('ZSMJ_MAJSOUL_PROXY', '0') == '0'


# ==========================================
# 【r57.55】系统代理健康探测
# ==========================================
# 为什么需要：Playwright 启动的 Chromium 默认继承 Windows 系统代理。
# 若系统代理指向一个已退出的代理软件端口（典型场景：Clash Verge 从 8080
# 换成 7897，但注册表里 ProxyServer 还是 8080），浏览器所有请求都会
# ERR_PROXY_CONNECTION_FAILED —— 页面根本加载不出来，最终表现成
# 「页面里找不到雀魂画布」，极易被误判成画布识别/注入问题。
# 实测直连雀魂 0.3s、经代理 3.1s，直连既可靠又更快。

def _parse_proxy_server(raw: str) -> Optional[tuple]:
    """从注册表 ProxyServer 值里解析出 (host, port)。

    支持三种写法：
      "127.0.0.1:8080"                          → 通用
      "http=127.0.0.1:8080;https=127.0.0.1:8080" → 按协议分列
      "http://127.0.0.1:8080"                    → 带 scheme
    解析不出来返回 None。
    """
    if not raw:
        return None
    text = str(raw).strip()
    # 按协议分列的写法：优先取 https，其次 http，最后第一个
    if '=' in text:
        parts = {}
        for seg in text.split(';'):
            if '=' in seg:
                k, v = seg.split('=', 1)
                parts[k.strip().lower()] = v.strip()
        text = parts.get('https') or parts.get('http') or (list(parts.values())[0] if parts else '')
    text = text.strip()
    if '://' in text:
        text = text.split('://', 1)[1]
    text = text.split('/')[0]
    if not text:
        return None
    if text.count(':') == 1:
        host, port_s = text.split(':', 1)
        try:
            return (host.strip(), int(port_s.strip()))
        except Exception:
            return None
    # 无端口（如纯主机名）或 IPv6，一律当作不可用
    return None


def _probe_system_proxy_state() -> tuple:
    """探测 Windows 系统代理是否指向一个连不上的端口。

    Returns:
        (dead, addr, detail)
          dead=True  ⇒ 系统代理已开启但端口连不上（浏览器走它必然失败）
          dead=False ⇒ 未开启系统代理，或代理端口活着

    非 Windows / 读注册表失败时一律返回 (False, '', 'unsupported')，
    保证调用方行为与修复前完全一致（零回归）。
    """
    try:
        import winreg  # noqa: PLC0415  （仅 Windows 存在）
    except Exception:
        return (False, '', 'unsupported')

    enable = 0
    server = ''
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r'Software\Microsoft\Windows\CurrentVersion\Internet Settings',
        )
        try:
            try:
                enable, _ = winreg.QueryValueEx(key, 'ProxyEnable')
            except Exception:
                enable = 0
            try:
                server, _ = winreg.QueryValueEx(key, 'ProxyServer')
            except Exception:
                server = ''
        finally:
            winreg.CloseKey(key)
    except Exception:
        return (False, '', 'regkey_unavailable')

    try:
        if int(enable) != 1:
            return (False, '', 'proxy_disabled')
    except Exception:
        return (False, '', 'proxy_disabled')

    parsed = _parse_proxy_server(server)
    if not parsed:
        return (False, str(server or ''), 'unparsable')

    host, port = parsed
    addr = f'{host}:{port}'
    # 代理软件通常就在本机；非本机地址也照样探（TCP 连一下最可靠）
    import socket
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(0.8)
        try:
            sock.connect((host, port))
        finally:
            sock.close()
        return (False, addr, 'alive')
    except Exception as e:
        return (True, addr, f'{type(e).__name__}: {e}')


# ==========================================
# Playwright 浏览器拦截器
# ==========================================

class MajsoulInterceptor:
    """雀魂 WebSocket 数据拦截器（Playwright 模式）

    工作原理（参考 majsoulrpa）：
    1. 在后台线程中启动 Playwright + Chromium 浏览器
    2. 在页面导航前注册 page.on("websocket") 监听器
    3. 通过 websocket.on("framesent") / "framereceived" 获取原始二进制帧
    4. 解析 Protobuf 编码的 liqi 协议消息

    所有 Playwright 操作都在同一个后台线程中执行（线程安全要求）。

    使用方式：
    1. 创建 MajsoulInterceptor 实例
    2. 调用 launch_and_start() 启动浏览器并开始监听
       （或先调用 launch_browser() 再调用 start()）
    3. 通过回调函数接收手牌数据
    4. 调用 stop() 停止并关闭浏览器
    """

    # 全局实例引用（用于跨线程访问）
    _instance: Optional['MajsoulInterceptor'] = None

    def __init__(self,
                 on_hand_data: Callable[[dict], None],
                 on_status_change: Optional[Callable[[str], None]] = None,
                 debug_port: int = 9222,
                 log_callback: Optional[Callable[[str], None]] = None):
        """
        Args:
            on_hand_data: 接收手牌数据的回调函数
            on_status_change: 状态变化回调
            debug_port: 兼容旧接口（Playwright 模式下不使用）
            log_callback: 日志回调
        """
        self.on_hand_data = on_hand_data
        self.on_status_change = on_status_change or (lambda s: None)
        self.debug_port = debug_port  # 兼容旧接口
        self.log_callback = log_callback or (lambda s: None)

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._connected = False
        self._browser_launched = False
        # 【r57.55】最近一次浏览器启动失败的原因（供 launch_browser 透出到 UI）
        self._launch_error: Optional[str] = None
        self._pending_requests: Dict[int, str] = {}
        self._record_fetch_seqs: Dict[int, str] = {}
        self._lock = threading.Lock()
        # 保存最新游戏状态（供手动刷新使用）
        self.latest_game_state: Optional[dict] = None
        # 【r58.62】牌谱入库管道 —— 把已解析的事件落成结构化 mjai。
        # 动机见 `majsoul_replay_logger` 顶部：老转换器 75% 手牌是 `?`，
        # 而拦截器本来就拿到了真实手牌，只是没存。
        self._replay_rec = None
        try:
            import majsoul_replay_logger as _mrl
            self._replay_rec = _mrl.ReplayRecorder(log_fn=self._log)
        except Exception as _e:
            try:
                self._log('牌谱记录器未启用（忽略）: %r' % (_e,), 'WARNING')
            except Exception:
                pass
        # 缓存最近一局的事件序列。用于"先启动浏览器进游戏、后点启动抓取"的场景：
        # 那时 syncGame / ActionNewRound 已经到达过，但拦截器创建时的 on_hand_data
        # 还只是个空占位函数，数据会被直接丢弃。启动抓取时按序回放即可补齐状态。
        self._event_cache: List[dict] = []
        self._event_cache_max = 400
        # ---- 主动同步（「刷新手牌」真正重新抓取）----
        # 外部（tkinter 主线程）不能直接调 Playwright sync API，只能把请求塞进
        # 这个队列，由 Playwright 线程的 pump 循环取出执行。
        self._outbox: "queue.Queue" = queue.Queue()
        self._sync_serial = 0         # 同步请求计数器
        self._sync_seq = 0            # 当前（最近一次）同步请求序号，0 = 无
        # 'idle' / 'pending'（已排队）/ 'sent'（已注入连接）/ 'failed'（发不出去）
        # / 'responded'（服务器回了快照）/ 'rejected'（服务器回了 error，拒绝了请求）
        self._sync_state = 'idle'
        self._sync_error = {}         # 'rejected' 时的错误详情 {code, message, json}
        self._last_ws_rx_ts = 0.0
        self._last_ws_rx_by_url: Dict[str, float] = {}
        self._last_hb_frame = None
        self._last_hb_inject_ts = 0.0
        # 【r54.13f】最近一次「自动操作被服务器拒绝」的详情
        # {seq, code, message, json, ts}；成功时置 None。
        # 注入成功（帧发出去了）≠ 操作成功（服务器受理了）—— 两者必须分开，
        # 否则日志写着"已注入"，牌却没出去。
        self._last_op_reject = None
        self._last_op_ok_seq = 0
        # 【r54.13f】手牌真相（MajsoulGameStateExtractor）—— 主程序启动抓取时挂上。
        # 红宝牌出牌编码纠正要用它（'5p' ↔ '0p'）。
        self.game_state = None
        self._last_reload_at = 0.0    # 上次重载页面时间（限流用）
        # 见过 lq.FastTest.* 流量的 WebSocket URL —— 用来只往"对局连接"上注入请求，
        # 免得往聊天等旁路连接发协议请求。
        self._game_ws_urls = set()
        # 【r55】大厅连接的 URL + 最近发出去的大厅请求（方法名 -> {hex, ts}）。
        # 匹配请求走 `.lq.Lobby.*`，和对局连接不是同一条；自动匹配**不猜**
        # match_mode 等枚举，直接重放用户手动点出来的那一帧，避免进错房间。
        self._lobby_ws_urls = set()
        self._lobby_ws_first_ts = 0.0
        self._lobby_enter_ts = 0.0
        self._lobby_enter_pending = False
        self._lobby_return_ts = 0.0
        self._page_load_ts = 0.0
        self._lobby_sent = {}
        self._lobby_sent_order = []
        self._lobby_notice_ts = 0.0      # 最近一次收到大厅推送的时间
        # 学到的匹配请求参数（仅供界面显示，重放仍是整帧原样）
        self._lobby_match_info = {}
        # 【r58.36】按房间归档的匹配帧（match_mode → rec）——
        # 帧重放降级时按目标房间取帧，不再重放"最近一帧"（手动打过银间后
        # 降级重放会串进银间，11-05 用户："回退一下到铜之间的匹配点击流程"）。
        # match_mode↔房间的实证映射（2026-11-04/05 用户确认）：2=铜间、5=银间。
        self._match_frames_by_mode = {}
        # 【r67.69】当前客户端走 startUnifiedMatch（请求只有 match_sid，
        # 不带 match_mode）；房间归属要等 NotifyMatchGameStart 回 mode_id
        # 才知道，先把最近一张 unified 帧挂着，match_start 时按号归档。
        self._pending_unified_frame = None
        self.match_pending = False       # 已排队等待匹配（match_pending_ts 内有效）
        self.match_pending_ts = 0.0
        self.match_started_ts = 0.0      # 收到 NotifyMatchGameStart 的时间
        self.match_last_error = None     # {'code','message','ts'}
        self.current_game_uuid: Optional[str] = None
        self._client_version: str = ''
        # 【r58.33】断线看门狗的画布点击回执（主线程回读）
        self.canvas_click_last = None    # {'ts','ok','tag','detail'}
        # 【r56】录制的"匹配流程"点击序列（画布内相对坐标）
        # 【r56.4】分两套 —— 用户原话："重启后进游戏的点击步骤是不一样的，
        # 没有前两步"。同一套坐标不可能同时适配两种起点：
        #   settle = 刚打完一局：排名确认 → 段位结算确认 → (关公告) →
        #            段位场 → 铜之间 → 四人东 → 匹配
        #   lobby  = 程序重启/已在大厅：段位场 → 铜之间 → 四人东 → 匹配
        # 旧文件（顶层直接是 clicks）载入时视为 settle。
        self._match_flows = {}           # {'settle': {...}, 'lobby': {...}}
        self._rec_kind = 'settle'        # 本次录制存到哪一套
        self._click_recording = False
        # 【r56.32】本次启动以来大厅流程回放次数 —— 0 时下一段大厅回放
        # 按"冷启动"处理（重启后大厅/弹窗加载慢，录制的 1 秒级节奏跟不上，
        # 18:52 实锤：4/4 点击只有段位赛生效，40 秒无匹配请求）
        self._lobby_replay_done = 0
        # 【r56.7】已录到的点击数（异步探针：Playwright 只能在拦截器线程
        # 执行，GUI 侧每 5 秒投一次 rec_peek，读这里上一次的结果）
        self._rec_click_count = 0
        # 【r56.5】公告 ✕ 的相对坐标（第一次点成功后会记住，写回 match_flow.json）
        self._notice_close_point = None
        self._notice_close_dirty = False
        # 最近一次公告识别结果：'present'/'absent'/'unknown'/'skipped'/'dismissed'/'stuck'
        self.notice_last_state = 'skipped'
        self.notice_last_metrics = {}
        self._notice_unknown_logged = False
        self.match_flow_last_replay_ts = 0.0
        self.match_flow_abort_reason = ''
        # 客户端**自己**发出 matchGame 的时间（回放点击后由前端发的，
        # 用来核对"流程点完到底有没有真的开始匹配"）
        self.client_match_sent_ts = 0.0
        self._last_match_result = None   # {'seq','code','message','ts'}
        self.last_match_sent_ts = 0.0
        # Playwright 对象（仅在 _thread 线程中访问）
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

        # 【r56】载入上次录制的匹配流程（log_callback 此时已就绪）
        try:
            self._load_match_flow()
        except Exception:
            pass
        try:
            self._load_match_frames()
        except Exception:
            pass

    def set_playwright_objects(self, playwright_obj, browser, page):
        """兼容旧接口（新版本中 Playwright 对象由内部管理）"""
        pass  # 不再需要外部设置

    def _log(self, msg: str, level: str = "INFO"):
        """记录日志"""
        prefix = f"[雀魂拦截器][{level}]"
        full_msg = f"{prefix} {msg}"
        self.log_callback(full_msg)
        getattr(logging, level.lower(), logging.info)(msg)

    def _on_ws_frame(self, data: bytes, direction: str, ws_url: Optional[str] = None):
        """处理来自浏览器的 WebSocket 帧

        Args:
            ws_url: 该帧所属的 WebSocket URL（可为 None，比如离线测试直接调用）
        """
        try:
            if not data or len(data) < 2:
                return

            # 调试：记录原始帧的前几个字节
            hex_preview = data[:20].hex() if len(data) >= 20 else data.hex()
            logging.debug(f"WS帧[{direction}] len={len(data)} hex={hex_preview}")

            _cv_m = re.search(rb'WebGL_2022-[0-9.]+', bytes(data))
            if _cv_m:
                self._client_version = _cv_m.group(0).decode('ascii')

            parsed = parse_majsoul_websocket_message(data)
            if not parsed:
                # 如果消息无法解析，记录调试信息
                logging.debug(f"WS帧[{direction}] 无法解析，len={len(data)}")
                return

            # 记录解析结果（调试）
            method = parsed.get('method', '')
            msg_type = parsed.get('msg_type', 0)
            logging.debug(f"WS帧[{direction}] 解析成功: method={method}, msg_type={msg_type}")

            if direction != 'sent':
                self._last_ws_rx_ts = time.time()
                if ws_url:
                    self._last_ws_rx_by_url[ws_url] = self._last_ws_rx_ts
            else:
                _mlow = (method or '').lower()
                if any(k in _mlow for k in ('heatbeat', 'heartbeat', 'loginbeat')):
                    _pl = parsed.get('data')
                    if isinstance(_pl, (bytes, bytearray)):
                        self._last_hb_frame = {
                            'method': method,
                            'payload': bytes(_pl),
                            'url': ws_url or '',
                            'ts': time.time()}

            req_method = None
            with self._lock:
                if parsed['msg_type'] == MSG_KIND_REQUEST and parsed.get('msg_index') is not None:
                    self._pending_requests[parsed['msg_index']] = parsed.get('method', '')
                elif parsed['msg_type'] == MSG_KIND_RESPONSE and parsed.get('msg_index') is not None:
                    req_method = self._pending_requests.pop(parsed['msg_index'], None)
                    if req_method:
                        parsed['method'] = req_method
                        logging.debug(f"WS帧[{direction}] 响应匹配请求: {req_method}")
                    else:
                        logging.debug(f"WS帧[{direction}] 响应未匹配到请求, msg_index={parsed.get('msg_index')}")

            if direction != 'sent' and req_method == 'lq.Lobby.fetchGameRecord':
                try:
                    self._on_game_record_fetched(parsed)
                except Exception as _e:
                    self._log(f"牌谱回包处理失败: {_e}", "WARNING")

            # 记住"对局连接"的 URL：lq.FastTest.* 只跑在对局用的那条 WebSocket 上，
            # 主动同步请求只往它上面注入，不去骚扰聊天等旁路连接。
            if ws_url and method and 'lq.FastTest' in method:
                self._game_ws_urls.add(ws_url)

            # 【r55】大厅侧：匹配/取消匹配都走 `.lq.Lobby.*`。
            #  · 记住大厅连接 URL（自动匹配要往这条上发）；
            #  · 把用户手动发出的 Lobby 请求整帧存下来（重放时只换序号）；
            #  · 大厅推送（公告/好友/匹配开始通知）用来判断"已回到大厅"。
            _is_lobby = bool(method) and 'lq.Lobby.' in method
            if _is_lobby and ws_url:
                if ws_url not in self._lobby_ws_urls:
                    self._lobby_ws_first_ts = time.time()
                    if not getattr(self, '_lobby_enter_ts', 0.0):
                        self._lobby_enter_ts = self._lobby_ws_first_ts
                self._lobby_ws_urls.add(ws_url)
                if getattr(self, '_lobby_enter_pending', False):
                    self._lobby_enter_ts = time.time()
                    self._lobby_enter_pending = False
                    self._lobby_return_ts = self._lobby_enter_ts
            if _is_lobby and direction == 'sent':
                self._remember_lobby_frame(method, data)
                # 客户端自己（用户手点 / 我们回放点击后前端代发）发出的
                # matchGame —— 用来判定"流程回放有没有真的落地"
                if 'matchgame' in method.lower() and 'cancel' not in method.lower():
                    self.client_match_sent_ts = time.time()
                elif 'startunifiedmatch' in method.lower() \
                        and 'cancel' not in method.lower():
                    self.client_match_sent_ts = time.time()
            if direction != 'sent' and msg_type == MSG_KIND_NOTICE and method \
                    and method.startswith('lq.'):
                self._lobby_notice_ts = time.time()

            game_data = extract_game_data(parsed)
            if game_data:
                sent = direction == 'sent'
                if game_data.get('type') in ('match_start', 'auth_game_request'):
                    _gu = str(game_data.get('game_uuid') or '')
                    if _gu:
                        self.current_game_uuid = _gu
                if game_data.get('type') == 'game_end' and not sent:
                    self._lobby_enter_pending = True
                    try:
                        self.request_game_record_fetch()
                    except Exception:
                        pass
                dir_str = "发送" if sent else "接收"
                self._log(f"WS消息[{dir_str}]: {game_data.get('method', '?')} -> {game_data.get('type', '?')}", "INFO")

                # 【r54.13f】自动操作到底有没有被服务器受理 —— 只对**我们注入的**
                # 序号（>= SYNC_GAME_REQ_SEQ）打日志，避免给用户自己点的每一手
                # 都多刷一行。被拒绝时必须 WARNING：这是"日志写已注入、牌没出去"
                # 唯一能自证的地方。
                if game_data.get('type') == 'op_result':
                    _op_seq = parsed.get('msg_index')
                    if game_data.get('error_code'):
                        self._last_op_reject = {
                            'seq': _op_seq,
                            'code': game_data.get('error_code'),
                            'message': game_data.get('error_message', ''),
                            'json': game_data.get('error_json', ''),
                            'ts': time.time(),
                        }
                        self._log(
                            f"❌ 服务器拒绝操作请求（seq={_op_seq}）: "
                            f"code={game_data.get('error_code')} "
                            f"message={game_data.get('error_message')!r} "
                            f"json={game_data.get('error_json')!r}", "WARNING")
                    elif isinstance(_op_seq, int) and _op_seq >= SYNC_GAME_REQ_SEQ:
                        self._last_op_ok_seq = _op_seq
                        self._log(f"✅ 服务器已受理操作请求（seq={_op_seq}）", "INFO")

                # 【r55】自动匹配的三态：受理 / 被拒 / 匹配成功。
                # 和出牌一样，"帧发出去了"不等于"服务器收了"，必须各有日志。
                if game_data.get('type') == 'matchgame_result':
                    if game_data.get('cancel'):
                        self.match_pending = False
                        self._log("⏹ 取消匹配请求结果: "
                                  + ("已受理" if not game_data.get('error_code')
                                     else f"被拒({game_data.get('error_code')})"),
                                  "INFO")
                    elif game_data.get('error_code'):
                        self.match_pending = False
                        self.match_last_error = {
                            'code': game_data.get('error_code'),
                            'message': game_data.get('error_message', ''),
                            'json': game_data.get('error_json', ''),
                            'ts': time.time(),
                        }
                        self._log(
                            f"❌ 匹配请求被拒绝: code={game_data.get('error_code')} "
                            f"message={game_data.get('error_message')!r} "
                            f"json={game_data.get('error_json')!r}", "WARNING")
                    else:
                        self.match_pending = True
                        self.match_pending_ts = time.time()
                        self.match_last_error = None
                        _mm = (self._lobby_match_info or {}).get('match_mode', '?')
                        self._log(f"✅ 匹配请求已被服务器受理（match_mode={_mm}），"
                                  f"等待匹配成功通知…", "INFO")
                elif game_data.get('type') == 'match_start':
                    self.match_pending = False
                    self.match_started_ts = time.time()
                    self._log(f"🎯 匹配成功: match_mode_id="
                              f"{game_data.get('match_mode_id')} "
                              f"game_uuid={game_data.get('game_uuid', '')!r} "
                              f"game_url={game_data.get('game_url')!r}", "INFO")
                    self._archive_matched_frame(
                        game_data.get('match_mode_id'))

                # 收到全量快照 = 主动同步（无论帧是我们注入的、还是页面重载后客户端自己发的）
                # 已经拿到结果，等在主线程轮询的"_await_majsoul_resync"会看到 responded。
                if game_data.get('type') == 'sync' and not sent:
                    self._sync_state = 'responded'
                elif game_data.get('type') == 'sync_error' and not sent:
                    # 服务器明确回了 error：接口存在，但拒绝了我们给的参数。
                    # 这是"有答案的失败"，必须和"没响应"区分开 —— 否则界面上会
                    # 看到假的"✅ 已重新抓取到全量快照"，却一直刷不出手牌。
                    self._sync_state = 'rejected'
                    self._sync_error = {
                        'code': game_data.get('error_code'),
                        'message': game_data.get('error_message'),
                        'json': game_data.get('error_json'),
                    }
                    self._log(
                        "服务器拒绝了 syncGame 请求: code=%s message=%r json=%r"
                        % (game_data.get('error_code'),
                           game_data.get('error_message'),
                           game_data.get('error_json')), "WARNING")

                if 'tiles' in game_data and game_data['tiles']:
                    tiles_str = majsoul_tiles_to_str(game_data['tiles'])
                    game_data['tiles_str'] = tiles_str
                    self._log(f"  手牌: {tiles_str}", "INFO")

                if 'tile' in game_data and game_data['tile']:
                    # 字牌显示为中文名（2z -> 南），避免与万子编码撞脸
                    game_data['tile_str'] = tile_to_readable(game_data['tile'])
                    self._log(f"  牌: {game_data['tile_str']}", "INFO")

                if 'dora' in game_data and game_data['dora']:
                    game_data['dora_str'] = str(game_data['dora'])
                    self._log(f"  Dora指示牌: {game_data['dora_str']}", "INFO")
                if 'doras' in game_data and game_data['doras']:
                    game_data['doras_str'] = ' '.join(game_data['doras'])
                    self._log(f"  Dora指示牌: {game_data['doras_str']}", "INFO")

                if 'round_wind' in game_data:
                    self._log(f"  场风: {game_data['round_wind']}", "INFO")
                if 'dealer' in game_data:
                    self._log(f"  庄家: 座位{game_data['dealer']}", "INFO")
                if 'ben' in game_data:
                    self._log(f"  本场: {game_data['ben']}", "INFO")
                if 'liqibang' in game_data:
                    self._log(f"  立直棒: {game_data['liqibang']}", "INFO")
                if 'left_tile_count' in game_data:
                    self._log(f"  剩余牌: {game_data['left_tile_count']}", "INFO")
                if 'is_sanma' in game_data and game_data['is_sanma']:
                    self._log(f"  场地类型: 3人麻将 (玩家数: {game_data.get('player_count', 3)})", "INFO")
                elif 'player_count' in game_data:
                    self._log(f"  场地类型: 4人麻将", "INFO")

                # 保存最新游戏状态（供手动刷新使用）+ 追加进事件缓存
                # 入缓存与"取本次要交付的回调"在同一把锁里完成，这样"换回调"与
                # "回放历史事件"并发时，某条事件只可能走其中一条路，不会两者都走
                # （否则会出现重复计数：手牌多一张/少一张）
                event_type = game_data.get('type')
                with self._lock:
                    if event_type in CACHEABLE_EVENT_TYPES:
                        self.latest_game_state = game_data
                        if event_type in ('new_round', 'sync'):
                            # 新的一局开始，丢弃上一局的缓存
                            self._event_cache = []
                        self._event_cache.append(game_data)
                        overflow = len(self._event_cache) - self._event_cache_max
                        if overflow > 0:
                            del self._event_cache[:overflow]
                    deliver_cb = self.on_hand_data

                # 【r58.62】牌谱入库：把这条事件喂给记录器（只读、异常全吞）。
                # 放在"入缓存之后"是因为记录器要按 new_round 开新文件，
                # 与缓存的分局语义保持一致；放在 deliver 之前是为了即使
                # 界面回调抛异常，牌谱也不会丢这条。
                try:
                    _rl = getattr(self, '_replay_rec', None)
                    if _rl is not None:
                        _rl.feed(game_data)
                except Exception:
                    pass

                if deliver_cb is not None:
                    # 【2026-10-15 修正】回调必须单独 try —— 原来它和"入缓存"
                    # 共用外层一个大 try，回调抛异常时这条事件在缓存里已经算
                    # "处理过"，界面却什么都没收到，形成"缓存认为已处理、
                    # 界面没处理"的半更新状态（而且不会再被回放补上）。
                    try:
                        deliver_cb(game_data)
                    except Exception as e:
                        logging.warning(
                            f"手牌回调异常（事件已进缓存，界面可能漏更新）: {e}")

        except Exception as e:
            logging.debug(f"处理 WS 帧异常: {e}")

    def _setup_websocket_hooks(self, page):
        """在 Playwright page 上安装 WebSocket 拦截器

        参考 majsoulrpa 的 PlaywrightFrameCapture：
        - page.on("websocket") 监听新的 WebSocket 连接
        - websocket.on("framesent") 拦截客户端发送的帧
        - websocket.on("framereceived") 拦截服务器推送的帧
        """
        def on_websocket(websocket):
            self._log(f"检测到 WebSocket 连接: {websocket.url}", "INFO")
            try:
                ws_url = websocket.url
            except Exception:
                ws_url = None

            def on_framesent(payload):
                try:
                    if isinstance(payload, bytes):
                        self._on_ws_frame(payload, 'sent', ws_url)
                    elif isinstance(payload, str):
                        self._on_ws_frame(payload.encode('utf-8'), 'sent', ws_url)
                except Exception as e:
                    logging.debug(f"framesent 处理异常: {e}")

            def on_framereceived(payload):
                try:
                    if isinstance(payload, bytes):
                        self._on_ws_frame(payload, 'received', ws_url)
                    elif isinstance(payload, str):
                        self._on_ws_frame(payload.encode('utf-8'), 'received', ws_url)
                except Exception as e:
                    logging.debug(f"framereceived 处理异常: {e}")

            def on_close():
                self._log("WebSocket 连接已关闭", "INFO")
                if ws_url:
                    self._game_ws_urls.discard(ws_url)

            websocket.on("framesent", on_framesent)
            websocket.on("framereceived", on_framereceived)
            websocket.on("close", on_close)

        page.on("websocket", on_websocket)
        self._log("已安装 WebSocket 拦截器（page.on('websocket')）", "INFO")

    def _on_page_console(self, msg):
        try:
            t = str(getattr(msg, 'type', '') or '').lower()
            text = str(getattr(msg, 'text', '') or '')
            if t in ('error', 'warning') and text:
                self._log(f"[PAGE-{t}] {text[:500]}",
                          "WARNING" if t == 'error' else "INFO")
        except Exception:
            pass

    def _on_page_error(self, err):
        try:
            self._log(f"[PAGE-ERROR] {str(err)[:800]}", "WARNING")
        except Exception:
            pass

    def _install_ws_send_hook(self, page):
        """给页面注入"主动发帧"的能力（供「刷新手牌」真正重新抓取使用）

        add_init_script 在导航前注册，才能覆盖雀魂客户端自己新建的 WebSocket；
        当前文档也立刻补一次（对已经建立的连接无能为力，但能覆盖之后新建的）。
        必须在 Playwright 线程内调用。
        """
        # 【r70】页面控制台/未捕获异常进主日志：注入脚本出错时可直接定位
        try:
            if not getattr(self, '_page_diag_hooked', False):
                self._page_diag_hooked = True
                page.on('console', self._on_page_console)
                page.on('pageerror', self._on_page_error)
        except Exception:
            pass
        try:
            page.add_init_script(WS_SEND_INIT_SCRIPT)
        except Exception as e:
            self._log(f"注册 WebSocket 发送脚本失败: {e}", "WARNING")
        try:
            page.evaluate(WS_SEND_INIT_SCRIPT)
        except Exception:
            pass  # 当前文档可能还没就绪，不影响 init script

        # 【r69】本地外观解锁：始终注入脚本，由 CFG.enabled 控制是否生效。
        # 这样浮窗「解锁」开关可在运行中通过 window.__msUnlockEnable(bool)
        # 立即开关，不必重启浏览器；启动默认值来自 auto_config.json。
        try:
            if LOCAL_UNLOCK_SCRIPT:
                _on = bool(_local_unlock_enabled())
                _on_js = "true" if _on else "false"
                # 初始开关：优先用 localStorage['ms_unlock_cfg'].enabled（运行时开关写入），
                # 没有则用 auto_config.json 的启动默认值。这样「解锁」开关开启后
                # 刷新页面也保持开启，不会回退到启动时的旧值。
                _flag_js = (
                    "(() => { var d = %s; try { var c = JSON.parse(localStorage.getItem('ms_unlock_cfg') || '{}') || {}; "
                    "var e = (typeof c.enabled === 'boolean') ? c.enabled : d; "
                    "window.__MS_UNLOCK = Object.assign(window.__MS_UNLOCK || {}, {enabled: e}); } "
                    "catch (err) { window.__MS_UNLOCK = Object.assign(window.__MS_UNLOCK || {}, {enabled: d}); } })();"
                    % _on_js
                )
                page.add_init_script(_flag_js)
                page.add_init_script(LOCAL_UNLOCK_SCRIPT)
                try:
                    page.evaluate(_flag_js)
                    page.evaluate(LOCAL_UNLOCK_SCRIPT)
                except Exception:
                    pass
                self._log(
                    "已注册本地外观解锁脚本（仅本地显示，不改服务器；启动默认=%s）"
                    % ("开" if _on else "关"), "INFO")
        except Exception as e:
            self._log(f"注册本地外观解锁脚本失败: {e}", "WARNING")

    def _drain_sent_sniff(self):
        """【r67.71】取走页面 send 钩子嗅到的发帧并喂学帧通道。

        Playwright framesent 抓不到的大厅请求（2026-12-14 实盘
        `lq.Lobby.*` sent 零条、只有回包）靠这个兜底。Playwright
        线程里调，0.5s 一轮；取走后页面缓冲清空（去重靠 _sent_sniff_seen）。
        """
        if self._page is None:
            return
        try:
            got = self._page.evaluate(
                "() => (window.__mjSentDrain ? window.__mjSentDrain() : null)")
        except Exception:
            return
        if not isinstance(got, list) or not got:
            return
        for item in got:
            try:
                hexs = (item or {}).get('h') or ''
                url = (item or {}).get('u') or ''
                if not hexs:
                    continue
                # 去重：同一帧（同 hex+url）只喂一次，避免 0.5s 轮询重复学
                key = (url, hexs[:64], len(hexs))
                seen = getattr(self, '_sent_sniff_seen', None)
                if seen is None:
                    self._sent_sniff_seen = {}
                    seen = self._sent_sniff_seen
                if key in seen:
                    continue
                seen[key] = time.time()
                if len(seen) > 512:
                    for k in sorted(seen, key=seen.get)[:256]:
                        seen.pop(k, None)
                raw = bytes.fromhex(hexs)
            except Exception:
                continue
            self._on_ws_frame(raw, 'sent', url or None)

    def _drain_outbox(self):
        """在 Playwright 线程内执行外部排队的请求（发帧 / 重载页面）

        tkinter 主线程不能直接调用 Playwright sync API，只能投队列由这里执行。
        """
        while True:
            try:
                item = self._outbox.get_nowait()
            except queue.Empty:
                return
            except Exception:
                return
            kind = item[0] if isinstance(item, tuple) else None
            payload = item[1] if isinstance(item, tuple) and len(item) > 1 else None
            if self._page is None:
                if kind == 'frame' and payload and payload[1] == self._sync_seq:
                    self._sync_state = 'failed'
                self._log(f"页面已关闭，丢弃排队请求({kind})", "WARNING")
                continue
            try:
                if kind == 'eval':
                    # 【r69】通用页面脚本执行（浮窗开关等运行时控制用）
                    try:
                        _res = self._page.evaluate(str(payload))
                        self._log(f"页面脚本执行: {_res}", "INFO")
                    except Exception as e:
                        self._log(f"页面脚本执行失败: {e}", "WARNING")
                    continue
                if kind == 'frame':
                    # 负载兼容 2/3/4 元组：(frame, seq[, urls, label])
                    frame = payload[0]
                    seq = payload[1] if len(payload) > 1 else None
                    urls = (payload[2] if len(payload) > 2 and payload[2]
                            else sorted(self._game_ws_urls))
                    label = (payload[3] if len(payload) > 3 and payload[3]
                             else SYNC_GAME_METHOD)
                    sent = self._page.evaluate(
                        "([hex, urls]) => (window.__mjWsSend ? window.__mjWsSend(hex, urls) : -1)",
                        [frame.hex(), urls])
                    if isinstance(sent, int) and sent > 0:
                        if seq == self._sync_seq:
                            self._sync_state = 'sent'
                        self._log(f"已注入请求帧（命中 {sent} 条连接）: {label}", "INFO")
                    else:
                        if seq == self._sync_seq:
                            self._sync_state = 'failed'
                        with self._lock:
                            self._pending_requests.pop(seq, None)
                        # 失败时把现场信息一起打出来，方便定位"为什么发不出去"
                        probe = None
                        try:
                            probe = self._page.evaluate(
                                "() => (window.__mjWsProbe ? window.__mjWsProbe() : null)")
                        except Exception:
                            probe = None
                        if sent == -1:
                            detail = "页面里没有 __mjWsSend（注入脚本未生效，试试重新点「启动网页版」）"
                        elif isinstance(probe, dict):
                            _kind = "大厅连接" if 'Lobby' in str(label) else "对局连接"
                            detail = (f"已知连接 {probe.get('total', '?')} 条，"
                                      f"其中已打开 {probe.get('opened', '?')} 条；"
                                      f"识别到的{_kind} {len(urls)} 条")
                        else:
                            detail = f"识别到的目标连接 {len(urls)} 条"
                        self._log(f"注入请求帧失败：页面中没有可用的雀魂连接（{detail}）",
                                  "WARNING")
                elif kind == 'rec_start':
                    # 【r56】开始录制点击：清空缓冲并打开录入开关
                    # 【r56.4】payload = 流程类型（'settle' / 'lobby'）
                    self._rec_kind = 'lobby' if payload == 'lobby' else 'settle'
                    try:
                        ok = self._page.evaluate(
                            "() => (window.__mjClickStart ? (window.__mjClickStart(), true) : false)")
                    except Exception as e:
                        ok = False
                        self._log(f"录制点击失败: {e}", "WARNING")
                    self._click_recording = bool(ok)
                    self._rec_click_count = 0
                    if ok:
                        _kn = '结算流程' if self._rec_kind == 'settle' else '大厅流程'
                        self._log(f"🎬 开始录制【{_kn}】（请在雀魂里按顺序点完）",
                                  "INFO")
                    else:
                        self._log("🎬 录制失败：页面里没有录制器"
                                  "（注入脚本没生效，试试重新点「启动网页版」）", "WARNING")
                elif kind == 'rec_stop':
                    # 【r56】结束录制：把画布内相对坐标存下来
                    try:
                        data = self._page.evaluate(
                            "() => (window.__mjClickStop ? window.__mjClickStop() : null)")
                    except Exception as e:
                        data = None
                        self._log(f"停止录制失败: {e}", "WARNING")
                    self._click_recording = False
                    clicks = list((data or {}).get('clicks') or [])
                    self._rec_click_count = len(clicks)
                    if clicks:
                        _kind = getattr(self, '_rec_kind', 'settle') or 'settle'
                        self._match_flows[_kind] = {
                            'clicks': clicks,
                            'canvas': (data or {}).get('canvas'),
                            'ts': time.time(),
                        }
                        _cv = (data or {}).get('canvas') or {}
                        _kn = '结算流程' if _kind == 'settle' else '大厅流程'
                        self._log(
                            f"🎬 已录制【{_kn}】：{len(clicks)} 次点击"
                            f"（画布 {float(_cv.get('w') or 0):.0f}x"
                            f"{float(_cv.get('h') or 0):.0f}）", "INFO")
                        self._save_match_flow()
                    else:
                        self._log("🎬 录制结束：一次点击都没录到"
                                  "（录制期间没在雀魂画布上点？）", "WARNING")
                elif kind == 'rec_peek':
                    # 【r56.7】录制中的进度探针（GUI 每 5 秒问一次）
                    try:
                        _d = self._page.evaluate(
                            "() => (window.__mjClickGet ? window.__mjClickGet() : null)")
                    except Exception:
                        _d = None
                    try:
                        self._rec_click_count = len(
                            (_d or {}).get('clicks') or [])
                    except Exception:
                        pass
                elif kind == 'clicks':
                    # 【r56】回放录制的点击序列
                    # 【r56.32】payload 兼容两元/三元：第三位是流程类型
                    _kd = payload[2] if len(payload) > 2 else None
                    self._replay_clicks(payload[0], payload[1], kind=_kd)
                elif kind == 'canvas_click':
                    # 【r58.33】断线看门狗：按画布相对坐标单击一次
                    # （复用回放的取画布 + mouse.click 原语；不查录制态——
                    #   断线弹窗优先级高于"正在录制绝不回放"，且看门狗
                    #   本身有冻结 120s + 最多 2 次的护栏）
                    _rx = float(payload[0]); _ry = float(payload[1])
                    _tag = payload[2] if len(payload) > 2 else 'reconnect'
                    try:
                        _rect = self._page.evaluate(
                            "() => (window.__mjCanvasRect ? window.__mjCanvasRect() : null)")
                    except Exception as e:
                        _rect = None
                        self._log(f"画布点击失败：取画布位置出错（{e}）", "WARNING")
                    _ok = False
                    _detail = ''
                    if not _rect or not _rect.get('w') or not _rect.get('h'):
                        _detail = "页面里找不到雀魂画布"
                        self._log(f"画布点击失败：{_detail}", "WARNING")
                    else:
                        _x = float(_rect['x']) + _rx * float(_rect['w'])
                        _y = float(_rect['y']) + _ry * float(_rect['h'])
                        try:
                            self._page.mouse.click(_x, _y)
                            _ok = True
                            self._log(f"🔌 已点击画布相对点 ({_rx:.2f},{_ry:.2f}) "
                                      f"[{_tag}] → ({_x:.0f},{_y:.0f})", "INFO")
                        except Exception as e:
                            _detail = f"点击失败（{e}）"
                            self._log(f"画布点击失败：{_detail}", "WARNING")
                    with self._lock:
                        self.canvas_click_last = {
                            'ts': time.time(), 'ok': _ok, 'tag': _tag,
                            'detail': _detail}
                elif kind == 'reload':
                    self._log("正在重新载入雀魂页面（等价浏览器 F5），客户端重连后会索取全量快照...", "INFO")
                    # 重载后是新文档：旧的连接 URL 一律作废，等新流量重新登记
                    self._game_ws_urls = set()
                    self._lobby_ws_urls = set()
                    self._lobby_ws_first_ts = 0.0
                    self._lobby_enter_ts = 0.0
                    self._lobby_enter_pending = False
                    self._page.reload(wait_until='domcontentloaded', timeout=60000)
            except Exception as e:
                if kind == 'frame':
                    if payload and payload[1] == self._sync_seq:
                        self._sync_state = 'failed'
                self._log(f"执行排队请求失败({kind}): {e}", "WARNING")

    def _run_loop(self, launch_browser: bool):
        """后台线程主函数

        所有 Playwright 操作都在此线程中执行。

        Args:
            launch_browser: 是否在此线程中启动浏览器
        """
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self._log("Playwright 未安装，请运行: pip install playwright && playwright install chromium", "ERROR")
            self.on_status_change("未安装 Playwright")
            self._running = False
            return

        self._log("开始监听...", "INFO")
        self.on_status_change("连接中...")

        if launch_browser:
            # 启动 Playwright + Chromium
            try:
                self._log("正在启动 Playwright Chromium 浏览器...", "INFO")
                self._playwright = sync_playwright().start()

                # 使用 launch_persistent_context 持久化用户数据（登录状态等）
                os.makedirs(BROWSER_USER_DATA_DIR, exist_ok=True)
                # 【r57.86】与 _open_majsoul_page 同口径：默认直连不走代理
                _args_old = [
                    '--disable-blink-features=AutomationControlled',
                    '--no-first-run',
                    '--no-default-browser-check',
                    '--start-maximized',
                ]
                if MAJSOUL_FORCE_DIRECT:
                    _args_old.extend(['--no-proxy-server', '--proxy-bypass-list=*'])
                self._context = self._playwright.chromium.launch_persistent_context(
                    user_data_dir=BROWSER_USER_DATA_DIR,
                    headless=False,
                    no_viewport=True,
                    args=_args_old
                )
                self._browser = None

                self._page = self._context.new_page()
                self._browser_launched = True
                self._log("Chromium 浏览器已启动（持久化模式）", "INFO")

                # 关键：在导航前注册 WebSocket 拦截器
                self._install_ws_send_hook(self._page)
                self._setup_websocket_hooks(self._page)

                # 导航到雀魂网页版
                self._log(f"正在打开雀魂网页版: {MAJSOUL_WEB_URL}", "INFO")
                self._page.goto(MAJSOUL_WEB_URL, wait_until='domcontentloaded', timeout=90000)
                self._page_load_ts = time.time()
                self._log(f"已打开雀魂网页版: {self._page.url}", "INFO")

                # 将浏览器窗口提到前面
                MajsoulClientLauncher.bring_browser_to_front()

            except Exception as e:
                self._log(f"启动 Playwright 浏览器失败: {e}", "ERROR")
                self.on_status_change("启动失败")
                self._running = False
                self._cleanup_playwright()
                return
        else:
            # 浏览器已由之前的 launch_browser 调用启动
            if not self._page:
                self._log("未检测到 Playwright 页面，请先点击「启动网页版」按钮", "ERROR")
                self.on_status_change("未连接浏览器")
                self._running = False
                return
            # 为已存在的 page 安装 WebSocket 拦截器
            try:
                self._install_ws_send_hook(self._page)
                self._setup_websocket_hooks(self._page)
            except Exception as e:
                self._log(f"安装 WebSocket 拦截器失败: {e}", "ERROR")
                self.on_status_change("连接失败")
                self._running = False
                return

        self._connected = True
        self.on_status_change("已连接")
        self._log("WebSocket 拦截器已就绪，等待对局消息...", "INFO")
        self._log("提示: 在浏览器中登录雀魂并进入对局即可自动抓取数据", "INFO")

        # 主循环：用 page.evaluate 维持 Playwright 事件循环
        # 关键：不能用 time.sleep()，否则事件回调不会被触发
        while self._running:
            try:
                self._page.evaluate("() => new Promise(r => setTimeout(r, 500))")
            except Exception:
                time.sleep(0.5)
            # 顺带执行外部排队的请求（注入同步帧 / 重载页面）
            self._drain_outbox()
            try:
                self._drain_sent_sniff()
            except Exception:
                pass

        self._connected = False
        self.on_status_change("已断开")
        self._log("监听已停止", "INFO")

        # 清理 Playwright 资源
        self._cleanup_playwright()

    def _cleanup_playwright(self):
        """清理 Playwright 资源（在后台线程中调用）"""
        try:
            if self._page:
                self._page = None
            if self._context:
                try:
                    self._context.close()
                except Exception:
                    pass
                self._context = None
            if self._browser:
                try:
                    self._browser.close()
                except Exception:
                    pass
                self._browser = None
            if self._playwright:
                try:
                    self._playwright.stop()
                except Exception:
                    pass
                self._playwright = None
            self._browser_launched = False
        except Exception:
            pass

    def launch_browser(self) -> bool:
        """启动浏览器并打开雀魂网页版（不开始监听）

        Returns:
            成功返回 True
        """
        if self._browser_launched and self._is_browser_alive():
            # 浏览器仍在运行，直接返回
            return True

        # 旧浏览器已关闭，清理旧状态
        if self._browser_launched:
            self._log("旧浏览器已关闭，准备重新启动...", "INFO")
            self._cleanup_playwright()
            self._browser_launched = False
            self._running = False
            self._connected = False
            if self._thread and self._thread.is_alive():
                # 等待旧线程退出
                self._thread.join(timeout=3)
            self._thread = None

        # 启动后台线程来运行 Playwright
        self._running = True
        MajsoulInterceptor._instance = self
        self._thread = threading.Thread(
            target=self._launch_only_loop, daemon=True
        )
        self._thread.start()

        # 等待浏览器启动完成（最多等 50 秒）
        # 【r57.55】等待窗口必须 > goto 的 timeout(45s)，否则 goto 还没结束
        # 就先返回 False，主程序会误判成「没有拦截器」。
        for _ in range(100):
            if self._browser_launched:
                return True
            if not self._running:
                if self._launch_error:
                    self._log(f"浏览器启动失败：{self._launch_error}", "ERROR")
                return False
            time.sleep(0.5)

        if not self._browser_launched:
            self._log("浏览器启动超时（50 秒内未完成）", "ERROR")
        return self._browser_launched

    def _open_majsoul_page(self, force_direct: bool = True):
        """建 context → 装 WebSocket 钩子 → 导航到雀魂。失败抛异常。

        【r57.55】从 _launch_only_loop 抽出，便于「代理失败 ⇒ 直连重试」。

        【r57.86】force_direct 默认改为 **True**：打开雀魂一律直连。
        --no-proxy-server 让 Chromium 完全忽略 Windows 系统代理设置，
        不受 Clash 等代理软件开关/端口变动影响（实测直连 0.3s，
        经代理 3.1s，且代理端口失效时会直接 ERR_PROXY_CONNECTION_FAILED）。
        如需走代理，设 ZSMJ_MAJSOUL_PROXY=1。

        必须在 Playwright 后台线程内调用。
        """
        # 使用 launch_persistent_context 持久化用户数据（登录状态等）
        os.makedirs(BROWSER_USER_DATA_DIR, exist_ok=True)
        _args = [
            '--disable-blink-features=AutomationControlled',
            '--no-first-run',
            '--no-default-browser-check',
            '--start-maximized',  # 最大化窗口
        ]
        if force_direct:
            # 彻底不走代理：等价于「始终直连」
            # 三条一起上，确保连 PAC 自动配置脚本也一并绕过
            _args.extend([
                '--no-proxy-server',
                '--proxy-bypass-list=*',
            ])
        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=BROWSER_USER_DATA_DIR,
            headless=False,
            no_viewport=True,  # 使用浏览器实际窗口大小
            args=_args
        )
        self._browser = None  # persistent_context 模式下没有独立的 browser 对象

        self._page = self._context.new_page()

        # 关键：在导航前注册 WebSocket 拦截器（必须在 Playwright 线程中调用）
        self._install_ws_send_hook(self._page)
        self._setup_websocket_hooks(self._page)

        # 导航到雀魂网页版
        self._log(
            f"正在打开雀魂网页版: {MAJSOUL_WEB_URL}"
            f"{'（直连模式·不走系统代理）' if force_direct else '（经系统代理）'}",
            "INFO")
        self._page.goto(MAJSOUL_WEB_URL, wait_until='domcontentloaded', timeout=45000)
        self._page_load_ts = time.time()

    def _launch_only_loop(self):
        """仅启动浏览器，不开始监听（后台线程）"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self._log("Playwright 未安装", "ERROR")
            self._running = False
            return

        try:
            self._log("正在启动 Playwright Chromium 浏览器...", "INFO")
            self._playwright = sync_playwright().start()

            # 【r57.55】启动前探测系统代理：指向死端口时直接强制直连
            # 【r57.86】用户拍板「不要用 Clash 做代理」⇒ 默认就直连，
            #          不再依赖「探测到死端口」才直连。探测降级为信息日志。
            _dead, _addr, _detail = _probe_system_proxy_state()
            _force_direct = bool(MAJSOUL_FORCE_DIRECT) or bool(_dead)
            if MAJSOUL_FORCE_DIRECT:
                if _dead:
                    self._log(
                        f"直连模式：忽略系统代理 {_addr}（当前连不上：{_detail}）",
                        "INFO")
                else:
                    self._log(
                        f"直连模式：忽略系统代理（{_addr or '无'}，{_detail}）"
                        f"，不走 Clash/v2rayN", "INFO")
            else:
                self._log(
                    f"经系统代理模式（ZSMJ_MAJSOUL_PROXY=1）："
                    f"{_detail}（{_addr or '无'}）", "WARNING")
                if _dead:
                    self._log(
                        f"⚠️ 系统代理 {_addr} 连不上（{_detail}）"
                        f"⇒ 本次强制直连，绕过系统代理", "WARNING")

            _open_err = None
            try:
                self._open_majsoul_page(force_direct=_force_direct)
            except Exception as _e:
                _open_err = _e
                _msg = str(_e)
                _proxy_like = ('ERR_PROXY' in _msg or 'ERR_TUNNEL' in _msg)
                if _proxy_like and not _force_direct:
                    # 代理相关失败且尚未直连 ⇒ 清理后用直连重试一次
                    self._log(
                        f"⚠️ 打开雀魂失败（{_msg.splitlines()[0][:160]}）⇒ "
                        f"判定为代理问题，改用直连重试", "WARNING")
                    try:
                        self._cleanup_playwright()
                    except Exception:
                        pass
                    self._playwright = sync_playwright().start()
                    try:
                        self._open_majsoul_page(force_direct=True)
                        _open_err = None
                    except Exception as _e2:
                        _open_err = _e2
            if _open_err is not None:
                raise _open_err

            # 【r57.55】竞态修复：_browser_launched 必须在导航成功后才置 True。
            # 修复前它在 goto 之前就置 True，导致 launch_browser() 的轮询拿到
            # True（以为成功），而 finally 又把它设回 False，主程序随即报
            # 「没有拦截器」—— 这正是日志里「找不到画布」与「没有拦截器」
            # 交替出现的成因。
            self._browser_launched = True
            self._launch_error = None
            self._log("Chromium 浏览器已启动（持久化模式）", "INFO")
            self._log(f"已打开雀魂网页版: {self._page.url}", "INFO")

            # 将浏览器窗口提到前面
            MajsoulClientLauncher.bring_browser_to_front()

            # 保持线程运行（浏览器保持打开）
            # 关键：不能用 time.sleep()，否则 Playwright sync API 的事件回调不会被触发
            # 需要用 page.evaluate() 来 pump 事件循环
            while self._running:
                # 检测浏览器/页面是否已被用户手动关闭
                try:
                    if self._page and self._page.is_closed():
                        self._log("检测到页面已关闭", "INFO")
                        break
                    # persistent_context 模式下检查 context pages 数量
                    if self._context:
                        pages = self._context.pages
                        if not pages:
                            self._log("检测到所有页面已关闭", "INFO")
                            break
                except Exception:
                    self._log("检测浏览器状态时异常，可能已关闭", "INFO")
                    break
                # 用 page.evaluate 维持 Playwright 事件循环（每次阻塞0.5秒）
                try:
                    self._page.evaluate("() => new Promise(r => setTimeout(r, 500))")
                except Exception:
                    # 页面可能已关闭或导航中
                    time.sleep(0.5)
                # 顺带执行外部排队的请求（注入同步帧 / 重载页面）
                self._drain_outbox()

        except Exception as e:
            # 【r57.55】把失败原因留给 launch_browser() 透出到 UI，
            # 避免主程序只说「没有拦截器」而把真因（如代理不通）埋掉。
            _em = str(e) or type(e).__name__
            self._launch_error = (_em.splitlines()[0][:300] if _em else '未知错误')
            if 'ERR_PROXY' in _em or 'ERR_TUNNEL' in _em:
                _dead, _addr, _detail = _probe_system_proxy_state()
                self._log(
                    f"启动 Playwright 浏览器失败: {_em.splitlines()[0][:200]}\n"
                    f"  原因：浏览器走不通代理。系统代理={_addr or '未设置'}"
                    f"（{_detail}）\n"
                    f"  处理：关闭系统代理，或在代理软件里重新「打开系统代理」"
                    f"让端口与设置一致；程序下次启动会自动改用直连。", "ERROR")
            else:
                self._log(
                    f"启动 Playwright 浏览器失败: {_em.splitlines()[0][:200]}", "ERROR")
        finally:
            self._cleanup_playwright()
            self._running = False
            self._browser_launched = False
            self._log("浏览器线程已结束", "INFO")

    def start(self):
        """开始监听 WebSocket 消息

        注意：WebSocket hooks 已在 _launch_only_loop / _run_loop 中
        在 Playwright 线程内安装完毕，此处只需启用监听标志即可。
        """
        if self._running and self._connected:
            return

        if self._browser_launched and self._page and self._is_browser_alive():
            # 浏览器已启动且 hooks 已在 Playwright 线程中安装
            # 只需设置 _connected 标志启用消息回调
            self._connected = True
            self.on_status_change("已连接")
            self._log("WebSocket 监听已启用，等待对局消息...", "INFO")
            self._log("提示: 在浏览器中登录雀魂并进入对局即可自动抓取数据", "INFO")
            return

        # 如果浏览器还没启动，同时启动浏览器和监听
        if not self._browser_launched:
            self._running = True
            self._thread = threading.Thread(
                target=self._run_loop, args=(True,), daemon=True
            )
            self._thread.start()

    def stop(self):
        """停止监听并关闭浏览器"""
        self._running = False
        self._connected = False
        if self._thread:
            self._thread.join(timeout=5)

    def stop_listening(self):
        """仅停止 WebSocket 监听，不关闭浏览器"""
        self._connected = False
        # 注意：不设置 _running = False，这样浏览器线程继续运行

    def set_hand_data_callback(self, callback):
        """替换手牌数据回调（线程安全，与事件缓存入队互斥）"""
        with self._lock:
            self.on_hand_data = callback

    def replay_cached_events(self, extractor, callback=None) -> int:
        """把"启动抓取"之前缓存的对局事件按序回放给状态机，并换上真回调

        典型场景：用户先点「启动网页版」并进入对局 —— 此时 syncGame / ActionNewRound
        已经到达，但拦截器创建时的 on_hand_data 只是空占位函数，数据被丢弃；
        之后才点「启动抓取」。全新初始化的状态机既没有开局的牌、也认不出座位，
        于是出牌时判不出"这是我自己打的"，手牌永远出不掉。

        整个"取走缓存 → 换回调 → 回放"过程持有内部锁，因此中途到达的 WebSocket
        帧会排队等待，保证「历史事件按序回放完」一定发生在「处理第一个实时事件」
        之前 —— 顺序不乱，也不会重复计数。被回放的事件同时从缓存移除。

        Args:
            extractor: MajsoulGameStateExtractor 实例
            callback: 可选，回放前替换 on_hand_data（主程序在这里换成真回调）

        Returns:
            实际回放的事件条数
        """
        with self._lock:
            events = self._event_cache
            self._event_cache = []
            if callback is not None:
                self.on_hand_data = callback

            count = 0
            failed = 0
            first_err = None
            for gd in events:
                try:
                    extractor.process_message(gd)
                    count += 1
                except Exception as e:
                    # 【2026-10-15 修正】原来只写 debug 日志（默认级别看不到）——
                    # 回放中途失败会让后续事件基于错误的基线继续推进（状态错位），
                    # 却完全无声。现在计数 + WARNING，并把首个错误暴露出来。
                    failed += 1
                    if first_err is None:
                        first_err = e
                    etype = gd.get('type') if isinstance(gd, dict) else '?'
                    logging.warning(f"回放缓存事件异常（type={etype}）: {e}")

        if failed:
            self._log(f"⚠️ 回放中有 {failed}/{len(events)} 条事件失败"
                      f"（首个错误: {first_err}）—— 状态可能不完整，"
                      f"建议点「刷新手牌」重新同步", "WARNING")
        if count:
            self._log(f"已回放 {count} 条缓存对局事件（补齐手牌/座位状态）", "INFO")
        return count

    def is_connected(self) -> bool:
        """是否已连接"""
        return self._connected

    # ==================================================================
    # 主动同步（「刷新手牌」真正重新抓取）
    # ==================================================================
    def game_ws_silence(self):
        now = time.time()
        vals = []
        for u in list(getattr(self, '_game_ws_urls', set()) or set()):
            ts = float(self._last_ws_rx_by_url.get(u, 0.0) or 0.0)
            if ts > 0:
                vals.append(ts)
        if not vals:
            ts = float(getattr(self, '_last_ws_rx_ts', 0.0) or 0.0)
            return (now - ts) if ts > 0 else None
        return now - max(vals)

    def request_heartbeat(self) -> int:
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        hb = getattr(self, '_last_hb_frame', None)
        if not isinstance(hb, dict) or not hb.get('method'):
            return 0
        url = str(hb.get('url') or '')
        game_urls = set(getattr(self, '_game_ws_urls', set()) or set())
        if url and game_urls and url not in game_urls:
            return 0
        method = str(hb['method'])
        if not method.startswith('.'):
            method = '.' + method
        payload = bytes(hb.get('payload') or b'')
        with self._lock:
            seq = self._new_sync_seq()
        wrapper = (_pb_bytes_field(1, method.encode('utf-8'))
                   + _pb_bytes_field(2, payload))
        frame = bytes([MSG_KIND_REQUEST]) + struct.pack('<H', seq & 0xFFFF) + wrapper
        urls = [url] if url else sorted(game_urls)
        self._outbox.put_nowait(('frame', (frame, None, urls, method.lstrip('.'))))
        self._last_hb_inject_ts = time.time()
        self._log('已注入主动心跳 %s（seq=%d）' % (method.lstrip('.'), seq), 'INFO')
        return seq

    def _new_sync_seq(self) -> int:
        """生成一个同步请求序号

        基址刻意选在 SYNC_GAME_REQ_SEQ（0xFEED = 65261），并只在基址之上小幅循环
        （+0..199），始终远离雀魂客户端自己的自增序号，降低撞号概率。
        """
        self._sync_serial = (self._sync_serial + 1) % 200
        return SYNC_GAME_REQ_SEQ + self._sync_serial

    def request_game_sync(self) -> int:
        """请求服务器重新下发一次全量快照（真正"重新抓取"手牌）

        做法：把一帧 .lq.FastTest.syncGame 注入到页面已建立的对局 WebSocket 上，
        服务器回 ResSyncGame（含 GameRestore.snapshot），由拦截器解析成 type='sync'，
        状态机 _restore_from_snapshot() 重建手牌/座位/舍牌/副露。

        Returns:
            >0: 请求序号（用 get_sync_request_state() 查询进度）
             0: 不可用（浏览器没启动 / 已关闭 / 排队失败）
        """
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        with self._lock:
            seq = self._new_sync_seq()
            self._sync_seq = seq
            # 自己先把 request_number -> method 登记上：即便 Playwright 的
            # framesent 钩子没为这帧回调（例如从 page.evaluate 里发出），
            # 响应也能被正确匹配成 syncGame，从而被解析成 type='sync'。
            self._pending_requests[seq] = SYNC_GAME_METHOD.lstrip('.')
            self._sync_state = 'pending'
            self._sync_error = {}
        try:
            self._outbox.put_nowait(('frame', (build_sync_game_frame(seq), seq)))
        except Exception as e:
            self._log(f"排队同步请求失败: {e}", "WARNING")
            return 0
        self._log(f"已排队一次全量同步请求（seq={seq}）", "INFO")
        return seq

    def request_input_operation(self, tile_code: str, moqie: bool = False,
                                timeuse: int = 0, reach: bool = False) -> int:
        """注入一帧出牌/立直请求 .lq.FastTest.inputOperation（r54.7/54.8）

        reach=True ⇒ index=1：打牌同时宣告立直（宣言牌即 tile，一帧完成）。
        其余说明同 request_game_sync：复用 outbox→__mjWsSend 通道，序号走
        基址循环但不登记 _pending_requests、不动 _sync_state。

        复用 syncGame 的 outbox→page.evaluate(__mjWsSend) 通道：对局
        WebSocket 在建立时已由客户端完成 authGame，同一条连接上发
        inputOperation 即以当前登录态操作。序号仍走 _new_sync_seq 基址
        循环（避开客户端自增），但**不登记** _pending_requests、不动
        _sync_seq/_sync_state —— ResCommon 响应无需匹配，出牌成败由
        后续 ActionDiscardTile（seat=我）确认。

        Returns:
            >0: 请求序号（仅作日志追踪）
             0: 不可用（浏览器没启动 / 已关闭 / 排队失败）
        """
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        # 【r54.13f】红宝牌形态纠正：分析层把赤5归一化成普通5（'5p'），
        # 直接发出去服务器会因为"手里没有这张 5p"静默拒绝。
        wire_code = self._resolve_wire_tile(tile_code, moqie=moqie)
        # 【r56.59 摸切声明恢复 + 读错对象 bug 修复】r56.58 的"无条件降级手切"
        # 是**方向性误判**，实盘统计（auto_debug_20261020）：
        #   · 22:12 前 wire 真带摸切声明：moqie=True 注入 340 巡，首帧落地 339
        #     （99.7%），唯一 1 次死 = 18:43:48 赤5形态不符（摸 0p 发 5p）；
        #   · 22:12–22:33（r56.57 闸门期）摸切巡 24 次死 13 次，死巡全部是
        #     "手里唯一的绝版张"（3筒/白/西…），同名牌有备胎时手切声明反而落地
        #     （22:16:02 7万）⇒ 服务器校验的是 (tile 串, 摸切) **联合**：
        #     打刚摸的绝版张必须 moqie=1；moqie=0 要求手里另有同名旧拷贝可打。
        # "摸切声明被吞"的真相是：r56.57 的闸门把 `_last_drawn_code` 用
        # getattr(self,...) 读在**拦截器**上，可它写在 **extractor**（deal 分支
        # L4169）——两个类，永远读到空串 ⇒ "摸牌真相 未知" ⇒ 每一巡摸切都被
        # 误降级成手切 ⇒ 绝版摸切张 100% 被吞 ⇒ "只出原有13张，第14张超时"。
        # 修法：摸牌真相一律从 self.game_state（extractor 引用）读；
        # wire 恢复按校验结果传 moqie。
        if moqie:
            gs = getattr(self, 'game_state', None)
            _drawn = str(getattr(gs, '_last_drawn_code', '') or '')
            _hand_now = list(getattr(gs, 'current_hand', []) or [])
            if _drawn:
                if wire_code != _drawn:
                    if _drawn in _hand_now and \
                            normalize_tile_code(_drawn) == normalize_tile_code(wire_code):
                        wire_code = _drawn  # 以摸牌真相形态为准（防赤/普通错位）
                    else:
                        self._log(
                            f"摸牌真相({_drawn or '无'})与所选形态({wire_code})不同张"
                            f"—— 打的是手里的旧拷贝，按手切声明发送", "INFO")
                        moqie = False
            else:
                # 摸牌真相未知（快照重建等罕见态）：只有"手里存在同名旧拷贝"
                # 时手切声明才可能被受理；绝版张降级手切必被吞 ⇒ 保留摸切声明。
                _n = sum(1 for t in _hand_now if normalize_tile_code(t) ==
                         normalize_tile_code(wire_code))
                if _n >= 2:
                    self._log(
                        f"摸牌真相未知且{wire_code}有{_n}张同名—— 降级为手切发送",
                        "INFO")
                    moqie = False
        with self._lock:
            seq = self._new_sync_seq()
            # 登记到 _pending_requests，响应回来时才能被识别成
            # inputOperation（否则 ResCommon 的 error 完全看不出——
            # 旧实现只有"已排队/已注入"两行日志，服务器拒绝等于静默）。
            self._pending_requests[seq] = 'inputOperation'
        try:
            frame = build_input_operation_frame(wire_code, moqie=moqie,
                                                timeuse=timeuse, reach=reach,
                                                seq=seq)
        except Exception as e:
            self._log(f"构造出牌帧失败({tile_code}): {e}", "WARNING")
            return 0
        try:
            # payload[1]=None：_drain_outbox 的 sync 状态比对(seq==self._sync_seq)
            # 对 None 恒假，不会污染同步状态机
            self._outbox.put_nowait(('frame', (frame, None)))
        except Exception as e:
            self._log(f"排队出牌请求失败({tile_code}): {e}", "WARNING")
            return 0
        note = '' if wire_code == tile_code else \
            (f'（按手牌真实形态发送：分析层 {tile_code} → wire {wire_code}）')
        self._log(f"已排队出牌请求（seq={seq} tile={wire_code} "
                  f"moqie={moqie} reach={reach}）{note}", "INFO")
        return seq

    def request_kyuushu(self, timeuse: int = 0) -> int:
        """注入一帧九种九牌（途中流局）请求 inputOperation type=10（r57.7）

        Q1 法医根因的执行层修复。用户原话："为什么刚刚推荐流局，但是
        程序点了跳过没点流局" —— recommend_fold 只进显示链路，执行层
        从来只能构造 出牌(1)/立直(7) 两种帧 ⇒ 推荐流局后程序 1 秒后
        照样自动打牌，窗口永久关闭。这里补上流局帧构造与注入。

        复用出牌请求同一条 outbox→page.evaluate(__mjWsSend) 通道；序号
        走 _new_sync_seq 循环并登记 _pending_requests（服务器拒绝时
        ResCommon 能被识别，不再静默）。成败判据：服务器接受后会立刻
        进入九种九牌流局结算并开新局；主程序按 2500ms 宽限核对
        （见 _verify_auto_kyuushu）。

        Returns:
            >0: 请求序号（仅作日志追踪）
             0: 不可用（浏览器没启动 / 已关闭 / 排队失败）
        """
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        with self._lock:
            seq = self._new_sync_seq()
            self._pending_requests[seq] = 'inputOperation'
        try:
            frame = build_kyuushu_frame(timeuse=timeuse, seq=seq)
        except Exception as e:
            self._log(f"构造九种九牌帧失败: {e}", "WARNING")
            return 0
        try:
            # payload[1]=None：_drain_outbox 的 sync 状态比对(seq==self._sync_seq)
            # 对 None 恒假，不会污染同步状态机（同出牌帧口径）
            self._outbox.put_nowait(('frame', (frame, None)))
        except Exception as e:
            self._log(f"排队九种九牌请求失败: {e}", "WARNING")
            return 0
        self._log(f"已排队九种九牌（流局）请求（seq={seq} type=10）", "INFO")
        return seq

    def _resolve_wire_tile(self, code: str, moqie: bool = False) -> str:
        """把归一化牌码解析成手牌里**真实存在的那一张**（r54.13f / r56.57 重写）

        用户 2026-10-20 定稿的两条口径（这里是唯一实现点）：
          ① "出牌肯定是请求出服务器下发过来的手牌啊，你看摸到的是宝牌
             就应该出宝牌" —— **摸切**发的是刚摸那张的 wire 原始形态：
             摸到赤5筒（'0p'）就打 '0p'，绝不许归一成 '5p'。
          ② "要出5筒就优先把不是宝牌的5筒出了" —— **手切**（非摸切）时，
             同一张 5 有赤/普通两种形态，优先发普通那张，把赤宝留在手里。

        为什么必须这么改（实证 2026-10-20 18:43:48，session
        mahjong_session_20261020_190553）：
          手牌 "234m 0456p 3477s 336z"（**同时含** '0p' 赤5筒与 '5p' 普通5筒），
          摸到的是赤5筒 → 推荐"5筒" → 旧实现发 tile=5p(moqie=True) →
          服务器 op_result 回**无 error** 却不下发 ActionDiscardTile（静默吞帧）
          → 1.6s 重发仍不出 → 超时，用户手动打。同一局另一个回合手牌是
          "4556p"（无 '0p'）时发 5p 就正常落地 —— 唯一差异就是赤宝在不在手里。

        旧实现的根因：`if code in hand: return code` 提前返回。分析层给的
        永远是归一化的 '5p'，而手里**确实也有** '5p'（普通5筒）⇒ 永远命中
        提前返回，下面的纠正分支一次都执行不到；而服务器要的是"摸切那张"
        = '0p'（它按 (tile, 摸切) 联合校验）。

        找不到就原样返回，交给服务器判断，不擅自换牌。
        """
        code = str(code or '')
        if not code:
            return code
        # 手牌真相在 MajsoulGameStateExtractor.current_hand（那里保留 '0p' 赤5
        # 写法）；拦截器自己不管手牌，所以由主程序在启动抓取时挂上引用。
        gs = getattr(self, 'game_state', None)
        hand = list(getattr(gs, 'current_hand', []) or []) or \
            list(getattr(self, 'current_hand', []) or [])
        target = normalize_tile_code(code)

        # ① 摸切：刚摸到那张的 wire 形态最权威（必须仍在手里，防陈旧）
        # 【r56.59】摸牌真相写在 extractor（deal 分支），不是拦截器自己——
        # 旧代码 getattr(self,...) 读拦截器恒得空串，"形态选择"与"校验闸门"
        # 双双失明。gs 就是主程序挂进来的 extractor 引用（game_state）。
        _drawn = str(getattr(gs, '_last_drawn_code', '') or
                     getattr(self, '_last_drawn_code', '') or '')
        if moqie and _drawn and _drawn in hand \
                and normalize_tile_code(_drawn) == target:
            return _drawn

        if not hand:
            return code

        # ② 手切/非摸切：5 的赤/普通两形态怎么选
        #    · code 是普通 '5x'（分析层一贯的归一化形态）⇒ **优先普通那张**，
        #      赤宝留在手里（用户口径"要出5筒就优先把不是宝牌的5筒出了"）；
        #    · code 明确是赤宝 '0x'（调用方点名要打赤宝）⇒ 先认它，不擅自换。
        if len(code) >= 2 and code[0] in ('0', '5'):
            _plain = '5' + code[1:]
            _red = '0' + code[1:]
            if code[0] == '5':
                if _plain in hand:
                    return _plain
                if _red in hand:
                    return _red
            else:
                if _red in hand:
                    return _red
                if _plain in hand:
                    return _plain

        if code in hand:
            return code
        for c in hand:
            if normalize_tile_code(c) == target:
                return c
        return code

    def request_input_chi_peng_gang(self, op_type: int, index: int = 0,
                                    timeuse: int = 0) -> int:
        """注入一帧吃/碰/大明杠请求 .lq.FastTest.inputChiPengGang（r54.8）

        op_type 用 E_PlayOperation 枚举：Chi=2 / Peng=3 / MingGang=5。
        index = 所选组合在 operationList 该项 combination 数组中的下标。
        """
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        with self._lock:
            seq = self._new_sync_seq()
            self._pending_requests[seq] = 'inputChiPengGang'
        try:
            frame = build_input_chi_peng_gang_frame(op_type, index=index,
                                                    timeuse=timeuse, seq=seq)
        except Exception as e:
            self._log(f"构造吃碰杠帧失败(type={op_type}): {e}", "WARNING")
            return 0
        try:
            self._outbox.put_nowait(('frame', (frame, None)))
        except Exception as e:
            self._log(f"排队吃碰杠请求失败(type={op_type}): {e}", "WARNING")
            return 0
        self._log(f"已排队吃碰杠请求（seq={seq} type={op_type} index={index}）",
                  "INFO")
        return seq

    def request_input_chi_peng_cancel(self, timeuse: int = 0) -> int:
        """注入一帧"跳过"请求（cancel_operation，r54.10）

        用于自动模式下非推荐的吃/碰/杠响应窗口：不代点副露，但替用户
        点掉"跳过"，不让窗口干等到服务器超时。
        """
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        with self._lock:
            seq = self._new_sync_seq()
            self._pending_requests[seq] = 'inputChiPengGang'
        try:
            frame = build_input_chi_peng_gang_frame(0, timeuse=timeuse,
                                                    seq=seq, cancel=True)
        except Exception as e:
            self._log(f"构造跳过帧失败: {e}", "WARNING")
            return 0
        try:
            self._outbox.put_nowait(('frame', (frame, None)))
        except Exception as e:
            self._log(f"排队跳过请求失败: {e}", "WARNING")
            return 0
        self._log(f"已排队跳过请求（seq={seq} cancel_operation=true）", "INFO")
        return seq

    def _grab_gray(self, max_w: int = NOTICE_GRAB_W):
        """截一张页面图并转成灰度 numpy 数组（【r56.5】，Playwright 线程内调用）

        返回 float32 的二维数组（0..255），失败返回 None（上层据此退回原逻辑）。
        **只做"看"，不点任何东西** —— 截图失败绝不能影响回放。
        """
        try:
            import io
            from PIL import Image
            import numpy as np
        except Exception as e:
            self._notice_dep_err = str(e)
            return None
        png = None
        try:
            png = self._page.screenshot(type='png', timeout=4000)
        except TypeError:
            # 老版本 Playwright 的 screenshot 没有 type 关键字
            try:
                png = self._page.screenshot()
            except Exception as e:
                self._notice_dep_err = str(e)
                return None
        except Exception as e:
            self._notice_dep_err = str(e)
            return None
        if not png:
            return None
        try:
            im = Image.open(io.BytesIO(png)).convert('L')
        except Exception as e:
            self._notice_dep_err = f"decode:{e}"
            return None
        w0, h0 = im.size
        if not w0 or not h0:
            return None
        if w0 > max_w:
            im = im.resize((max_w, max(1, int(round(h0 * max_w / float(w0))))),
                           Image.BILINEAR)
        return np.asarray(im, dtype=np.float32)

    def _detect_notice(self):
        """看当前画面有没有公告弹窗 ⇒ ('present'|'absent'|'unknown', bbox, metrics)"""
        g = self._grab_gray()
        if g is None:
            return 'unknown', None, {'err': getattr(self, '_notice_dep_err', 'no_image')}
        try:
            r = analyze_notice_panel(g)
        except Exception as e:
            return 'unknown', None, {'err': f'analyze:{e}'}
        return ('present' if r.get('present') else 'absent'), r.get('bbox'), \
            (r.get('metrics') or {})

    def _auto_dismiss_notice(self, vw: float, vh: float) -> dict:
        """识别并关掉公告弹窗（【r56.5】）

        为什么要有：录流程时如果没公告，坐标里就没有"关公告"这一步；下次真出
        公告时整条流程会从错的位置开始点，全乱。

        安全设计（重点）：
          1. 判不准 ⇒ **不动手**（'absent'/'unknown' 一律直接进入回放）；
          2. 只在"识别到的面板自身"（右上角/左上角/底部中央）附近点，最多
             NOTICE_MAX_TRIES 次 —— 那些点即便没点中 ✕，落点也属于弹窗
             自己，不会点进大厅功能；全失败再按 ESC 兜底（不点击坐标）；
          3. 每点一次都重新截图确认，弹窗没了就停，绝不多点。

        返回 {'state','clicks','ok','bbox'}；state 见 notice_last_state 注释。
        """
        st, bbox, mt = self._detect_notice()
        self.notice_last_metrics = dict(mt or {})
        self.notice_last_state = st
        if st != 'present' or not bbox:
            if st == 'unknown' and not getattr(self, '_notice_unknown_logged', False):
                # 每次回放只在第一次"看不了"时提示一次，别每步刷屏
                self._notice_unknown_logged = True
                self._log(f"公告识别：看不了画面（{mt.get('err')}）⇒ 直接走流程",
                          "INFO")
            return {'state': st, 'clicks': 0, 'ok': False, 'bbox': None}
        x1, y1, x2, y2 = bbox
        self._log(
            f"🔍 识别到公告弹窗（面板 {x1:.2f}~{x2:.2f} × {y1:.2f}~{y2:.2f}，"
            f"背景亮度 {mt.get('bg_l')}）⇒ 先关掉再走流程", "INFO")
        cands = []
        if self._notice_close_point:
            cands.append(tuple(self._notice_close_point))
        cx = (x1 + x2) / 2.0
        cands += [(x2 - 0.022, y1 + 0.022),        # 面板内右上角（常见 ✕ 位置）
                  (x2 + 0.006, y1 - 0.006),        # 面板外右上角（✕ 常压边框）
                  (cx, y2 - 0.060),                # 【r57.86】面板内底部中央（确认/关闭按钮常见位）
                  (x1 + 0.022, y1 + 0.022),        # 【r57.86】面板内左上角（部分公告 ✕ 在左）
                  (x2 - 0.045, y1 + 0.050)]
        cands.append(NOTICE_CLOSE_DEFAULT)
        cands += [(cx, y2 + 0.035),                # 【r57.86】面板外正下方（确认按钮压边框时）
                  (x1 - 0.006, y1 - 0.006)]        # 【r57.86】面板外左上角
        seen, uniq = set(), []
        for c in cands:
            k = (round(float(c[0]), 3), round(float(c[1]), 3))
            if k in seen:
                continue
            seen.add(k)
            uniq.append(k)
        clicked = 0
        for rx, ry in uniq[:NOTICE_MAX_TRIES]:
            rx = min(0.99, max(0.01, rx))
            ry = min(0.99, max(0.01, ry))
            try:
                self._page.mouse.click(rx * vw, ry * vh)
                clicked += 1
            except Exception as e:
                self._log(f"点公告 ✕ 失败（{rx:.3f},{ry:.3f}）: {e}", "WARNING")
                continue
            time.sleep(0.9)
            st2, _, mt2 = self._detect_notice()
            self.notice_last_metrics = dict(mt2 or {})
            if st2 != 'present':
                # 学到这个点，下次优先用（不同窗口大小相对坐标仍有效）
                self._notice_close_point = (round(rx, 4), round(ry, 4))
                self._notice_close_dirty = True
                self.notice_last_state = 'dismissed'
                self._log(f"✅ 公告已关闭（第 {clicked} 次点击 "
                          f"{rx:.3f},{ry:.3f}）", "INFO")
                return {'state': 'dismissed', 'clicks': clicked, 'ok': True,
                        'bbox': bbox}
        # 【r57.86】候选点全没关掉：先等 1.5s（弹窗动画/延迟加载可能没走完）
        # 再补一次检测；仍关不掉就按 ESC 兜底（ESC 不点击任何坐标，不会
        # 误触大厅功能），最后还不行才认输走流程。
        time.sleep(1.5)
        st3, _, mt3 = self._detect_notice()
        self.notice_last_metrics = dict(mt3 or {})
        if st3 != 'present':
            self.notice_last_state = 'dismissed'
            self._log(f"✅ 公告延迟关闭（点击 {clicked} 次 + 等待后消失）", "INFO")
            return {'state': 'dismissed', 'clicks': clicked, 'ok': True,
                    'bbox': bbox}
        try:
            self._page.keyboard.press("Escape")
            time.sleep(0.9)
            st4, _, mt4 = self._detect_notice()
            self.notice_last_metrics = dict(mt4 or {})
            if st4 != 'present':
                self.notice_last_state = 'dismissed'
                self._log("✅ 公告已关闭（ESC 兜底）", "INFO")
                return {'state': 'dismissed', 'clicks': clicked, 'ok': True,
                        'bbox': bbox}
        except Exception as e:
            self._log(f"ESC 兜底失败：{e}", "WARNING")
        self.notice_last_state = 'stuck'
        self._log(f"⚠️ 识别到公告但点了 {clicked} 次都没关掉 —— 仍然按流程走"
                  f"（若卡住请手动关一次再录一遍流程）", "WARNING")
        return {'state': 'stuck', 'clicks': clicked, 'ok': False, 'bbox': bbox}

    def _replay_clicks(self, points, rec_canvas=None, kind=None):
        """回放录制的点击序列（【r56】，必须在 Playwright 线程内执行）

        坐标口径：录制时存的是**画布内相对坐标**（rx/ry ∈ 0..1），回放时按
        当前画布矩形还原 ⇒ 改窗口大小/挪动窗口都还能对上。
        尺寸偏差 >15% 直接放弃（宁可让用户重录，也不要在错位的情况下乱点）。
        【r56.32】kind='lobby' 且本次启动**首次**大厅回放 = 冷启动：
        重启后大厅/弹窗加载慢，录制的 1 秒级节奏跟不上 ⇒ 画布稳定后再
        多等 4 秒、步间等待 ×2（仍受单步 6s / 总 35s 封顶约束）。
        18:52 实锤：4/4 点击只有段位赛生效，40 秒无匹配请求 ⇒ 降级帧重放。
        """
        points = list(points or [])
        if not points:
            return 0
        if getattr(self, '_click_recording', False):
            # 正在录制时绝不回放（否则自己的点击会被录进去，流程越滚越乱）
            self.match_flow_abort_reason = "正在录制，跳过回放"
            return 0
        self.match_flow_abort_reason = ''
        try:
            rect = self._page.evaluate(
                "() => (window.__mjCanvasRect ? window.__mjCanvasRect() : null)")
        except Exception as e:
            self._log(f"回放匹配流程失败：取画布位置出错（{e}）", "WARNING")
            self.match_flow_abort_reason = f"取画布位置出错（{e}）"
            return 0
        if not rect or not rect.get('w') or not rect.get('h'):
            self._log("回放匹配流程失败：页面里找不到雀魂画布", "WARNING")
            self.match_flow_abort_reason = "页面里找不到雀魂画布"
            return 0

        # 【r56.14】等大厅 UI 就绪再点：刚进大厅 / 页面刚加载完时画布尺寸
        # 还会抖（Laya 自适应布局 + 资源加载），此刻回放会"第一击点空、
        # 后面全歪"（用户实证 08:55：只点了段位场一下，铜之间/四人东
        # 没点中）。判据：连续两次采样（间隔 0.4s）宽高不变才算稳；
        # 最多等 2 秒，超时警告但继续（不无限等）。
        _prev = dict(rect)
        _stable_hits = 0
        _deadline = time.time() + 2.0
        while time.time() < _deadline:
            time.sleep(0.4)
            try:
                _r2 = self._page.evaluate(
                    "() => (window.__mjCanvasRect ? window.__mjCanvasRect() : null)")
            except Exception:
                _r2 = None
            if (_r2 and _r2.get('w') and _r2.get('h')
                    and abs(float(_r2['w']) - float(_prev['w'])) < 1.0
                    and abs(float(_r2['h']) - float(_prev['h'])) < 1.0):
                _stable_hits += 1
                if _stable_hits >= 2:
                    break
            else:
                _stable_hits = 0
            if _r2 and _r2.get('w'):
                _prev = dict(_r2)
        if _stable_hits < 2:
            self._log("⚠️ 回放前画布未稳定（页面可能还在加载）—— 仍按流程走，"
                      "但可能点偏；若只点了第一步，请稍等再试或重录流程",
                      "WARNING")
            self.match_flow_abort_reason = "回放前画布未稳定（页面加载中）"
        else:
            self._log("✅ 画布已稳定，开始回放", "INFO")
            # 【r56.16】用稳定后的画布尺寸做后续校验与点击换算：
            # rect 还是进入函数时采的旧值，稳定等待期间布局若变了
            # （Laya 自适应），按旧 rect 换算会整体点偏。
            rect = dict(_prev)

        # 【r56.32】冷启动宽限：本次启动首段大厅回放，界面/弹窗还在慢加载
        _is_cold_lobby = (kind == 'lobby'
                          and getattr(self, '_lobby_replay_done', 0) == 0)
        if _is_cold_lobby:
            self._log("🧊 冷启动大厅（本次启动首轮回放）：界面加载慢，"
                      "回放前多等 4s、步间等待 ×2", "INFO")
            time.sleep(4.0)
            try:
                _r3 = self._page.evaluate(
                    "() => (window.__mjCanvasRect ? window.__mjCanvasRect() : null)")
            except Exception:
                _r3 = None
            if _r3 and _r3.get('w') and _r3.get('h'):
                rect = dict(_r3)      # 多等期间布局若再变，用最新矩形

        # 【r56.75】回放期间关掉页面录制，避免把自己的点击又录进去。
        # 但用户已点「录制」（乐观旗已立）时绝不能关 —— 12:41 实锤：
        # 回放把录制态清掉，用户那遍录制被整体杀掉且无感。
        if not getattr(self, '_click_recording', False):
            try:
                self._page.evaluate(
                    "() => { if (window.__mjRecClick) { window.__mjRecClick = false; } }")
            except Exception:
                pass
            self._click_recording = False

        rec_w = float((rec_canvas or {}).get('w') or 0)
        if rec_w:
            dev = abs(float(rect['w']) - rec_w) / rec_w
            if dev > 0.15:
                self._log(
                    f"⚠️ 画布尺寸变化过大（录制 {rec_w:.0f}px → 现在 "
                    f"{float(rect['w']):.0f}px），回放会点偏 —— 已跳过。"
                    f"请按当前窗口重新录制一次匹配流程", "WARNING")
                self.match_flow_abort_reason = (
                    f"画布尺寸从 {rec_w:.0f}px 变成 {float(rect['w']):.0f}px，"
                    f"按比例回放会点偏，请按当前窗口重录")
                return 0

        # 【r56.5】回放前先"看一眼"：有公告就先关掉，没公告绝不动手。
        # 注意用 innerWidth/innerHeight 换算 —— screenshot 截的是视口，
        # 相对坐标 ↔ 视口是同一套口径（画布可能有留白，不能用画布矩形换算）。
        _vw = float(rect.get('iw') or 0) or float(rect['w'])
        _vh = float(rect.get('ih') or 0) or float(rect['h'])
        _notice_giveup = False
        self._notice_unknown_logged = False
        try:
            _sv = self._auto_dismiss_notice(_vw, _vh)
            _notice_giveup = (_sv.get('state') == 'stuck')
            if _sv.get('state') == 'dismissed':
                time.sleep(0.4)      # 等弹窗收起动画
            if self._notice_close_dirty:
                # 学到的关闭点写回文件（失败不影响本次回放）
                self._notice_close_dirty = False
                try:
                    self._save_match_flow()
                except Exception:
                    pass
        except Exception as e:
            self._log(f"公告识别出错（忽略，继续回放）: {e}", "WARNING")

        # 【r56.27】总时长封顶：按比例压缩每步等待
        # 【r56.27】12s 封顶把录制的节奏压没了 —— 结算流程 7 步横跨
        # 排名→确认→跳大厅→选场→匹配，录制时的 dt 是"等客户端跳转完"
        # 的真实时间（实拍第 3→4 步 4.5s = 回大厅动画）；压缩到 ~0.7 倍
        # 后动画没走完就点下一步 ⇒ 中间步点空 ⇒ 匹配那步永远点不中
        # （15:39 / 16:35 两局实锤：7/7 点击执行、75 秒无匹配请求）。
        # 封顶放宽到 35s（单步 6s）：正常 17s 的流程完全不压缩。
        # 【r56.32】冷启动大厅：步间等待 ×2（先 ×2 再过封顶，单步仍 ≤6s）
        _dt_k = 2.0 if _is_cold_lobby else 1.0
        waits = [max(0.35, min(6.0, (float(c.get('dt') or 0)) * _dt_k / 1000.0))
                 for c in points]
        total = sum(waits)
        if total > 35.0:
            k = 35.0 / total
            waits = [max(0.3, w * k) for w in waits]

        done = 0
        for i, c in enumerate(points):
            # 【r56.75】用户中途点「录制」⇒ 立刻让出页面（录制优先）。
            # 12:41 实锤：回放占住 Playwright 线程 24 秒，rec_start 排队
            # 等到回放结束才执行，窗口塌成 0，用户点的东西一个没录到。
            if getattr(self, '_click_recording', False):
                self.match_flow_abort_reason = "用户开始录制，回放中止让位"
                self._log("⏹ 用户开始录制 ⇒ 回放第 %d 步中止（录制优先，"
                          "不抢页面）" % (i + 1), "WARNING")
                break
            time.sleep(waits[i])
            # 【r56.5】中途也可能弹公告（多半在"确认完段位结算、刚回大厅"这一步）
            # ⇒ 每次点击前都看一眼。判不准/点不掉都不影响本次回放的坐标序列。
            if i > 0 and not _notice_giveup:
                try:
                    _mv = self._auto_dismiss_notice(_vw, _vh)
                    if _mv.get('state') == 'dismissed':
                        time.sleep(0.4)
                    elif _mv.get('state') == 'stuck':
                        # 已经点不掉就放弃后续所有"看一眼"，避免反复乱点
                        _notice_giveup = True
                except Exception:
                    pass
            x = float(rect['x']) + float(c.get('rx', 0)) * float(rect['w'])
            y = float(rect['y']) + float(c.get('ry', 0)) * float(rect['h'])
            # 【r56.27】逐步可见性：点击坐标进日志，"点偏在哪一步"可对账
            self._log(f"回放第 {i + 1}/{len(points)} 步: ({x:.0f},{y:.0f})"
                      f" 等 {waits[i]:.1f}s", "INFO")
            try:
                self._page.mouse.click(x, y)
                done += 1
            except Exception as e:
                self._log(f"回放点击失败（第 {i + 1}/{len(points)} 次）: {e}",
                          "WARNING")
                self.match_flow_abort_reason = f"第 {i + 1} 次点击失败（{e}）"
                break
        self.match_flow_last_replay_ts = time.time()
        if kind == 'lobby':
            # 【r56.32】只有本启动的**第一段**大厅回放吃冷启动宽限
            try:
                self._lobby_replay_done = getattr(self, '_lobby_replay_done', 0) + 1
            except Exception:
                pass
        self._log(f"⚡ 已回放匹配流程：{done}/{len(points)} 次点击", "INFO")
        return done

    def start_click_record(self, kind: str = 'settle') -> bool:
        """开始录制点击流程（【r56】）—— 真正执行在 Playwright 线程

        kind: 'settle'（打完一局的结算流程）/ 'lobby'（重启后在大厅直接匹配）
        """
        if not self._browser_launched or self._page is None or not self._running:
            self._log("录制失败：还没启动网页版/抓取", "WARNING")
            return False
        # 【r56.75】乐观置位：不等 Playwright 线程处理 rec_start。
        # ①「正在录制绝不回放」守卫**立刻**生效（否则排在其后的回放照样进）；
        # ② 已在跑的回放会在下一步前中止让位（见 _replay_clicks 循环头）；
        # ③ 若页面 evaluate 失败，Playwright 侧 rec_start 处理会把它纠正回 False。
        self._rec_kind = 'lobby' if kind == 'lobby' else 'settle'
        self._click_recording = True
        self._rec_click_count = 0
        try:
            self._outbox.put_nowait(
                ('rec_start', 'lobby' if kind == 'lobby' else 'settle'))
        except Exception as e:
            self._log(f"排队录制请求失败: {e}", "WARNING")
            return False
        return True

    def stop_click_record(self) -> bool:
        """结束录制并保存（【r56】）"""
        if self._page is None:
            return False
        try:
            self._outbox.put_nowait(('rec_stop', None))
        except Exception as e:
            self._log(f"排队结束录制失败: {e}", "WARNING")
            return False
        return True

    def is_click_recording(self) -> bool:
        return bool(getattr(self, '_click_recording', False))

    def peek_click_count(self) -> int:
        """【r56.7】当前已录到的点击数（返回上一次探针结果，异步刷新）

        Playwright 的 evaluate 只能在拦截器线程执行 ⇒ 这里只投一个
        rec_peek，下一次调用就能读到刚刷新的计数。GUI 每 5 秒轮询一次
        足够（倒计时提示用），不会阻塞主线程。
        """
        try:
            self._outbox.put_nowait(('rec_peek', None))
        except Exception:
            pass
        return int(getattr(self, '_rec_click_count', 0) or 0)

    def _flow_of(self, kind=None):
        """取某套流程（【r56.4】kind=None ⇒ 优先近期录的那套）"""
        flows = getattr(self, '_match_flows', None) or {}
        if kind:
            return flows.get(kind) or {}
        # 无指定：取 ts 最新的一套（录制顺序即优先级）
        best, best_ts = {}, -1.0
        for f in flows.values():
            if not isinstance(f, dict) or not f.get('clicks'):
                continue
            try:
                ts = float(f.get('ts') or 0.0)
            except Exception:
                ts = 0.0
            if ts > best_ts:
                best, best_ts = f, ts
        return best

    def has_match_flow(self, kind=None) -> bool:
        """是否录到过匹配流程（kind=None ⇒ 任一套有就算有）"""
        f = self._flow_of(kind)
        return bool(f and f.get('clicks'))

    def flow_kinds(self) -> list:
        """已录制的流程类型列表（诊断/UI 用）"""
        flows = getattr(self, '_match_flows', None) or {}
        return sorted(k for k, v in flows.items()
                      if isinstance(v, dict) and v.get('clicks'))

    # 【r58.52】当前房间档位（由主程序在切档/启动时注入）。
    # 拦截器自己不知道大厅 UI 是哪个房间，只能被告知。
    _room_mode = None
    _room_mode_set_ts = 0.0

    # 【r69】浮窗「解锁」开关：运行时开/关本地外观解锁（不改服务器）。
    # 页面里已注入 majsoul_local_unlock.js，这里通过 outbox 的 'eval' 通道
    # 调 window.__msUnlockEnable(bool) 立即生效。
    _local_unlock_on = False

    def set_local_unlock(self, enabled: bool) -> bool:
        on = bool(enabled)
        self._local_unlock_on = on
        js = ("() => (window.__msUnlockEnable ? window.__msUnlockEnable(%s) : -1)"
              % ("true" if on else "false"))
        try:
            self._outbox.put_nowait(('eval', js))
        except Exception:
            pass
        self._log(f"🎨 本地外观解锁: {'开启' if on else '关闭'}", "INFO")
        return on

    def set_room_mode(self, mode):
        """【r58.52】主程序切档时调用：切换后续使用的匹配流程文件。

        返回 True 表示档位真的变了（需要重新载入流程）。
        """
        m = str(mode or '').strip().lower() or None
        if m == self._room_mode:
            return False
        self._room_mode = m
        import time as _t
        self._room_mode_set_ts = _t.time()
        try:
            self._load_match_flow()
        except Exception:
            pass
        return True

    def _match_flow_path(self):
        """【r58.52】按当前档位返回**要读**的匹配流程文件。"""
        try:
            return match_flow_file_for(getattr(self, '_room_mode', None))
        except Exception:
            return MATCH_FLOW_FILE

    def _match_flow_write_path(self):
        """【r58.60】按当前档位返回**要写**的匹配流程文件（不回退）。

        读用 `_match_flow_path`（带存在性回退，老录制仍可用）；
        写必须不回退，否则第一次保存永远建不出 `match_flow_<mode>.json`。
        """
        try:
            return match_flow_write_path(getattr(self, '_room_mode', None))
        except Exception:
            return MATCH_FLOW_FILE

    def _save_match_flow(self):
        """把录制的流程落盘（【r56】重启后仍可用；【r56.4】两套并存）

        文件格式：{"settle": {...}, "lobby": {...}}
        旧版单流程文件（顶层 clicks）在载入时自动归为 settle。
        """
        flows = {k: v for k, v in (getattr(self, '_match_flows', None) or {}).items()
                 if isinstance(v, dict) and v.get('clicks')}
        if not flows:
            return
        payload = dict(flows)
        # 【r56.5】把"学到"的公告关闭点一起存（用户/调试也能手改）
        _ncp = getattr(self, '_notice_close_point', None)
        if _ncp:
            payload['_notice_close'] = [round(float(_ncp[0]), 4),
                                        round(float(_ncp[1]), 4)]
        # 【r58.52】按当前房间档位存到 `match_flow_<mode>.json`
        # （铜/银/金 的大厅坐标与结算屏数量不同，混用同一份必然点偏）
        # 【r58.60】保存走 write_path（不回退），否则专用文件永远建不出来
        _mf_path = self._match_flow_write_path()
        try:
            with open(_mf_path, 'w', encoding='utf-8') as fh:
                json.dump(payload, fh, ensure_ascii=False)
            _desc = '、'.join(
                ('结算流程' if k == 'settle' else '大厅流程') + f"({len(v.get('clicks') or [])}点)"
                for k, v in flows.items())
            self._log(f"匹配流程已保存到 {os.path.basename(_mf_path)}"
                      f"：{_desc}（重启程序后仍可用；档位={self._room_mode or '默认'}）",
                      "INFO")
        except Exception as e:
            self._log(f"保存匹配流程失败: {e}", "WARNING")

    def _load_match_flow(self):
        """启动时载入上次录制的流程（【r56】/【r56.4】两套）"""
        # 【r58.59】★档位回退必须显式告警，不许静默★
        #
        # 用户 2026-11-05：「我选了银之间挡，为什么还是按铜之间的
        # 匹配流程了」。
        #
        # 根因：`match_flow_file_for('silver')` 在
        # `match_flow_silver.json` **不存在**时静默回退到通用
        # `match_flow.json`（那份是在铜间录的坐标）。静默回退的后果是
        # 用户以为"切了档位就换流程"，实际还在点铜间的位置 ——
        # 铜/银/金 大厅的段位按钮纵向位置不同，点偏就进错房间或原地打转。
        #
        # ⇒ 回退时打一条 WARNING，明确写出"缺哪份、正在用哪份"。
        try:
            _mf_path = self._match_flow_path()
            _want_mode = str(getattr(self, '_room_mode', '') or '').lower()
            _want_name = {'bronze': '铜间', 'silver': '银间',
                          'gold': '金间'}.get(_want_mode, '')
            if (_want_name and _mf_path == MATCH_FLOW_FILE):
                self._log(
                    '⚠️ 没录过【%s】的匹配流程（缺 match_flow_%s.json）'
                    '⇒ 正在回退使用通用 match_flow.json —— 那份很可能是在'
                    '别的档位录的坐标，**可能点偏房间**。'
                    '请在本档位手动点一次匹配并重新录制。'
                    % (_want_name, _want_mode), 'WARNING')
            with open(_mf_path, 'r', encoding='utf-8') as fh:
                d = json.load(fh)
            if _mf_path != MATCH_FLOW_FILE:
                self._log('已载入档位专用匹配流程 %s'
                          % os.path.basename(_mf_path), 'INFO')
        except FileNotFoundError:
            return
        except Exception as e:
            self._log(f"读取匹配流程文件失败（忽略）: {e}", "WARNING")
            return
        if not isinstance(d, dict):
            return
        flows = {}
        _legacy = False
        # 旧格式：{"clicks": [...], "canvas": {...}} ⇒ 视为结算流程
        if d.get('clicks'):
            flows['settle'] = d
            _legacy = True
        else:
            for k in ('settle', 'lobby'):
                v = d.get(k)
                if isinstance(v, dict) and v.get('clicks'):
                    flows[k] = v
        if not flows:
            return
        self._match_flows = flows
        # 【r56.5】上次学到的公告关闭点（没有就 None，走动态推算）
        _ncp = d.get('_notice_close')
        if (isinstance(_ncp, (list, tuple)) and len(_ncp) >= 2):
            try:
                self._notice_close_point = (float(_ncp[0]), float(_ncp[1]))
            except Exception:
                self._notice_close_point = None
        _desc = '、'.join(
            ('结算流程' if k == 'settle' else '大厅流程') + f"({len(v.get('clicks') or [])}点)"
            for k, v in flows.items())
        self._log(f"已载入录制的匹配流程：{_desc}", "INFO")
        if _legacy:
            # 【r56.4】顺手把旧格式升级成 {"settle": ...}，
            # 之后补录大厅流程就能并存，不会互相覆盖。
            self._save_match_flow()

    def match_flow_info(self, kind=None) -> dict:
        f = self._flow_of(kind) or {}
        cv = f.get('canvas') or {}
        pts = []
        for c in (f.get('clicks') or []):
            cw = float(c.get('cw') or 0)
            ch = float(c.get('ch') or 0)
            pts.append([round(float(c.get('rx', 0)) * cw),
                        round(float(c.get('ry', 0)) * ch)])
        return {'clicks': len(f.get('clicks') or []),
                'points': pts,
                'canvas_w': float(cv.get('w') or 0),
                'canvas_h': float(cv.get('h') or 0),
                'ts': f.get('ts', 0.0),
                'kinds': self.flow_kinds()}

    def request_canvas_click(self, rx: float, ry: float, tag: str = 'reconnect') -> bool:
        """【r58.33】按画布相对坐标（0..1）单击一次（断线看门狗用）。

        tkinter 主线程不能直接调 Playwright，走 _outbox 由 Playwright 线程
        执行；结果写 self.canvas_click_last 供主线程回读。排队成功即返回
        True（点击成败看 canvas_click_last）。
        """
        if not self._browser_launched or self._page is None or not self._running:
            return False
        try:
            self._outbox.put_nowait(('canvas_click', (float(rx), float(ry), tag)))
            return True
        except Exception as e:
            self._log(f"排队画布点击失败: {e}", "WARNING")
            return False

    def request_replay_match_flow(self, kind=None) -> int:
        """回放录制的匹配流程（【r56】）；返回点击次数，0 = 没流程/排队失败

        为什么需要这个：实战流程是"排名界面确认 → 段位结算确认 → 关公告 →
        段位场 → 铜之间 → 四人东 → 匹配"，前面几步全是纯客户端 UI，
        服务器 RPC 无法替代。雀魂大厅是画布渲染，没有 DOM 可点 ⇒ 只能录一次
        再按相对坐标回放。

        【r56.4】kind 指定用哪一套（settle/lobby）；None ⇒ 最新录的那套。
        """
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        f = self._flow_of(kind) or {}
        clicks = list(f.get('clicks') or [])
        if not clicks:
            return 0
        try:
            self._outbox.put_nowait(
                ('clicks', (clicks, f.get('canvas'), kind)))
        except Exception as e:
            self._log(f"排队回放匹配流程失败: {e}", "WARNING")
            return 0
        _kn = ''
        flows = getattr(self, '_match_flows', None) or {}
        for k, v in flows.items():
            if v is f:
                _kn = '结算流程' if k == 'settle' else '大厅流程'
                break
        self._log(f"已排队回放{_kn}（{len(clicks)} 次点击）", "INFO")
        return len(clicks)

    def _remember_lobby_frame(self, method: str, data: bytes):
        """记住一帧用户手动发出的大厅请求（【r55】自动匹配用）


        为什么不自己拼 matchGame：房间（铜之间/银之间）、match_mode、
        client_version_string 这些字段的枚举/取值我们没有权威来源，
        猜错就是"进了别的场"或者被服务器拒。**重放用户自己点出来的
        那一帧**是唯一不会猜错的做法（与 r54.13e 的教训一致：wire 口径
        必须有实证）。
        """
        if not method or not isinstance(data, (bytes, bytearray)) or len(data) < 4:
            return
        key = method
        low_m = method.lower()
        # 【r55 自审】心跳类请求每十几秒一条，记下来毫无意义，而且会把真正的
        # 匹配帧从"只留 40 条"的淘汰队列里挤掉（学到的帧不能因为挂机久了就没了）。
        if 'heatbeat' in low_m or 'heartbeat' in low_m or 'loginbeat' in low_m:
            return
        rec = {'hex': bytes(data).hex(), 'ts': time.time()}

        # 顺手把 ReqJoinMatchQueue 的两个字段解出来（只读、不改帧）：
        #   1=match_mode(uint32)  2=client_version_string(string)
        # 解析只为日志/界面能显示"学到的是哪个场"，重放仍是原样整帧。
        if 'matchgame' in low_m and 'cancel' not in low_m:
            try:
                parsed = parse_majsoul_websocket_message(bytes(data))
                payload = (parsed or {}).get('data') or b''
                pf = _parse_protobuf_fields(bytes(payload)) if payload else {}
                rec['match_mode'] = _decode_uint32(pf.get(1, 0))
                rec['client_version'] = _decode_string(pf.get(2, b''))
            except Exception:
                pass
            self._lobby_match_info = {
                'method': method,
                'match_mode': rec.get('match_mode', 0),
                'client_version': rec.get('client_version', ''),
                'ts': rec['ts'],
            }
        # 【r67.69】当前客户端走 startUnifiedMatch（优先，此点前只认过
        # matchGame ⇒ 帧库一直是空的，自动匹配被迫走 12 连点流程）：
        # ReqStartUnifiedMatch：1=match_sid(string) 2=client_version_string。
        # 它不带房间号：把整帧留在 _pending_unified_frame，等后续
        # NotifyMatchGameStart 报回 match_mode_id 再按号归档——归档键
        # 只用服务器回执，不靠抓本地字符串猜。
        elif 'startunifiedmatch' in low_m and 'cancel' not in low_m:
            try:
                parsed = parse_majsoul_websocket_message(bytes(data))
                payload = (parsed or {}).get('data') or b''
                pf = _parse_protobuf_fields(bytes(payload)) if payload else {}
                rec['match_sid'] = _decode_string(pf.get(1, b''))
                rec['client_version'] = _decode_string(pf.get(2, b''))
            except Exception:
                pass
            rec['_unified'] = True
            try:
                if not hasattr(self, '_pending_unified_frame'):
                    self._pending_unified_frame = None
                rec_p = dict(rec)
                rec_p['_method'] = method
                self._pending_unified_frame = rec_p
            except Exception:
                pass
            self._lobby_match_info = {
                'method': method,
                'match_mode': int((getattr(
                    self, '_lobby_match_info', {}) or {}).get(
                    'match_mode', 0) or 0),
                'client_version': rec.get('client_version', ''),
                'match_sid': rec.get('match_sid', ''),
                'unified': True,
                'ts': rec['ts'],
            }
        self._lobby_sent[key] = rec
        if key in self._lobby_sent_order:
            self._lobby_sent_order.remove(key)
        self._lobby_sent_order.append(key)
        # 淘汰最旧的一条，但**永远不淘汰匹配帧**（那是自动匹配唯一的凭据）
        while len(self._lobby_sent_order) > 40:
            idx = 0
            while idx < len(self._lobby_sent_order) \
                    and ('matchgame' in self._lobby_sent_order[idx].lower()
                         or 'startunifiedmatch'
                         in self._lobby_sent_order[idx].lower()):
                idx += 1
            if idx >= len(self._lobby_sent_order):
                break
            self._lobby_sent.pop(self._lobby_sent_order.pop(idx), None)
        low = low_m
        if 'matchgame' in low_m and 'cancel' not in low_m \
                and rec.get('match_mode'):
            # 【r58.36】按房间归档（同房间新帧覆盖旧帧）；
            # 归档连原始方法名一起存（r55 A11 口径：重放标签=原方法名）
            try:
                if not hasattr(self, '_match_frames_by_mode'):
                    self._match_frames_by_mode = {}
                rec2 = dict(rec)
                rec2['_method'] = method
                self._match_frames_by_mode[int(rec['match_mode'])] = rec2
                self._save_match_frames()
            except Exception:
                pass
        if 'matchgame' in low or 'readyplay' in low \
                or 'startunifiedmatch' in low:
            _mm = rec.get('match_mode')
            _extra = f"，match_mode={_mm}" if _mm is not None else ""
            _sid = rec.get('match_sid') or ''
            if _sid:
                _extra += (f"，match_sid={_sid[:24]}")
            self._log(
                f"📥 已记住大厅请求 {method}（{len(data)} 字节{_extra}）"
                f"—— 之后可在无对局时自动重放", "INFO")

    # 【r67.69】startUnifiedMatch 是当前客户端真实走的匹配 RPC
    # （2026-12-14 会话实测：lq.Lobby.startUnifiedMatch → match_start），
    # 本地库里到 match_frames.json 的持久化/归档都靠这三个小方法。
    _MATCH_METHOD_MARKERS = ('matchgame', 'startunifiedmatch')

    @classmethod
    def _is_match_method(cls, method: str) -> bool:
        low = str(method or '').lower()
        if 'cancel' in low:
            return False
        return any(m in low for m in cls._MATCH_METHOD_MARKERS)

    def _archive_matched_frame(self, match_mode_id):
        """把挂着的 unified 帧按服务器回执的 match_mode_id 归档落盘"""
        try:
            mode = int(match_mode_id)
        except Exception:
            return
        rec = getattr(self, '_pending_unified_frame', None)
        if not rec or not rec.get('hex') or not mode:
            return
        # 只有"最近发出去的"才归属这一场：挂机几小时的旧帧不能
        # 借这一场匹配成功来认领房间（要等下一场匹配成功再归档）。
        try:
            if rec.get('ts') is not None \
                    and time.time() - float(rec['ts']) > 600:
                return
        except Exception:
            pass
        try:
            if not hasattr(self, '_match_frames_by_mode'):
                self._match_frames_by_mode = {}
            rec2 = dict(rec)
            rec2['match_mode'] = mode
            self._match_frames_by_mode[mode] = rec2
            self._lobby_match_info = {
                'method': rec2.get('_method') or '.lq.Lobby.startUnifiedMatch',
                'match_mode': mode,
                'client_version': rec2.get('client_version', ''),
                'match_sid': rec2.get('match_sid', ''),
                'unified': True,
                'ts': float(rec2.get('ts') or time.time()),
            }
            self._save_match_frames()
            self._log(f"📥 已按 mode {mode} 归档匹配帧并持久化"
                      f"（match_sid={rec2.get('match_sid', '')[:24]}）", "INFO")
        except Exception as e:
            self._log(f"匹配帧归档失败: {e}", "WARNING")

    def _save_match_frames(self):
        """写 match_frames.json（原子替换；写失败只警告不打断）"""
        try:
            frames = getattr(self, '_match_frames_by_mode', {}) or {}
            payload = {'frames': {
                str(k): dict(v) for k, v in frames.items()
                if isinstance(v, dict) and v.get('hex')}}
            tmp = MATCH_FRAMES_FILE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False, indent=1)
            os.replace(tmp, MATCH_FRAMES_FILE)
        except Exception as e:
            self._log(f"匹配帧库落盘失败: {e}", "WARNING")

    def _load_match_frames(self):
        """载入 match_frames.json（不存在/损坏就当没有，不报错）"""
        try:
            with open(MATCH_FRAMES_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except Exception:
            return
        frames = (data or {}).get('frames') if isinstance(data, dict) else None
        if not isinstance(frames, dict):
            return
        loaded = 0
        for k, v in frames.items():
            try:
                mode = int(k)
            except Exception:
                continue
            if not isinstance(v, dict) or not v.get('hex'):
                continue
            rec = dict(v)
            rec['match_mode'] = mode
            self._match_frames_by_mode[mode] = rec
            loaded += 1
            if loaded == 1:
                self._lobby_match_info = {
                    'method': rec.get('_method') or '',
                    'match_mode': mode,
                    'client_version': rec.get('client_version', ''),
                    'match_sid': rec.get('match_sid', ''),
                    'unified': bool(rec.get('_unified')),
                    'ts': float(rec.get('ts') or 0.0),
                }
        if loaded:
            self._log(f"已载入匹配帧库（{loaded} 帧："
                      f"{sorted(i for i in self._match_frames_by_mode)}"
                      f"，无需手动点击即可重连匹配）", "INFO")

    def has_match_frame_for_mode(self, match_mode) -> bool:
        """目标房间是否已经学到可重放的匹配帧（持久库也算）"""
        try:
            mode = int(match_mode)
        except Exception:
            return False
        rec = getattr(self, '_match_frames_by_mode', {}).get(mode)
        if rec and rec.get('hex'):
            return True
        try:
            for v in (getattr(self, '_match_frames_by_mode', {}) or {}).values():
                if not isinstance(v, dict) or not v.get('hex'):
                    continue
                if str(v.get('_method') or '').lstrip('.') != 'lq.Lobby.startUnifiedMatch':
                    continue
                if str(v.get('match_sid') or '').startswith('1:'):
                    return True
        except Exception:
            pass
        return False

    def has_lobby_match_frame(self) -> bool:
        """是否已经学到"匹配"请求（用户手动点过一次匹配）"""
        if any(self._is_match_method(m) for m in getattr(
                self, '_lobby_sent', {}) or {}):
            return True
        modes = getattr(self, '_match_frames_by_mode', {}) or {}
        return any(isinstance(v, dict) and v.get('hex') for v in modes.values())

    def lobby_match_info(self) -> dict:
        """学到的匹配请求参数（__init__/无记录时返回 {}）"""
        info = getattr(self, '_lobby_match_info', None)
        return dict(info) if isinstance(info, dict) else {}

    def is_matching(self) -> bool:
        """是否已排队等待匹配（受理后 120 秒内有效，防止陈旧标志挡住重试）"""
        if not getattr(self, 'match_pending', False):
            return False
        if time.time() - getattr(self, 'match_pending_ts', 0.0) > 120:
            self.match_pending = False
            return False
        return True

    def request_game_record_fetch(self, game_uuid=None, delay=15.0) -> int:
        uuid = str(game_uuid or getattr(self, 'current_game_uuid', '') or '')
        if not uuid:
            self._log("对局结束：缺少 game_uuid，跳过牌谱抓取", "WARNING")
            return 0
        if delay and delay > 0:
            try:
                with self._lock:
                    if not hasattr(self, '_record_fetch_timers'):
                        self._record_fetch_timers = {}
                    old = self._record_fetch_timers.pop(uuid, None)
                if old is not None:
                    try:
                        old.cancel()
                    except Exception:
                        pass
                t = threading.Timer(float(delay), self._fire_game_record_fetch, args=(uuid, 0))
                t.daemon = True
                with self._lock:
                    self._record_fetch_timers[uuid] = t
                t.start()
                self._log(f"对局结束：{float(delay):.0f}s 后抓取牌谱 uuid={uuid}", "INFO")
                return -1
            except Exception as e:
                self._log(f"排队抓取牌谱失败: {e}", "WARNING")
                return 0
        return self._fire_game_record_fetch(uuid, 0)

    def _fire_game_record_fetch(self, uuid, attempt=0) -> int:
        if not getattr(self, '_running', False) or getattr(self, '_page', None) is None:
            return 0
        urls = sorted(getattr(self, '_lobby_ws_urls', set()) or set())
        if not urls:
            if attempt < 4:
                try:
                    t = threading.Timer(2.0, self._fire_game_record_fetch, args=(uuid, attempt + 1))
                    t.daemon = True
                    t.start()
                    return -1
                except Exception:
                    pass
            self._log("对局结束：未找到大厅连接，跳过牌谱抓取", "WARNING")
            return 0
        try:
            _cv = str(getattr(self, '_client_version', '') or 'WebGL_2022-0.16.303')
            payload = (_pb_bytes_field(1, uuid.encode('utf-8'))
                       + _pb_bytes_field(2, _cv.encode('utf-8')))
            method = '.lq.Lobby.fetchGameRecord'
            wrapper = (_pb_bytes_field(1, method.encode('utf-8'))
                       + _pb_bytes_field(2, payload))
            raw = bytearray(bytes([MSG_KIND_REQUEST]) + b'\x00\x00' + wrapper)
            with self._lock:
                seq = self._new_sync_seq()
                self._pending_requests[seq] = 'lq.Lobby.fetchGameRecord'
                if not hasattr(self, '_record_fetch_seqs'):
                    self._record_fetch_seqs = {}
                self._record_fetch_seqs[seq] = uuid
            raw[1:3] = struct.pack('<H', seq & 0xFFFF)
            self._outbox.put_nowait(('frame', (bytes(raw), seq, urls,
                                               'lq.Lobby.fetchGameRecord')))
            self._log(f"对局结束：排队抓取牌谱 uuid={uuid}", "INFO")
            return seq
        except Exception as e:
            self._log(f"排队抓取牌谱失败: {e}", "WARNING")
            return 0

    def _on_game_record_fetched(self, parsed):
        idx = parsed.get('msg_index')
        with self._lock:
            uuid = self._record_fetch_seqs.pop(idx, '')
        data = bytes(parsed.get('data') or b'')
        f = _parse_protobuf_fields(data) if data else {}
        err = f.get(1)
        if isinstance(err, bytes) and err:
            ef = _parse_protobuf_fields(err)
            self._log(f"牌谱抓取失败 uuid={uuid}: {_decode_string(ef.get(6, b'')) or ef}", "WARNING")
            _ec = ef.get(1)
            if isinstance(_ec, list) and _ec:
                _ec = _ec[0]
            if _ec == 1004 and uuid:
                with self._lock:
                    if not hasattr(self, '_record_fetch_retries'):
                        self._record_fetch_retries = {}
                    _n = int(self._record_fetch_retries.get(uuid, 0))
                    if _n < 3:
                        self._record_fetch_retries[uuid] = _n + 1
                    else:
                        _n = -1
                if _n >= 0:
                    try:
                        _gap = (15.0, 30.0, 60.0)[min(_n, 2)]
                        t = threading.Timer(_gap, self._fire_game_record_fetch, args=(uuid, 0))
                        t.daemon = True
                        t.start()
                        self._log(f"牌谱未就绪(1004)，{_gap:.0f}s 后重试 uuid={uuid}（第 {_n + 1} 次）", "INFO")
                    except Exception as e:
                        self._log(f"牌谱重试排程失败: {e}", "WARNING")
            return
        blob = f.get(4) or b''
        if not blob or not uuid:
            self._log(f"牌谱抓取无数据 uuid={uuid}", "WARNING")
            return
        try:
            out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   'logs', 'paipu')
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, uuid + '.bin'), 'wb') as fh:
                fh.write(blob)
            self._log(f"牌谱已落盘 {uuid}.bin（{len(blob)} 字节）", "INFO")
        except Exception as e:
            self._log(f"牌谱落盘失败: {e}", "WARNING")

    def _derive_unified_frame(self, target_mode):
        try:
            frames = getattr(self, '_match_frames_by_mode', None) or {}
            sid_s = '1:%d' % int(target_mode)
            for k, v in frames.items():
                if not isinstance(v, dict) or not v.get('hex'):
                    continue
                _um = str(v.get('_method') or '').lstrip('.')
                if _um != 'lq.Lobby.startUnifiedMatch':
                    continue
                src = str(v.get('match_sid') or '')
                if not src.startswith('1:'):
                    continue
                try:
                    rawb = bytearray.fromhex(v['hex'])
                except Exception:
                    continue
                rec = dict(v)
                _rebuilt = False
                try:
                    if len(rawb) >= 3 and rawb[0] == MSG_KIND_REQUEST:
                        wf = _parse_protobuf_fields(bytes(rawb[3:]))
                        wb1 = wf.get(1)
                        wb2 = wf.get(2)
                        if isinstance(wb1, bytes) and isinstance(wb2, bytes):
                            pf = _parse_protobuf_fields(wb2)
                            cvb = pf.get(2)
                            if isinstance(cvb, bytes):
                                new_payload = (_pb_bytes_field(
                                    1, sid_s.encode('ascii'))
                                    + _pb_bytes_field(2, cvb))
                                new_wrapper = (_pb_bytes_field(1, wb1)
                                               + _pb_bytes_field(2, new_payload))
                                rawb = bytearray(bytes(rawb[:3]) + new_wrapper)
                                _rebuilt = True
                except Exception:
                    _rebuilt = False
                if not _rebuilt:
                    sb = src.encode('ascii')
                    nb = sid_s.encode('ascii')
                    i = rawb.find(sb)
                    if i < 0:
                        continue
                    if len(nb) == len(sb):
                        rawb[i:i + len(nb)] = nb
                    else:
                        rawb = bytearray(bytes(rawb).replace(sb, nb))
                rec['hex'] = bytes(rawb).hex()
                rec['match_sid'] = sid_s
                rec['match_mode'] = int(target_mode)
                rec['ts'] = time.time()
                frames[target_mode] = rec
                self._match_frames_by_mode = frames
                try:
                    self._save_match_frames()
                except Exception:
                    pass
                self._log(f"自动匹配：已按模式派生目标房间帧（mode {target_mode}，"
                          f"match_sid={sid_s}）", "INFO")
                return rec
        except Exception:
            return None
        return None

    def request_replay_lobby_match(self, mode=None) -> int:
        """重放上一次手动触发的 matchGame / startUnifiedMatch（【r55】）

        Args:
            mode: 期望匹配的房间 mode_id（2=铜间、5=银间、8=金间）；
                None 时按环境变量 ZSMJ_AUTO_REMATCH_MODE（默认 5=银间）。

        Returns:
            >0: 请求序号；0 = 没学到帧 / 没有可用的大厅连接 / 排队失败
        """
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        # 【r58.36】帧重放目标房间：优先取「目标房间的已学帧」，
        # 缺帧就**不发**（宁可等手动点一次，也不串房）。
        # 目标可经 ZSMJ_AUTO_REMATCH_MODE 改；默认 5=银间（用户 12-15 拍板不打金间）。
        try:
            target_mode = int(mode) if mode is not None else int(
                os.environ.get('ZSMJ_AUTO_REMATCH_MODE', '5'))
        except Exception:
            target_mode = 5
        pick = None
        # 【r58.36】目标房间的帧从归档取（_lobby_sent 按方法名做键，
        # 手动银间一次就会覆盖铜间帧——归档才是按房间保真的库）
        rec_m = getattr(self, '_match_frames_by_mode', {}).get(target_mode)
        if not rec_m or not rec_m.get('hex'):
            rec_m = self._derive_unified_frame(target_mode)
        if rec_m and rec_m.get('hex'):
            pick = (rec_m.get('_method') or '.lq.Lobby.matchGame', rec_m)
            self._log(f"自动匹配：重放目标房间帧（mode {target_mode}）", "INFO")
        else:
            self._log(f"自动匹配跳过：还没学到目标房间（mode {target_mode}）"
                      f"的匹配帧 —— 请在客户端手动点一次该房间的「匹配」，"
                      f"程序学到后自动落盘，之后全自动直发", "WARNING")
            return 0
        if not pick or not pick[1]:
            self._log("自动匹配跳过：还没学到匹配请求"
                      "（请手动点一次匹配，程序记下后就能自动重复）", "WARNING")
            return 0
        method, rec = pick
        try:
            raw = bytearray(bytes.fromhex(rec['hex']))
        except Exception as e:
            self._log(f"自动匹配失败：记下的帧无法还原（{e}）", "WARNING")
            return 0
        with self._lock:
            seq = self._new_sync_seq()
            # 响应也登记一下，好把服务器的拒绝（如"段位不足/正在对局"）看见
            self._pending_requests[seq] = method
        if len(raw) >= 3 and raw[0] == MSG_KIND_REQUEST:
            raw[1:3] = struct.pack('<H', seq & 0xFFFF)
        urls = sorted(self._lobby_ws_urls)
        if not urls:
            # 绝不能回落到 _game_ws_urls：matchGame 发到对局连接上必被丢弃，
            # 而且会给出"已注入、没反应"的假成功。
            self._log("自动匹配跳过：还没识别到大厅连接"
                      "（先在大厅里随便点开一个界面，或等大厅公告刷新后重试）",
                      "WARNING")
            return 0
        try:
            self._outbox.put_nowait(
                ('frame', (bytes(raw), None, urls, method)))
        except Exception as e:
            self._log(f"排队匹配请求失败: {e}", "WARNING")
            return 0
        self.last_match_sent_ts = time.time()
        self.match_last_error = None
        _mm = rec.get('match_mode', target_mode)
        self._log(f"已排队匹配请求（seq={seq}，重放 {method}，match_mode={_mm}，"
                  f"目标大厅连接 {len(urls)} 条）", "INFO")
        return seq

    def get_sync_request_state(self, seq: int) -> str:
        """查询同步请求进度

        Returns:
            'pending'（已排队）/ 'sent'（已注入连接）/ 'failed'（发不出去）/
            'responded'（服务器回了快照）/ 'rejected'（服务器回了 error，拒绝请求）；
            序号不是当前请求时返回 'stale'；序号无效返回 'idle'。
        """
        if not seq or seq <= 0:
            return 'idle'
        if seq != self._sync_seq:
            return 'stale'
        return self._sync_state

    def get_sync_error(self) -> dict:
        """当 get_sync_request_state() 返回 'rejected' 时，取服务器给的错误详情

        Returns:
            {'code': int|None, 'message': str, 'json': str}；无错误时为空 dict
        """
        return dict(self._sync_error or {})

    def reload_page_for_resync(self, min_interval: float = 20.0) -> int:
        """重新载入雀魂页面（等价浏览器 F5），强制客户端自己重连并索取快照

        这是"注入 syncGame 无响应"时的兜底：页面重载后客户端必然发
        authGame + syncGame，拦截器照常捕获，效果与用户手动"重新进游戏"一致。
        带最小间隔限流，避免连续点击把页面刷爆。

        Returns:
            >0: 请求序号；0: 被限流或不可用
        """
        now = time.time()
        if now - self._last_reload_at < min_interval:
            self._log(f"距上次重载不足 {min_interval:.0f} 秒，跳过重载（避免把页面刷爆）", "INFO")
            return 0
        if not self._browser_launched or self._page is None or not self._running:
            return 0
        if self._page.is_closed():
            return 0
        self._last_reload_at = now
        self._page_load_ts = now
        self._lobby_enter_pending = True
        self._lobby_enter_ts = 0.0
        with self._lock:
            seq = self._new_sync_seq()
            self._sync_seq = seq
            self._sync_state = 'pending'
        try:
            self._outbox.put_nowait(('reload', seq))
        except Exception as e:
            self._log(f"排队页面重载失败: {e}", "WARNING")
            return 0
        self._log("已排队重新载入雀魂页面（强制重新抓取）", "INFO")
        return seq

    def reload_cooldown_remaining(self, min_interval: float = 20.0) -> float:
        """距离下次允许重载页面还有多少秒（0 表示现在就能重载）"""
        return max(0.0, min_interval - (time.time() - self._last_reload_at))

    def page_age(self):
        ts = float(getattr(self, '_page_load_ts', 0.0) or 0.0)
        return (time.time() - ts) if ts > 0 else None

    def is_browser_launched(self) -> bool:
        """浏览器是否已启动"""
        return self._browser_launched

    def _is_browser_alive(self) -> bool:
        """检测浏览器是否真正存活（不仅检查标志，还检查 Playwright 对象有效性）"""
        if not self._browser_launched:
            return False
        if not self._page:
            return False
        if not self._running:
            return False
        try:
            # is_closed() 检测页面是否已关闭
            if self._page.is_closed():
                return False
            # persistent_context 模式下检查 context 是否还活着
            if self._context:
                try:
                    # 尝试访问 context 的 pages 属性，如果已关闭会抛异常
                    _ = self._context.pages
                except Exception:
                    return False
            return True
        except Exception:
            return False


# ==========================================
# 雀魂网页版启动器（Playwright 模式）
# ==========================================

class MajsoulClientLauncher:
    """雀魂网页版启动器（Playwright 模式）

    使用 Playwright Python 库启动 Chromium 浏览器，
    打开雀魂网页版，并通过 page.on("websocket") 拦截 WebSocket 消息。

    参考 https://github.com/Apricot-S/majsoulrpa 的实现
    """

    # 全局拦截器实例
    _interceptor: Optional[MajsoulInterceptor] = None

    @staticmethod
    def find_majsoul_exe() -> Optional[str]:
        """查找雀魂桌面客户端（仅用于信息展示）"""
        username = os.environ.get('USERNAME', '')
        paths = [
            os.path.expanduser(f"~/AppData/LocalLow/CatFoodStudio/janthird"),
            f"C:\\Users\\{username}\\AppData\\LocalLow\\CatFoodStudio\\janthird",
        ]
        for path in paths:
            if os.path.exists(path):
                return path
        return None

    @staticmethod
    def _get_log_callback():
        """获取日志回调"""
        return lambda msg: logging.info(msg)

    @staticmethod
    def launch_with_debug(port: int = 9222) -> Optional[str]:
        """通过 Playwright 启动雀魂网页版

        创建一个 MajsoulInterceptor 实例并启动浏览器。
        后续调用 start_capture() 来开始 WebSocket 监听。

        Returns:
            成功返回 "playwright"，失败返回 None
        """
        # 如果已有拦截器且浏览器仍存活，直接返回
        if MajsoulClientLauncher._interceptor and MajsoulClientLauncher._interceptor.is_browser_launched():
            if MajsoulClientLauncher._interceptor._is_browser_alive():
                logging.info("浏览器仍在运行，直接使用")
                MajsoulClientLauncher.bring_browser_to_front()
                return "playwright"
            else:
                logging.info("旧浏览器已关闭，将创建新实例")
                # 清理旧拦截器
                old = MajsoulClientLauncher._interceptor
                old._cleanup_playwright()
                old._browser_launched = False
                old._running = False
                MajsoulClientLauncher._interceptor = None

        # 创建新的拦截器实例
        interceptor = MajsoulInterceptor(
            on_hand_data=lambda data: None,  # 占位，后续由主程序替换
            on_status_change=lambda s: None,
            log_callback=MajsoulClientLauncher._get_log_callback(),
        )
        MajsoulClientLauncher._interceptor = interceptor

        # 启动浏览器
        if interceptor.launch_browser():
            MajsoulClientLauncher.bring_browser_to_front()
            return "playwright"
        else:
            logging.error(
                "启动 Playwright 浏览器失败: %s"
                % (getattr(interceptor, '_launch_error', None) or '未知原因'))
            return None

    @staticmethod
    def get_interceptor() -> Optional[MajsoulInterceptor]:
        """获取当前的拦截器实例"""
        return MajsoulClientLauncher._interceptor

    @staticmethod
    def get_page():
        """获取当前的 Playwright page 对象"""
        if MajsoulClientLauncher._interceptor:
            return MajsoulClientLauncher._interceptor._page
        return None

    @staticmethod
    def bring_browser_to_front():
        """将 Playwright 浏览器窗口提到最前面（Windows API）"""
        try:
            import ctypes
            import ctypes.wintypes

            user32 = ctypes.windll.user32

            EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

            found_hwnd = [None]

            def _enum_callback(hwnd, lparam):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buffer = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buffer, length + 1)
                    title = buffer.value
                    if 'maj-soul' in title.lower() or '雀魂' in title or 'chromium' in title.lower():
                        found_hwnd[0] = hwnd
                        return False
                return True

            user32.EnumWindows(EnumWindowsProc(_enum_callback), 0)

            if found_hwnd[0]:
                SW_RESTORE = 9
                user32.ShowWindow(found_hwnd[0], SW_RESTORE)
                user32.SetForegroundWindow(found_hwnd[0])
                logging.info("已将浏览器窗口提到前面")
                return True
            else:
                logging.warning("未找到浏览器窗口")
                return False

        except Exception as e:
            logging.warning(f"无法将浏览器窗口提到前面: {e}")
            return False

    @staticmethod
    def launch_with_debug_classic(port: int = 9222) -> Optional[str]:
        """兼容旧接口"""
        return MajsoulClientLauncher.launch_with_debug(port)


# ==========================================
# 游戏状态提取器
# ==========================================

class MajsoulGameStateExtractor:
    """从雀魂 WebSocket 消息中提取完整游戏状态

    消息流程：
    1. ActionNewRound: 新局开始，包含初始手牌、场风、庄家、dora
    2. ActionDealTile: 摸牌（自己或他人）
    3. ActionDiscardTile: 出牌
    4. ActionChiPengGang: 吃碰杠
    5. ActionAnGangAddGang: 暗杠加杠
    6. ActionBaBei: 拔北（三人麻将）
    7. ActionHule: 和牌
    8. ActionLiuJu: 流局
    """

    def __init__(self):
        self.my_seat = 0  # 我的座位号 0-3
        # 座位是否已被可靠来源确认（AuthGame 的 seat_list，或首次摸牌兜底推断）。
        # 一旦确认为 True 就锁定，不再被后续 deal 消息覆盖。
        # 修复前这里没有该标志，导致别家摸牌（tile 非空）把 my_seat 改掉，
        # 进而 is_my_discard 判 False、出牌不移除 → 手牌只增不减。
        self.my_seat_confirmed = False
        self._last_deal_seat = None  # 上一次自己摸牌的座位号（用于判断自己出牌）
        # 【r56.57】刚摸到的那张牌的**wire 原始形态**（'0p'=赤5筒 / '5p'=普通）。
        # 为什么必须记：手牌里可能同时有 '0p' 与 '5p'（赤宝+普通），归一化后
        # 都是 5筒 —— 光看 current_hand 永远分不清"摸切要打哪一张"。用户实测
        # （2026-10-20 18:43:48）：摸到赤5筒、推荐"5筒"、注入 tile=5p 却
        # **不落地**（服务器按 (tile, 摸切) 联合校验，手里那张物理上是 0p）。
        self._last_drawn_code = ''
        # 【2026-10-15 补】sync 回放期间置 True。
        # 回放序列开头的 ActionNewRound 只是"本局的开局记录"，不是"换了对局"，
        # 不能触发下面的座位锁定释放（否则回放中途座位会短暂失锁）。
        self._in_restore = False
        self.current_hand: List[str] = []  # 我的手牌
        self.my_melds: List[dict] = []  # 我的副露
        self.discards: Dict[int, List[str]] = {0: [], 1: [], 2: [], 3: []}  # 各家舍牌
        self.all_melds: Dict[int, List[dict]] = {0: [], 1: [], 2: [], 3: []}  # 各家副露
        self.dora_indicators: List[str] = []  # dora 指示牌
        self.riichi_declared: Dict[int, bool] = {0: False, 1: False, 2: False, 3: False}
        self.player_names: Dict[int, str] = {0: '', 1: '', 2: '', 3: ''}
        # 场况信息
        self.dealer_seat = 0  # 庄家座位号
        self.round_wind = '东'  # 场风
        self.honba = 0  # 本场数
        self.riichi_sticks = 0  # 供托立直棒数
        self.scores: List[int] = [25000, 25000, 25000, 25000]  # 各家分数
        self.left_tile_count = 0  # 剩余牌数
        self.game_initialized = False
        # 场地类型
        self.player_count = 4  # 玩家数量（3或4）
        self.is_sanma = False  # 是否3人麻将
        # 3人麻将特有：拔北记录
        self.north_tiles_drawn: Dict[int, int] = {0: 0, 1: 0, 2: 0, 3: 0}  # 各家拔北数量
        # 【2026-10-16 第十六轮】此前"能抓到但没让算法知道"的对局字段
        #   zhenting_by_seat: 各家是否振听（振听 = 不能荣和，只能自摸）
        #   my_operations:    服务器当前允许我做的操作（OptionalOperationList 归一化）
        #   my_tingpais:      服务器算好的我的听牌信息（tile/count/fu/haveyi）
        #   server_scores:    从出牌/副露消息里实时刷新的点数（此前只在开局拿得到）
        self.zhenting_by_seat: Dict[int, bool] = {}
        self.my_operations: Optional[dict] = None
        # 【r56.45】my_operations 的"归属戳"：这份权限是服务器为**哪张舍牌**
        # 下发的（OptionalOperationList 只出现在 ActionDiscardTile/DealTile 等
        # 消息里，且只对收件人有效）。必须跟权限快照一起跨消息携带 —— 主程序
        # _absorb_wire_intel 的兜底分支会从 state_update 里取 my_operations，
        # 若用"当前消息的 tile"重新打戳，陈旧权限就被冒充成本张牌的权限
        # （2026-10-20 会话 11 次假"读牌差异"实锤）。
        self.my_operations_tile = ''
        self.my_tingpais: List[dict] = []
        self.server_scores: Optional[List[int]] = None
        # 【结果级指标 2026-10-26】局边界点数历史。
        # 为什么只在局边界记：discard/meld 消息也带 scores，但一场 6.8 万条
        # 全记会爆内存；而"和了率/放铳率/终局顺位"只需要每个局边界一条。
        # 每条 = {'tag': 'new_round'|'hule'|'liuju'|'game_end', 'ts': float,
        #         'scores': [int,...], 'delta': [int,...]?, 'kyoku'/'honba'?}
        # 落盘路径：_dump_replay → replay_*.json 的 score_history 字段。
        self.score_history: List[dict] = []
        # 玩家 account_id（用于识别座位）
        self.my_account_id: Optional[int] = None
        self._pending_account_id: Optional[int] = None  # 从 authGame 请求中获取
        self.current_game_uuid: Optional[str] = None  # 【r68】对局 uuid（authGame 请求 / 匹配成功通知）
        self.last_bot_audit: Optional[dict] = None    # 【r68】最近一场 authGame 的人机审计结果（浮窗显示用）
        # 可选日志回调（由主程序接入，让状态机的告警能在界面上看到）
        self.log_callback: Optional[Callable[[str], None]] = None

    def _log(self, msg: str, level: str = "INFO"):
        """记录日志（若主程序接入了 log_callback，同时推送到界面日志区）"""
        full_msg = f"[雀魂状态][{level}] {msg}"
        if self.log_callback:
            try:
                self.log_callback(full_msg)
            except Exception:
                pass
        getattr(logging, level.lower(), logging.info)(full_msg)

    def _restore_from_snapshot(self, snap: dict) -> dict:
        """用断线重连快照（GameSnapshot）重建全部状态

        覆盖"重新进游戏 / 掉线重连 / 刷新页面后回到进行中对局"的场景：
        此时服务器不重发 ActionNewRound，只在 ResSyncGame 里给一份完整快照。

        Args:
            snap: _parse_game_snapshot() 的解析结果

        Returns:
            状态摘要（与 _get_state_summary() 同构）
        """
        seat_map = {0: '东', 1: '南', 2: '西', 3: '北'}
        self.round_wind = seat_map.get(snap.get('chang', 0), '东')
        self.dealer_seat = snap.get('ju', 0) % 4
        self.honba = snap.get('ben', 0)
        self.riichi_sticks = snap.get('liqibang', 0)
        self.left_tile_count = snap.get('left_tile_count', 0)

        # 座位：快照里的 index_player 是最权威的来源，直接锁定
        idx = snap.get('index_player')
        if isinstance(idx, int) and 0 <= idx < 4:
            if self.my_seat != idx:
                self._log(f"座位确认: my_seat {self.my_seat} -> {idx}（来自断线重连快照）")
            else:
                self._log(f"座位确认: my_seat = {idx}（来自断线重连快照）")
            self._log(f"[雀魂状态][INFO] 新局状态: my_seat={idx} 已锁定（断线重连）")
            self.my_seat = idx
            self.my_seat_confirmed = True

        self.current_hand = list(snap.get('hands', []))
        self.dora_indicators = list(snap.get('doras', []))

        players = snap.get('players', [])
        seat_count = len(players) if len(players) in (3, 4) else 4
        self.player_count = seat_count
        self.is_sanma = (seat_count == 3)

        # 与 new_round 分支保持一致：按实际座位数重建各家容器
        self.discards = {i: [] for i in range(seat_count)}
        self.all_melds = {i: [] for i in range(seat_count)}
        self.riichi_declared = {i: False for i in range(seat_count)}
        for i in range(min(seat_count, len(players))):
            p = players[i]
            self.discards[i] = list(p.get('qipais', []))
            self.all_melds[i] = list(p.get('mings', []))
            self.riichi_declared[i] = bool(p.get('liqiposition', 0))

        self.scores = [p.get('score', 0) for p in players] or [25000] * seat_count
        self.my_melds = list(self.all_melds.get(self.my_seat, []))
        self.north_tiles_drawn = {i: 0 for i in range(seat_count)}
        self._last_deal_seat = None
        self._last_drawn_code = ''   # 【r56.57】快照重建后摸切真相未知
        self.game_initialized = True

        # 诊断：快照 hands 张数 vs 该家 PlayerSnapshot.tilenum（"我现在手里几张"）。
        # 对不上说明快照的牌面切片和当前位置不同步 —— 后面会用 actions 回放纠正。
        my_ps = players[self.my_seat] if 0 <= self.my_seat < len(players) else None
        tilenum = (my_ps or {}).get('tilenum', 0)
        if tilenum and len(self.current_hand) != tilenum:
            self._log(f"快照 hands({len(self.current_hand)}张) 与 tilenum({tilenum}) 不一致，"
                      f"以 actions 回放结果为准", "WARNING")

        self._log(f"断线重连快照已重建: 座位{self.my_seat} 手牌{len(self.current_hand)}张 "
                  f"场风{self.round_wind} 本场{self.honba} 剩余{self.left_tile_count}")
        return self._get_state_summary()

    def _replay_restore_actions(self, actions: List[bytes], snap: dict) -> int:
        """把 GameRestore.actions（本局从开局到当前的全部动作）回放到状态机

        为什么必须回放：syncGame 的 snapshot 只给出"某一时刻"的切片，而 actions 才是
        本局至今的完整动作序列（majsoulrpa 重建 round state 用的正是 actions）。
        先套快照拿到座位 / 场风 / 分数等基线，再按序回放，当前手牌 / 舍牌 / 副露就能
        精确落到"现在"。

        做法上分两层保险：
          1) 只认"从本局开局开始"的完整序列（首条必须是 ActionMJStart/ActionNewRound），
             半截序列宁可不用，免得把好状态回放坏；
          2) action_data 按明文解（GameRestore 里的数据没做 XOR）；若明文解不出开局手牌，
             自动改用"解密"再试一次（防止不同服务器版本行为不同）。

        回放完成后，场况类字段（场风 / 庄家 / 本场 / 供托 / 剩余牌 / 分数 / 宝牌）
        强制以快照为准 —— 这些字段快照里一定是"现在"的值，而回放出来的是开局值。

        Returns:
            实际回放成功的动作条数（0 表示未回放，保持快照状态）
        """
        if not actions:
            return 0

        # 解出 (name, data) 序列
        decoded: List[tuple] = []
        for raw in actions:
            if not isinstance(raw, (bytes, bytearray)):
                continue
            f = _parse_protobuf_fields(bytes(raw))
            name = _decode_string(f[2]) if 2 in f else ''
            data = f[3] if isinstance(f.get(3), (bytes, bytearray)) else b''
            decoded.append((name, bytes(data)))
        if not decoded:
            return 0

        first_name = decoded[0][0] or ''
        if not ('ActionMJStart' in first_name or 'ActionNewRound' in first_name):
            self._log(f"restore actions 未从本局开局开始（首条={first_name or '?'}），"
                      f"跳过回放，仅用快照", "WARNING")
            return 0

        def _decode_one(name: str, data: bytes, obfuscated: bool):
            """把一条 restore action 反包成 ActionPrototype，复用实时解析逻辑"""
            proto = (_pb_uint_field(1, 0)
                     + _pb_bytes_field(2, name.encode('utf-8'))
                     + _pb_bytes_field(3, data))
            return extract_game_data(
                {'msg_type': MSG_KIND_NOTICE, 'method': 'lq.ActionPrototype',
                 'data': proto, 'msg_index': None, '__replay__': True},
                action_data_obfuscated=obfuscated)

        # 探测：明文解能否解出开局手牌；不行就换"解密"模式重试
        obfuscated = False
        for name, data in decoded[:6]:
            if 'ActionNewRound' in name:
                try:
                    probe = _decode_one(name, data, False)
                except Exception as e:
                    # 解码探测失败不再换模式就直接当明文用（_decode_uint32
                    # 已做 list/异常兜底）—— 探测炸掉不应影响后续回放
                    self._log(f"restore 明文探测异常（按明文继续）: {e}", "WARNING")
                    probe = {}
                if not probe or not probe.get('tiles'):
                    obfuscated = True
                    self._log("restore action_data 明文解析未得到开局手牌，改用解密模式重试", "WARNING")
                break

        applied = 0
        self._last_restore_events = []
        for name, data in decoded:
            if not name:
                continue
            # 【2026-10-16】_decode_one 也必须逐条兜底：任何一条 action 的
            # 解码异常以前会直接冒泡到外层 ⇒ 整个回放放弃 ⇒ "本次同步放弃"
            # ⇒ 状态永远修不回来（碰中漏收后点刷新就是这个死法）。
            try:
                game_data = _decode_one(name, data, obfuscated)
            except Exception as e:
                self._log(f"回放 {name} 解码失败（跳过该条）: {e}", "WARNING")
                continue
            if not game_data:
                continue
            try:
                self.process_message(game_data)
                applied += 1
                if isinstance(game_data, dict) and game_data.get('type') in (
                        'new_round', 'deal', 'discard', 'meld', 'gang',
                        'babei'):
                    self._last_restore_events.append(dict(game_data))
            except Exception as e:
                self._log(f"回放 {name} 失败: {e}", "WARNING")
        if applied <= 0:
            return 0

        # ---- 场况类字段"以快照为准"（没有快照时保留回放结果） ----
        # 这些字段快照里一定是"现在"的值，而回放出来的是开局值，所以有快照就覆盖。
        # 但 2026-10-15 实测发现：本版本服务器对 syncGame 只回 actions、不回 snapshot
        # （round_id="-1"/step=1000000 → GameRestore{2:actions[36], 3:passed_waiting_time,
        # 4:game_state}，没有 field 1）。此时必须保留回放得到的值，
        # 否则会被空字典的默认值清成 0 张/东场，等于白回放。
        snap = snap or {}
        seat_map = {0: '东', 1: '南', 2: '西', 3: '北'}
        if 'chang' in snap:
            self.round_wind = seat_map.get(snap.get('chang', 0), '东')
        if 'ju' in snap:
            self.dealer_seat = snap.get('ju', 0) % 4
        if 'ben' in snap:
            self.honba = snap.get('ben', 0)
        if 'liqibang' in snap:
            self.riichi_sticks = snap.get('liqibang', 0)
        if 'left_tile_count' in snap:
            self.left_tile_count = snap.get('left_tile_count', 0)
        if snap.get('doras'):
            self.dora_indicators = list(snap.get('doras'))
        players = snap.get('players', [])
        if players:
            self.scores = [p.get('score', 0) for p in players]
        idx = snap.get('index_player')
        if isinstance(idx, int) and 0 <= idx < 4:
            self.my_seat = idx
            self.my_seat_confirmed = True
            self._log(f"[雀魂状态][INFO] 新局状态: my_seat={idx} 已锁定（回放快照）")
        self.my_melds = list(self.all_melds.get(self.my_seat, []))

        self._log(f"已回放本局 {applied} 个动作，状态推进到当前"
                  f"（手牌{len(self.current_hand)}张，座位{self.my_seat}，"
                  f"{'以快照校正场况' if snap else '场况取自回放'}）")
        return applied

    def _is_my_seat(self, seat) -> bool:
        """判断某个动作消息里的 seat 是不是"我"。

        【2026-10-15 补】原实现直接用 `seat == self.my_seat`，这在座位**未确认**时
        是危险的：`self.my_seat` 可能是默认值 0，也可能是换对局前残留的旧座位 ——
        两种情况都会把别家的出牌/副露误判成我的，从而错删自己的手牌
        （典型症状：手牌只增不减 / 出的牌不是手里那张）。

        判据分两档：
          · 座位已确认 → 唯一判据 `seat == my_seat`；
          · 座位未确认 → **不采信 my_seat**，只认"本局见过该座位的带牌摸牌"
            （`_last_deal_seat`）。摸牌消息里只有自己的那张带牌面，所以
            "带牌摸牌的座位"就是我；而任何一次出牌之前必定先有一次自己的摸牌，
            因此这个判据不会漏掉我自己的动作。
        """
        if seat is None or seat < 0:
            return False
        if self.my_seat_confirmed:
            return seat == self.my_seat
        return getattr(self, '_last_deal_seat', None) == seat

    def _absorb_wire_extras(self, game_data: dict) -> None:
        """把"能抓到但以前丢掉"的对局字段并进状态（第十六轮）

        统一入口 —— 无论哪条动作消息，只要带了 zhenting / tingpais / operation /
        scores，就在这里落账，避免在每个分支里重复写（漏一个分支就漏一类消息）。

        · zhenting：**按 seat** 记（谁振听），振听 = 不能荣和、只能自摸。
        · tingpais：只有"我方动作"的听牌信息才收进 my_tingpais（服务器只会
          给你自己的听牌，别家那张不看）。
        · operation：OptionalOperationList 描述的是"收件人此刻能做什么"，
          收件人永远是自己，所以直接存。
        · scores/liqibang：出牌/副露消息里带的实时点数，覆盖旧的场况快照。
        """
        seat = game_data.get('seat')
        if 'zhenting' in game_data and isinstance(seat, int) and seat >= 0:
            self.zhenting_by_seat[seat] = bool(game_data['zhenting'])

        # ActionNewRound 的 tingpais1（TingPaiInfo 列表）同样是"我的听牌信息"
        # （开局 13 张就能听牌的情形，如天听/地和前置）。
        if isinstance(game_data.get('tingpais1'), list) and game_data['tingpais1']:
            self.my_tingpais = list(game_data['tingpais1'])

        op = game_data.get('operation')
        if isinstance(op, dict) and op.get('operations') is not None:
            self.my_operations = op
            # 【r56.45】戳跟权限一起走：这份 operation 所在消息的 tile
            #（discard/deal 有；meld/new_round 没有 ⇒ 空串）。主程序据此
            # 判断"这份权限是不是为本张舍牌下发的"，空串 = 无法归属。
            self.my_operations_tile = str(
                game_data.get('tile') or game_data.get('tile_str') or '')

        scores = game_data.get('scores')
        if isinstance(scores, list) and scores:
            self.server_scores = list(scores)
            self.scores = list(scores)

        # tingpais 的"归属"要等座位解析完才能判（首条带牌摸牌之前 my_seat 还没确认）。
        # 这里只留个底，真正落账放到 _get_state_summary（那时分支已跑完、座位已定）。
        self._last_wire_msg = game_data

    def _record_score(self, tag: str, extra: Optional[dict] = None) -> None:
        """【结果级指标 2026-10-26】在局边界记一条点数快照。

        背景：`scores` 从第十六轮起就一直在解析（ActionNewRound field 6 /
        ActionHule field 2·3·5 / ActionNoTile 等），`_absorb_wire_extras` 也会
        把它刷进 `server_scores` —— 但**从来没有落盘**。于是：
          · `meta.json` 没有点数
          · 440 个 mjson 的 start_kyoku.scores 恒为 [25000]*4
          · `NotifyGameEndResult` 只记了消息类型，没记 payload
        ⇒ 「平均顺位」这一项一直算不出来（不是算法问题，是采集端没存）。

        本方法只解决"存"这一步。调用点必须限定在局边界（new_round / hule /
        liuju / game_end），不要挂到 discard/meld 上（那会一场 6.8 万条）。
        """
        try:
            sc = self.server_scores or self.scores
            if not isinstance(sc, list) or not sc:
                return
            rec = {'tag': tag, 'ts': round(time.time(), 3), 'scores': [int(x) for x in sc]}
            if extra:
                for k, v in extra.items():
                    if v is None:
                        continue
                    try:
                        rec[k] = v
                    except Exception:
                        pass
            # 同 tag 同分数的连续重复直接跳过（重连 sync 会重放边界消息）
            if self.score_history:
                prev = self.score_history[-1]
                if (prev.get('tag') == tag and prev.get('scores') == rec['scores']
                        and prev.get('delta') == rec.get('delta')):
                    return
            self.score_history.append(rec)
            if len(self.score_history) > 400:
                del self.score_history[:100]
        except Exception:
            pass

    def is_my_zhenting(self) -> bool:
        """我是否振听（抓不到该字段时返回 False，绝不误报）"""
        if not self.zhenting_by_seat:
            return False
        return bool(self.zhenting_by_seat.get(self.my_seat, False))

    def process_message(self, game_data: dict) -> Optional[dict]:
        """处理一条游戏数据消息，更新状态

        Returns:
            如果状态有变化，返回状态摘要字典
            否则返回 None
        """
        msg_type = game_data.get('type')

        # 【2026-10-16 第十六轮】先把"能抓到但以前丢掉"的字段落账 —— 放在所有
        # 分支之前，这样新增消息类型也不会漏收（sync 回放也走这里）。
        self._absorb_wire_extras(game_data)

        # ---- AuthGame：最可靠的座位来源 ----
        # 请求里有自己的 account_id，响应里有 seat_list（座位 -> account_id）。
        # 两者比对即可精确定位自己坐几号位，比"谁摸牌谁是我"可靠得多。
        if msg_type == 'auth_game_request':
            acc = game_data.get('account_id')
            if acc:
                self._pending_account_id = acc
                self._log(f"AuthGame 请求: account_id={acc}")
            if game_data.get('game_uuid'):
                self.current_game_uuid = str(game_data.get('game_uuid'))
            return None

        if msg_type == 'auth_game_response':
            seat_list = game_data.get('seat_list') or []
            acc = self._pending_account_id or self.my_account_id
            if acc and seat_list:
                try:
                    seat_idx = seat_list.index(acc)
                except ValueError:
                    seat_idx = None
                if seat_idx is not None and 0 <= seat_idx < 4:
                    self.my_account_id = acc
                    if self.my_seat != seat_idx:
                        self._log(f"座位确认: my_seat {self.my_seat} -> {seat_idx}（来自 AuthGame seat_list）")
                    else:
                        self._log(f"座位确认: my_seat = {seat_idx}（来自 AuthGame seat_list）")
                    self._log(f"[雀魂状态][INFO] 新局状态: my_seat={seat_idx} 已锁定（AuthGame）")
                    self.my_seat = seat_idx
                    self.my_seat_confirmed = True
                else:
                    # 【r56.47】2026-10-20 会话实锤 3 次 AuthGame 有 2 次
                    # "seat_list 里找不到自己"（t=45.6 / 764.8 失败，
                    # t=2124.5 成功），且都发生在 ActionNewRound 前 ~12s。
                    # 两次失败均由"首次带牌摸牌"兜底正确锁定（局00/局04 均
                    # 座位2），属自愈条件；但旧警告不带 seat_list 内容，
                    # 无法判断是"牌桌未坐满"还是"账号类型不匹配"——
                    # 补 contents/is_game_start，下次出现即可定位。
                    self._log(
                        f"AuthGame 响应的 seat_list 中找不到自己"
                        f"（account_id={acc}，seat_list={list(seat_list)}，"
                        f"is_game_start={game_data.get('is_game_start')}）"
                        f"—— 将退回摸牌兜底识别", "WARNING")
            else:
                self._log("AuthGame 响应缺少 seat_list 或 account_id，将退回摸牌兜底识别", "WARNING")

            # 【r68】人机/AI 对手审计：players / robots / ready_id_list / game_config
            try:
                if _bot_audit is not None:
                    _audit = _bot_audit.build_audit_from_game_data(
                        game_data,
                        self_account_id=acc,
                        game_uuid=getattr(self, 'current_game_uuid', None),
                    )
                    self.last_bot_audit = _audit  # 【r68】供浮窗面板读取
                    _key = (
                        _audit.get('game_uuid'),
                        tuple(seat_list),
                        tuple(p.get('account_id') for p in (game_data.get('players') or [])),
                        tuple(r.get('account_id') for r in (game_data.get('robots') or [])),
                        tuple(game_data.get('ready_id_list') or []),
                        bool(game_data.get('is_game_start')),
                    )
                    if _key != getattr(self, '_last_bot_audit_key', None):
                        self._last_bot_audit_key = _key
                        _bot_audit.append_audit(_audit)
                        self._log(_audit.get('summary', '[BOT-AUDIT]'), "INFO")
                        try:
                            _pstr = ' | '.join(
                                f"{p.get('account_id')}:{p.get('nickname', '')}"
                                f"(level={((p.get('level') or {}).get('id', 0))},"
                                f"score={((p.get('level') or {}).get('score', 0))})"
                                for p in (game_data.get('players') or [])
                            )
                            _rstr = ' | '.join(
                                f"{r.get('account_id')}:{r.get('nickname', '')!r}"
                                for r in (game_data.get('robots') or [])
                            ) or '无'
                            self._log(f"[BOT-AUDIT] players=[{_pstr}] robots=[{_rstr}]", "INFO")
                        except Exception:
                            pass
            except Exception as _audit_err:
                self._log(f"[BOT-AUDIT] 解析异常: {_audit_err}", "WARNING")
            return None

        # ---- SyncGame：断线重连 / 重新进入进行中的对局 ----
        # 服务器下发本局的重建数据，用来把手牌/舍牌/副露/宝牌恢复到"现在"。
        # 修复前这里没有分支，导致重新进游戏后 game_initialized 永远为 False，
        # 点"刷新手牌"只会提示"游戏尚未初始化"。
        #
        # 【2026-10-15 实测修正】以前这里**硬要求 snapshot**，没有就整包丢掉。
        # 实测（diag_syncgame.py 抓到真实响应，1532 字节）发现本版本服务器对
        #   .lq.FastTest.syncGame  ReqSyncGame{round_id:"-1", step:1000000}
        # 回的是 GameRestore{2: actions[36 条], 3: passed_waiting_time, 4: game_state}，
        # **根本不含 field 1 (snapshot)**。于是服务器每次都在好好回包，我们每次都丢，
        # 表现为"点了刷新手牌没反应 / 重新进游戏刷不出手牌"。
        # 现在改成两条路都认：
        #   有 snapshot → 套快照拿基线，再用 actions 回放到"现在"（原逻辑）
        #   无 snapshot → 直接按从开局开始的完整 actions 重建（action 日志本身就够，
        #                 ActionNewRound 带 13 张起手牌 / 场风 / 庄家 / 宝牌）
        if msg_type == 'sync':
            restore = game_data.get('game_restore') or {}
            snap = restore.get('snapshot') or {}
            actions = restore.get('actions') or []

            def _sync_fail(reason: str):
                """重建失败如实上报：服务器确实回了 sync 帧（_sync_state 已被
                1326 行标成 'responded'），但内容没能重建出状态 —— 必须改标
                'failed'，否则主程序的等待循环会打出假的"✅ 已从服务器重新
                抓取到全量快照"（2026-10-16 实测：回放放弃后仍报同步成功，
                用户看到的还是错误手牌）。

                【r57.86】`_sync_state` 只定义在 MajsoulInterceptor（L1887），
                **本类没有** —— 直接 `self._sync_state` 会 AttributeError，
                把这个"如实上报"变成"抛异常打断整个 sync 处理"。
                2026-10-31 探针 T2 实测复现。改用 getattr 兜底。
                """
                self._log(reason, "WARNING")
                if getattr(self, '_sync_state', None) == 'responded':
                    self._sync_state = 'failed'
                return None

            if not snap and not actions:
                return _sync_fail("收到 SyncGame 但既没有快照也没有动作序列，忽略")

            # 【r57.86】★座位校正（对局中途启动的核心修复）★
            # 用户 2026-10-31 16:46「为啥没法自动分析了」。
            #
            # 现象链（实盘日志取证）：
            #   16:39:55 上一半庄结束 → 16:41:32 重启程序 → 16:42:38 匹配新半庄
            #   → 16:43 起 `[PLAY]`/`[TRACE]`/`[DEFENSE]`/`[UKEIRE]` **全部归零**
            #   → 只剩 `[LAYOUT]`/`[WAIT]`/`[NOSCHED]`（这些不依赖"我的手牌")
            #   → 9 次 syncGame 回放，手牌**恒为 13 张**（3n+1 = 待摸牌态）
            #   → `show_result` 走"⏳ 待摸牌"分支直接 return（L12149）
            #   ⇒ 分析链路根本不启动，界面只剩向听/进张。
            #
            # 根因：摸牌要 `seat == self.my_seat` 才进 current_hand（L4620）。
            # 对局中途启动时**漏收 ActionNewRound**（那一刻 WS 钩子还没装好），
            # 于是 new_round 的"东1局释放座位锁定"没执行，`my_seat` 停在
            # **上一半庄的座位**；之后每次 syncGame 回放又因 `_in_restore=True`
            # 被禁止释放（那是对的，回放里的 new_round 不是新对局）
            # ⇒ 座位永远纠正不回来 ⇒ 我的摸牌全被当成"别家摸牌"丢弃
            # ⇒ 手牌只可能是起手的 13 张，一巡都推不动。
            #
            # 修复：回放前**无条件**用 actions 里的"唯一带牌摸牌者"校正座位。
            # 判据比"上一局残留值"硬得多 —— 实时流里别家的 ActionDealTile.tile
            # 为空，只有自己的带牌（见 `_sniff_my_seat_from_actions` 说明）。
            # 但快照里的 index_player 是**服务器权威**，有它就不覆盖。
            _snap_has_seat = isinstance((snap or {}).get('index_player'), int)
            if snap:
                # 第一步：套快照拿到座位 / 场风 / 分数等基线与兜底牌面
                self._restore_from_snapshot(snap)
            else:
                self._log(f"SyncGame 未带快照（本版本服务器只回动作日志），"
                          f"改按 {len(actions)} 条 actions 从开局重建", "INFO")

            if not _snap_has_seat:
                _seat_sniff = _sniff_my_seat_from_actions(actions)
                if _seat_sniff is not None:
                    if _seat_sniff != self.my_seat:
                        self._log(
                            f"座位修正: my_seat {self.my_seat} -> {_seat_sniff}"
                            f"（回放 actions 里唯一带牌摸牌者；原值疑似上一局残留，"
                            f"会导致本局摸牌全被丢弃、手牌恒为13张）", "WARNING")
                        self._log(f"[雀魂状态][INFO] 新局状态: "
                                  f"my_seat={_seat_sniff} 已锁定（回放校正）")
                        self.my_seat = _seat_sniff
                    elif not self.my_seat_confirmed:
                        self._log(f"座位预判: my_seat = {_seat_sniff}"
                                  f"（actions 里唯一带牌的那家摸牌）")
                        self._log(f"[雀魂状态][INFO] 新局状态: "
                                  f"my_seat={_seat_sniff} 已锁定（预判）")
                    self.my_seat_confirmed = True

            # 第二步：按 GameRestore.actions 回放本局动作，把牌面推进到"现在"
            replayed = 0
            # 回放期间禁止"新对局边界"释放座位锁定（见 new_round 分支的说明）
            self._in_restore = True
            try:
                replayed = self._replay_restore_actions(actions, snap)
            except Exception as e:
                self._log(f"回放 restore actions 异常: {e}", "WARNING")
            finally:
                self._in_restore = False

            if not replayed:
                if snap:
                    self._log("未回放 restore actions，手牌以快照为准")
                else:
                    return _sync_fail(
                        "SyncGame 无快照且 actions 未能回放（序列不完整？），本次同步放弃")
            elif not snap:
                # 无快照路径：座位由回放中"带牌摸牌"那条兜底识别，可能没识别到
                if not self.my_seat_confirmed:
                    self._log("SyncGame 回放后仍未锁定座位（未抓到 AuthGame 且本轮"
                              "没有带牌摸牌），手牌可能不准，建议重新点「▶抓取」",
                              "WARNING")
                if not self.game_initialized:
                    return _sync_fail("SyncGame 回放后对局仍未初始化，本次同步无效")

            return self._get_state_summary()

        if msg_type == 'new_round':
            # 新局开始
            # 【2026-10-15 补】换对局时必须释放上一局的座位锁定。
            # 任何对局都从"东1局"起手（chang=0 且 ju=0）。若此刻 game_initialized
            # 已为 True，说明这是**上一局对局之后的新对局**（换对局 / 连打下一局），
            # 而 my_seat_confirmed 还停留在上一局的座位 —— 于是本局的出牌/副露全按
            # 旧座位判断，全都认不出来，手牌只增不减。
            # 这里释放锁定，让本局的"首次带牌摸牌"重新确认座位。
            # 两种情形**不释放**：
            #   · _in_restore —— sync 回放里的 new_round 不是"新对局"；
            #   · game_initialized 为 False —— 本会话第一局，本来就没锁定过。
            _nr_scores = [int(x) for x in (game_data.get('scores') or [])
                          if isinstance(x, (int, float))]
            _fresh_game = (
                len(_nr_scores) >= 3
                and _nr_scores[0] in (25000, 35000)
                and all(x == _nr_scores[0] for x in _nr_scores)
                and int(game_data.get('ben', 0) or 0) == 0
                and int(game_data.get('liqibang', 0) or 0) == 0)
            if (game_data.get('chang', 0) == 0 and game_data.get('ju', 0) == 0
                    and self.game_initialized and not self._in_restore
                    and _fresh_game):
                if self.my_seat_confirmed:
                    self._log(
                        f"检测到新对局（东1局）：释放上一局的座位锁定"
                        f"（原 my_seat={self.my_seat}），本局由首次摸牌重新确认",
                        "WARNING")
                self.my_seat_confirmed = False

            self.round_wind = game_data.get('round_wind', '东')
            self.dealer_seat = game_data.get('dealer', 0)
            self.honba = game_data.get('ben', 0)
            self.riichi_sticks = game_data.get('liqibang', 0)
            self.left_tile_count = game_data.get('left_tile_count', 0)

            # 新局时尝试识别 my_seat（从 game_data 中获取）
            if 'my_seat' in game_data and game_data.get('my_seat') is not None:
                new_seat = game_data['my_seat']
                if self.my_seat != new_seat:
                    self.my_seat = new_seat
                    self._log(f"新局识别 my_seat = {new_seat}（来自 new_round 消息）")
            self._log(f"新局状态: my_seat={self.my_seat}, dealer={self.dealer_seat}, "
                      f"round_wind={self.round_wind}, tiles_count={len(game_data.get('tiles', []))}")

            if 'scores' in game_data:
                self.scores = game_data['scores']

            # 场地类型识别（3人/4人）
            self.player_count = game_data.get('player_count', 4)
            self.is_sanma = game_data.get('is_sanma', False)
            # 重置拔北记录
            self.north_tiles_drawn = {i: 0 for i in range(self.player_count)}

            # dora 指示牌
            self.dora_indicators = []
            if 'doras' in game_data:
                self.dora_indicators = list(game_data['doras'])
            elif 'dora' in game_data:
                self.dora_indicators = [game_data['dora']]

            # 初始手牌
            self.current_hand = list(game_data.get('tiles', []))

            # 【2026-10-16 第三十三轮】庄家起手识别：ActionNewRound.tiles 是
            # "我的手牌"，庄家起手 14 张、闲家 13 张 —— 拿到 14 张 ⇒ 我就是
            # 庄家 ⇒ my_seat = 庄家座位号（proto 注释：ju 就是庄家座位号），
            # 立即锁定。为什么必须有这条：庄家的第 14 张随 NewRound 直接到达，
            # 本局第一次"带牌摸牌"要等庄家第二巡 —— 在这之前座位未锁定，
            # 庄家第一次出牌不会从手牌移除（2026-10-15 防误删设计），
            # 多出的一张从此永久残留（实测：出 sou1 后界面侧纠正了，
            # 状态机仍 +1；之后 UI 与状态机**同步地错**，摸牌侧张数对账
            # 永远查不出来）。sync 回放同走本分支 ⇒ 重放在 NewRound 这条
            # 就能锁座，重建出的手牌不会再带着 +1 去盖"✅已同步"的章。
            _nr_tiles = game_data.get('tiles', []) or []
            if (len(_nr_tiles) == 14 and not self.my_seat_confirmed
                    and isinstance(self.dealer_seat, int)
                    and 0 <= self.dealer_seat < 4):
                self.my_seat = self.dealer_seat
                self.my_seat_confirmed = True
                self._log(f"座位识别: my_seat = {self.dealer_seat}"
                          f"（庄家起手 14 张，NewRound 直接锁定）")
                self._log(f"[雀魂状态][INFO] 新局状态: my_seat={self.dealer_seat} 已锁定（庄家14张）")

            self.my_melds = []
            # 3人场只有3个座位，但保留4个key以兼容
            seat_count = self.player_count
            self.discards = {i: [] for i in range(seat_count)}
            self.all_melds = {i: [] for i in range(seat_count)}
            self.riichi_declared = {i: False for i in range(seat_count)}
            # 【2026-10-16 第十六轮】新局重置换这些"每局重新开始"的新字段
            self.zhenting_by_seat = {}
            self.my_operations = None
            self.my_operations_tile = ''
            self.my_tingpais = []
            # 本局开局消息自带 operation/tingpais1，重置之后再把它们收回来
            # （否则上面这次重置会把开局就有的"我能做什么/我的听牌"抹掉）
            self._absorb_wire_extras(game_data)
            self.game_initialized = True
            self._last_deal_seat = None  # 重置摸牌座位记录
            self._last_drawn_code = ''   # 【r56.57】新局重置换摸切真相

            # 【结果级指标】开局四家点数（= 上一局的结算结果）落一条
            self._record_score('new_round', {
                'kyoku': game_data.get('ju'),
                'honba': game_data.get('ben'),
                'chang': game_data.get('chang'),
            })

            return self._get_state_summary()

        elif msg_type == 'deal':
            # 摸牌
            seat = game_data.get('seat', -1)
            tile = game_data.get('tile', '')

            # 【r57.86】摸牌链路诊断（只留痕，不改行为）
            # 用户 2026-10-31：「为啥没法自动分析了」。
            # 实锤：16:39:55 之后（新半庄）主程序再无一条 [PLAY]/[TRACE]/[DEFENSE]，
            # 手牌恒定 13 张 —— 分析链路因「3n+1 待摸牌」直接 return，
            # 根因只能是"我的摸牌没被加进 current_hand"。
            # 而加手牌的唯一条件是 L4620 的 `seat == self.my_seat`，
            # 所以这里必须能看到 seat / tile / my_seat / confirmed 四元组。
            # 节流 3 秒，避免每巡刷屏。
            try:
                _now = time.time()
                if _now - float(getattr(self, '_dbg_deal_ts', 0) or 0) >= 3.0:
                    self._dbg_deal_ts = _now
                    self._log(
                        f"摸牌诊断: seat={seat} tile={tile!r} "
                        f"my_seat={self.my_seat} confirmed={self.my_seat_confirmed} "
                        f"hand={len(self.current_hand)}张 "
                        f"({majsoul_tiles_to_str(self.current_hand)})",
                        "INFO")
            except Exception:
                pass

            # 座位识别：只在尚未确认时，用"带 tile 的摸牌消息"兜底推断一次并锁定。
            # 修复要点：绝不能每次都覆盖 —— 否则别家摸牌（tile 非空）会把 my_seat
            # 改掉，出牌时 is_my_discard 判 False，手牌只增不减。
            if tile and seat >= 0:
                if not self.my_seat_confirmed:
                    self.my_seat = seat
                    self.my_seat_confirmed = True
                    self._log(f"座位兜底识别: my_seat = {seat}（首次带牌摸牌，已锁定）")
                    self._log(f"[雀魂状态][INFO] 新局状态: my_seat={seat} 已锁定（首次带牌摸牌）")
                elif seat != self.my_seat:
                    self._log(
                        f"别家(座位{seat})摸牌 —— my_seat 保持 {self.my_seat}，不覆盖",
                        "DEBUG")
                # 记录最后一次自己摸牌的座位，用于 discard 时判断是否是自己出的牌
                self._last_deal_seat = seat

            if tile and seat >= 0 and seat == self.my_seat:
                self.current_hand.append(tile)
                # 【r56.57】记下这张摸牌的 wire 原始形态（'0p' 赤5 / '5p' 普通）
                # —— 自动出牌"摸切"时必须原样发回去，见 _resolve_wire_tile。
                self._last_drawn_code = str(tile)

            if 'doras' in game_data:
                self.dora_indicators = list(game_data['doras'])

            self.left_tile_count = game_data.get('left_tile_count', self.left_tile_count)

            return self._get_state_summary()

        elif msg_type == 'discard':
            # 出牌
            seat = game_data.get('seat', -1)
            tile = game_data.get('tile', '')

            if seat >= 0 and tile:
                # 座位字典的 key 数由 player_count 决定（3人/4人场），估算有偏差时
                # 直接下标会 KeyError 把整条回放动作吞掉 —— 用 setdefault 兜底
                self.discards.setdefault(seat, []).append(tile)
                # 自己出牌时从手牌中移除
                # 【2026-10-15 补】统一走 _is_my_seat()：座位未确认时不再拿 my_seat
                # （默认 0 / 换对局前残留的旧值）去比，避免把别家的出牌误判成
                # "我出的"从而错删手牌。
                is_my_discard = self._is_my_seat(seat)
                if is_my_discard:
                    # 【r56.57】摸切记录随本次出牌作废：下一张摸牌会重新写入，
                    # 中间若被手切用掉，陈旧值会让 moqie 判定拿到上一巡的牌。
                    self._last_drawn_code = ''
                    idx = find_tile_in_hand(tile, self.current_hand)
                    if idx is not None:
                        removed = self.current_hand.pop(idx)
                        if normalize_tile_code(removed) != normalize_tile_code(tile):
                            self._log(
                                f"出牌归一化移除: 打出 {tile_to_readable(tile)}，"
                                f"手牌移除 {tile_to_readable(removed)}",
                                "DEBUG")
                    else:
                        self._log(
                            f"出牌移除失败: {tile_to_readable(tile)} 不在手牌 "
                            f"({len(self.current_hand)}张: {majsoul_tiles_to_str(self.current_hand)})",
                            "WARNING")

            if game_data.get('is_liqi'):
                self.riichi_declared[seat] = True

            return self._get_state_summary()

        elif msg_type == 'meld':
            # 吃碰杠（ActionChiPengGang）
            #   type: **0 = 吃(chi), 1 = 碰(pon), 2 = 大明杠(daiminkan)**
            #   大明杠在 wire 里 tiles 就是 **4 张**（mahjong-helper 真抓包样本：
            #   {"seat":2,"type":2,"tiles":["3z","3z","3z","3z"],"froms":[2,2,2,0]}）。
            #   这里再兜一层：万一只带 3 张，也补成公开的 4 张 —— 少算一张就会
            #   把"这张牌没了"判错（进张/危险度都受影响）。
            seat = game_data.get('seat', -1)
            tiles = game_data.get('tiles', [])
            meld_type = game_data.get('meld_type', 0)
            if (meld_type == 2 and len(tiles) == 3 and len(set(tiles)) == 1):
                tiles = list(tiles) + [tiles[0]]

            if seat >= 0:
                meld_info = {
                    'tiles': tiles,
                    'type': meld_type,
                    'froms': game_data.get('froms', [])
                }
                self.all_melds.setdefault(seat, []).append(meld_info)

                if self._is_my_seat(seat):
                    self.my_melds.append(meld_info)
                    # 从手牌中移除被使用的牌
                    # 【第三十八轮修正】tiles 含**被鸣的那张**（来自别家），
                    # 原实现"手里有几张同名牌就删几张"，会把要保留的第 3 张
                    # 同牌也吞掉（手里 3×X 碰第 4 张 X 留 1 张、或持 6m 吃 6m）
                    # ⇒ 暗手永久 -1，且摸牌侧/出牌侧对账都查不出（两侧同错）。
                    # 现按 froms 精确删：只删来源是我方座位的那些张。
                    _froms = game_data.get('froms', []) or []
                    _my_seat_val = getattr(self, 'my_seat', None)
                    _removed = 0
                    if (isinstance(_my_seat_val, int) and _my_seat_val >= 0
                            and len(_froms) == len(tiles) and len(tiles) > 0):
                        # wire 保证 froms[i] 与 tiles[i] 一一对应（各张来源座位）
                        for _i, _t in enumerate(tiles):
                            if _froms[_i] == _my_seat_val and _t in self.current_hand:
                                self.current_hand.remove(_t)
                                _removed += 1
                    else:
                        # froms 缺失/长度不符 → 兜底：手里出 N-1 张
                        #（碰/吃/大明杠被鸣的都是别家的 1 张）
                        # 【r56.44】旧实现每轮都从 tiles 头部重新扫，手里有
                        # 两张同名牌时两轮都命中同一张 ⇒ 同名牌删两次、该删
                        # 的另两张永远删不掉（局06 实锤：暗手 244668m 吃
                        # 678m，两轮都命中 6万 ⇒ 删出 2448m，8万反被留下，
                        # 与服务器持续差一张直至雪崩）。
                        # 现按 wire 顺序删：tiles 的排列约定是
                        # [手牌张..., 被鸣的那张]（majsoulrpa 对 chi/peng 的
                        # 校验 from_values[:2]==[seat,seat]、tile_values[-1]
                        # 为被鸣牌；mahjong-helper 大明杠样本 froms=[2,2,2,0]
                        # 同序）⇒ 删前 N-1 张、每张按索引只删一次。
                        for _t in tiles[:max(0, len(tiles) - 1)]:
                            if _t in self.current_hand:
                                self.current_hand.remove(_t)
                                _removed += 1
                    if _removed != max(0, len(tiles) - 1):
                        self._log(
                            f"副露出牌数异常：tiles={len(tiles)} 张、"
                            f"从手中移除 {_removed} 张"
                            f"（手牌现 {len(self.current_hand)} 张）", "WARNING")

            return self._get_state_summary()

        elif msg_type == 'gang':
            # 【2026-10-16 第十五轮 · 关键修正】type 语义此前**写反了**！
            #   ActionAnGangAddGang.type:  **2 = 加杠(kakan)，3 = 暗杠(ankan)**
            #   依据（majsoul 客户端实现，两个独立来源一致）：
            #     · Akagi/majsoul2mjai.py:
            #           class OperationAnGangAddGang:  AnGang = 3;  AddGang = 2
            #     · mahjong-helper 的真实抓包样本:
            #           他家加杠 {"type":2,"tiles":"3z"} / 他家暗杠 {"type":3,"tiles":"3s"}
            #   旧代码按 2=暗杠 / 3=加杠 处理，后果正是用户报的
            #   "这个也没有识别别人杠的"：
            #     ① 真·暗杠(type=3) 被当成加杠 → 去找"前置碰" → 找不到 →
            #        什么都不做（主程序侧别家暗杠被**静默吞掉**，这张牌的 4 张
            #        被误判成"还剩"：进张虚高、危险度虚高）；
            #     ② 真·加杠(type=2) 被当成暗杠 → 新增一组 4 张，**原有碰没升级**
            #        → 同一组副露被算成 3+4=7 张（副露数/张数全错）。
            seat = game_data.get('seat', -1)
            if seat >= 0:
                tile = game_data.get('tile', '')
                gang_kind = game_data.get('meld_type', 0)
                meld_info = {'tiles': [tile] * 4, 'type': gang_kind,
                             'is_ankan': (gang_kind != 2)}

                # 【2026-10-15 修正】原实现把两种杠一视同仁，有两个问题：
                #   ① all_melds / my_melds 无条件 append 一个 4 张面子 ——
                #      加杠时那组"碰"（3 张）已经在 meld 分支记过，于是同一组
                #      副露被算两次，副露数虚高（进而影响向听/张数推算）。
                #   ② current_hand.remove(tile) 只删 1 张 —— 暗杠应该从暗手
                #      移走 3 张（第 4 张是刚摸进来的），只删 1 张会留下 2 张幽灵牌。
                # 现在按类型分流：加杠(2)把已有的碰**升级**成杠（暗手出 1 张）；
                # 暗杠(3)才追加新面子（暗手出 3 张）。
                prev = self.all_melds.setdefault(seat, [])
                upgraded = False
                if gang_kind == 2:                      # 加杠 kakan
                    for i, m in enumerate(prev):
                        mt = m.get('tiles') or []
                        # 只有"3 张、且 3 张全是同一张牌"的**碰**才能被加杠升级。
                        # 只查 mt[0] 会把首张同牌的**吃**（如 3m4m5m 遇到加杠 3m）
                        # 误当成碰、把顺子改写成杠。
                        if len(mt) == 3 and mt[0] == tile and mt[1] == tile:
                            prev[i] = meld_info
                            upgraded = True
                            break
                if not upgraded:
                    prev.append(meld_info)

                if self._is_my_seat(seat):
                    if upgraded:
                        for i, m in enumerate(self.my_melds):
                            mt = m.get('tiles') or []
                            if len(mt) == 3 and mt[0] == tile and mt[1] == tile:
                                self.my_melds[i] = meld_info
                                break
                    else:
                        self.my_melds.append(meld_info)
                    # 加杠出 1 张；暗杠（或没找到旧碰的兜底路径）出 4 张。
                    # 【第三十八轮修正】暗杠原删 3 张 —— 但 wire 顺序是
                    # ActionDealTile(摸进第 4 张 X) → ActionAnGangAddGang(type=3)，
                    # deal 分支已把摸牌入手 ⇒ 此时手里共 4 张 X，必须全删
                    # （暗手 14→10）。删 3 会留下 1 张幽灵牌，且出牌对账与
                    # 重同步都无法根治（重同步恢复正确状态，下次暗杠再错）。
                    # 循环内"不在手里即停"天然兜底：万一 deal 未到（手里 3 张）
                    # 也只删 3 张不报错。
                    # 【r54.13 修正】红宝牌变体互通：暗杠红5筒时 wire tile
                    # 报 '0p'，循环删 1 张 '0p' 后手里没有第二张 '0p' 就停，
                    # 剩下 3 张普通 '5p' 全成幽灵牌 ⇒ "应为14实际17"张数风暴
                    # → syncGame 重放 → 自动出牌重复注入。删牌时 0m/0p/0s
                    # 与 5m/5p/5s 视为同种。
                    remove_n = 1 if upgraded else 4
                    for _ in range(remove_n):
                        if tile in self.current_hand:
                            self.current_hand.remove(tile)
                            continue
                        _alt = None
                        if len(tile) == 2 and tile[0] == '0':
                            _alt = '5' + tile[1]     # '0p' → '5p'
                        elif (len(tile) == 2 and tile[0] == '5'
                              and tile[1] in 'mps'):
                            _alt = '0' + tile[1]     # '5p' → '0p'
                        if _alt and _alt in self.current_hand:
                            self.current_hand.remove(_alt)
                            continue
                        break

            if 'doras' in game_data:
                self.dora_indicators = list(game_data['doras'])

            return self._get_state_summary()

        elif msg_type == 'babei':
            # 拔北（仅3人麻将）
            # 3人麻将中，北风牌作为宝牌，每次摸到北可以拔出
            seat = game_data.get('seat', -1)
            if seat >= 0:
                self.north_tiles_drawn[seat] = self.north_tiles_drawn.get(seat, 0) + 1
                # 【2026-10-16 用户反馈】"这个拔北不要算在手牌里" ——
                # 拔出去的那张北已经不在手里，必须从 current_hand 移除。
                # 原实现只累加 north_tiles_drawn、完全没动手牌 ⇒ 拔北后再摸
                # 岭上牌，手牌会变成 15 张，报告顶部就一直喊
                # "⚠️ 手牌张数异常：共 15 张"。
                # ActionBaBei 的 proto 只有 seat/doras/moqie（**没有 tile 字段**），
                # 但拔北只可能是北（4z），所以直接摘掉一张北即可。
                # 注意：拔北**不是副露** —— 绝不能记进 my_melds，否则会被当成
                # 3 张面子，同样破坏"暗手+副露面子 ∈ {13,14}"这条不变式
                # （而且拔北不损门清，立直后也能拔）。
                if self._is_my_seat(seat):
                    idx = find_tile_in_hand('4z', self.current_hand)
                    if idx is not None:
                        self.current_hand.pop(idx)
                    else:
                        self._log(
                            f"拔北但手里没有北（手牌{len(self.current_hand)}张: "
                            f"{majsoul_tiles_to_str(self.current_hand)}）—— "
                            f"疑似漏了摸牌消息", "WARNING")
                # 拔北**不计入舍牌池** —— 北是拔出来的，不是打出来的，
                # 实时路径（主文件 babei 分支）就不进 public_discards。
                # 【第三十八轮修正】原实现 append 进 self.discards，导致
                # 刷新/重同步（_sync_other_players_from_game_state 原样灌
                # discards）后凭空多出一张伪舍牌 + 巡目 +1，污染读牌口径。
                # 拔北数量已由 north_tiles_drawn 单独记录（state_summary
                # 也带出），这里不再写 discards。
                if 'doras' in game_data:
                    self.dora_indicators = list(game_data['doras'])

                return self._get_state_summary()
            # seat 异常（<0，理论不出现）：不走任何状态变更，直接返回当前快照
            return self._get_state_summary()

        elif msg_type == 'hule':
            # 和牌
            # 【结果级指标】和了后四家点数 + 每家得失（delta_scores 是权威增量，
            # 比日志里「本地推断」的番符点数可靠 —— 后者只在役种信息缺失时兜底）
            self._record_score('hule', {
                'delta': game_data.get('delta_scores'),
                'old': game_data.get('old_scores'),
                'hules': [
                    {'seat': h.get('seat'), 'delta': h.get('delta_scores'),
                     'deltas': h.get('deltas')}
                    for h in (game_data.get('hules') or [])
                    if isinstance(h, dict)
                ] or None,
            })
            return self._get_state_summary()

        elif msg_type == 'liuju':
            # 流局
            self._record_score('liuju', {
                'delta': game_data.get('delta_scores'),
                'old': game_data.get('old_scores'),
            })
            return self._get_state_summary()

        elif msg_type == 'liqi_success':
            # 立直成功
            seat = game_data.get('seat', -1)
            if seat >= 0:
                self.riichi_declared[seat] = True
            self.riichi_sticks = game_data.get('liqibang', self.riichi_sticks)
            return self._get_state_summary()

        elif msg_type == 'auth_game_request':
            # authGame 请求：保存 account_id
            account_id = game_data.get('account_id', 0)
            if account_id:
                self.my_account_id = account_id
                self._pending_account_id = account_id
                self._log(f"获取到 account_id = {account_id}")
            return None  # 不需要返回状态摘要

        elif msg_type == 'auth_game_response':
            # 兼容分支：正常路径已在 process_message 顶部提前 return；
            # 这里只保留座位/人数更新（不重复写 BOT-AUDIT）。
            seat_list = game_data.get('seat_list', []) or []
            if seat_list and self._pending_account_id is not None:
                for i, aid in enumerate(seat_list):
                    if aid == self._pending_account_id:
                        self.my_seat = i
                        self.my_account_id = self._pending_account_id
                        self._log(f"通过 authGame 识别 my_seat = {i}（account_id={self._pending_account_id}）")
                        break
            if seat_list:
                self.player_count = len(seat_list)
                self.is_sanma = (self.player_count == 3)
            return self._get_state_summary()

        elif msg_type == 'sync':
            return self._get_state_summary()

        elif msg_type == 'game_end':
            # 【结果级指标 2026-10-26】对局（东风战/半庄）结束 ⇒ 记终局点数。
            # 这是「平均顺位」唯一的数据来源：`NotifyGameEndResult` 的 payload
            # 我们目前不解析（只认消息类型），但 ActionHule/ActionNoTile 已经
            # 把最后一局的四家点数刷进了 server_scores，所以这里取到的就是终局值。
            # 用 self.scores 兜底：万一某条 hule 没带 scores，scores 还留着旧值。
            self._record_score('game_end')
            # 【r56.13】半庄结束 ⇒ 手牌清空。这条是自动匹配"漏收 game_end"
            # 自愈判据的唯一可达路径：GUI 侧 _maybe_auto_match 的早自愈是
            # "120 秒无牌局消息 **且 手牌<13**"（对局中手牌恒 ≥13），
            # 而 current_hand 原来在 game_end 后原样保留最后一手 13/14 张
            # ⇒ 判据永远不成立 ⇒ 漏收一次 game_end 就得干等 600 秒
            # （实盘 00:43:43 / 01:24:04 两次"10 分钟无消息才离局"实证）。
            # 清空后 120 秒即可自愈。sync 重建（snapshot/actions）会自然
            # 填回手牌，不影响下一局。
            self.current_hand = []
            return self._get_state_summary()

        return None

    def _get_state_summary(self) -> dict:
        """获取当前游戏状态摘要"""
        # 【2026-10-16 第十六轮】tingpais 的归属要在座位解析之后判：分支跑完
        # 才会把 my_seat 定下来，所以在这里补一次"这条 tingpais 是不是我的"。
        _lm = getattr(self, '_last_wire_msg', None)
        if isinstance(_lm, dict) and 'tingpais' in _lm:
            _s = _lm.get('seat')
            if isinstance(_s, int) and self._is_my_seat(_s):
                self.my_tingpais = list(_lm.get('tingpais') or [])
        # 根据庄家座位和我的座位计算自风
        # 4人场：座位0=东,1=南,2=西,3=北
        # 3人场：座位0=东,1=南,2=西（无北家）
        if self.is_sanma:
            seat_wind_map = {0: '东', 1: '南', 2: '西'}
            relative_seat = (self.my_seat - self.dealer_seat + 3) % 3
        else:
            seat_wind_map = {0: '东', 1: '南', 2: '西', 3: '北'}
            relative_seat = (self.my_seat - self.dealer_seat + 4) % 4
        my_wind = seat_wind_map.get(relative_seat, '东')
        is_dealer = (self.my_seat == self.dealer_seat)

        # 将手牌字符串转为可读格式
        hand_str = majsoul_tiles_to_str(self.current_hand)

        # dora 指示牌转可读格式
        dora_str = ' '.join(self.dora_indicators) if self.dora_indicators else ''

        return {
            'hand': list(self.current_hand),
            'hand_str': hand_str,
            'melds': list(self.my_melds),
            'discards': {k: list(v) for k, v in self.discards.items()},
            'all_melds': {k: list(v) for k, v in self.all_melds.items()},
            'dora_indicators': list(self.dora_indicators),
            'dora_str': dora_str,
            # 场况信息
            'dealer_seat': self.dealer_seat,
            'round_wind': self.round_wind,
            'my_seat': self.my_seat,
            'my_wind': my_wind,
            'is_dealer': is_dealer,
            'honba': self.honba,
            'riichi_sticks': self.riichi_sticks,
            'riichi_declared': dict(self.riichi_declared),
            'scores': list(self.scores) if isinstance(self.scores, list) else self.scores,
            'player_names': dict(self.player_names),
            'left_tile_count': self.left_tile_count,
            # 场地类型
            'player_count': self.player_count,
            'is_sanma': self.is_sanma,
            'north_tiles_drawn': dict(self.north_tiles_drawn),
            # 【2026-10-16 第十六轮】此前"能抓到但没让算法知道"的字段
            'zhenting_by_seat': dict(self.zhenting_by_seat),
            'my_zhenting': self.is_my_zhenting(),
            'my_operations': self.my_operations,
            # 【r56.45】权限的归属戳（为哪张舍牌下发）—— 与 my_operations
            # 同步刷新，主程序靠它防止把陈旧权限当成本张牌的权威。
            # getattr 防御：__init__ 未跑（探针 __new__ 桩/半初始化）时
            # 回落 ''（无归属），跨校验直接跳过而非 AttributeError 崩溃
            # 或误报——'' 的失败模式是安全的。
            'my_operations_tile': getattr(self, 'my_operations_tile', ''),
            'my_tingpais': list(self.my_tingpais),
            'server_scores': (list(self.server_scores)
                              if isinstance(self.server_scores, list)
                              else None),
        }
