#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""雀魂手牌同步回归测试（离线，不依赖 Playwright / 雀魂账号）

用合成 protobuf 消息直接驱动 MajsoulGameStateExtractor，验证座位识别与手牌增减。

背景：2026-10-14 实跑日志（mahjong_session_20261014_225321.json）显示手牌
      只增不减（13 -> 12 -> 13 -> 14 -> ... 一直到 21），打出的牌一直留在手里。
      根因：deal 消息里的"自动识别 my_seat"每次都用消息里的 seat 覆盖 my_seat，
      别家摸牌（tile 非空）把座位改掉后，is_my_discard 永远判 False，出牌不移除。

本脚本钉死以下行为，防止回归：
  1. AuthGame 的 seat_list + account_id 能精确锚定座位
  2. 座位一旦确认就被锁定，别家摸牌（tile 非空）不得覆盖
  3. 自己出牌必须从手牌中移除；别家摸牌不得进自己手牌
  4. 红宝牌（0m）与普通 5 的归一化匹配

运行：python test_majsoul_sync.py
"""

import io
import os
import struct
import sys

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from majsoul_interceptor import (
    extract_game_data,
    parse_majsoul_websocket_message,
    MajsoulGameStateExtractor,
    MajsoulInterceptor,
)

MSG_NOTICE = 1
MSG_REQUEST = 2
MSG_RESPONSE = 3


# ============================================================
# protobuf 最小编码器（只覆盖本项目解析器用到的 wire type）
# ============================================================
def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _tag(field: int, wire_type: int) -> bytes:
    return _varint((field << 3) | wire_type)


def f_varint(field: int, value: int) -> bytes:
    return _tag(field, 0) + _varint(value)


def f_str(field: int, text: str) -> bytes:
    raw = text.encode('utf-8')
    return _tag(field, 2) + _varint(len(raw)) + raw


def f_bytes(field: int, raw: bytes) -> bytes:
    return _tag(field, 2) + _varint(len(raw)) + raw


# ============================================================
# 各类消息构造（字段号与 liqi.proto 对齐）
# ============================================================
def msg_new_round(tiles, chang=0, ju=0, ben=0, scores=(25000, 25000, 25000, 25000),
                  liqibang=0, left_tile_count=69):
    out = b''
    out += f_varint(1, chang)
    out += f_varint(2, ju)
    out += f_varint(3, ben)
    for t in tiles:
        out += f_str(4, t)
    for s in scores:
        out += f_varint(6, s)
    out += f_varint(8, liqibang)
    out += f_varint(13, left_tile_count)
    return out


def msg_deal(seat, tile, left_tile_count):
    out = f_varint(1, seat)
    if tile:
        out += f_str(2, tile)
    out += f_varint(3, left_tile_count)
    return out


def msg_discard(seat, tile):
    return f_varint(1, seat) + f_str(2, tile)


def msg_auth_request(account_id):
    """ReqAuthGame.account_id = 1"""
    return f_varint(1, account_id)


def msg_auth_response(seat_list):
    """ResAuthGame.seat_list = 3 (repeated uint32，非 packed)"""
    out = b''
    for acc in seat_list:
        out += f_varint(3, acc)
    return out


def msg_fulu(meld_type, tiles, froms):
    """GameSnapshot.PlayerSnapshot.Fulu: 1=type, 2=tile, 3=from"""
    out = f_varint(1, meld_type)
    for t in tiles:
        out += f_str(2, t)
    for f in froms:
        out += f_varint(3, f)
    return out


def msg_chi_peng_gang(seat, meld_type, tiles, froms=()):
    """ActionChiPengGang: 1=seat, 2=type(0吃/1碰/2大明杠), 3=tiles, 4=froms"""
    out = f_varint(1, seat) + f_varint(2, meld_type)
    for t in tiles:
        out += f_str(3, t)
    for f in froms:
        out += f_varint(4, f)
    return out


def msg_angang_addgang(seat, gang_type, tile, doras=()):
    """ActionAnGangAddGang: 1=seat, 2=type, 3=tiles, 6=doras

    【2026-10-16 第十五轮】type 语义修正为 **2=加杠(kakan) / 3=暗杠(ankan)**
    （旧注释写成 2暗杠/3加杠，与 majsoul 客户端实现相反：
      Akagi `OperationAnGangAddGang: AnGang=3, AddGang=2`）。
    """
    out = f_varint(1, seat) + f_varint(2, gang_type) + f_str(3, tile)
    for d in doras:
        out += f_str(6, d)
    return out


def msg_babei(seat, moqie=False, doras=()):
    """ActionBaBei: 1=seat, 6=doras, 9=moqie

    注意：**没有 tile 字段** —— 拔北只可能是北（4z），
    所以抓包层要移除手牌时直接摘一张 4z。
    """
    out = f_varint(1, seat)
    for d in doras:
        out += f_str(6, d)
    out += f_varint(9, 1 if moqie else 0)
    return out


def msg_player_snapshot(score, liqiposition, tilenum, qipais, mings=()):
    """GameSnapshot.PlayerSnapshot: 1=score 2=liqiposition 3=tilenum 4=qipais 5=mings"""
    out = f_varint(1, score)
    out += f_varint(2, liqiposition)
    out += f_varint(3, tilenum)
    for t in qipais:
        out += f_str(4, t)
    for m in mings:
        out += f_bytes(5, m)
    return out


def msg_snapshot(chang=0, ju=0, ben=0, index_player=0, left_tile_count=60,
                 hands=(), doras=(), liqibang=0, players=()):
    """GameSnapshot"""
    out = f_varint(1, chang)
    out += f_varint(2, ju)
    out += f_varint(3, ben)
    out += f_varint(4, index_player)
    out += f_varint(5, left_tile_count)
    for t in hands:
        out += f_str(6, t)
    for d in doras:
        out += f_str(7, d)
    out += f_varint(8, liqibang)
    for p in players:
        out += f_bytes(9, p)
    return out


def msg_sync_response(snapshot):
    """ResSyncGame: 4 = game_restore(GameRestore{1: snapshot})"""
    game_restore = f_bytes(1, snapshot)
    return f_bytes(4, game_restore)


def msg_action_prototype(step, name, data):
    """ActionPrototype: 1=step 2=name 3=data（GameRestore.actions 的元素形态）"""
    return f_varint(1, step) + f_str(2, name) + f_bytes(3, data)


def msg_sync_response_full(snapshot, actions=()):
    """ResSyncGame，GameRestore 同时带 snapshot 与 actions

    GameRestore: 1=snapshot 2=actions(repeated ActionPrototype) 4=game_state
    """
    game_restore = f_bytes(1, snapshot)
    for a in actions:
        game_restore += f_bytes(2, a)
    game_restore += f_varint(4, 1)
    return f_bytes(4, game_restore)


def msg_error(code, message='', json_param='', u32_params=(), str_params=()):
    """lq.Error: 1=code 2=u32_params 3=str_params 4=json_param 5=level 6=message"""
    raw = f_varint(1, code)
    for n in u32_params:
        raw += f_varint(2, n)
    for s in str_params:
        raw += f_str(3, s)
    if json_param:
        raw += f_str(4, json_param)
    raw += f_varint(5, 3)
    if message:
        raw += f_str(6, message)
    return raw


def msg_sync_error_response(code, message='', json_param=''):
    """ResSyncGame 只带 error（服务器拒绝）：ResSyncGame{1: Error}"""
    return f_bytes(1, msg_error(code, message, json_param))


# ============================================================
# WebSocket 信封构造（喂给 MajsoulInterceptor._on_ws_frame）
#   Notice  : [0x01] + Wrapper{name, data}
#   Request : [0x02] + uint16_le(idx) + Wrapper{name, data}
#   Response: [0x03] + uint16_le(idx) + Wrapper{name='', data}
# ============================================================
def frame_notice(method, payload):
    return b'\x01' + f_str(1, method) + f_bytes(2, payload)


def frame_request(idx, method, payload=b''):
    return b'\x02' + struct.pack('<H', idx) + f_str(1, method) + f_bytes(2, payload)


def frame_response(idx, payload):
    return b'\x03' + struct.pack('<H', idx) + f_str(1, '') + f_bytes(2, payload)


# ============================================================
# 测试驱动
# ============================================================
RESULTS = []


def check(name, cond, detail=''):
    ok = bool(cond)
    RESULTS.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -> {detail}" if detail and not ok else ''))


def feed(extractor, method, payload, msg_type=MSG_NOTICE):
    game_data = extract_game_data({'method': method, 'data': payload, 'msg_type': msg_type})
    if not game_data:
        raise AssertionError(f'{method} 解析失败（extract_game_data 返回 None）')
    extractor.process_message(game_data)
    return game_data


# 13 张起手牌（含 2z 对子，便于验证出牌后的计数）
HAND13 = ['1m', '1m', '3m', '4m', '5m', '1p', '2p', '3p', '7s', '8s', '9s', '2z', '2z']


def group_a_authgame():
    """主路径：AuthGame 的 seat_list 锚定座位，之后别家摸牌不得覆盖"""
    print('\n[组 A] AuthGame 锚定座位（主路径）')
    ex = MajsoulGameStateExtractor()

    my_acc = 12345
    # 我坐 3 号位（西家）
    seat_list = [111, 222, 333, my_acc]

    print('  -> 发送 AuthGame 请求 / 接收响应（seat_list=[111,222,333,12345]）')
    feed(ex, 'lq.FastTest.authGame', msg_auth_request(my_acc), msg_type=MSG_REQUEST)
    feed(ex, 'lq.FastTest.authGame', msg_auth_response(seat_list), msg_type=MSG_RESPONSE)
    check('my_seat 锚定为 3', ex.my_seat == 3, f'实际 {ex.my_seat}')
    check('座位已标记为已确认', ex.my_seat_confirmed is True)

    print('  -> 新局，我是座位 3，起手 13 张')
    feed(ex, 'ActionNewRound', msg_new_round(HAND13, ju=3))
    check('新局后 my_seat 仍为 3', ex.my_seat == 3, f'实际 {ex.my_seat}')
    check('手牌 13 张', len(ex.current_hand) == 13, f'实际 {len(ex.current_hand)}')

    print('  -> 别家（座位 0）摸牌，tile 非空 = 9p   [关键场景]')
    feed(ex, 'ActionDealTile', msg_deal(0, '9p', 68))
    check('my_seat 仍为 3（不被别家覆盖）', ex.my_seat == 3, f'实际 {ex.my_seat}')
    check('手牌仍 13 张（别家的牌不进我手牌）', len(ex.current_hand) == 13,
          f'实际 {len(ex.current_hand)}')

    print('  -> 我（座位 3）打出 1m')
    feed(ex, 'ActionDiscardTile', msg_discard(3, '1m'))
    check('手牌 12 张', len(ex.current_hand) == 12, f'实际 {len(ex.current_hand)}')
    check('1m 只剩 1 张', ex.current_hand.count('1m') == 1,
          f"剩余 {ex.current_hand.count('1m')} 张")

    print('  -> 我（座位 3）摸到 5s')
    feed(ex, 'ActionDealTile', msg_deal(3, '5s', 67))
    check('手牌 13 张', len(ex.current_hand) == 13, f'实际 {len(ex.current_hand)}')
    check('5s 已加入手牌', '5s' in ex.current_hand)

    print('  -> 别家（座位 1）摸牌，tile 非空 = 3s')
    feed(ex, 'ActionDealTile', msg_deal(1, '3s', 66))
    check('my_seat 仍为 3', ex.my_seat == 3, f'实际 {ex.my_seat}')
    check('手牌仍 13 张', len(ex.current_hand) == 13, f'实际 {len(ex.current_hand)}')

    print('  -> 我（座位 3）打出 2z')
    feed(ex, 'ActionDiscardTile', msg_discard(3, '2z'))
    check('手牌 12 张', len(ex.current_hand) == 12, f'实际 {len(ex.current_hand)}')
    check('2z 只剩 1 张', ex.current_hand.count('2z') == 1,
          f"剩余 {ex.current_hand.count('2z')} 张")


def group_b_fallback():
    """兜底路径：没有 AuthGame 时，用首次带牌摸牌锁定座位，之后不再覆盖"""
    print('\n[组 B] 无 AuthGame 时的摸牌兜底 + 锁定')
    ex = MajsoulGameStateExtractor()

    feed(ex, 'ActionNewRound', msg_new_round(HAND13))
    check('初始 my_seat 未确认', ex.my_seat_confirmed is False)

    print('  -> 我（座位 2）摸牌 5s（首次带牌摸牌，触发兜底锁定）')
    feed(ex, 'ActionDealTile', msg_deal(2, '5s', 68))
    check('兜底锁定 my_seat = 2', ex.my_seat == 2, f'实际 {ex.my_seat}')
    check('手牌 14 张', len(ex.current_hand) == 14, f'实际 {len(ex.current_hand)}')

    print('  -> 别家（座位 2 之外的座位 0）摸牌 9p')
    feed(ex, 'ActionDealTile', msg_deal(0, '9p', 67))
    check('my_seat 仍为 2（锁定生效）', ex.my_seat == 2, f'实际 {ex.my_seat}')
    check('手牌仍 14 张', len(ex.current_hand) == 14, f'实际 {len(ex.current_hand)}')

    print('  -> 我（座位 2）打出 1m')
    feed(ex, 'ActionDiscardTile', msg_discard(2, '1m'))
    check('手牌 13 张', len(ex.current_hand) == 13, f'实际 {len(ex.current_hand)}')


def group_c_red_five():
    """红宝牌归一化：手里是 0m（红5万），出牌消息里可能是 0m 或 5m"""
    print('\n[组 C] 红宝牌归一化匹配')
    ex = MajsoulGameStateExtractor()
    hand = ['0m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s', '1z', '1z', '3z', '4z']
    feed(ex, 'ActionNewRound', msg_new_round(hand))
    feed(ex, 'ActionDealTile', msg_deal(0, '1s', 68))
    check('手牌 14 张', len(ex.current_hand) == 14, f'实际 {len(ex.current_hand)}')

    # 用普通 5m 的编码打出手里的红 5，应能通过归一化匹配移除
    feed(ex, 'ActionDiscardTile', msg_discard(0, '5m'))
    check('打出 5m 后手牌 13 张（归一化匹配到 0m）', len(ex.current_hand) == 13,
          f'实际 {len(ex.current_hand)}')
    check('红 5（0m）已被移除', '0m' not in ex.current_hand)


def group_d_reconnect():
    """断线重连（重新进游戏）：靠 ResSyncGame 的完整快照重建状态"""
    print('\n[组 D] 断线重连 / 重新进游戏，用快照恢复手牌')
    ex = MajsoulGameStateExtractor()
    check('重建前未初始化', ex.game_initialized is False)

    # 我坐 2 号位，已副露 1 组（碰 5z），手牌 9 张
    my_hand = ['2m', '3m', '4m', '6p', '7p', '1s', '2s', '3s', '1z']
    pon_5z = msg_fulu(1, ['5z', '5z', '5z'], [0, 2, 2])
    players = [
        msg_player_snapshot(25000, 0, 13, ['1m', '9m']),          # 座位0 舍牌2
        msg_player_snapshot(24000, 0, 13, ['2z']),                # 座位1 舍牌1
        msg_player_snapshot(26000, 0, 9, ['3p', '4p', '5p'], [pon_5z]),  # 座位2 = 我
        msg_player_snapshot(25000, 2, 13, ['7z']),                # 座位3 已立直
    ]
    snapshot = msg_snapshot(chang=0, ju=2, ben=1, index_player=2, left_tile_count=42,
                            hands=my_hand, doras=['8s'], liqibang=1, players=players)
    payload = msg_sync_response(snapshot)

    print('  -> 收到 ResSyncGame（含 GameSnapshot：座位2 手牌9张 已碰5z 本场1 供托1）')
    feed(ex, 'lq.FastTest.syncGame', payload, msg_type=MSG_RESPONSE)

    check('状态已初始化', ex.game_initialized is True)
    check('my_seat = 2（取自快照 index_player）', ex.my_seat == 2, f'实际 {ex.my_seat}')
    check('座位已锁定', ex.my_seat_confirmed is True)
    check('手牌 9 张', len(ex.current_hand) == 9, f'实际 {len(ex.current_hand)}')
    check('手牌内容正确', ex.current_hand == my_hand, f'实际 {ex.current_hand}')
    check('本场 = 1', ex.honba == 1, f'实际 {ex.honba}')
    check('供托 = 1', ex.riichi_sticks == 1, f'实际 {ex.riichi_sticks}')
    check('宝牌指示牌 = [8s]', ex.dora_indicators == ['8s'], f'实际 {ex.dora_indicators}')
    check('剩余牌 = 42', ex.left_tile_count == 42, f'实际 {ex.left_tile_count}')
    check('我的舍牌 3 张', len(ex.discards.get(2, [])) == 3,
          f"实际 {len(ex.discards.get(2, []))}")
    check('我的副露 1 组', len(ex.my_melds) == 1, f'实际 {len(ex.my_melds)}')
    check('座位3 已立直', ex.riichi_declared.get(3) is True)
    check('分数还原 4 家', len(ex.scores) == 4 and ex.scores[1] == 24000,
          f'实际 {ex.scores}')

    print('  -> 重建后继续出牌，验证移除生效')
    feed(ex, 'ActionDiscardTile', msg_discard(2, '2m'))
    check('出牌生效：手牌 8 张', len(ex.current_hand) == 8, f'实际 {len(ex.current_hand)}')

    print('  -> 重建后再来一条别家带牌摸牌，座位不得被覆盖')
    feed(ex, 'ActionDealTile', msg_deal(1, '9p', 41))
    check('my_seat 仍为 2', ex.my_seat == 2, f'实际 {ex.my_seat}')
    check('手牌仍 8 张', len(ex.current_hand) == 8, f'实际 {len(ex.current_hand)}')


def group_e_lazy_start():
    """先启动网页版进游戏、后点「启动抓取」：靠事件缓存回放补齐状态

    这是用户实际踩到的路径（2026-10-15）：
      拦截器在「启动网页版」时就被 MajsoulClientLauncher 创建，on_hand_data 是
      `lambda data: None` 这个空占位函数；而 _on_ws_frame 没有任何"是否已启动抓取"
      的判断，于是进对局时的 syncGame / 摸牌 / 出牌 全部被吞掉。
      等用户点「启动抓取」时新建的状态机是空的 —— 没有手牌、认不出座位，
      出牌判不出"是我自己打的"，手牌永远出不掉。
    """
    print('\n[组 E] 先启动网页版进游戏 → 后点启动抓取：事件缓存回放')
    # 「启动网页版」：拦截器带空占位回调创建（与 MajsoulClientLauncher 完全一致）
    interceptor = MajsoulInterceptor(
        on_hand_data=lambda data: None,   # 占位，后续由主程序替换
        on_status_change=lambda s: None,
    )

    def ws(frame):
        interceptor._on_ws_frame(frame, 'received')

    my_hand = ['2m', '3m', '4m', '6p', '7p', '1s', '2s', '3s', '1z', '1z', '5z', '5z', '7z']
    my_acc = 12345

    print('  -> 进对局：AuthGame 请求/响应 + syncGame 请求/响应到达，但回调是空占位')
    ws(frame_request(100, 'lq.FastTest.authGame', msg_auth_request(my_acc)))
    ws(frame_response(100, msg_auth_response([111, 222, my_acc, 333])))
    ws(frame_request(101, 'lq.FastTest.syncGame'))
    ws(frame_response(101, msg_sync_response(
        msg_snapshot(chang=0, ju=2, ben=0, index_player=2, left_tile_count=55,
                     hands=my_hand, doras=['8s'],
                     players=[msg_player_snapshot(25000, 0, 13, ['1m']),   # 座位0 舍牌1
                              msg_player_snapshot(25000, 0, 13, ['9p']),   # 座位1 舍牌1
                              msg_player_snapshot(25000, 0, 13, []),       # 座位2 = 我
                              msg_player_snapshot(25000, 0, 13, ['2z'])]))))# 座位3 舍牌1

    print('  -> 继续对局：我摸9p / 我打2m / 别家摸打……（同样被空回调吞掉）')
    ws(frame_notice('ActionDealTile', msg_deal(2, '9p', 54)))
    ws(frame_notice('ActionDiscardTile', msg_discard(2, '2m')))
    ws(frame_notice('ActionDealTile', msg_deal(0, '3m', 53)))
    ws(frame_notice('ActionDiscardTile', msg_discard(0, '3m')))

    check('事件已进缓存（5 条）', len(interceptor._event_cache) == 5,
          f'实际 {len(interceptor._event_cache)}')
    # 注：AuthGame 那 2 条被 sync 事件清掉了 —— 这是有意设计：GameSnapshot 已包含
    # 座位/手牌全量状态，早于 sync 的事件都是冗余的，回放时不必再看

    # 「启动抓取」：新建状态机 + 回放
    ex = MajsoulGameStateExtractor()
    check('新状态机为空（未初始化）', ex.game_initialized is False)

    replayed = interceptor.replay_cached_events(ex, callback=ex.process_message)
    check('回放 5 条事件', replayed == 5, f'实际 {replayed}')
    check('回放后状态已初始化', ex.game_initialized is True)
    check('回放后 my_seat = 2', ex.my_seat == 2, f'实际 {ex.my_seat}')
    check('回放后座位已锁定', ex.my_seat_confirmed is True)
    check('回放后手牌 13 张', len(ex.current_hand) == 13, f'实际 {len(ex.current_hand)}')
    check('2m 已被移除（我打出的那张）', '2m' not in ex.current_hand, f'实际 {ex.current_hand}')
    check('9p 已在手牌中（我摸到的那张）', '9p' in ex.current_hand)
    check('我的舍牌记录 1 张', len(ex.discards.get(2, [])) == 1,
          f"实际 {ex.discards.get(2)}")
    check('缓存已消费：再次回放返回 0', interceptor.replay_cached_events(ex) == 0)

    # 回放之后，实时链路必须照常工作（主程序在这里把回调换成真回调）
    print('  -> 「启动抓取」之后打出 7z —— 实时链路仍要能移除')
    ws(frame_notice('ActionDiscardTile', msg_discard(2, '7z')))
    check('实时出牌生效：手牌 12 张', len(ex.current_hand) == 12,
          f'实际 {len(ex.current_hand)}')
    check('7z 已被移除', '7z' not in ex.current_hand)

    # ── 另一种入口：正常开新局（没有 syncGame），座位靠"首次带牌摸牌"兜底识别 ──
    # 注：new_round 和 sync 一样是"状态基线"事件，出现时会清空此前缓存，
    #     所以 AuthGame 那些事件永远保留不下来（也不需要 —— 新局带完整起手牌）
    print('\n  [E2] 另一入口：新局（无 syncGame），座位靠兜底摸牌识别')
    interceptor2 = MajsoulInterceptor(
        on_hand_data=lambda data: None,
        on_status_change=lambda s: None,
    )

    def ws2(frame):
        interceptor2._on_ws_frame(frame, 'received')

    ws2(frame_request(200, 'lq.FastTest.authGame', msg_auth_request(my_acc)))
    ws2(frame_response(200, msg_auth_response([my_acc, 222, 333, 444])))
    check('E2 AuthGame 不进缓存（基线由 new_round/sync 提供，无需保留）',
          len(interceptor2._event_cache) == 0,
          f'实际 {len(interceptor2._event_cache)}')

    ws2(frame_notice('ActionNewRound', msg_new_round(HAND13)))
    check('E2 new_round 清空旧缓存', len(interceptor2._event_cache) == 1,
          f'实际 {len(interceptor2._event_cache)}')
    ws2(frame_notice('ActionDealTile', msg_deal(0, '5s', 68)))   # 我(座位0)摸牌
    ws2(frame_notice('ActionDiscardTile', msg_discard(0, '1m')))
    check('E2 最终缓存 3 条', len(interceptor2._event_cache) == 3,
          f'实际 {len(interceptor2._event_cache)}')

    ex2 = MajsoulGameStateExtractor()
    n2 = interceptor2.replay_cached_events(ex2, callback=ex2.process_message)
    check('E2 回放 3 条', n2 == 3, f'实际 {n2}')
    check('E2 兜底识别 my_seat = 0', ex2.my_seat == 0, f'实际 {ex2.my_seat}')
    check('E2 座位已锁定', ex2.my_seat_confirmed is True)
    check('E2 手牌 13 张（13 + 摸5s − 打1m）', len(ex2.current_hand) == 13,
          f'实际 {len(ex2.current_hand)}')
    check('E2 1m 被移除（只剩 1 张）', ex2.current_hand.count('1m') == 1,
          f"剩余 {ex2.current_hand.count('1m')} 张")
    check('E2 5s 已在手牌', '5s' in ex2.current_hand)


def group_f_restart():
    """停止 → 再启动抓取：状态机已有数据，必须跳过回放，否则出牌会重复生效"""
    print('\n[组 F] 停止 → 再启动抓取：守卫跳过回放，不重复扣牌')
    interceptor = MajsoulInterceptor(
        on_hand_data=lambda data: None,
        on_status_change=lambda s: None,
    )

    def ws(frame):
        interceptor._on_ws_frame(frame, 'received')

    ws(frame_notice('ActionNewRound', msg_new_round(HAND13)))
    ws(frame_notice('ActionDealTile', msg_deal(0, '5s', 68)))

    ex = MajsoulGameStateExtractor()
    n1 = interceptor.replay_cached_events(ex, callback=ex.process_message)
    check('首次启动抓取：回放 2 条', n1 == 2, f'实际 {n1}')
    check('手牌 14 张（13 + 摸到的 5s）', len(ex.current_hand) == 14,
          f'实际 {len(ex.current_hand)}')

    print('  -> 实时又走一条出牌（进缓存 + 直接交给新回调，只处理一次）')
    ws(frame_notice('ActionDiscardTile', msg_discard(0, '1m')))
    check('实时出牌：手牌 13 张', len(ex.current_hand) == 13,
          f'实际 {len(ex.current_hand)}')
    check('该出牌仍留在缓存里（1 条）', len(interceptor._event_cache) == 1,
          f'实际 {len(interceptor._event_cache)}')

    # 主程序守卫：状态机已有数据 → 不再回放，否则这 1 条会被第二次应用
    has_state = bool(ex.game_initialized or ex.current_hand)
    check('守卫判定为"已有状态"', has_state is True)
    if not has_state:
        interceptor.replay_cached_events(ex, callback=ex.process_message)
    check('跳过回放后手牌仍 13 张（未重复扣牌）', len(ex.current_hand) == 13,
          f'实际 {len(ex.current_hand)}')


class _FakePage:
    """假的 Playwright page：只实现 _drain_outbox 需要的方法"""

    def __init__(self, send_result=1):
        self.send_result = send_result
        self.evaluated = []      # 记录 evaluate 过的脚本/参数
        self.reloaded = 0

    def evaluate(self, script, arg=None):
        self.evaluated.append((script, arg))
        if '__mjWsSend' in script:
            return self.send_result
        return None

    def is_closed(self):
        return False

    def reload(self, **kwargs):
        self.reloaded += 1


def _make_interceptor(send_result=1):
    """造一个"浏览器已启动"的拦截器（不碰 Playwright）"""
    itc = MajsoulInterceptor(on_hand_data=lambda d: None, on_status_change=lambda s: None)
    itc._browser_launched = True
    itc._running = True
    itc._page = _FakePage(send_result)
    return itc


def group_g_active_sync():
    """「刷新手牌」真正重新抓取：注入 syncGame 请求 + 快照/动作回放"""
    print('\n[组 G] 主动同步（刷新手牌真正重新抓取）')

    # ---- G1：请求帧编码往返 ----
    from majsoul_interceptor import build_sync_game_frame, SYNC_GAME_METHOD
    import majsoul_interceptor as mi
    frame = build_sync_game_frame(0xFEED)
    parsed = mi.parse_majsoul_websocket_message(frame)
    check('G1 请求帧解析回 Request', parsed['msg_type'] == MSG_REQUEST, f"实际 {parsed.get('msg_type')}")
    # 线上方法名带前导点（.lq.FastTest.syncGame），解析器会把它去掉
    check('G1 方法名为 lq.FastTest.syncGame', parsed['method'] == SYNC_GAME_METHOD.lstrip('.'),
          f"实际 {parsed.get('method')}")
    check('G1 常量本身带前导点（与线上一致）', SYNC_GAME_METHOD.startswith('.lq.FastTest'))
    check('G1 请求编号 = 0xFEED', parsed['msg_index'] == 0xFEED, f"实际 {parsed.get('msg_index')}")
    inner = mi._parse_protobuf_fields(parsed['data'])
    check('G1 ReqSyncGame.round_id = "-1"', inner.get(1) == b'-1', f"实际 {inner.get(1)}")
    check('G1 ReqSyncGame.step = 1000000', mi._decode_uint32(inner.get(2, 0)) == 1000000,
          f"实际 {mi._decode_uint32(inner.get(2, 0))}")

    # ---- G2：request_game_sync 的状态机 pending -> sent ----
    itc = _make_interceptor()
    seq = itc.request_game_sync()
    check('G2 request_game_sync 返回序号', seq > 0, f'实际 {seq}')
    check('G2 状态 = pending', itc.get_sync_request_state(seq) == 'pending',
          f'实际 {itc.get_sync_request_state(seq)}')
    check('G2 队列里已有 1 件待办', itc._outbox.qsize() == 1)
    itc._drain_outbox()
    check('G2 发帧后状态 = sent', itc.get_sync_request_state(seq) == 'sent',
          f'实际 {itc.get_sync_request_state(seq)}')
    check('G2 页面 evaluate 收到了发送脚本',
          any('__mjWsSend' in s for s, _ in itc._page.evaluated))
    check('G2 页面 evaluate 收到的是 hex 帧',
          any(isinstance(a, list) and len(a) == 2 and a[0] == build_sync_game_frame(seq).hex()
              for _, a in itc._page.evaluated
              if isinstance(a, list)),
          '参数不是 [hex, urls]')

    # ---- G3：收到 ResSyncGame 后状态 -> responded ----
    itc._on_ws_frame(frame_response(seq, msg_sync_response(
        msg_snapshot(chang=0, ju=0, ben=0, index_player=0, left_tile_count=60,
                     hands=['1m', '2m', '3m'], doras=['8s'],
                     players=[msg_player_snapshot(25000, 0, 13, [])]))), 'received')
    check('G3 收到快照后状态 = responded', itc.get_sync_request_state(seq) == 'responded',
          f'实际 {itc.get_sync_request_state(seq)}')
    check('G3 快照事件进入事件缓存',
          any(e.get('type') == 'sync' for e in itc._event_cache))
    check('G3 对局连接 URL 被记住（无 URL 传入时不记）', isinstance(itc._game_ws_urls, set))

    # ---- G4：发不出去时状态 = failed ----
    itc2 = _make_interceptor(send_result=0)
    seq2 = itc2.request_game_sync()
    itc2._drain_outbox()
    check('G4 没有可用连接时状态 = failed', itc2.get_sync_request_state(seq2) == 'failed',
          f'实际 {itc2.get_sync_request_state(seq2)}')
    check('G4 失败后清理 pending_requests',
          (seq2 & 0xFFFF) not in itc2._pending_requests)

    # ---- G5：重载页面的限流 ----
    itc3 = _make_interceptor()
    r1 = itc3.reload_page_for_resync(min_interval=20.0)
    check('G5 首次重载返回序号', r1 > 0, f'实际 {r1}')
    r2 = itc3.reload_page_for_resync(min_interval=20.0)
    check('G5 20 秒内第二次重载被限流', r2 == 0, f'实际 {r2}')
    itc3._drain_outbox()
    check('G5 重载已真正执行', itc3._page.reloaded == 1, f'实际 {itc3._page.reloaded}')
    check('G5 重载后仍等快照（状态 pending）',
          itc3.get_sync_request_state(r1) == 'pending',
          f'实际 {itc3.get_sync_request_state(r1)}')
    check('G5 限流剩余时间在 (0, 20] 秒', 0 < itc3.reload_cooldown_remaining() <= 20.0,
          f'实际 {itc3.reload_cooldown_remaining()}')
    check('G5 传入 0 秒窗口时不再限流', itc3.reload_cooldown_remaining(min_interval=0.0) == 0.0)
    check('G5 重载后清空旧的对局连接 URL', itc3._game_ws_urls == set(),
          f'实际 {itc3._game_ws_urls}')

    # ---- G6：换新请求后，旧序号查询返回 stale ----
    itc4 = _make_interceptor()
    old_seq = itc4.request_game_sync()
    new_seq = itc4.reload_page_for_resync(min_interval=0.0)
    check('G6 新旧序号不同', old_seq != new_seq and new_seq > 0, f'{old_seq} / {new_seq}')
    check('G6 旧序号返回 stale', itc4.get_sync_request_state(old_seq) == 'stale',
          f'实际 {itc4.get_sync_request_state(old_seq)}')
    check('G6 新序号返回当前状态', itc4.get_sync_request_state(new_seq) == 'pending',
          f'实际 {itc4.get_sync_request_state(new_seq)}')
    check('G6 序号 0 返回 idle', itc4.get_sync_request_state(0) == 'idle')

    # ---- G7：JS 注入脚本具备关键能力 ----
    js = mi.WS_SEND_INIT_SCRIPT
    check('G7 注入脚本包装了 WebSocket', 'window.WebSocket = Patched' in js)
    check('G7 注入脚本提供发送函数', 'window.__mjWsSend' in js)
    check('G7 注入脚本支持按 URL 过滤', 'allow.indexOf(ws.url)' in js)
    check('G7 未知对局连接时限定同根域', "ws.url.indexOf(root)" in js)

    # ---- G8：快照 + actions 回放，把牌面推进到"现在" ----
    ex = MajsoulGameStateExtractor()
    # 快照给的是"开局那一眼"的手牌（13 张，含 2m）；真正的当前手牌要靠 actions 回放
    snap_hand = ['1m', '2m', '3m', '4m', '5m', '6p', '7p', '8p', '1s', '2s', '3s', '2z', '5z']
    cur_hand = ['1m', '3m', '4m', '5m', '6p', '7p', '8p', '1s', '2s', '3s', '2z', '5z', '9p']
    actions = [
        msg_action_prototype(0, 'ActionNewRound',
                             msg_new_round(snap_hand, ju=2, left_tile_count=69)),
        msg_action_prototype(1, 'ActionDealTile', msg_deal(2, '9p', 54)),
        msg_action_prototype(2, 'ActionDiscardTile', msg_discard(2, '2m')),
    ]
    players = [msg_player_snapshot(25000, 0, 13, []),
               msg_player_snapshot(25000, 0, 13, []),
               msg_player_snapshot(25000, 0, 13, ['2m']),   # 我（座位2）已打 2m
               msg_player_snapshot(25000, 0, 13, [])]
    snapshot = msg_snapshot(chang=0, ju=2, ben=0, index_player=2, left_tile_count=54,
                            hands=snap_hand, doras=['8s'], players=players)
    feed(ex, 'lq.FastTest.syncGame', msg_sync_response_full(snapshot, actions),
         msg_type=MSG_RESPONSE)
    check('G8 状态已初始化', ex.game_initialized is True)
    check('G8 my_seat = 2', ex.my_seat == 2, f'实际 {ex.my_seat}')
    check('G8 手牌已被回放到当前（13 张）', len(ex.current_hand) == 13,
          f'实际 {len(ex.current_hand)}: {ex.current_hand}')
    check('G8 当前手牌内容正确（摸9p 打2m）', sorted(ex.current_hand) == sorted(cur_hand),
          f'实际 {sorted(ex.current_hand)}')
    check('G8 我打出的 2m 已进舍牌', ex.discards.get(2) == ['2m'],
          f"实际 {ex.discards.get(2)}")
    check('G8 场况以快照为准（剩余54，不是回放的53）', ex.left_tile_count == 54,
          f'实际 {ex.left_tile_count}')
    check('G8 宝牌指示牌以快照为准', ex.dora_indicators == ['8s'],
          f'实际 {ex.dora_indicators}')

    # ---- G9：actions 不从开局开始 → 跳过回放，保持快照状态 ----
    ex2 = MajsoulGameStateExtractor()
    bad_actions = [msg_action_prototype(5, 'ActionDealTile', msg_deal(2, '9p', 54))]
    feed(ex2, 'lq.FastTest.syncGame', msg_sync_response_full(snapshot, bad_actions),
         msg_type=MSG_RESPONSE)
    check('G9 半截序列被跳过，手牌 = 快照值', len(ex2.current_hand) == 13,
          f'实际 {len(ex2.current_hand)}')
    check('G9 半截序列下 2m 仍在手牌里（没被错误回放）', '2m' in ex2.current_hand,
          f'实际 {ex2.current_hand}')

    # ---- G10：actions 数据是"加密"的也能救回来（自动探测） ----
    ex3 = MajsoulGameStateExtractor()
    from majsoul_interceptor import decode_action_bytes as _xor
    enc_actions = [
        msg_action_prototype(0, 'ActionNewRound', _xor(msg_new_round(snap_hand, ju=2))),
        msg_action_prototype(1, 'ActionDealTile', _xor(msg_deal(2, '9p', 54))),
        msg_action_prototype(2, 'ActionDiscardTile', _xor(msg_discard(2, '2m'))),
    ]
    feed(ex3, 'lq.FastTest.syncGame', msg_sync_response_full(snapshot, enc_actions),
         msg_type=MSG_RESPONSE)
    check('G10 加密 actions 自动探测后仍能回放', '2m' not in ex3.current_hand,
          f'实际 {ex3.current_hand}')

    # ---- G11：页面已关闭时排队请求被安全丢弃 ----
    itc5 = _make_interceptor()
    seq5 = itc5.request_game_sync()
    itc5._page = None            # 浏览器被用户关掉
    itc5._drain_outbox()         # 不得抛异常
    check('G11 页面关闭后状态 = failed', itc5.get_sync_request_state(seq5) == 'failed',
          f'实际 {itc5.get_sync_request_state(seq5)}')
    check('G11 队列已清空', itc5._outbox.qsize() == 0, f'实际 {itc5._outbox.qsize()}')

    # ---- G12：服务器【拒绝】syncGame（只回 error，不带快照）→ rejected ----
    # 这是"服务器认不认这个接口"的判定关键：如果服务器回了 error，
    # 说明接口名/信封都是对的，只是参数（round_id/step）被驳回
    itc6 = _make_interceptor()
    seq6 = itc6.request_game_sync()
    itc6._drain_outbox()
    itc6._on_ws_frame(frame_response(seq6, msg_sync_error_response(
        1002, '参数错误', '{"reason":"bad step"}')), 'received')
    check('G12 服务器拒绝后状态 = rejected',
          itc6.get_sync_request_state(seq6) == 'rejected',
          f'实际 {itc6.get_sync_request_state(seq6)}')
    err6 = itc6.get_sync_error()
    check('G12 get_sync_error 带回 code', err6.get('code') == 1002, f'实际 {err6}')
    check('G12 get_sync_error 带回 message', err6.get('message') == '参数错误', f'实际 {err6}')
    check('G12 get_sync_error 带回 json', err6.get('json') == '{"reason":"bad step"}',
          f'实际 {err6}')
    check('G12 拒绝时【不】产生 sync 快照事件',
          not any(e.get('type') == 'sync' for e in itc6._event_cache),
          f"事件: {[e.get('type') for e in itc6._event_cache]}")

    # ---- G13：错误响应会被标成 sync_error（不再假装成功） ----
    res_err = extract_game_data({
        'method': 'lq.FastTest.syncGame',
        'data': msg_sync_error_response(1004, '不在对局中'),
        'msg_type': MSG_RESPONSE,
    }) or {}
    check('G13 type = sync_error', res_err.get('type') == 'sync_error',
          f"实际 {res_err.get('type')}")
    check('G13 解析出 error_code', res_err.get('error_code') == 1004, f'实际 {res_err}')
    check('G13 解析出 error_message', res_err.get('error_message') == '不在对局中',
          f'实际 {res_err}')
    check('G13 没有被当成 game_restore', 'game_restore' not in res_err, f'实际 {res_err}')

    # ---- G14：正常成功响应仍解析出 step（ResSyncGame.step = 3） ----
    ok_payload = msg_sync_response(msg_snapshot(hands=['1m'])) + f_varint(3, 42)
    res_ok = extract_game_data({
        'method': 'lq.FastTest.syncGame',
        'data': ok_payload,
        'msg_type': MSG_RESPONSE,
    }) or {}
    check('G14 成功响应 type = sync', res_ok.get('type') == 'sync', f'实际 {res_ok.get("type")}')
    check('G14 成功响应解析出 step = 42', res_ok.get('step') == 42, f'实际 {res_ok}')
    check('G14 成功响应不带 error_code', 'error_code' not in res_ok, f'实际 {res_ok}')


_FIXTURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'test_fixtures')
_FIXTURE_BIGSYNC = os.path.join(_FIXTURE_DIR, 'syncgame_res_nosnapshot.hex')


def _load_hex_fixture(path):
    """读 .hex 夹具（'#' 开头是注释，其余是连续的 hex 串）"""
    if not os.path.exists(path):
        return None
    chunks = []
    with io.open(path, encoding='utf-8') as fp:
        for line in fp:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            chunks.append(line)
    try:
        return bytes.fromhex(''.join(chunks))
    except ValueError:
        return None


def group_j_no_snapshot_restore():
    """【2026-10-15 实测根因】服务器对 syncGame 只回 actions、不回 snapshot

    用 diag_syncgame.py 抓到的真实响应（1532 字节）当夹具，钉死两件事：
      1) packed repeated int32（scores）必须整段解出来，否则 player_count 算成 1，
         座位 1/2/3 的舍牌回放全部 KeyError，手牌只增不减；
      2) 没有 snapshot 时也要能按 actions 从开局重建 —— 以前这里直接 return None，
         表现为"服务器回了包、界面却刷不出手牌"。
    """
    print('\n[组 J] SyncGame 无快照（纯 actions）重建 —— 真实服务器响应夹具')

    from majsoul_interceptor import (                       # noqa: E402
        _decode_int32_list,
        _sniff_my_seat_from_actions,
    )

    # ---- J1~J4：packed / 非打包 / 负分 三种 repeated int32 编码 ----
    packed = bytes.fromhex('a8c301' * 4)                    # field 6 = 32 0c + 4×25000
    check('J1 packed scores 整段解出 4 个数', _decode_int32_list(packed) == [25000] * 4,
          f'实际 {_decode_int32_list(packed)}')
    check('J1 非打包（重复字段）仍然可用',
          _decode_int32_list([25000, 25000, 25000, 25000]) == [25000] * 4)
    neg = _varint((1 << 64) - 25000)                        # int32 负数线上是 64 位补码
    check('J2 packed 里的负分按 int32 还原', _decode_int32_list(neg) == [-25000],
          f'实际 {_decode_int32_list(neg)}')
    check('J3 空 bytes 不会炸', _decode_int32_list(b'') == [], f'实际 {_decode_int32_list(b"")}')
    check('J4 单值 bytes 仍按旧行为处理', _decode_int32_list(bytes([0x80, 0x02])) == [256],
          f'实际 {_decode_int32_list(bytes([0x80, 0x02]))}')

    # ---- J5：真实响应夹具 ----
    raw = _load_hex_fixture(_FIXTURE_BIGSYNC)
    if raw is None:
        check('J5 真实响应夹具存在', False,
              f'缺 {_FIXTURE_BIGSYNC}；请用 diag_syncgame.py 重新抓一份')
        return
    check('J5 夹具是 1532 字节的 Response 帧',
          len(raw) == 1532 and raw[:1] == b'\x03', f'实际 {len(raw)} 字节, 首字节 {raw[:1]!r}')

    parsed = parse_majsoul_websocket_message(raw)
    parsed['method'] = 'lq.FastTest.syncGame'   # Response 的 name 为空，靠 msg_index 反查
    gd = extract_game_data(parsed) or {}
    restore = gd.get('game_restore') or {}
    check('J5 type = sync', gd.get('type') == 'sync', f"实际 {gd.get('type')}")
    check('J5 GameRestore 里【没有】snapshot（这就是根因）', 'snapshot' not in restore,
          f'实际键 {sorted(restore.keys())}')
    check('J5 但带 36 条 actions', restore.get('action_count') == 36,
          f"实际 {restore.get('action_count')}")

    # ---- J6：不依赖 AuthGame 的座位预判 ----
    seat = _sniff_my_seat_from_actions(restore.get('actions') or [])
    check('J6 从 actions 预判出座位 = 1', seat == 1, f'实际 {seat}')

    # ---- J7~J13：走状态机，验证重建结果 ----
    ex = MajsoulGameStateExtractor()
    logs = []
    ex._log = lambda msg, level='INFO': logs.append((level, msg))
    summary = ex.process_message(gd)

    check('J7 对局已初始化（以前这里是 False）', ex.game_initialized is True)
    check('J7 返回了状态摘要', isinstance(summary, dict) and bool(summary.get('hand')),
          f'实际 {summary}')
    check('J8 手牌 14 张', len(ex.current_hand) == 14, f'实际 {len(ex.current_hand)}')
    expect_hand = ['2p', '5p', '9m', '4s', '4p', '8s', '3p', '4p', '5s', '5p',
                   '8s', '9m', '1p', '4s']
    check('J8 手牌内容与"起手13−我打4+我摸5"逐张吻合',
          sorted(ex.current_hand) == sorted(expect_hand),
          f'实际 {sorted(ex.current_hand)}')
    check('J9 my_seat = 1（南家）', ex.my_seat == 1, f'实际 {ex.my_seat}')
    check('J10 player_count = 4', ex.player_count == 4, f'实际 {ex.player_count}')
    check('J10 四家分数都解出来了 = 25000',
          ex.scores == [25000] * 4, f'实际 {ex.scores}')
    expect_discards = {0: ['2z', '9p', '6z', '9s', '2z'],      # 庄家先打，多一张
                       1: ['1s', '1m', '3m', '1z'],
                       2: ['9m', '9p', '3z', '9s'],
                       3: ['2z', '3z', '1z', '1s']}
    check('J11 四家舍牌全部回放出来（以前座位1/2/3 直接 KeyError）',
          {k: list(v) for k, v in ex.discards.items()} == expect_discards,
          f"实际 { {k: list(v) for k, v in ex.discards.items()} }")
    check('J11 回放期间没有任何动作失败',
          not any('失败' in m for _, m in logs),
          f'实际 {[m for _, m in logs if "失败" in m]}')
    check('J11 我(座位1)的舍牌正确', ex.discards.get(1) == ['1s', '1m', '3m', '1z'],
          f"实际 {ex.discards.get(1)}")
    check('J12 宝牌指示牌 = 9m', ex.dora_indicators == ['9m'], f'实际 {ex.dora_indicators}')
    check('J12 剩余牌数 = 52', ex.left_tile_count == 52, f'实际 {ex.left_tile_count}')
    check('J13 开局没有"出牌移除失败"告警（座位预判生效）',
          not any('出牌移除失败' in m for _, m in logs),
          f'实际 {[m for _, m in logs if "移除失败" in m]}')
    check('J13 日志说明走了无快照重建',
          any('未带快照' in m for _, m in logs), f'实际 {[m for _, m in logs][:3]}')


_GUI_MOD_CACHE = {}


def _load_gui_module():
    """加载主程序模块（带缓存，避免重复 exec 拖慢测试）"""
    if 'mod' in _GUI_MOD_CACHE:
        return _GUI_MOD_CACHE['mod']
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location(
        'zsmj_enhanced_for_test', os.path.join(here, '日麻记牌器增强版.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _GUI_MOD_CACHE['mod'] = mod
    return mod


def group_h_refresh_layers():
    """主程序「刷新手牌」的策略：先同步（含一次重试）→ 默认不重载，只本地重绘

    2026-10-15 用户反馈"点刷新手牌直接就要重新进游戏了" → 重载页面改成**用户显式勾选**
    才允许的最后手段；默认行为是"尽力向服务器要一次快照，要不到就按本地状态重绘"。
    """
    print('\n[组 H] 刷新手牌策略（主程序层）')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    class _FakeRoot:
        def after(self, _delay, fn):
            fn()       # 立即执行，把"轮询"变成同步

        def after_cancel(self, _job):
            pass

    class _FakeTime:
        def __init__(self):
            self.t = 1000.0

        def time(self):
            self.t += 1.0      # 每次读表都前进 1 秒 → 超时分支能快速跑到
            return self.t

    class _FakeVar:
        def __init__(self, value=False):
            self._v = value

        def get(self):
            return self._v

    class _FakeInterceptor:
        def __init__(self, seq, state='sent', states=None, reload_seq=0, sync_error=None):
            self.seq = seq
            self.state = state
            self.states = list(states) if states else None   # 依次弹出，用完用 state 兜底
            self.reload_seq = reload_seq
            self.reload_calls = 0
            self.sync_calls = 0
            self.sync_error = dict(sync_error or {})

        def is_connected(self):
            return True

        def request_game_sync(self):
            self.sync_calls += 1
            return self.seq

        def get_sync_request_state(self, _seq):
            if self.states:
                return self.states.pop(0)
            return self.state

        def get_sync_error(self):
            return dict(self.sync_error)

        def reload_page_for_resync(self):
            self.reload_calls += 1
            return self.reload_seq

    def _make_gui(interceptor, allow_reload=False):
        gui = GUI.__new__(GUI)
        gui.majsoul_interceptor = interceptor
        gui.mini_overlay = None
        gui.root = _FakeRoot()
        gui.logs = []
        gui.applied = []
        gui.allow_page_reload_var = _FakeVar(allow_reload)
        gui._update_work_log = lambda msg: gui.logs.append(msg)
        gui._apply_majsoul_state_to_ui = lambda **kw: gui.applied.append(kw)
        return gui

    real_time = mod.time
    try:
        # H1 成功路径：服务器回传快照（一次等待后即到）
        mod.time = _FakeTime()
        itc = _FakeInterceptor(seq=7, states=['sent', 'responded'])
        gui = _make_gui(itc)
        gui._refresh_hand_from_majsoul()
        check('H1 发起了主动同步请求', itc.sync_calls == 1, f'实际 {itc.sync_calls}')
        check('H1 未触发页面重载', itc.reload_calls == 0, f'实际 {itc.reload_calls}')
        check('H1 先本地重绘一次（force），拿到快照后再幂等重绘一次',
              gui.applied == [{'force': True}, {}], f'实际 {gui.applied}')
        check('H1 日志报"已重新抓取到全量快照"',
              any('已从服务器重新抓取到全量快照' in m for m in gui.logs), f'实际 {gui.logs}')

        # H2 同步迟迟不回 → 自动【重试一次】，重试后拿到快照；仍然不重载页面
        mod.time = _FakeTime()
        itc = _FakeInterceptor(seq=8, state='responded',
                               states=['sent', 'sent', 'sent'])
        gui = _make_gui(itc)
        gui._refresh_hand_from_majsoul()
        check('H2 超时后重试了一次同步', itc.sync_calls == 2, f'实际 {itc.sync_calls}')
        check('H2 重试后拿到快照，未重载页面', itc.reload_calls == 0, f'实际 {itc.reload_calls}')
        check('H2 重试后重绘一次', gui.applied == [{'force': True}, {}], f'实际 {gui.applied}')
        check('H2 日志提示正在重试', any('正在重试一次' in m for m in gui.logs),
              f'实际 {gui.logs}')

        # H3 请求发不出去（页面里没有对局连接）→ 默认不重载，本地重绘 + 说明原因
        mod.time = _FakeTime()
        itc = _FakeInterceptor(seq=10, state='failed', reload_seq=0)
        gui = _make_gui(itc)
        gui._refresh_hand_from_majsoul()
        check('H3 不发起重试（failed 状态重试无意义）', itc.sync_calls == 1,
              f'实际 {itc.sync_calls}')
        check('H3 默认不重载页面', itc.reload_calls == 0, f'实际 {itc.reload_calls}')
        check('H3 退回本地重绘', gui.applied == [{'force': True}], f'实际 {gui.applied}')
        check('H3 日志说明已按本地状态重绘',
              any('已按本地状态重绘' in m for m in gui.logs), f'实际 {gui.logs}')

        # H4 未连接时直接提示，不发请求
        mod.time = _FakeTime()
        itc = _FakeInterceptor(seq=11)
        itc.is_connected = lambda: False
        gui = _make_gui(itc)
        gui._refresh_hand_from_majsoul()
        check('H4 未连接时不发同步请求', itc.sync_calls == 0, f'实际 {itc.sync_calls}')
        check('H4 未连接时不重绘', gui.applied == [], f'实际 {gui.applied}')
        check('H4 日志提示先启动抓取', any('抓取未连接' in m for m in gui.logs),
              f'实际 {gui.logs}')

        # H5 用户显式勾选"允许重载页面"后，超时才走重载（并且重载后能拿到快照）
        mod.time = _FakeTime()
        itc = _FakeInterceptor(seq=12, state='responded', reload_seq=99,
                               states=['failed', 'failed', 'failed'])
        gui = _make_gui(itc, allow_reload=True)
        gui._refresh_hand_from_majsoul()
        check('H5 勾选后才会重载页面', itc.reload_calls == 1, f'实际 {itc.reload_calls}')
        check('H5 日志提示正在重载', any('正在重载雀魂页面' in m for m in gui.logs),
              f'实际 {gui.logs}')
        check('H5 重载后拿到快照并重绘', gui.applied == [{'force': True}, {}],
              f'实际 {gui.applied}')

        # H6 服务器【拒绝】同步请求（只回 error）→ 明确告诉用户"接口是认的，是参数不对"
        #    这是"服务器到底认不认 .lq.FastTest.syncGame"的可操作判定路径：
        #    rejected = 接口存在且被受理（有应答），只是参数被驳回 → 我们改编码即可
        mod.time = _FakeTime()
        itc = _FakeInterceptor(seq=13, state='rejected',
                               sync_error={'code': 1002, 'message': '参数错误',
                                           'json': '{"reason":"bad step"}'})
        gui = _make_gui(itc)
        gui._refresh_hand_from_majsoul()
        check('H6 拒绝时不重试（重试同样的参数没意义）', itc.sync_calls == 1,
              f'实际 {itc.sync_calls}')
        check('H6 拒绝时不重载页面', itc.reload_calls == 0, f'实际 {itc.reload_calls}')
        check('H6 日志明确写出"拒绝了"', any('拒绝了' in m for m in gui.logs),
              f'实际 {gui.logs}')
        check('H6 日志带上 error code', any('1002' in m for m in gui.logs), f'实际 {gui.logs}')
        check('H6 日志带上 error message', any('参数错误' in m for m in gui.logs),
              f'实际 {gui.logs}')
        check('H6 日志带上 error json', any('bad step' in m for m in gui.logs),
              f'实际 {gui.logs}')
        check('H6 日志给出"接口是认的"结论', any('服务器【认】' in m for m in gui.logs),
              f'实际 {gui.logs}')
        check('H6 拒绝路径下只做了一次本地重绘', gui.applied == [{'force': True}],
              f'实际 {gui.applied}')

        # H7 服务器拒绝事件要【实时】写进日志（用户不用等手动刷新才知道）
        #    这条是"怎么看服务器认不认"最省事的入口：日志区直接给出答案
        gui = _make_gui(None)
        gui.majsoul_game_state = None
        gui.current_dora_indicators = []
        gui._process_majsoul_data({'type': 'sync_error',
                                   'method': 'lq.FastTest.syncGame',
                                   'error_code': 1002,
                                   'error_message': '参数错误',
                                   'error_json': '{"reason":"bad step"}'})
        check('H7 拒绝事件实时写入日志',
              any('拒绝了主动同步请求' in m for m in gui.logs), f'实际 {gui.logs}')
        check('H7 日志含 error code', any('1002' in m for m in gui.logs), f'实际 {gui.logs}')
        check('H7 日志含 error message', any('参数错误' in m for m in gui.logs),
              f'实际 {gui.logs}')
        check('H7 日志点明"接口是认的"',
              any('是【认】的' in m for m in gui.logs), f'实际 {gui.logs}')
    finally:
        mod.time = real_time


def group_i_meld_alert():
    """碰杠吃闪烁提醒：只要可吃/碰/杠就【持续闪】，且不能被分析结果顶掉

    用户 2026-10-15 反馈（本文档最重要的回归点）：
      "别人出的牌我可以吃碰杠还是没有闪烁提醒，而且是推荐吃碰杠才闪烁，
        不推荐就只是亮一点提示"
    """
    print('\n[组 I] 碰杠吃闪烁提醒（持续闪、不推荐也闪、不被分析顶掉）')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    import tkinter as tk

    class _FakeLabel:
        def __init__(self):
            self.kw = {}

        def config(self, **kw):
            self.kw.update(kw)

    class _FakeText:
        def __init__(self):
            self.content = ''

        def config(self, **_kw):
            pass

        def delete(self, *_a):
            self.content = ''

        def insert(self, index, text, _tag=None):
            if str(index) == '1.0':
                self.content = text + self.content
            else:
                self.content = self.content + text

        def get(self, *_a):
            return self.content

        def tag_config(self, *_a, **_kw):
            pass

    class _FakeRoot:
        def __init__(self, auto_run=True):
            self.auto_run = auto_run
            self.jobs = []

        def after(self, delay, fn):
            self.jobs.append((delay, fn))
            if self.auto_run:
                fn()          # 立即执行，方便把"轮询"跑完
            return len(self.jobs)

        def after_cancel(self, _job):
            pass

    class _FakeOverlay:
        def __init__(self):
            self.rec_highlight_lbl = _FakeLabel()
            self.rec_text = _FakeText()

        def is_visible(self):
            return True

        def update_log(self, _msg):
            pass

        def update_hand(self, _tiles, _melds=None):
            pass

    def _make_alert_gui(auto_run=False):
        # 注意：闪烁是"自己给自己排下一帧"的循环，auto_run=True 会无限递归，
        # 所以默认只记录排期不执行，测试里按需手动 tick。
        gui = GUI.__new__(GUI)
        gui.root = _FakeRoot(auto_run=auto_run)
        gui.rec_highlight_lbl = _FakeLabel()
        gui.rec_text = _FakeText()
        gui.mini_overlay = _FakeOverlay()
        gui.logs = []
        gui._update_work_log = lambda msg: gui.logs.append(msg)
        gui._meld_alert = None
        gui._meld_alert_ttl = 9.0
        gui._meld_alert_blink = 0
        gui._meld_alert_running = False
        gui._meld_alert_job = None
        return gui

    class _FakeTurnManager:
        player_wind = '东'

        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south', 'opposite': 'west', 'prev': 'north'}

    def _make_discard_gui(advice, my_seat=2):
        """构造一个只够跑 discard 分支的假 GUI（分析函数直接打桩）"""
        gui = _make_alert_gui()
        gui.majsoul_game_state = None       # 走 state_update=None 的支路
        gui.turn_manager = _FakeTurnManager()
        gui.player_count = 4
        gui.is_sanma = False
        gui._get_my_abs_seat_num = lambda: my_seat
        gui._build_abs_to_relative_seat_map = lambda: {0: 'west', 1: 'north', 2: 'east', 3: 'south'}
        gui.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        gui.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        gui.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        gui._analyze_meld_opportunities = (
            lambda _tile, _seat: list(advice) if advice is not None else [])
        gui._update_other_players_display = lambda: None     # 牌河渲染与本次断言无关
        return gui

    # ---- I1 登记提醒后进入"持续闪烁"状态，主窗口+浮窗一起点亮 ----
    gui = _make_alert_gui()
    gui._set_meld_alert('🔔 可碰 5筒', 1, recommended=True)
    check('I1 提醒处于活跃状态', gui._meld_alert_active() is True)
    check('I1 主窗口大字点亮为碰杠吃提醒',
          gui.rec_highlight_lbl.kw.get('text', '').startswith('✅推荐 可碰 5筒'),
          f"实际 {gui.rec_highlight_lbl.kw.get('text')!r}")
    check('I1 浮窗大字同步点亮',
          gui.mini_overlay.rec_highlight_lbl.kw.get('text', '').startswith('✅推荐 可碰 5筒'),
          f"实际 {gui.mini_overlay.rec_highlight_lbl.kw.get('text')!r}")
    # 2026-10-15 补：推荐标记必须【前置】—— 大字位宽度有限，
    # 标记放末尾会被截断，用户就看不出"到底推不推荐"。
    check('I1 标记位于最前（截断也不丢）',
          gui.rec_highlight_lbl.kw.get('text', '').index('✅') == 0,
          f"实际 {gui.rec_highlight_lbl.kw.get('text')!r}")

    # ---- I2 关键回归：分析完成时的 _stop_meld_flash() 不能顶掉提醒 ----
    gui._stop_meld_flash()
    check('I2 分析完成不会顶掉进行中的提醒', gui._meld_alert_active() is True)
    check('I2 大字仍是碰杠吃提醒',
          '可碰 5筒' in gui.rec_highlight_lbl.kw.get('text', '')
          and gui.rec_highlight_lbl.kw.get('text', '').startswith('✅推荐'),
          f"实际 {gui.rec_highlight_lbl.kw.get('text')!r}")
    check('I2 浮窗大字也没被顶掉',
          '可碰 5筒' in gui.mini_overlay.rec_highlight_lbl.kw.get('text', ''))

    # ---- I3 需要强制收起时才收（换局/离场等） ----
    gui._stop_meld_flash(force=True)
    check('I3 force 可以收起提醒', gui._meld_alert_active() is False)
    check('I3 大字恢复成等待文案',
          gui.rec_highlight_lbl.kw.get('text') == GUI._MELD_IDLE_TEXT_MAIN,
          f"实际 {gui.rec_highlight_lbl.kw.get('text')!r}")

    # ---- I4 不推荐也要闪（只改配色/频率） ----
    gui_r = _make_alert_gui(auto_run=False)
    gui_r._set_meld_alert('🔔 可碰 5筒', 1, recommended=True)
    check('I4 推荐时用快速闪烁',
          gui_r.root.jobs and gui_r.root.jobs[-1][0] == GUI._MELD_BLINK_FAST_MS,
          f'实际 {gui_r.root.jobs[-1][0] if gui_r.root.jobs else None}')
    gui_n = _make_alert_gui(auto_run=False)
    gui_n._set_meld_alert('🔔 可碰 5筒', 1, recommended=False)
    check('I4 不推荐时同样处于闪烁状态（不是只亮一下）',
          gui_n._meld_alert_active() is True)
    check('I4 不推荐时用慢速闪烁（仍在闪）',
          gui_n.root.jobs and gui_n.root.jobs[-1][0] == GUI._MELD_BLINK_SLOW_MS,
          f'实际 {gui_n.root.jobs[-1][0] if gui_n.root.jobs else None}')
    check('I4 不推荐时大字带 ⚠️ 标记',
          '⚠️' in gui_n.rec_highlight_lbl.kw.get('text', ''),
          f"实际 {gui_n.rec_highlight_lbl.kw.get('text')!r}")
    check('I4 推荐时大字带 ✅ 标记',
          '✅' in gui_r.rec_highlight_lbl.kw.get('text', ''),
          f"实际 {gui_r.rec_highlight_lbl.kw.get('text')!r}")
    fg_rec, _ = GUI._meld_alert_style(1, True, True)
    fg_non, _ = GUI._meld_alert_style(1, False, True)
    check('I4 推荐/不推荐的配色不同', fg_rec != fg_non, f'{fg_rec} vs {fg_non}')

    # ---- I5 TTL 到期自动收起 ----
    class _FakeTimeMod:
        def __init__(self):
            self.t = 1000.0

        def time(self):
            return self.t

    real_time = mod.time
    try:
        mod.time = _FakeTimeMod()
        gui5 = _make_alert_gui(auto_run=False)
        gui5._set_meld_alert('🔔 可碰 5筒', 1, True, ttl=5)
        check('I5 到期前仍活跃', gui5._meld_alert_active() is True)
        mod.time.t = 1000.0 + 6.0
        check('I5 到期后不再活跃', gui5._meld_alert_active() is False)
        gui5._meld_alert_tick()
        check('I5 到期后 tick 自动收起', gui5._meld_alert is None,
              f'实际 {gui5._meld_alert!r}')

        # ---- I6 集成：别家出牌 → 有对子（不推荐）→ 也会建立闪烁提醒 ----
        advice = ['🔔 可碰: 5筒（手中2张，北家刚出）→ ⚠️ 客风牌，碰后无役（需做断幺九等）']
        g6 = _make_discard_gui(advice)
        g6._process_majsoul_data({'type': 'discard', 'seat': 1, 'tile': '5p',
                                  'tile_str': '5筒'})
        check('I6 别家出牌后可碰 → 建立提醒',
              g6._meld_alert_active() is True, f'实际 {g6._meld_alert!r}')
        check('I6 不推荐（无 ✅）时也建立提醒 → recommended=False',
              g6._meld_alert and g6._meld_alert['recommended'] is False,
              f"实际 {g6._meld_alert and g6._meld_alert.get('recommended')}")
        check('I6 大字点亮为可碰提示（⚠️ 前置，一眼可见"不推荐"）',
              g6.rec_highlight_lbl.kw.get('text', '').startswith('⚠️不推荐 可碰 5筒'),
              f"实际 {g6.rec_highlight_lbl.kw.get('text')!r}")
        # 吃的多组合必须被压缩（"可吃: 5筒 → 678m | 789m" → "可吃 5筒 → 678m等"），
        # 否则大字位超宽，正好把推荐标记挤出可视区。
        check('I6 大字文案很短（<= 16 字，不会被裁掉标记）',
              len(g6.rec_highlight_lbl.kw.get('text', '')) <= 16,
              f"实际 {len(g6.rec_highlight_lbl.kw.get('text', ''))} 字: "
              f"{g6.rec_highlight_lbl.kw.get('text')!r}")
        g6._stop_meld_flash()      # 模拟随后分析线程跑完
        check('I6 随后分析完成，提醒仍然在闪',
              g6._meld_alert_active() is True)

        # ---- I6b 吃的多组合被压缩（否则大字位超宽把标记挤掉） ----
        advice_chi = ['🔔 可吃: 5筒 → 678m | 789m（北家刚出）→ ⚠️ 副露后丧失门清（1翻）']
        g6b = _make_discard_gui(advice_chi)
        g6b._process_majsoul_data({'type': 'discard', 'seat': 1, 'tile': '5p',
                                   'tile_str': '5筒'})
        t6b = g6b.rec_highlight_lbl.kw.get('text', '')
        check('I6b 吃的多组合压缩为"…等"（不再列全）',
              '等' in t6b and '|' not in t6b, f"实际 {t6b!r}")
        check('I6b 标记仍在最前', t6b.startswith('⚠️不推荐'), f"实际 {t6b!r}")

        # ---- I7 推荐的碰（含 ✅）→ recommended=True ----
        advice2 = ['🔔 可碰: 5筒（手中2张，北家刚出）→ ✅ 场风/自风役牌，碰后确定有役！']
        g7 = _make_discard_gui(advice2)
        g7._process_majsoul_data({'type': 'discard', 'seat': 1, 'tile': '5p',
                                  'tile_str': '5筒'})
        check('I7 推荐（含 ✅）时 recommended=True',
              g7._meld_alert and g7._meld_alert['recommended'] is True,
              f"实际 {g7._meld_alert and g7._meld_alert.get('recommended')}")
        check('I7 推荐时用快闪',
              g7.root.jobs and g7.root.jobs[-1][0] == GUI._MELD_BLINK_FAST_MS)

        # ---- I8 无可吃碰杠 → 不建立提醒 ----
        g8 = _make_discard_gui([])
        g8._set_meld_alert('🔔 可碰 1万', 1, True)      # 先留一条旧的
        g8._process_majsoul_data({'type': 'discard', 'seat': 1, 'tile': '9s',
                                  'tile_str': '9条'})
        check('I8 吃碰杠不了 → 提醒被收起', g8._meld_alert_active() is False)

        # ---- I9 自己出牌 → 提醒被收起 ----
        g9 = _make_discard_gui(advice, my_seat=2)
        g9._set_meld_alert('🔔 可碰 5筒', 1, False)
        g9._process_majsoul_data({'type': 'discard', 'seat': 2, 'tile': '1m',
                                  'tile_str': '1万'})
        check('I9 自己出牌后提醒被收起', g9._meld_alert_active() is False)

        # ---- I10 收浮窗时不能把主窗口已经设好的"👉打出: XX"顶掉 ----
        g10 = _make_alert_gui()
        g10.rec_highlight_lbl.config(text='👉打出: 3万', fg='#ff4444')
        g10._stop_mini_meld_flash()
        check('I10 浮窗收起不影响主窗口文案',
              g10.rec_highlight_lbl.kw.get('text') == '👉打出: 3万',
              f"实际 {g10.rec_highlight_lbl.kw.get('text')!r}")
        check('I10 浮窗大字位回到中性等待',
              g10.mini_overlay.rec_highlight_lbl.kw.get('text') == GUI._MELD_IDLE_TEXT_MINI,
              f"实际 {g10.mini_overlay.rec_highlight_lbl.kw.get('text')!r}")

        # ---- I11 自己碰/吃/杠完成后：旧提醒必须让位 + 触发"接下来打哪张" ----
        # 用户 2026-10-15 反馈："这个我吃碰杠完没有下一步推荐出的牌"。
        # 根因就是之前 meld 分支不清提醒 → 大字位一直被旧提醒占着，
        # show_result() 走"让位"分支，新的 👉打出: XX 画不上去。
        g11 = _make_discard_gui(advice, my_seat=2)
        g11.root = _FakeRoot(auto_run=True)     # 让兜底 after(80) 立刻跑
        g11._analysis_thread = None
        g11._last_hand_snapshot = None
        calls = []
        g11._smart_discard_analysis = lambda: calls.append(1)
        g11._min_tiles_for_analysis = lambda pos=None: 11
        g11.player_hands['east'] = [mod.MahjongTile('pin', 1)] * 11
        g11.player_melds['east'] = [{'tiles': [mod.MahjongTile('pin', 5)] * 3,
                                     'type': 'pon', 'is_ankan': False}]
        # 直接登记提醒（不用 _set_meld_alert —— 它会自排期闪烁，
        # 与 auto_run=True 的假 root 会无限递归）
        g11._meld_alert = {'text': '可碰 5筒', 'priority': 1,
                           'recommended': False,
                           'expires_at': mod.time.time() + 5}
        check('I11 前置：旧提醒是活跃的', g11._meld_alert_active() is True)
        g11._process_majsoul_data({'type': 'meld', 'seat': 2,
                                   'tiles': ['5p', '5p', '5p'],
                                   'tiles_str': '5筒 5筒 5筒'})
        check('I11 自己副露后旧提醒被收起（大字位腾出来）',
              g11._meld_alert_active() is False)
        check('I11 自己副露后触发了出牌分析（接下来打哪张）',
              len(calls) == 1, f'实际 {calls}')
    finally:
        mod.time = real_time


def group_k_gang_handling():
    """暗杠/加杠：加杠必须"升级"已有的碰（不能重复计入副露）；暗杠从暗手移除 3 张"""
    print('\n[组 K] 暗杠 / 加杠（副露不重复计数 + 暗手移除张数）')
    ex = MajsoulGameStateExtractor()
    ex.my_seat = 0
    ex.my_seat_confirmed = True

    # 13 张：5m×2 + 123m + 456p + 78s + 3z×3
    hand = ['5m', '5m', '1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s',
            '3z', '3z', '3z']
    feed(ex, 'ActionNewRound', msg_new_round(hand))
    check('起手 13 张', len(ex.current_hand) == 13, f'实际 {len(ex.current_hand)}')
    check('起手无副露', len(ex.my_melds) == 0, f'实际 {len(ex.my_melds)}')

    print('  -> 碰 5m（ActionChiPengGang type=1）')
    feed(ex, 'ActionChiPengGang', msg_chi_peng_gang(0, 1, ['5m', '5m', '5m'], [1, 0, 0]))
    check('碰后 my_melds = 1 组', len(ex.my_melds) == 1, f'实际 {len(ex.my_melds)}')
    check('碰后手牌 11 张（暗手移除 2 张 5m）', len(ex.current_hand) == 11,
          f'实际 {len(ex.current_hand)}')
    check('手里 5m 清空', ex.current_hand.count('5m') == 0,
          f"剩余 {ex.current_hand.count('5m')}")

    print('  -> 摸到第 3 张 5m')
    feed(ex, 'ActionDealTile', msg_deal(0, '5m', 60))
    check('摸牌后手牌 12 张', len(ex.current_hand) == 12, f'实际 {len(ex.current_hand)}')
    check('手里有 1 张 5m', ex.current_hand.count('5m') == 1,
          f"实际 {ex.current_hand.count('5m')}")

    print('  -> 加杠 5m（ActionAnGangAddGang type=2 = kakan）   [关键场景]')
    feed(ex, 'ActionAnGangAddGang', msg_angang_addgang(0, 2, '5m'))
    check('加杠后 my_melds 仍为 1 组（升级，不是新增）', len(ex.my_melds) == 1,
          f'实际 {len(ex.my_melds)}')
    check('该组副露升级为 4 张', len(ex.my_melds[0].get('tiles', [])) == 4,
          f"实际 {len(ex.my_melds[0].get('tiles', []))}")
    check('all_melds 也是 1 组（不重复计数）', len(ex.all_melds.get(0, [])) == 1,
          f"实际 {len(ex.all_melds.get(0, []))}")
    check('加杠从暗手移除 1 张', len(ex.current_hand) == 11,
          f'实际 {len(ex.current_hand)}')

    print('  -> 暗杠 3z（ActionAnGangAddGang type=3 = ankan）   [关键场景]')
    feed(ex, 'ActionAnGangAddGang', msg_angang_addgang(0, 3, '3z'))
    check('暗杠后 my_melds = 2 组', len(ex.my_melds) == 2, f'实际 {len(ex.my_melds)}')
    check('暗杠从暗手移除 3 张', len(ex.current_hand) == 8,
          f'实际 {len(ex.current_hand)}')
    check('手里 3z 清空', ex.current_hand.count('3z') == 0,
          f"剩余 {ex.current_hand.count('3z')}")

    print('  -> 别家（座位 2）暗杠 7s，不应影响我的手牌')
    hand_before = len(ex.current_hand)
    feed(ex, 'ActionAnGangAddGang', msg_angang_addgang(2, 3, '7s'))
    check('别家暗杠不进我的手牌', len(ex.current_hand) == hand_before,
          f'实际 {len(ex.current_hand)}')
    check('别家暗杠记入 all_melds[2]', len(ex.all_melds.get(2, [])) == 1,
          f"实际 {len(ex.all_melds.get(2, []))}")


def group_l_new_game_seat_lock():
    """换对局：东1局释放上一局的座位锁定；座位未确认时不得把别家动作当自己的"""
    print('\n[组 L] 换对局释放座位锁定 + 未确认座位不误删')

    # ---- L1：跨对局的座位锁定必须释放，之后由首次摸牌重新确认 ----
    ex = MajsoulGameStateExtractor()
    my_acc = 12345
    feed(ex, 'lq.FastTest.authGame', msg_auth_request(my_acc), msg_type=MSG_REQUEST)
    feed(ex, 'lq.FastTest.authGame', msg_auth_response([111, 222, my_acc, 444]),
         msg_type=MSG_RESPONSE)
    check('L1 对局A：AuthGame 锚定座位 2 并锁定',
          ex.my_seat == 2 and ex.my_seat_confirmed is True,
          f'实际 seat={ex.my_seat} confirmed={ex.my_seat_confirmed}')

    feed(ex, 'ActionNewRound', msg_new_round(HAND13))          # A 局东1局
    check('L1 对局A 首局不释放（此前从未锁定过）', ex.my_seat_confirmed is True)
    feed(ex, 'ActionDealTile', msg_deal(2, '5s', 68))
    feed(ex, 'ActionDiscardTile', msg_discard(2, '1m'))
    check('L1 对局A 我摸打后手牌 13 张（13 + 摸5s − 打1m）',
          len(ex.current_hand) == 13, f'实际 {len(ex.current_hand)}')
    check('L1 对局A 打出的 1m 已移除（只剩 1 张）',
          ex.current_hand.count('1m') == 1,
          f"剩余 {ex.current_hand.count('1m')}")

    print('  -> 换对局：新的东1局（chang=0, ju=0）   [关键场景]')
    feed(ex, 'ActionNewRound', msg_new_round(HAND13))          # B 局东1局
    check('L1 换对局后座位锁定被释放', ex.my_seat_confirmed is False,
          f'实际 {ex.my_seat_confirmed}')
    check('L1 换对局后 my_seat 保留旧值（等本局重新确认）', ex.my_seat == 2,
          f'实际 {ex.my_seat}')
    check('L1 换对局后手牌 = 新局起手 13 张', len(ex.current_hand) == 13,
          f'实际 {len(ex.current_hand)}')

    hand_before = len(ex.current_hand)
    feed(ex, 'ActionDiscardTile', msg_discard(2, '1m'))
    check('L1 未确认期间：旧座位的出牌不误删我的手牌',
          len(ex.current_hand) == hand_before,
          f'实际 {len(ex.current_hand)}')

    print('  -> 我（新局仍是座位 2）摸到 5s → 重新确认座位')
    feed(ex, 'ActionDealTile', msg_deal(2, '5s', 68))
    check('L1 首次带牌摸牌重新确认座位 = 2',
          ex.my_seat == 2 and ex.my_seat_confirmed is True,
          f'实际 seat={ex.my_seat} confirmed={ex.my_seat_confirmed}')
    feed(ex, 'ActionDiscardTile', msg_discard(2, '1m'))
    check('L1 重新确认后出牌正常移除（13 张）', len(ex.current_hand) == 13,
          f'实际 {len(ex.current_hand)}')

    # ---- L2：sync 回放里的 new_round 不是"新对局"，不得释放锁定 ----
    ex2 = MajsoulGameStateExtractor()
    ex2.my_seat = 1
    ex2.my_seat_confirmed = True
    ex2.game_initialized = True          # 模拟"本局已经在抓"
    snap_hand = ['1m', '2m', '3m', '4m', '5m', '6p', '7p', '8p', '1s', '2s', '3s', '2z', '5z']
    actions = [msg_action_prototype(0, 'ActionNewRound',
                                    msg_new_round(snap_hand, chang=0, ju=0))]
    snapshot = msg_snapshot(chang=0, ju=0, ben=0, index_player=1, left_tile_count=69,
                            hands=snap_hand, doras=['8s'],
                            players=[msg_player_snapshot(25000, 0, 13, [])
                                     for _ in range(4)])
    feed(ex2, 'lq.FastTest.syncGame', msg_sync_response_full(snapshot, actions),
         msg_type=MSG_RESPONSE)
    check('L2 sync 回放不释放座位锁定', ex2.my_seat_confirmed is True,
          f'实际 {ex2.my_seat_confirmed}')
    check('L2 回放后 my_seat 仍为 1', ex2.my_seat == 1, f'实际 {ex2.my_seat}')

    # ---- L3：座位从未确认过（默认 0）时，座位 0 出牌不得误删我的手牌 ----
    ex3 = MajsoulGameStateExtractor()
    feed(ex3, 'ActionNewRound', msg_new_round(HAND13))
    check('L3 初始座位未确认且为默认 0',
          ex3.my_seat == 0 and ex3.my_seat_confirmed is False,
          f'实际 seat={ex3.my_seat} confirmed={ex3.my_seat_confirmed}')
    hand_before = len(ex3.current_hand)
    feed(ex3, 'ActionDiscardTile', msg_discard(0, '1m'))
    check('L3 未确认时座位 0 出牌不误删（修复前的隐患）',
          len(ex3.current_hand) == hand_before,
          f'实际 {len(ex3.current_hand)}')
    feed(ex3, 'ActionDealTile', msg_deal(0, '5s', 68))
    check('L3 首次带牌摸牌后才锁定', ex3.my_seat_confirmed is True)
    feed(ex3, 'ActionDiscardTile', msg_discard(0, '1m'))
    check('L3 锁定后出牌正常移除（13 张）', len(ex3.current_hand) == 13,
          f'实际 {len(ex3.current_hand)}')

    # ---- L4：副露同样只在座位确认后才算我的 ----
    ex4 = MajsoulGameStateExtractor()
    feed(ex4, 'ActionNewRound', msg_new_round(HAND13))
    feed(ex4, 'ActionChiPengGang', msg_chi_peng_gang(0, 1, ['1m', '1m', '1m'], [1, 0, 0]))
    check('L4 未确认时副露不计入 my_melds / 不动我的手牌',
          len(ex4.my_melds) == 0 and len(ex4.current_hand) == 13,
          f'实际 melds={len(ex4.my_melds)} hand={len(ex4.current_hand)}')
    check('L4 但该副露仍记入 all_melds[0]（别家副露照常记录）',
          len(ex4.all_melds.get(0, [])) == 1,
          f"实际 {len(ex4.all_melds.get(0, []))}")


def group_m_discard_reconcile_idempotent():
    """自己出牌后的兜底纠正必须幂等 —— 一张牌只能删一次

    2026-10-15 用户实测踩到的缺陷：手牌含 1万×2 时，打完 1万 后手牌
    14 → **12** 张（应为 13），之后所有向听/进张/推荐都建立在缺一张的错牌上。
    根因：`_reconcile_my_discard_tile` 对同一条出牌会被调用**两次**
    （discard 分支 + 200ms 后的 _refresh_hand_and_analyze_after_discard），
    而旧判据是"手里还有没有这张牌"—— 同名牌必然还在，于是删了两遍。
    现在以"出牌前张数"为基准，天然幂等。
    """
    print('\n[组 M] 出牌兜底纠正的幂等性（同名牌不能被删两遍）')
    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MahjongTile = mod.MahjongTile

    def mk(s, v):
        return MahjongTile(s, v)

    class _TM:
        def get_my_position(self):
            return 'east'

    def full_hand():
        """14 张：1万×2 + 345万 + 123筒 + 9筒 + 789条 + 南南"""
        return [mk('man', 1), mk('man', 1), mk('man', 3), mk('man', 4), mk('man', 5),
                mk('pin', 1), mk('pin', 2), mk('pin', 3), mk('pin', 9),
                mk('sou', 7), mk('sou', 8), mk('sou', 9),
                mk('honor', 2), mk('honor', 2)]

    def make_gui():
        g = GUI.__new__(GUI)
        g.turn_manager = _TM()
        g.logs = []
        g._update_work_log = lambda m: g.logs.append(str(m))
        return g

    # ---- M1 状态机已删对（14→13）→ 不许再删 ----
    g1 = make_gui()
    g1.player_hands = {'east': full_hand()}
    g1._my_discard_hand_before = 14
    su1 = {'hand': ['1m', '3m', '4m', '5m', '1p', '2p', '3p', '9p',
                    '7s', '8s', '9s', '2z', '2z']}          # 13 张，已删对
    r1 = g1._reconcile_my_discard_tile(su1, 'man', 1)
    check('M1 状态机已删对 → 不做纠正', r1 is False, f'实际 {r1}')
    check('M1 摘要手牌保持 13 张', len(su1['hand']) == 13,
          f"实际 {len(su1['hand'])}")
    check('M1 手里 1万 仍是 1 张（没被多删）',
          sum(1 for c in su1['hand'] if c == '1m') == 1,
          f"实际 {sum(1 for c in su1['hand'] if c == '1m')}")

    # ---- M2 状态机漏删（还是 14 张）→ 纠正；同一消息第二次调用必须无动作 ----
    g2 = make_gui()
    g2.player_hands = {'east': full_hand()}
    g2._my_discard_hand_before = 14
    su2 = {'hand': ['1m', '1m', '3m', '4m', '5m', '1p', '2p', '3p', '9p',
                    '7s', '8s', '9s', '2z', '2z']}          # 14 张，漏删
    ra = g2._reconcile_my_discard_tile(su2, 'man', 1)
    rb = g2._reconcile_my_discard_tile(su2, 'man', 1)      # 第二次（模拟 _refresh_）
    check('M2 状态机漏删 → 第一次纠正生效', ra is True, f'实际 {ra}')
    check('M2 第二次调用不再动手（幂等）', rb is False, f'实际 {rb}')
    check('M2 最终是 13 张、不是 12 张', len(su2['hand']) == 13,
          f"实际 {len(su2['hand'])}")
    check('M2 1万 只剩 1 张',
          sum(1 for c in su2['hand'] if c == '1m') == 1,
          f"实际 {sum(1 for c in su2['hand'] if c == '1m')}")

    # ---- M3 摘要里没有 hand → 修界面侧那份，同样不许删两遍 ----
    g3 = make_gui()
    g3.player_hands = {'east': full_hand()}
    g3._my_discard_hand_before = 14
    rc = g3._reconcile_my_discard_tile(None, 'man', 1)
    rd = g3._reconcile_my_discard_tile(None, 'man', 1)
    check('M3 无摘要手牌 → 第一次修界面侧', rc is True, f'实际 {rc}')
    check('M3 第二次不再删（幂等）', rd is False, f'实际 {rd}')
    check('M3 界面手牌 14 → 13 张', len(g3.player_hands['east']) == 13,
          f"实际 {len(g3.player_hands['east'])}")

    # ---- M4 没有基准（中途接管抓取）→ 保守，不乱删 ----
    g4 = make_gui()
    g4.player_hands = {'east': [mk('honor', 2), mk('honor', 2)]}
    # 故意不设 _my_discard_hand_before
    su4 = {'hand': ['2z']}                                 # 状态机只剩 1 张
    r4 = g4._reconcile_my_discard_tile(su4, 'honor', 2)
    check('M4 无基准时不误删（保守策略）', r4 is False, f'实际 {r4}')
    check('M4 摘要手牌保持 1 张', len(su4['hand']) == 1, f"实际 {len(su4['hand'])}")

    # ---- M5 源码级：基准在 discard 分支被记录，两处都走同一套判据 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('M5 discard 分支记录出牌前张数作为基准',
          '_my_discard_hand_before = len(' in src)
    check('M5 判据基于"张数没有比出牌前少 1"',
          'return n_after >= n_before' in src)
    check('M5 _refresh_ 的兜底也改走同一判据（不再无条件 pop）',
          'self._reconcile_my_discard_tile(None, s, v)' in src)


def group_n_meld_no_yaku():
    """副露无役判定：碰/吃/杠之前先算"副露之后还有没有役"

    2026-10-16 用户实战反馈（本文档第二重要的回归点）：
      > "这个碰吃杠完是会无役的，你这个还一直推荐我碰吃一九牌，
      >  吃一定要谨慎吧，直接陷入死胡同的胜率0.1%"
      手牌：万 3万3万 7万8万 / 条 1条1条 7条8条9条 / 副露 4万5万6万（吃）

    日麻硬规则：和牌必须至少有一个役。副露会一次性丢掉所有门清类役种
    （立直/平和/一杯口/七对子/九莲/国士），只剩断幺九、役牌、三色同顺、
    一气通顺、纯/混全带幺九、对对和、清一色、混老头。副露后若一个役都
    做不出 = 这次副露是纯粹负收益（和不了牌），必须打 ❌ 且**不掺 ✅**
    （调用方用 any('✅' in a) 判"推荐"）。
    """
    print('\n[组 N] 副露无役判定（无役的碰/吃必须 ❌不推荐）')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MahjongTile = mod.MahjongTile
    from collections import Counter

    def mk(s, v):
        return MahjongTile(s, v)

    class _Var:
        """轻量 tk 变量替身：只实现 .get()"""

        def __init__(self, v='东'):
            self.v = v

        def get(self):
            return self.v

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '东'

        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    def make_gui():
        g = GUI.__new__(GUI)
        g.turn_manager = _TM()
        g.root = None
        g.round_wind_var = _Var('东')
        g.player_wind_var = _Var('东')
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_count = 4
        g.is_sanma = False
        g.current_dora_indicators = [mk('man', 1)]
        g._get_my_abs_seat_num = lambda: 2                     # 我是东家
        g._build_abs_to_relative_seat_map = (
            lambda: {0: 'west', 1: 'north', 2: 'east', 3: 'south'})
        return g

    # ---- 用户手牌（原话少列一张，补 5条 凑 10 张暗手；
    #      5条 既不断幺九也不新增役路，不影响无役判定）----
    HIDDEN = [mk('man', 3), mk('man', 3), mk('man', 7), mk('man', 8),
              mk('sou', 1), mk('sou', 1), mk('sou', 7), mk('sou', 8),
              mk('sou', 9), mk('sou', 5)]
    CHI_MELD = {'tiles': [mk('man', 4), mk('man', 5), mk('man', 6)],
                'type': 'chi', 'is_ankan': False}

    g = make_gui()

    # ---- N1 核心判定：这手牌副露后做不出任何役 ----
    r = g._open_hand_yaku_routes(HIDDEN, [CHI_MELD])
    check('N1 用户手牌判定为无役（routes 为空）',
          r['dead'] is True and r['routes'] == [],
          f"routes={r['routes']} dead={r['dead']}")
    check('N1 detail 明说"和不了牌"', '无役' in r['detail'], r['detail'])

    # ---- N2~N8 别家出牌时的副露建议 ----
    # 我是 2 号位（东家）→ 上家=北家=1 号位（_build_abs_to_relative_seat_map:
    # {2:'east', 3:'south', 0:'west', 1:'north'}，prev='north'）
    def opp(spec):
        """北家（上家，座位1）打出 spec 牌时的副露建议"""
        g.player_hands['east'] = list(HIDDEN)
        g.player_melds['east'] = [dict(CHI_MELD)]
        g.public_discards = {'east': [], 'south': [], 'west': [],
                             'north': [mk(*spec)]}
        return g._analyze_meld_opportunities(mk(*spec), 1)

    # 无役死胡同类：必须 ❌不推荐，且整条建议里不许出现 ✅
    for spec, why in [(('sou', 1), '1条（一九·手中对子）'),
                      (('sou', 9), '9条（一九·上家可吃）'),
                      (('man', 6), '6万（上家可吃）')]:
        adv = opp(spec)
        tag = f"{spec[0]}{spec[1]}"
        check(f'N2 {why}：有副露可能', bool(adv),
              f'实际 {len(adv)} 条')
        check(f'N2 {why}：全部标 ❌不推荐',
              bool(adv) and all(a.startswith('🔔 ❌') for a in adv
                                if a.startswith('🔔')),
              f'实际 {adv}')
        # 【第二十七轮】🔔 行之外现在会有附属行"🃏 碰/吃完建议打: X"，
        # 裁决口径只看 🔔 主行；🃏 行是切牌信息，不带裁决前缀。
        check(f'N2 {why}：不含任何 ✅（❌ 分支绝不掺 ✅）',
              not any('✅' in a for a in adv), f'实际 {adv}')

    # 有代价但盘活类：必须点明役路，并给 ⚠️ 谨慎
    # 【r56.15 修正旧假活路】这手（副露 456m 后暗手 3 张幺九 1s1s9s）吃 6s：
    # 旧"三色只要两个花色"松判据把 man456+sou678 算成三色同顺成立 ⇒ 曾判
    # "✅ 唯一活路【三色同顺】"。三色同顺规则要求三花色同番顺（缺 pin 一家
    # 做不出）⇒ 收紧后是真死手，回到 ❌（2026-10-16 铁律：吃完无役还推荐
    # = 死胡同；r56.15 的放宽只救"真有役路"的手，不救松判据的假活路）。
    adv = opp(('sou', 6))
    check('N3 6条（上家可吃）：松判据假活路修正 ⇒ ❌不推荐',
          bool(adv) and all(a.startswith('🔔 ❌不推荐') for a in adv
                            if a.startswith('🔔')),
          f'实际 {adv}')
    check('N3 6条：❌ 文案点明"副露也救不回来"',
          any('副露也救不回来' in a for a in adv), f'实际 {adv}')
    check('N3b 6条：附属行"🃏 吃完建议打"在位（第二十七轮）',
          any(a.startswith('🃏 吃完建议打') for a in adv), f'实际 {adv}')

    adv = opp(('man', 9))
    check('N4 9万（一九·上家可吃）：点明吃后可做一气通顺/三色同顺',
          bool(adv) and any('一气通顺' in a or '三色同顺' in a for a in adv),
          f'实际 {adv}')
    check('N4 9万：一九牌破坏断幺九要警告',
          any('断幺九不成立' in a for a in adv), f'实际 {adv}')

    # 没有副露可能的：不应产生任何建议
    check('N5 1万（一九·配不齐）：无副露建议', not opp(('man', 1)),
          f'实际 {opp(("man", 1))}')
    check('N5 白（三元·字牌不能吃、手中无对）：无副露建议',
          not opp(('honor', 5)), f'实际 {opp(("honor", 5))}')

    # ---- N6 面板"碰杠吃建议"区（自己手牌里的可碰牌）----
    g.player_hands['east'] = list(HIDDEN)
    g.player_melds['east'] = [dict(CHI_MELD)]
    g.public_discards = {'east': [], 'south': [], 'west': [],
                         'north': [mk('sou', 1)]}
    ms = g._analyze_meld_suggestions(list(HIDDEN), Counter(HIDDEN), True)
    check('N6 面板可碰建议标 ❌不推荐（3万/1条 都是无役碰）',
          any('❌不推荐' in a for a in ms), f'实际 {ms}')
    check('N6 面板建议不含 ✅', not any('✅' in a for a in ms),
          f'实际 {ms}')

    # ---- N7 对照组：断幺九路线成立的副露手牌，不许误杀 ----
    H2 = [mk('man', 2), mk('man', 3), mk('man', 4),
          mk('pin', 3), mk('pin', 4), mk('pin', 5),
          mk('sou', 5), mk('sou', 6), mk('sou', 7),
          mk('sou', 2), mk('sou', 3)]
    M2 = {'tiles': [mk('man', 6), mk('man', 7), mk('man', 8)],
          'type': 'chi', 'is_ankan': False}
    r2 = g._open_hand_yaku_routes(H2, [M2])
    check('N7 对照组不断幺九误杀', not r2['dead'] and '断幺九' in r2['routes'],
          f"routes={r2['routes']}")
    g.player_hands['east'] = list(H2)
    g.player_melds['east'] = [dict(M2)]
    g.public_discards = {'east': [], 'south': [], 'west': [],
                         'north': [mk('sou', 4)]}
    adv2 = g._analyze_meld_opportunities(mk('sou', 4), 1)
    check('N7 对照组副露建议含 ✅（不被判成死胡同）',
          any('✅' in a for a in adv2), f'实际 {adv2}')

    # ---- N8 大字位文案：❌ 前缀不再被重复加工 ----
    t = GUI._meld_alert_display_text(
        {'text': '🔔 ❌不推荐 可碰: 1条', 'recommended': False})
    check('N8 大字文案保留 ❌ 且不重复加"⚠️不推荐"',
          t.startswith('❌') and '不推荐' not in t.replace('❌不推荐', '', 1),
          f'实际 {t!r}')

    # ---- N9 源码级：吃牌不再零评估 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('N9 吃牌分支接入役路评估（不再 pass 零评估；r56.18 用最优组合）',
          "_evaluate_meld_yaku(discarded_tile, 'chi', 0," in src
          and '_best_pair)' in src)
    check('N9 存在 _find_chi_options_detailed（配牌对象级返回）',
          'def _find_chi_options_detailed' in src)
    check('N9 无役结论文案在位（"和不了牌"）', '和不了牌' in src)
    check('N9 _analyze_meld_suggestions 也走 _meld_yaku_tips',
          src.count('self._meld_yaku_tips(') >= 3)


def group_o_auto_analysis_entry():
    """自动分析入口：张数不足（同步漏牌）时也必须刷新面板

    2026-10-16 用户实战反馈：
      > "说我进张已绝就不给自动分析了"
    手牌 9 张暗手 + 1 组副露 = 共 12 张（非法，状态机漏记一张）时，
    旧代码的触发门槛（暗手 >= 13-3n-k = 10）把分析整个挡掉，面板一直
    冻在上一轮含"进张已绝"的报告上 —— 体感就是"分析停了"。
    现在任何非空手牌 + 签名变化都会重算（签名去重仍在），报告里明说
    "张数异常、建议刷新"。
    """
    print('\n[组 O] 自动分析入口（张数不足也要刷新面板，不能静默冻住）')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '东'

        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    def make_gui():
        g = GUI.__new__(GUI)
        g.turn_manager = _TM()
        g.root = None
        g.round_wind_var = None            # _open_hand_yaku_routes 有 hasattr 兜底
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_count = 4
        g.is_sanma = False
        g.mini_overlay = None
        g._analysis_thread = None
        g._last_hand_snapshot = None
        g._get_my_abs_seat_num = lambda: 2
        g._build_abs_to_relative_seat_map = (
            lambda: {0: 'west', 1: 'north', 2: 'east', 3: 'south'})
        g._update_hand_display = lambda: None
        g._update_discard_combo = lambda: None
        g._update_meld_display = lambda: None
        g._update_other_players_display = lambda: None   # 牌河渲染与断言无关
        g._update_work_log = lambda m: None
        g.calls = []
        g._smart_discard_analysis = lambda force=False: g.calls.append(force)
        return g

    CHI = {'tiles': ['4m', '5m', '6m'], 'type': 'chi', 'is_ankan': False}

    def push(g, hand_codes, melds=None, hand_str=''):
        g.player_hands['east'] = []          # 模拟"全新同步"
        su = {'hand': list(hand_codes), 'hand_str': hand_str,
              'melds': melds if melds is not None else []}
        g._apply_majsoul_hand_to_ui(su)

    # ---- O1 核心回归：非法 12 张（9 暗手 + 1 副露）也要触发分析 ----
    g1 = make_gui()
    push(g1, ['3m', '3m', '7m', '8m', '1s', '1s', '7s', '8s', '9s'],
         [dict(CHI)], '3m3m 7m 8m 1s1s 789s')
    check('O1 非法张数（9 暗手+1 副露=12 张）也触发分析（旧门槛会整个挡掉）',
          len(g1.calls) == 1, f'实际调用 {len(g1.calls)} 次')
    check('O1 触发后记账（同一手牌重复推送不重跑）',
          g1._last_hand_snapshot is not None)

    # ---- O2 同一手牌再推一次 → 签名去重仍然生效 ----
    push(g1, ['3m', '3m', '7m', '8m', '1s', '1s', '7s', '8s', '9s'],
         [dict(CHI)], '3m3m 7m 8m 1s1s 789s')
    check('O2 同一手牌重复推送不重复分析（去重未丢）',
          len(g1.calls) == 1, f'实际调用 {len(g1.calls)} 次')

    # ---- O3 摸牌后手牌变化 → 必须再分析 ----
    push(g1, ['3m', '3m', '7m', '8m', '1s', '1s', '7s', '8s', '9s', '5s'],
         [dict(CHI)], '3m3m 7m 8m 1s1s 789s 5s')
    check('O3 摸牌后（9→10 暗手）立刻再分析', len(g1.calls) == 2,
          f'实际调用 {len(g1.calls)} 次')

    # ---- O4 合法 13 张（10 暗手 + 1 副露）照旧触发 ----
    g4 = make_gui()
    push(g4, ['3m', '3m', '7m', '8m', '1s', '1s', '7s', '8s', '9s', '5s'],
         [dict(CHI)])
    check('O4 合法 13 张（10 暗手+1 副露）照旧触发', len(g4.calls) == 1,
          f'实际调用 {len(g4.calls)} 次')

    # ---- O5 无副露的 13/14 张（最常见路径）不受影响 ----
    g5 = make_gui()
    push(g5, ['1m', '1m', '3m', '4m', '5m', '1p', '2p', '3p',
              '7s', '8s', '9s', '2z', '2z'], [], '13张')
    push(g5, ['1m', '1m', '3m', '4m', '5m', '1p', '2p', '3p',
              '7s', '8s', '9s', '2z', '2z', '9p'], [], '14张')
    check('O5 无副露 13 张 + 14 张各触发一次', len(g5.calls) == 2,
          f'实际调用 {len(g5.calls)} 次')

    # ---- O6 空手牌不触发（对局结束/清空）----
    g6 = make_gui()
    push(g6, [], [])
    check('O6 空手牌不触发分析', len(g6.calls) == 0, f'实际 {g6.calls}')

    # ---- O7 源码级：三处入口都不再用张数门槛挡回 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('O7 _apply_majsoul_hand_to_ui 触发门槛放宽为"任何非空手牌"',
          'if tiles:\n            # 创建输入快照进行比较' in src)
    check('O7 _try_analysis_if_needed 不再用 _min_tiles_for_analysis 挡回',
          'min_tiles_for_analysis = self._min_tiles_for_analysis(my_pos)\n'
          '        if len(current_tiles) < min_tiles_for_analysis:' not in src)
    check('O7 报告含"张数异常"警告（漏同步可见化）',
          '⚠️ 手牌张数异常' in src and '疑似漏同步' in src)
    check('O7 异常日志经 show_result 回主线程写（后台线程不碰 Tkinter）',
          'if anomaly_log:\n                self._update_work_log(anomaly_log)' in src)


def group_p_big_yaku_direction():
    """大番役种方向：同结构时往 6 翻/3 翻/2 翻的役种上靠

    2026-10-16 用户需求："我们要尽量往大番数的役种方向做"。
    原引擎只有**保护性**维度（_evaluate_yaku_impact：别拆大番核心牌），
    没有**方向性**加成 —— 两手牌向听/进张打平时不会因"更接近三色同顺/
    混一色"而优先。本组钉死：
      1. _evaluate_big_yaku_strength 的评分语义（染手高分、散牌 0 分、
         副露排除门清役、梯度连续、三色同刻不误报）；
      2. 接线：总分成里的 -big_yaku_score * w_big_yaku、理由文案；
      3. 护栏：只在 shanten_change <= 0 时生效（绝不用大番换速度）；
      4. 「关于」按钮回到主窗口（_show_about 曾是死代码）。
    """
    print('\n[组 P] 大番役种方向 + 关于按钮回归')
    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MahjongTile = mod.MahjongTile
    from collections import Counter

    def mk(s, v):
        return MahjongTile(s, v)

    g = GUI.__new__(GUI)

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '东'

        def get_my_position(self):
            return 'east'

    g.turn_manager = _TM()
    g.round_wind_var = type('V', (), {'get': staticmethod(lambda: '东')})()
    g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    g.is_sanma = False
    g.player_count = 4
    g.current_dora_indicators = []

    def strength(tiles, is_open=False):
        return g._evaluate_big_yaku_strength(tiles, is_open)

    # ---- P1 染手：清一色/混一色饱和高分 ----
    sc, routes = strength([mk('man', v) for v in [1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 9, 2, 3, 4]])
    check('P1 清一色手牌 → 满分档且点名清一色', sc >= 10 and '清一色' in routes,
          f'score={sc} routes={routes}')
    sc, routes = strength([mk('man', v) for v in [1, 2, 3, 4, 5, 6, 7, 8, 9, 2, 3]]
                          + [mk('honor', 5)] * 3)
    check('P1 混一色（单花色+字牌）→ 高分且点名混一色',
          sc >= 7 and '混一色' in routes, f'score={sc} routes={routes}')

    # ---- P2 两翻役：三色同顺 / 一气通顺 ----
    # 【r56.81 口径修正】三色同顺要**三色**都成形、一气要**三段**齐全。
    # 旧断言用的是"两色/两段即算成立"，那是把半成品当成立役 ——
    # 实盘 23:08:44 正是靠这条假路线把"打掉唯一役源（3 张白）"奖励成最优。
    # 两色/两段现在只给梯度分（1.5），不进 routes。
    sc, routes = strength([mk('man', 1), mk('man', 2), mk('man', 3),
                           mk('pin', 1), mk('pin', 2), mk('pin', 3),
                           mk('sou', 5), mk('sou', 6), mk('sou', 7),
                           mk('honor', 1), mk('honor', 1), mk('honor', 2), mk('honor', 3)])
    check('P2 三色同顺（仅两色 123 成形）→ 不算成立役，但给方向分',
          '三色同顺' not in routes and sc > 0,
          f'score={sc} routes={routes}')
    # 真·三色齐全（man/pin/sou 都有 123）
    sc, routes = strength([mk('man', 1), mk('man', 2), mk('man', 3),
                           mk('pin', 1), mk('pin', 2), mk('pin', 3),
                           mk('sou', 1), mk('sou', 2), mk('sou', 3),
                           mk('honor', 1), mk('honor', 1), mk('honor', 2), mk('honor', 3)])
    check('P2b 三色同顺（三色齐全）→ 路线被点名', '三色同顺' in routes,
          f'score={sc} routes={routes}')
    sc, routes = strength([mk('man', 1), mk('man', 2), mk('man', 3),
                           mk('man', 4), mk('man', 5), mk('man', 6),
                           mk('pin', 2), mk('pin', 3), mk('pin', 4),
                           mk('honor', 1), mk('honor', 1), mk('honor', 2), mk('honor', 3)])
    check('P2 一气通顺（同花色仅两段）→ 不算成立役，但给方向分',
          '一气通顺' not in routes and sc > 0,
          f'score={sc} routes={routes}')
    # 真·三段齐全
    sc, routes = strength([mk('man', 1), mk('man', 2), mk('man', 3),
                           mk('man', 4), mk('man', 5), mk('man', 6),
                           mk('man', 7), mk('man', 8), mk('man', 9),
                           mk('honor', 1), mk('honor', 1), mk('honor', 2), mk('honor', 3)])
    check('P2b 一气通顺（三段齐全）→ 路线被点名', '一气通顺' in routes,
          f'score={sc} routes={routes}')

    # ---- P3 散牌必须 ≈0（不无差别放分）----
    sc, routes = strength([mk('man', 1), mk('man', 9), mk('pin', 1), mk('pin', 9),
                           mk('sou', 1), mk('sou', 9), mk('honor', 1), mk('honor', 2),
                           mk('honor', 3), mk('honor', 4), mk('man', 5), mk('pin', 5), mk('sou', 5)])
    check('P3 四门散牌 → 0 分（三色同刻不误报）', sc == 0.0, f'score={sc} routes={routes}')

    # ---- P4 副露排除门清役（七对子）----
    pairs5 = [mk('man', 1), mk('man', 1), mk('pin', 2), mk('pin', 2),
              mk('sou', 3), mk('sou', 3), mk('honor', 5), mk('honor', 5),
              mk('man', 7), mk('man', 7), mk('pin', 9), mk('sou', 9), mk('man', 3)]
    sc_c, routes_c = strength(pairs5, False)
    sc_o, routes_o = strength(pairs5, True)
    check('P4 门清 5 对 → 七对子入榜', '七对子' in routes_c, f'routes={routes_c}')
    check('P4 副露后 5 对 → 七对子被排除', '七对子' not in routes_o,
          f'routes={routes_o}')
    check('P4 副露后分数低于门清', sc_o < sc_c, f'closed={sc_c} open={sc_o}')

    # ---- P5 混一色梯度连续（杂牌越少分越高）----
    base_h = [mk('honor', 1), mk('honor', 2), mk('honor', 3), mk('honor', 4)]
    sc_far, _ = strength([mk('man', v) for v in [1, 2, 3, 4, 5, 6]]
                         + [mk('pin', 3), mk('pin', 4), mk('sou', 3), mk('sou', 4)] + base_h)
    sc_near, routes_near = strength([mk('man', v) for v in [1, 2, 3, 4, 5, 6]]
                                    + [mk('pin', 3), mk('pin', 4)] + base_h)
    check('P5 杂牌 2 张 > 杂牌 4 张（梯度连续，方向性来源）',
          sc_near > sc_far, f'near={sc_near} far={sc_far}')
    check('P5 杂牌 <=2 才点名混一色路线', '混一色' in routes_near,
          f'routes={routes_near}')

    # ---- P6 用户的无役副露手牌不得被虚高（不能干扰断幺九/无役判定）----
    sc, routes = strength([mk('man', 3), mk('man', 3), mk('man', 7), mk('man', 8),
                           mk('sou', 1), mk('sou', 1), mk('sou', 7), mk('sou', 8),
                           mk('sou', 9), mk('sou', 5),
                           mk('man', 4), mk('man', 5), mk('man', 6)], True)
    check('P6 无役副露手牌低分（<=5，只保留三色/一气 partial）',
          0 < sc <= 5.0, f'score={sc} routes={routes}')

    # ---- P7 接线：总分成项 / 权重 / 护栏 / 理由 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    # 【r56.28 口径】打点通道改为 max(大番路线分, 番数潜力×1.6) 合并
    check('P7 总分成含 -_value_term * w_big_yaku（r56.28：路线分与番数潜力 max 合并）',
          '-_value_term * w_big_yaku +' in src)
    check('P7 远听档权重 2.0 / 近听档 0.6（近听档只做同分微调）',
          'w_big_yaku = 2.0' in src and 'w_big_yaku = 0.6' in src)
    check('P7 护栏：向听劣化时清零（绝不用大番换速度）',
          "if shanten_change > 0:\n                big_yaku_score = 0.0" in src)
    # 【r58.63】调用点新增 dora_tiles。断言从逐字匹配改成核心实参。
    check('P7 评估基于打出后的等效手牌（暗手+副露面子）',
          'sim_hand + meld_tiles_expanded, is_open_hand,' in src
          and 'known_used=known_used' in src)
    check('P7b 路线规划传入宝牌（r58.63）',
          'dora_tiles=_dora_b' in src)
    check('P7 结果字典带 big_yaku / big_yaku_routes',
          "'big_yaku': big_yaku_score," in src)

    # ---- P8 理由文案 ----
    r_hi = g._generate_discard_reasons_v2(
        mk('honor', 3), 2, 0, 0, 18, 18, 0, 0, 0, 0,
        pairs5, Counter(pairs5), big_yaku=8.0, big_yaku_routes=['对对和', '七对子'])
    check('P8 高分路线 → 🌟 保持大番路线',
          any('🌟 保持大番路线' in x and '对对和' in x for x in r_hi), f'{r_hi}')
    r_lo = g._generate_discard_reasons_v2(
        mk('man', 5), 1, 0, 0, 18, 18, 0, 0, 0, 0,
        pairs5, Counter(pairs5), big_yaku=3.0, big_yaku_routes=['三色同顺'])
    check('P8 中分路线 → 💡 可做XX', any('💡 可做三色同顺' in x for x in r_lo), f'{r_lo}')
    r_no = g._generate_discard_reasons_v2(
        mk('man', 5), 1, 0, 0, 18, 18, 0, 0, 0, 0,
        pairs5, Counter(pairs5), big_yaku=0.0, big_yaku_routes=[])
    check('P8 无路线 → 不挂大番文案（不制造噪音）',
          not any('大番' in x or '可做' in x for x in r_no), f'{r_no}')

    # ---- P9 行为级：真实分析跑一遍，理由里出现大番路线 ----
    try:
        import tkinter as tk
        g2 = GUI.__new__(GUI)

        class _TM:
            wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
            player_wind = '东'

            def get_my_position(self):
                return 'east'

            def get_relative_positions(self):
                return {'self': 'east', 'next': 'south',
                        'opposite': 'west', 'prev': 'north'}

        g2.turn_manager = _TM()
        g2.root = tk.Tk()
        g2.root.withdraw()
        g2.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g2.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g2.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g2.round_wind_var = tk.StringVar(value="东")
        g2.player_wind_var = tk.StringVar(value="东")
        g2.is_dealer_var = tk.BooleanVar(value=False)
        g2.current_dora_indicators = []
        g2.is_sanma = False
        g2.player_count = 4
        g2.mini_overlay = None
        g2.riichi_players = set()
        g2._is_my_turn = True
        g2._analysis_thread = None
        g2._last_hand_snapshot = None
        g2._analysis_loading_active = False
        g2._stop_analysis_loading = lambda: None
        g2._update_work_log = lambda m: None
        g2._stop_meld_flash = lambda: None
        g2._start_mini_meld_flash = lambda *a, **kw: None
        g2._update_other_players_display = lambda: None
        g2.analysis_text = tk.Text(g2.root)
        g2.rec_text = tk.Text(g2.root)
        g2.rec_highlight_lbl = tk.Label(g2.root)
        g2.work_log_text = tk.StringVar()
        g2.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}
        _oa = g2.root.after

        def _sa(ms, func=None, *a):
            if func is not None:
                try:
                    func(*a)
                except Exception:
                    pass
                return 0
            return _oa(ms)
        g2.root.after = _sa

        g2.player_hands['east'] = [
            mk('man', 1), mk('man', 2), mk('man', 3), mk('man', 4), mk('man', 5),
            mk('man', 6), mk('man', 7), mk('man', 8), mk('pin', 3), mk('pin', 4),
            mk('honor', 1), mk('honor', 1), mk('honor', 2), mk('honor', 2)]
        g2._smart_discard_analysis_core()
        out = g2.analysis_text.get('1.0', tk.END)
        g2.root.destroy()
        check('P9 真实分析：染手推荐理由出现大番路线文案',
              '保持大番路线' in out and ('混一色' in out or '一气通顺' in out),
              '未找到大番路线理由')
    except Exception as e:
        check('P9 真实分析：染手推荐理由出现大番路线文案', False, str(e))

    # ---- P10 「关于」按钮回归 ----
    check('P10 主窗口有「关于」按钮（不再是死代码）',
          'ttk.Button(env_frame, text="关于", command=self._show_about)' in src)
    check('P10 _show_about 方法存在（含彩蛋入口）',
          hasattr(GUI, '_show_about') and 'def _show_about' in src)


def group_q_full_chain():
    """全逻辑链端到端：合成消息 → 提取器 → _process_majsoul_data →
    _apply_majsoul_hand_to_ui → 分析线程 → show_result → 面板/浮窗

    2026-10-16 背景：本文件其它组只驱动到【提取器】，test_all_scenarios
    只驱动【分析核心】，中间一整条 GUI 链路没有端到端验证。自主排查
    （.workbuddy/tmp/audit_chain.py）时发现并修掉两个坑，本组钉死：

      Q2 分析崩溃后 _last_hand_snapshot 被入口消耗 → 同一手牌再推
         （出牌后的 200ms 兜底 / 浮窗刷新）全部被签名去重挡掉，面板
         永久冻在出错信息上。修法：run_analysis 的 except 里把闸门清零。
      Q3 ActionAnGangAddGang（暗杠/加杠）在 _process_majsoul_data 里
         没有分支：不记日志、自己的杠不置 _is_my_turn、别家暗杠的 4 张
         明牌不进 player_melds。修法：补 gang 分支（同 meld 分支套路）。

    探针环境注意：没有 mainloop，后台线程碰 Tcl 会抛
    "main thread is not in main loop"（实测主线程在 mainloop 里时跨线程
    调用正常，是探针假象）——Tk 变量一律用 _Var 替身；后台线程排的
    after(0) 回调入队，由 run_pending0() 在主线程执行（模拟 mainloop）。
    """
    print('\n[组 Q] 全逻辑链端到端（消息→状态机→GUI→分析→面板/浮窗）')

    import threading
    import tkinter as tk

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    # 空手牌路径会弹 messagebox.showinfo（模态），探针里必须打桩
    mod.messagebox = type('M', (), {'showinfo': staticmethod(lambda *a, **k: None),
                                    'showwarning': staticmethod(lambda *a, **k: None),
                                    'showerror': staticmethod(lambda *a, **k: None)})
    MAIN_TID = threading.get_ident()

    class _Var:
        """轻量 Tk 变量替身（get/set），避开探针无 mainloop 的 Tcl 限制"""

        def __init__(self, value=''):
            self._v = value

        def get(self):
            return self._v

        def set(self, v):
            self._v = v

    class FakeOverlay:
        """记录型浮窗：验证链路不炸，也验证浮窗真的收到了数据"""

        def __init__(self):
            self.visible = True
            self.hands = []
            self.logs = []
            self.recs = []
            self.clears = 0
            self.rec_highlight_lbl = tk.Label(text='')
            self.rec_text = tk.Text()

        def is_visible(self):
            return self.visible

        def update_hand(self, tiles, melds=None):
            self.hands.append((len(tiles), len(melds or [])))

        def update_log(self, msg):
            self.logs.append(str(msg))

        def update_recommend(self, text, freshness='none'):
            self.recs.append((len(text), freshness))

        def update_game_info(self, **kw):
            pass

        def set_capture_status(self, *a, **kw):
            pass

        def set_game_mode(self, *a, **kw):
            pass

        def set_sync_var(self, *a, **kw):
            pass

        def clear_all(self):
            self.clears += 1

    def make_gui():
        g = GUI.__new__(GUI)

        class _TM:
            wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
            player_wind = '西'

            def get_my_position(self):
                return 'east'

            def set_player_wind(self, w):
                self.player_wind = w

            def set_dealer_status(self, d):
                pass

            def get_relative_positions(self):
                return {'self': 'east', 'next': 'south',
                        'opposite': 'west', 'prev': 'north'}

        g.turn_manager = _TM()
        g.root = tk.Tk()
        g.root.withdraw()
        g.majsoul_game_state = MajsoulGameStateExtractor()
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.round_wind_var = _Var("东")
        g.player_wind_var = _Var("西")
        g.is_dealer_var = _Var(False)
        g.current_dora_indicators = []
        g.is_sanma = False
        g.player_count = 4
        g.mini_overlay = FakeOverlay()
        g.riichi_players = set()
        g._is_my_turn = False
        g._analysis_thread = None
        g._last_hand_snapshot = None
        g._analysis_loading_active = False
        g._my_last_discard = None
        g._my_discard_hand_before = None
        g._meld_alert = None
        g._meld_alert_ttl = 9.0
        g._meld_alert_blink = 0
        g._meld_alert_running = False
        g._meld_alert_job = None
        g._stop_analysis_loading = lambda: None
        g._update_hand_display = lambda: None
        g._update_discard_combo = lambda: None
        g._update_meld_display = lambda: None
        g._update_other_players_display = lambda: None
        g._update_wind_relations_display = lambda: None
        g._update_current_position_display = lambda: None
        g._sync_current_to_overlay = lambda: None
        g._start_win_rate_calculation = lambda *a, **kw: None
        g._start_mini_meld_flash = lambda *a, **kw: None
        g.logs = []
        g._update_work_log = lambda m: g.logs.append(str(m))
        g.analysis_text = tk.Text(g.root)
        g.rec_text = tk.Text(g.root)
        g.rec_highlight_lbl = tk.Label(g.root)
        g.work_log_text = _Var("")
        g.north_tiles_drawn = {}
        g.after_jobs = []
        g.pending0 = []

        def _rec_after(ms, func=None, *a):
            g.after_jobs.append((ms, func))
            # ms==0：主线程排的立即执行；后台线程排的入队等 run_pending0
            if ms == 0 and func is not None:
                if threading.get_ident() == MAIN_TID:
                    func()
                else:
                    g.pending0.append(func)
            return len(g.after_jobs)
        g.root.after = _rec_after

        g.ana_calls = []

        def _ana(force=False):
            g.ana_calls.append(force)
            g._smart_discard_analysis_core()
        g._smart_discard_analysis = _ana

        def run_pending0():
            while g.pending0:
                fn = g.pending0.pop(0)
                fn()
        g.run_pending0 = run_pending0
        return g

    def gfeed(g, method, payload, msg_type=MSG_NOTICE, label=''):
        """走真实 GUI 链路（等价 mainloop 里执行的拦截器回调）"""
        try:
            game_data = extract_game_data(
                {'method': method, 'data': payload, 'msg_type': msg_type})
            if not game_data:
                raise AssertionError(f'{method} 解析失败')
            g._process_majsoul_data(game_data)
            return True
        except Exception as e:
            check(f'Q 链路无异常（{label or method}）', False,
                  f'{type(e).__name__}: {e}')
            return False

    def anchor(g, my=2, my_acc=222):
        """AuthGame 锚定座位：account_id 必须出现在 seat_list 的 my 下标"""
        seat_list = [111, 333, 444, 555]
        seat_list[my] = my_acc
        gfeed(g, 'lq.FastTest.authGame', msg_auth_request(my_acc),
              msg_type=MSG_REQUEST, label='auth req')
        gfeed(g, 'lq.FastTest.authGame', msg_auth_response(seat_list),
              msg_type=MSG_RESPONSE, label='auth resp')
        check('Q 座位锚定（AuthGame seat_list）',
              g.majsoul_game_state.my_seat == my,
              f'实际 {g.majsoul_game_state.my_seat}')

    def invariant(g):
        my = g.turn_manager.get_my_position()
        return (len(g.player_hands.get(my, []))
                + sum(len(m.get('tiles', [])) for m in g.player_melds.get(my, [])))

    def hand_codes(g):
        return [f"{t.value}z" if t.suit == 'honor' else f"{t.value}{t.suit[0]}"
                for t in g.player_hands.get('east', [])]

    MY = 2

    # ================= Q1 一整巡真实消息序列 =================
    g = make_gui()
    anchor(g, MY)

    gfeed(g, 'ActionNewRound', msg_new_round(HAND13, ju=2, ben=1), label='new round')
    check('Q1 新局后暗手 13 张', len(g.player_hands['east']) == 13,
          f'实际 {len(g.player_hands["east"])}')
    n0 = len(g.ana_calls)
    check('Q1 新局即触发首次分析', n0 == 1, f'实际 {n0}')

    for seat in (0, 1, 3):
        gfeed(g, 'ActionDealTile', msg_deal(seat, '', 60), label='other deal')
    check('Q1 别家摸牌不进我手牌、不触发分析',
          len(g.player_hands['east']) == 13 and len(g.ana_calls) == n0,
          f'暗手 {len(g.player_hands["east"])}，新增分析 {len(g.ana_calls) - n0}')
    check('Q1 别家摸牌不覆盖座位', g.majsoul_game_state.my_seat == MY,
          f'实际 {g.majsoul_game_state.my_seat}')

    gfeed(g, 'ActionDealTile', msg_deal(MY, '9p', 60), label='my deal')
    check('Q1 我摸牌后 14 张', len(g.player_hands['east']) == 14,
          f'实际 {len(g.player_hands["east"])}')
    check('Q1 我摸牌后触发 1 次分析', len(g.ana_calls) == n0 + 1,
          f'实际 {len(g.ana_calls) - n0}')

    n1m_before = hand_codes(g).count('1m')
    gfeed(g, 'ActionDiscardTile', msg_discard(MY, '1m'), label='my discard')
    check('Q1 我出牌后 13 张', len(g.player_hands['east']) == 13,
          f'实际 {len(g.player_hands["east"])}')
    check('Q1 我出的 1m 从暗手移除（HAND13 有两张 1m，应剩一张）',
          n1m_before == 2 and hand_codes(g).count('1m') == 1,
          f'计数 {n1m_before}→{hand_codes(g).count("1m")}')
    check('Q1 我出牌后触发 1 次分析', len(g.ana_calls) == n0 + 2,
          f'实际 {len(g.ana_calls) - n0}')
    check('Q1 出牌后排了 200ms 兜底任务',
          any(ms == 200 for ms, _ in g.after_jobs))

    before_hand = list(g.player_hands['east'])
    for ms, fn in list(g.after_jobs):
        if ms == 200 and fn:
            fn()
    check('Q1 200ms 兜底后仍 13 张（没被删两遍）',
          len(g.player_hands['east']) == 13, f'实际 {len(g.player_hands["east"])}')
    check('Q1 200ms 兜底未改变手牌内容',
          [str(t) for t in g.player_hands['east']] == [str(t) for t in before_hand])

    # 别家打 2z（我有一对）→ 碰杠吃闪烁提醒链
    gfeed(g, 'ActionDealTile', msg_deal(1, '', 59), label='other deal')
    gfeed(g, 'ActionDiscardTile', msg_discard(1, '2z'), label='other discard 2z')
    check('Q1 别家打 2z（我有一对）→ 闪烁提醒点亮', g._meld_alert_active())
    hl = g.rec_highlight_lbl.cget('text') if hasattr(g.rec_highlight_lbl, 'cget') else ''
    check('Q1 大字位换成碰杠吃提醒文案',
          bool(hl) and hl != GUI._MELD_IDLE_TEXT_MAIN, f'{hl[:30]!r}')

    # 上家（1 号位）打 6m，我持 4m5m → 可吃 456m
    gfeed(g, 'ActionDealTile', msg_deal(1, '', 58), label='other deal')
    gfeed(g, 'ActionDiscardTile', msg_discard(1, '6m'), label='other discard 6m')
    adv = g._analyze_meld_opportunities(mod.MahjongTile('man', 6), 1)
    check('Q1 上家打 6m → 出现吃牌建议', any('可吃' in a for a in adv),
          f'{len(adv)} 条')

    n1 = len(g.ana_calls)
    gfeed(g, 'ActionChiPengGang',
          msg_chi_peng_gang(MY, 0, ['4m', '5m', '6m'], froms=(1,)), label='my chi')
    check('Q1 吃后暗手 11 张', len(g.player_hands['east']) == 11,
          f'实际 {len(g.player_hands["east"])}')
    check('Q1 吃后副露 1 组', len(g.player_melds['east']) == 1,
          f'实际 {len(g.player_melds["east"])}')
    check('Q1 吃后总张数 14（不变式）', invariant(g) == 14, f'实际 {invariant(g)}')
    check('Q1 吃后触发 1 次分析', len(g.ana_calls) == n1 + 1,
          f'实际 {len(g.ana_calls) - n1}')
    # 【第二十八轮】无役升级为大字位闪烁 —— 这副手牌正是副露后无役死胡同，
    # 吃后大字位不再"收起让位"，而是亮 🚨 无役警告（用户点名要明显提示）；
    # 非无役手牌仍按旧语义收起。
    _q1_alert_txt = str((g._meld_alert or {}).get('text', ''))
    check('Q1 吃后大字位：无役手牌亮 🚨（否则收起）',
          ('🚨' in _q1_alert_txt) or not g._meld_alert_active(),
          f'大字位 {_q1_alert_txt!r}')
    panel = g.analysis_text.get('1.0', tk.END)
    hl2 = g.rec_highlight_lbl.cget('text') if hasattr(g.rec_highlight_lbl, 'cget') else ''
    check('Q1 吃后分析面板已刷新（含推荐/待摸牌）',
          '推荐出牌' in panel or '待摸牌' in panel or '打出' in hl2,
          f'大字位 {hl2[:20]!r}')

    n2 = len(g.ana_calls)
    gfeed(g, 'ActionDiscardTile', msg_discard(MY, '1p'), label='my discard 2')
    check('Q1 再出牌后 10 暗手/总 13',
          len(g.player_hands['east']) == 10 and invariant(g) == 13,
          f'实际 {len(g.player_hands["east"])}/{invariant(g)}')
    check('Q1 再出牌后触发 1 次分析', len(g.ana_calls) == n2 + 1,
          f'实际 {len(g.ana_calls) - n2}')

    n3 = len(g.ana_calls)
    gfeed(g, 'ActionDealTile', msg_deal(MY, '2s', 57), label='my deal 2')
    gfeed(g, 'ActionDiscardTile', msg_discard(MY, '9s'), label='my discard 3')
    check('Q1 摸打循环后总张数 13', invariant(g) == 13, f'实际 {invariant(g)}')
    check('Q1 摸+打各触发 1 次分析', len(g.ana_calls) == n3 + 2,
          f'实际 {len(g.ana_calls) - n3}')

    n4 = len(g.ana_calls)
    for _ in range(3):
        gfeed(g, 'ActionDealTile', msg_deal(0, '', 56), label='other deal x3')
        gfeed(g, 'ActionDiscardTile', msg_discard(0, '9m'), label='other discard x3')
    check('Q1 同状态重复推送 3 次不重复分析（签名去重仍在）',
          len(g.ana_calls) == n4, f'实际 {len(g.ana_calls) - n4}')

    check('Q1 浮窗收到过手牌更新', len(g.mini_overlay.hands) > 0,
          f'{len(g.mini_overlay.hands)} 次')
    check('Q1 浮窗收到过推荐推送', len(g.mini_overlay.recs) > 0,
          f'{len(g.mini_overlay.recs)} 次')
    check('Q1 新局时浮窗被清空', g.mini_overlay.clears >= 1,
          f'{g.mini_overlay.clears} 次')
    g.root.destroy()

    # ================= Q2 分析崩溃后闸门必须复位 =================
    g2 = make_gui()
    del g2._smart_discard_analysis          # 露出类上的真入口（起线程+异常保护）
    g2.core_calls = []
    _orig_core = GUI._smart_discard_analysis_core

    def _counting_core():
        g2.core_calls.append(1)
        _orig_core(g2)
    g2._smart_discard_analysis_core = _counting_core

    su = {'hand': list(HAND13), 'hand_str': 'x', 'melds': []}
    g2._apply_majsoul_hand_to_ui(su)
    g2._analysis_thread.join(timeout=30)
    g2.run_pending0()
    check('Q2 真入口首次推送跑 1 轮核心', len(g2.core_calls) == 1,
          f'实际 {len(g2.core_calls)}')

    _orig_shanten = GUI._calculate_precise_shanten

    def _boom(self, h):
        raise RuntimeError('boom')
    GUI._calculate_precise_shanten = _boom
    try:
        g2._smart_discard_analysis()          # 真入口：起线程 + 异常保护
        g2._analysis_thread.join(timeout=30)
        g2.run_pending0()
        panel2 = g2.analysis_text.get('1.0', tk.END)
        check('Q2 分析崩溃后面板显示错误信息（不是静默）',
              '出错' in panel2 and 'boom' in panel2)

        # 关键：恢复后同一手牌再推，必须能重新分析（闸门被崩溃消耗就会冻住）
        GUI._calculate_precise_shanten = _orig_shanten
        n_before = len(g2.core_calls)
        g2._apply_majsoul_hand_to_ui(su)
        g2._analysis_thread.join(timeout=30)
        g2.run_pending0()
        check('Q2 崩溃恢复后同一手牌再推 → 能重新分析（闸门已复位）',
              len(g2.core_calls) == n_before + 1,
              f'实际 {len(g2.core_calls) - n_before} 次')
    finally:
        GUI._calculate_precise_shanten = _orig_shanten
    g2.root.destroy()

    # ================= Q3 暗杠/加杠 GUI 链路 =================
    g3 = make_gui()
    anchor(g3, MY)
    tiles5 = ['1m', '1m', '1m', '2m', '2m', '3m', '3m', '4m', '5m', '6m', '7m', '8m', '9m']
    gfeed(g3, 'ActionNewRound', msg_new_round(tiles5, ju=2, ben=1), label='new round')
    check('Q3 暗杠测试起手 13 张', len(g3.player_hands['east']) == 13,
          f'实际 {len(g3.player_hands["east"])}')
    n5 = len(g3.ana_calls)

    gfeed(g3, 'ActionAnGangAddGang', msg_angang_addgang(1, 3, '5z'), label='other ankan')
    check('Q3 别家暗杠记入 player_melds（1 组 4 张明信息）',
          len(g3.player_melds.get('north', [])) == 1
          and len(g3.player_melds['north'][0]['tiles']) == 4,
          f'{[(m["type"], len(m["tiles"])) for m in g3.player_melds.get("north", [])]}')
    check('Q3 别家暗杠不触发我的重算', len(g3.ana_calls) == n5,
          f'实际 {len(g3.ana_calls) - n5}')
    check('Q3 工作日志记录了别家暗杠', any('暗杠' in l for l in g3.logs))

    gfeed(g3, 'ActionAnGangAddGang', msg_angang_addgang(MY, 3, '1m'), label='my ankan')
    check('Q3 我暗杠后暗手 10 张', len(g3.player_hands['east']) == 10,
          f'实际 {len(g3.player_hands["east"])}')
    check('Q3 我暗杠后副露 1 组 4 张',
          len(g3.player_melds['east']) == 1
          and len(g3.player_melds['east'][0]['tiles']) == 4,
          f'实际 {[(m["type"], len(m["tiles"])) for m in g3.player_melds["east"]]}')
    check('Q3 我暗杠后触发分析', len(g3.ana_calls) == n5 + 1,
          f'实际 {len(g3.ana_calls) - n5}')
    check('Q3 我暗杠后总张数 14（不变式）', invariant(g3) == 14,
          f'实际 {invariant(g3)}')
    check('Q3 自己的杠置了 _is_my_turn（该我继续打牌）', g3._is_my_turn is True)

    n6 = len(g3.ana_calls)
    gfeed(g3, 'ActionDealTile', msg_deal(MY, '3m', 50), label='rinshan deal')
    gfeed(g3, 'ActionDiscardTile', msg_discard(MY, '9m'), label='discard after ankan')
    check('Q3 岭上摸打后 10 暗手/总 14',
          len(g3.player_hands['east']) == 10 and invariant(g3) == 14,
          f'实际 {len(g3.player_hands["east"])}/{invariant(g3)}')
    check('Q3 岭上摸+打各触发 1 次分析', len(g3.ana_calls) == n6 + 2,
          f'实际 {len(g3.ana_calls) - n6}')
    g3.root.destroy()

    # ================= Q5 暗杠不算副露（门清保留）=================
    # 【第十五轮】is_open_hand 原来写 `len(melds) > 0` ⇒ 只要暗杠过就判成
    # 副露手，立直/门清役被全丢。日麻里暗杠**不丧失门清**，改为排除 is_ankan。
    g5 = make_gui()
    anchor(g5, MY)
    gfeed(g5, 'ActionNewRound', msg_new_round(tiles5, ju=2, ben=1),
          label='new round q5')
    gfeed(g5, 'ActionAnGangAddGang', msg_angang_addgang(MY, 3, '1m'),
          label='my ankan q5')
    check('Q5 我暗杠的副露被标成 is_ankan=True（供门清判断）',
          bool(g5.player_melds['east'])
          and g5.player_melds['east'][0].get('is_ankan') is True,
          f"{[(m.get('type'), m.get('is_ankan')) for m in g5.player_melds['east']]}")
    _seen_open = []
    _orig_st = GUI._assess_strategy_tier

    def _spy_st(_self, hand, melds_exp, is_open, shanten):
        _seen_open.append(is_open)
        return _orig_st(_self, hand, melds_exp, is_open, shanten)
    GUI._assess_strategy_tier = _spy_st
    try:
        g5._last_hand_snapshot = None
        g5._smart_discard_analysis_core()
    finally:
        GUI._assess_strategy_tier = _orig_st
    check('Q5 只有暗杠时 is_open_hand=False（暗杠不丧失门清）',
          bool(_seen_open) and all(x is False for x in _seen_open),
          f'captured={_seen_open}')
    g5.root.destroy()

    # 对照组：同样的手牌但副露是"碰" ⇒ is_open_hand 必须为 True（没改坏）
    g5b = make_gui()
    anchor(g5b, MY)
    gfeed(g5b, 'ActionNewRound', msg_new_round(tiles5, ju=2, ben=1),
          label='new round q5b')
    gfeed(g5b, 'ActionChiPengGang',
          msg_chi_peng_gang(MY, 1, ['2m', '2m', '2m'], [1, 2, 2]),
          label='my pon q5b')
    _seen_open_b = []
    GUI._assess_strategy_tier = (
        lambda _s, h, me, io, sh: (_seen_open_b.append(io),
                                  _orig_st(_s, h, me, io, sh))[1])
    try:
        g5b._last_hand_snapshot = None
        g5b._smart_discard_analysis_core()
    finally:
        GUI._assess_strategy_tier = _orig_st
    check('Q5 对照：吃/碰时 is_open_hand=True（门清确实被丢）',
          bool(_seen_open_b) and all(x is True for x in _seen_open_b),
          f'captured={_seen_open_b}')
    g5b.root.destroy()

    # ================= Q4 源码级 =================
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('Q4 _process_majsoul_data 有 gang 分支（暗杠/加杠）',
          "elif msg_type == 'gang':" in src)
    check('Q4 gang 分支按 2=加杠 / 3=暗杠 区分并记日志',
          "is_kakan = (gang_kind == 2)" in src
          and "kind_name = '加杠' if is_kakan" in src)
    check('Q4 gang 分支把别家暗杠记入 player_melds',
          "'tiles': [gang_tile] * 4," in src)
    check('Q4 加杠找不到前置碰时**补记**（不能静默吞掉）',
          '按明杠补记 4 张' in src)
    check('Q4 暗杠不算门清丧失（is_open_hand 排除 is_ankan）',
          "is_open_hand = any(not m.get('is_ankan', False) for m in melds)" in src)
    check('Q4 分析崩溃后闸门复位（_last_hand_snapshot 清零）',
          '崩溃后把闸门还回去' in src
          and 'self._last_hand_snapshot = None\n                def show_error' in src)


def group_r_meld_verdict_precision():
    """碰/杠/吃的裁决精度：消掉碰的误报，补上吃的专属风险

    2026-10-16 用户实战反馈（第三轮，接组 N）：
      > "碰杠怎么都是谨慎了，其实吃才是要谨慎的吧，还是有其他说法"

    诊断脚本 .workbuddy/tmp/diag_meld_verdict.py 定位到 3 个问题：
      ① `⚠️ 副露后丧失门清（1翻）` **无条件**出现（只要门清就出），
         把"副露后无役 / 只剩一条役路"这类真风险彻底淹没 ——
         一手副露前后役路完全一致、向听数=1 的零风险碰也被判"⚠️谨慎"。
         **这就是"碰杠都是谨慎"的元凶。**
      ② 断幺九提示只看"牌是不是幺九 + 手里剩几张幺九"，
         不看**是不是这次副露造成的**：门清手里本来就有幺九（断幺九早已
         做不成）时，碰一张字牌也要报"碰此幺九后断幺九不成立"——假警报。
      ③ 吃（chi）和碰共用同一套逻辑，没有任何专属维度。日麻里吃才是最
         该谨慎的：碰/杠消耗的是"手里多出来的同牌"，不动搭子；吃必须
         拿走**相邻两张**，直接牺牲一个现有搭子，且只能吃上家。

    修法：门清提示降为中性的 📌（只报打点，不参与"谨慎"裁决）；
          断幺九只在"因本次副露失去断幺九"时给 ⚠️；
          吃补"拆搭子"专属维度（拆两面 ⚠️ / 拆嵌张 📌）+ "只能吃上家"提示。
    """
    print('\n[组 R] 碰杠吃裁决精度（碰消误报 / 吃补专属风险）')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MahjongTile = mod.MahjongTile

    def mk(s, v):
        return MahjongTile(s, v)

    class _Var:
        def __init__(self, v='东'):
            self.v = v

        def get(self):
            return self.v

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '西'

        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    g = GUI.__new__(GUI)
    g.turn_manager = _TM()
    g.root = None
    g.round_wind_var = _Var('东')
    g.player_wind_var = _Var('西')
    g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_count = 4
    g.is_sanma = False
    g.current_dora_indicators = [mk('man', 1)]
    g._get_my_abs_seat_num = lambda: 2
    g._build_abs_to_relative_seat_map = (
        lambda: {0: 'west', 1: 'north', 2: 'east', 3: 'south'})

    def tips_of(hand, melds, tile, action, chi=None):
        return g._meld_yaku_tips(hand, melds, tile, action, chi)

    def verdict_of(tips, action='pon'):
        # 【r56.15】委托产品 _meld_verdict（裁决唯一入口铁律）—— 旧简化版
        # 只认 ❌/⚠️ 前缀，不识别"确定有役/唯一活路/可做"强信号，与产品
        # 口径脱节（R2 碰中确定有役却报"中性"即此坑）。strip() 去掉产品
        # 前缀自带的行尾空格，便于与断言字面量比对。
        return g._meld_verdict(tips, action).strip()

    # ---- R1 零风险的碰：门清 + 断幺九手 + 对子，碰后役路完全不变 ----
    H_R1 = [mk('man', 2), mk('man', 2), mk('man', 3), mk('man', 4),
            mk('man', 5), mk('man', 6), mk('pin', 3), mk('pin', 4),
            mk('pin', 5), mk('sou', 5), mk('sou', 6), mk('sou', 7),
            mk('pin', 8), mk('pin', 8)]
    t1 = tips_of(H_R1, [], mk('pin', 8), 'pon')
    check('R1 零风险的碰不再被判"谨慎"（r56.15：断幺九成立 ⇒ ✅推荐）',
          verdict_of(t1) == '✅推荐', f'{verdict_of(t1)} | {t1}')
    check('R1 仍给出"断幺九确定成立"的正向结论',
          any('断幺九确定成立' in t for t in t1), f'{t1}')

    # ---- R2 假警报：门清手里本来就有幺九，碰役牌 ----
    H_R2 = [mk('man', 2), mk('man', 3), mk('man', 4), mk('pin', 5),
            mk('pin', 6), mk('pin', 7), mk('sou', 2), mk('sou', 3),
            mk('sou', 4), mk('honor', 7), mk('honor', 7), mk('sou', 9),
            mk('sou', 9), mk('man', 5)]
    t2 = tips_of(H_R2, [], mk('honor', 7), 'pon')
    check('R2 碰役牌（中）不再以 ⚠️ 假报"破坏断幺九"',
          not any(t.startswith('⚠️') and '断幺九不成立' in t for t in t2), f'{t2}')
    check('R2 明说断幺九本不成立、与本次碰无关',
          any('与本次碰无关' in t for t in t2), f'{t2}')
    check('R2 役牌碰裁决 ✅推荐（碰中确定有役，强信号覆盖"只剩一条"⚠️）',
          verdict_of(t2) == '✅推荐', f'{verdict_of(t2)} | {t2}')
    check('R2 役牌仍被正面标出"确定有役"',
          any('确定有役' in t for t in t2), f'{t2}')

    # ---- R3 真死手必须保留：111m 副露挡断幺 + 三色松判据修正（r56.15）----
    # 【r56.15 修正旧假活路】旧"三色同顺只要两个花色"松判据把 man234+
    # sou234 算成已成立 ⇒ 曾判"⚠️ 只能靠【三色同顺】救回来"。三色同顺
    # 规则要求三花色同番顺（两色做不出）⇒ 收紧后该手是真死手，必须 ❌
    # （回归用户 2026-10-16 铁律："吃完无役还推荐 = 死胡同"）。
    H_R3 = [mk('man', 1), mk('man', 1), mk('man', 2), mk('man', 3),
            mk('man', 4), mk('pin', 5), mk('pin', 6), mk('pin', 7),
            mk('sou', 2), mk('sou', 3), mk('sou', 4), mk('sou', 5),
            mk('sou', 6), mk('sou', 7)]
    t3 = tips_of(H_R3, [], mk('man', 1), 'pon')
    check('R3 三色松判据修正后是真死手 ⇒ ❌不推荐（不许假活路复活）',
          verdict_of(t3) == '❌不推荐'
          and any('【立直】被打断' in t for t in t3), f'{verdict_of(t3)} | {t3}')

    # ---- R4 无役死胡同：仍 ❌ 且绝不掺 ✅（组 N 的核心不变量）----
    H_R4 = [mk('man', 3), mk('man', 3), mk('man', 7), mk('man', 8),
            mk('sou', 1), mk('sou', 1), mk('sou', 7), mk('sou', 8),
            mk('sou', 9), mk('sou', 5)]
    M_R4 = {'tiles': [mk('man', 4), mk('man', 5), mk('man', 6)],
            'type': 'chi', 'is_ankan': False}
    t4 = tips_of(H_R4, [M_R4], mk('sou', 1), 'pon')
    check('R4 无役副露仍是 ❌ 且不掺 ✅',
          verdict_of(t4) == '❌不推荐' and not any('✅' in t for t in t4), f'{t4}')

    # ---- R5 吃专属：拆两面搭子 → 成本提示 ----
    # 【r56.15】⚠️→📌：拆搭子是**成本**不是"和不了牌"的风险。用户 2026-10-19：
    # "最终有役就好，根据当前牌型看碰吃后有没有役" —— 裁决改由役路驱动，
    # 与"丧失门清"同一先例（真风险不能被成本提示淹没，否则吃永远推荐不出去）。
    # 【第三十八轮】役牌判据收紧（对子起步）：原 H_R5 里孤张 1z(东) 会让
    # 修复前的宽松判据把"役牌"算进 after routes（孤张做不出刻子役，假活
    # 路），R6 因此被短路成中性。现改为 1z1z 对子 —— 役牌 route 名副
    # 其实，R6 继续测它原本要测的"嵌张损失小"维度。
    H_R5 = [mk('man', 2), mk('man', 3), mk('man', 5), mk('man', 6),
            mk('pin', 7), mk('pin', 8), mk('sou', 2), mk('sou', 3),
            mk('sou', 4), mk('sou', 5), mk('sou', 5), mk('pin', 9),
            mk('honor', 1), mk('honor', 1)]
    t5 = tips_of(H_R5, [], mk('man', 4), 'chi', [mk('man', 2), mk('man', 3)])
    check('R5 吃拆两面搭子 → 📌 成本提示并说明原因（r56.15 起不拦 ✅）',
          any(t.startswith('📌') and '两面搭子' in t and '2万3万' in t for t in t5),
          f'{t5}')
    check('R5 吃有"只能吃上家"的固有提示',
          any('只能吃上家' in t for t in t5), f'{t5}')

    # ---- R6 吃嵌张 → 损失小 ----
    # 【r56.39】锁死口径复核：吃 4m（3m4m5m）后打 2m/6m ⇒ 暗手
    # 789p+234s+5s5s+1z1z 成听牌形 ⇒ 提速 1 真实（不是混传假值），
    # r56.16 立直保护不触发，维持 r56.15 ✅推荐。
    t6 = tips_of(H_R5, [], mk('man', 4), 'chi', [mk('man', 3), mk('man', 5)])
    check('R6 吃嵌张搭子损失小 → 📌 成本提示 + 役牌路线 ✅推荐（r56.15）',
          verdict_of(t6, 'chi') == '✅推荐'
          and any('嵌张' in t for t in t6)
          and any(t.startswith('📌') and '嵌张' in t for t in t6),
          f'{verdict_of(t6, "chi")} | {t6}')
    check('R6b 详情仍保留"只剩【役牌】一条役路"⚠️ 真风险（✅ 不吞风险）',
          any(t.startswith('⚠️') and '只剩【役牌】' in t for t in t6), f'{t6}')

    # ---- R7 门清提示降级为中性 ----
    check('R7 门清丧失是中性 📌（不再以 ⚠️ 参与裁决）',
          any(t.startswith('📌') and '丧失门清' in t for t in t1)
          and not any(t.startswith('⚠️') and '丧失门清' in t for t in t1),
          f'{t1}')
    check('R7 门清提示动词跟随动作（吃场景说"吃后"而不是"碰后"）',
          any('吃后丧失门清' in t for t in t6)
          and not any('碰后丧失门清' in t for t in t6), f'{t6}')

    # ---- R8 端到端：别家出牌的可碰建议不再无脑 ⚠️ ----
    g.player_hands['east'] = list(H_R1)
    g.player_melds['east'] = []
    g.public_discards = {'east': [], 'south': [], 'west': [],
                         'north': [mk('pin', 8)]}
    adv = g._analyze_meld_opportunities(mk('pin', 8), 1)
    pon_lines = [a for a in adv if '可碰' in a]
    check('R8 端到端：零风险的碰建议 ✅推荐（断幺九成立，不再谨慎）',
          bool(pon_lines) and all(a.startswith('🔔 ✅推荐 可碰') for a in pon_lines),
          f'{adv}')

    # 端到端：吃的建议必须带上专属成本标记（📌 拆搭子，一眼可辨）
    # 【r56.39】锁死口径复核：吃 4m 后打 2m/6m 即听牌 ⇒ 提速 1 真实，
    # 维持 r56.15 ✅推荐，拆搭子成本以 📌 保留在详情里。
    g.player_hands['east'] = list(H_R5)
    g.public_discards = {'east': [], 'south': [], 'west': [],
                         'north': [mk('man', 4)]}
    adv_chi = g._analyze_meld_opportunities(mk('man', 4), 1)
    chi_lines = [a for a in adv_chi if '可吃' in a]
    check('R8 端到端：吃建议不再被成本提示摁成 ⚠️谨慎（r56.15：役牌成立 ⇒ ✅）',
          bool(chi_lines) and all(a.startswith('🔔 ✅推荐 可吃') for a in chi_lines),
          f'{adv_chi}')
    check('R8 端到端：吃建议仍带 📌 拆搭子成本标记（一眼可辨）',
          bool(chi_lines) and all('拆掉手里的两面搭子' in a for a in chi_lines),
          f'{adv_chi}')

    # ---- R9 源码级 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('R9 死代码分支已删除（yaochu_after==0 且 tile 是幺九 永假）',
          'elif yaochu_after == 0 and tile.is_yaochu():' not in src)
    check('R9 无条件的"⚠️ 副露后丧失门清"文案已移除',
          "'⚠️ 副露后丧失门清（1翻），确保有役再碰'" not in src)
    check('R9 吃专属维度在位（拆搭子判定）',
          '吃要拆掉手里的' in src and "if action == 'chi' and chi_tiles" in src)
    check('R9 断幺九提示改为按"是否本次造成"归因',
          '与本次{_verb}无关' in src)


def group_s_meld_rescue():
    """无役手牌里"碰能救活"必须被推荐（用户反馈第四轮）

    用户原话：
      > "有时候我吃完别人的是无役的，然后我还有两个中，那肯定是推荐碰来让
      >  自己有役啊，这个如果我吃完无役那就别推荐的"

    复现出的两个毛病（诊断见 .workbuddy/tmp/diag_meld_rescue.py）：
      ① `_analyze_meld_suggestions` 把**所有对子合并成一行**、裁决取"最差的
         那个" ⇒ "碰中（三元牌，碰后确定有役）"被"碰3万（只剩一条役路）"
         连坐成 ⚠️谨慎，用户看不到"碰中就能有役"；
      ② 手牌本身无役时，用 `route_now['dead']` 直接判"碰了也和不了牌" ——
         拿**碰之前**的状态给**碰之后**下结论，把"碰了正好做出对对和"
         这类活路也一起枪毙了。
      ③ 更隐蔽的是口径分裂：主窗口建议区显示 "🔔 ⚠️谨慎 可碰: 中"，
         大字位却因为 `recommended = any('✅')` 显示 "✅推荐 可碰 中"。

    修法：新增唯一裁决入口 `_meld_verdict(tips, action)`，
          ❌不推荐 > ✅推荐（碰/杠的"确定有役/唯一活路"）> ⚠️谨慎 > 中性；
          可碰对子**按裁决分组分别成行**。吃不做 ✅ 提升（用户要求"吃要谨慎"）。
    """
    print('\n[组 S] 无役手牌的"碰能救活"（碰要推荐 / 吃要谨慎）')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MahjongTile = mod.MahjongTile
    from collections import Counter

    def mk(s, v):
        return MahjongTile(s, v)

    class _Var:
        def __init__(self, v='东'):
            self.v = v

        def get(self):
            return self.v

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '西'

        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    g = GUI.__new__(GUI)
    g.turn_manager = _TM()
    g.root = None
    g.round_wind_var = _Var('南')
    g.player_wind_var = _Var('西')
    g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g.player_count = 4
    g.is_sanma = False
    g.current_dora_indicators = [mk('man', 1)]
    g._get_my_abs_seat_num = lambda: 2
    g._build_abs_to_relative_seat_map = (
        lambda: {0: 'west', 1: 'north', 2: 'east', 3: 'south'})

    # ---- S1 门清多对子手：碰对子丢立直 ⇒ ⚠️谨慎 + 归因（第二十九轮）----
    # 【语义变更】旧断言"门清无役 ⇒ 碰出对对和是 ✅唯一活路"是错的：
    # 门清手牌随时可以立直（立直本身就是役），routes 恒含立直 ⇒ 不存在
    # "碰前已死"。碰对子丢掉的是立直，裁决 ⚠️谨慎 并点名归因。
    # （用户实战：门清好形手碰 1筒 被推荐 —— 碰掉的就是立直。）
    H_A = [mk('man', 3), mk('man', 3), mk('pin', 5), mk('pin', 5),
           mk('sou', 7), mk('sou', 7), mk('honor', 1), mk('honor', 1),
           mk('man', 2), mk('man', 4), mk('man', 6), mk('pin', 8), mk('pin', 9)]
    rA = g._open_hand_yaku_routes(H_A, [])
    check('S1 前置：门清手牌 routes 含立直（不是 dead）',
          rA['dead'] is False and '立直' in rA['routes'], f"{rA['routes']}")
    ms_a = g._analyze_meld_suggestions(list(H_A), Counter(H_A), False)
    # 注：本组测试桩 get_my_position 恒 'east' ⇒ 桩环境里"东"=自风役牌，
    # 碰东 ✅ 是桩语义下的正确输出（真实程序 get_my_position 由 player_wind
    # 驱动，两者一致）。断言收紧到**数牌对子**（3万/5筒/7条）。
    check('S1 门清手碰对子不再 ✅"唯一活路"（碰掉的是立直）',
          not any('唯一活路' in a for a in ms_a), f'{ms_a}')
    # 【r56.15 语义再变更】r56.6 修掉的是"谎报对对和可达"（旧判据"≥2 对"
    # 就说可达，实际 1 刻 + 2 对根本做不出）。现在 potential 口径：刻子副露+
    # 暗刻+对子 **== 4**（再碰/摸一组材料即成）且等效向听 <=2 才算可达。
    # 这手牌碰 3万 后 = 333m + 55p/77s/东东 共 4 组材料 + 2m4m6m 嵌张
    # （向听 2）⇒ 真·差一步 ⇒ 按用户 2026-10-19"最终有役就好"判 ✅推荐。
    # r56.6 的"假可达"仍由 round29 U1 / r566 C7（1碰+3对+3散，向听 3）
    # 等钉子钉着。
    # 【r56.82 口径修正】旧断言把 "1 刻 + 3 对"(=4 块)当成"对对和差一步"
    # —— 错:那还要再碰 3 组才成,是一手和不了牌的牌,却被推荐碰。
    # 精确判据:14 张态下 m(副露刻)+t(暗刻)+k(待转化对)==4 且留 1 对作将,
    # 差一步 ⇒ k==1 ⇒ **m+t==3 且对子 >=2**。H_A 碰 3万 后 = 333m +
    # 55p/77s/东东 + 246m + 89p,最多 1 刻 ⇒ 差得远,必须诚实报 ❌。
    check('S1b 碰数牌对子不再假报"对对和差一步"(1 刻 + 3 对差得远)',
          not any(a.startswith('🔔 ✅推荐 可碰') and '对对和' in a
                  for a in ms_a)
          and not any('再碰/摸一组刻子' in a for a in ms_a),
          f'{ms_a}')
    check('S1d 不再用旧话术谎报"只能靠【对对和】救回来"(r56.15 起 potential '
          '走"差一步可达"新文案;completed 路线仍为空)',
          not any('只能靠【对对和】救回来' in a for a in ms_a), f'{ms_a}')
    check('S1d2 诚实报"副露后无役"(无役的碰不推荐)',
          any('❌不推荐' in a and '无役' in a for a in ms_a), f'{ms_a}')
    # 【r56.82 正向钉】真·3 刻 + 2 对手:333m(碰)+555p+777s+99s+44m+2m
    # ⇒ m+t = 1+2 = 3、对子 2 组、向听 0 = **双碰听**。
    # 【口径变更（注明原因）】旧断言期望文案"再碰/摸一组刻子"——那是把
    # 这张手当成"差一步"的旧口径。但 3 刻 + 2 对 = 已听牌（等 9s/4m
    # 双碰），和了就是**已成立的对对和**，不该再讲"再碰一组"。
    # r56.82 起它进 routes ⇒ 文案为"✅ 碰后可做【对对和】（副露后仍有役）"。
    H_G = [mk('man', 3), mk('man', 3), mk('pin', 5), mk('pin', 5), mk('pin', 5),
           mk('sou', 7), mk('sou', 7), mk('sou', 7), mk('sou', 9), mk('sou', 9),
           mk('man', 4), mk('man', 4), mk('man', 2)]
    ms_g = g._analyze_meld_suggestions(list(H_G), Counter(H_G), False)
    check('S1e 真·3 刻 + 2 对（双碰听）⇒ 对对和是**成立役路**，不再讲"再碰一组"',
          any('对对和' in a and '副露后仍有役' in a for a in ms_g)
          and not any('再碰/摸一组刻子' in a for a in ms_g), f'{ms_g}')
    check('S1e 且对对和方向(3 组刻子+2 对子)被正面标出',
          any('✅ 对对和路线' in a for a in ms_g), f'{ms_g}')
    # 【r56.82 口径统一钉】"✅ 对对和路线"文案必须与 routes 同源：
    # 旧版这里是独立算式 `trip_melds+trips+pairs >= 5`，与 _open_hand_yaku_routes
    # 的 routes 判据两套口径 ⇒ 会出现"文案说对对和路线、裁决又说无役"的分裂。
    # 断言：H_A（1 刻+3 对，routes 无对对和）不得出现该文案。
    check('S1e2 对对和文案与 routes 同源（routes 无 ⇒ 不刷"对对和路线"）',
          not any('✅ 对对和路线' in a for a in ms_a), f'{ms_a}')
    check('S1c 不再出现"碰了也和不了牌"的误判',
          not any('碰了也和不了牌' in a for a in ms_a), f'{ms_a}')

    # ---- S2 副露手 + 中中：碰中必须单独标 ✅推荐 ----
    # 【r56.15】补设 player_melds（H_B/M_B 本就是"已副露 456m"的场景，
    # 旧断言在两种装配下都过所以没设；r56.15 potential 起装配会影响裁决，
    # 这里按真实场景钉死）。
    H_B = [mk('man', 3), mk('man', 3), mk('man', 7), mk('man', 8),
           mk('honor', 7), mk('honor', 7), mk('sou', 7), mk('sou', 8),
           mk('sou', 9), mk('sou', 5)]
    M_B = {'tiles': [mk('man', 4), mk('man', 5), mk('man', 6)],
           'type': 'chi', 'is_ankan': False}
    g.player_melds['east'] = [dict(M_B)]
    ms_b = g._analyze_meld_suggestions(list(H_B), Counter(H_B), True)
    pon_lines = [a for a in ms_b if '可碰' in a]
    check('S2 碰"中"（三元牌，确定有役）单独成行并标 ✅推荐',
          any(a.startswith('🔔 ✅推荐 可碰: 中') for a in pon_lines),
          f'{pon_lines}')
    check('S2 碰"3万"不再与"中"混为一谈（单独成行；r56.15：断幺九成立 ⇒ ✅推荐）',
          any(a.startswith('🔔 ✅推荐 可碰: 3万') for a in pon_lines),
          f'{pon_lines}')
    check('S2 ✅推荐行里明确写了"碰后确定有役"',
          any(a.startswith('🔔 ✅推荐 可碰: 中') and '确定有役' in a
              for a in pon_lines), f'{pon_lines}')

    # ---- S3 无役手 + 碰救不了 → 仍 ❌ ----
    H_C = [mk('man', 3), mk('man', 3), mk('man', 7), mk('man', 8),
           mk('sou', 1), mk('sou', 1), mk('sou', 7), mk('sou', 8),
           mk('sou', 9), mk('sou', 5)]
    M_C = {'tiles': [mk('man', 4), mk('man', 5), mk('man', 6)],
           'type': 'chi', 'is_ankan': False}
    g.player_melds['east'] = [dict(M_C)]
    ms_c = g._analyze_meld_suggestions(list(H_C), Counter(H_C), True)
    check('S3 无役且碰救不了 ⇒ 仍 ❌不推荐（不许被"救活"逻辑放过）',
          any(a.startswith('🔔 ❌不推荐 可碰') for a in ms_c)
          and not any(a.startswith('🔔 ✅推荐 可碰') for a in ms_c),
          f'{ms_c}')

    # ---- S4 端到端：别家打中 → 碰建议 ✅推荐 ----
    g.player_hands['east'] = list(H_B)
    g.player_melds['east'] = [dict(M_B)]
    g.public_discards = {'east': [], 'south': [], 'west': [],
                         'north': [mk('honor', 7)]}
    adv_pon = g._analyze_meld_opportunities(mk('honor', 7), 1)
    check('S4 端到端：别家打中 ⇒ 碰建议标 ✅推荐（旧实现是 ⚠️谨慎）',
          any(a.startswith('🔔 ✅推荐 可碰: 中') for a in adv_pon), f'{adv_pon}')

    # ---- S5 端到端：吃不能救活（r56.15 收紧三色 completed 判据后）----
    # 【r56.15 修正旧假活路】H_C + 456m 副露手吃 6s：旧"三色只要两个
    # 花色"松判据（man456 + sou678）把缺 pin 一家的死手报成"唯一活路
    # 【三色同顺】✅"。三色同顺规则要求三花色同番顺 ⇒ 收紧后真死手，
    # 回到 ❌（用户 2026-10-16 铁律："吃完无役还推荐 = 死胡同"）。
    g.player_hands['east'] = list(H_C)
    g.player_melds['east'] = [dict(M_C)]
    g.public_discards = {'east': [], 'south': [], 'west': [],
                         'north': [mk('sou', 6)]}
    adv_chi = g._analyze_meld_opportunities(mk('sou', 6), 1)
    check('S5 三色松判据修正 ⇒ 吃 6s ❌不推荐（假活路不复活）',
          any(a.startswith('🔔 ❌不推荐 可吃') for a in adv_chi), f'{adv_chi}')
    check('S5 ❌ 文案点明"副露也救不回来"',
          any(a.startswith('🔔 ❌不推荐 可吃') and '副露也救不回来' in a
              for a in adv_chi), f'{adv_chi}')

    # ---- S6 _meld_verdict 单元：优先级 ❌ > ✅(碰/杠) > ⚠️ > 空 ----
    V = GUI._meld_verdict
    check('S6 ❌ 优先级最高（即便同时有 ✅ 和 ⚠️）',
          V(['❌ 不推荐：副露后无役', '✅ 确定有役', '⚠️ 只剩一条役路'], 'pon')
          == '❌不推荐 ')
    check('S6 碰/杠见"确定有役"⇒ ✅推荐（即便同时有 ⚠️）',
          V(['✅ 三元牌(中)，碰后确定有役！', '⚠️ 副露后只剩【役牌】一条役路'],
            'pon') == '✅推荐 ')
    check('S6 碰见"唯一活路"⇒ ✅推荐',
          V(['✅ 碰后可做【对对和】（原本无役，这是唯一活路）'], 'pon')
          == '✅推荐 ')
    check('S6 吃见"确定有役"但带 📌 拆搭子成本 ⇒ ✅推荐（r56.15 起同口径）',
          V(['✅ 吃后确定有役', '📌 吃要拆掉手里的两面搭子'], 'chi')
          == '✅推荐 ')
    # 【r56.17 口径更新（用户 11:36"对吃放的太宽了吧"）】吃见"仍有役可做"
    # （远景 potential）不再 ✅推荐；碰/杠保持 r56.15 口径。
    # 纯 tips（无 ⚠️ 行）⇒ 中性空串；实战 tips 由 _meld_yaku_tips 补
    # "⚠️ 没有成立役路"行 ⇒ ⚠️谨慎（端到端见 r5615 探针 C4）。
    check('S6 吃只有远景 potential ⇒ 非 ✅（r56.17 收紧，原 r56.15 ✅）',
          V(['✅ 吃后仍有役可做：【断幺九】（暗手剩1张幺九，打掉打成）'], 'chi')
          == '')
    check('S6 碰只有远景 potential 仍 ✅推荐（r56.15 口径不变）',
          V(['✅ 碰后仍有役可做：【断幺九】（暗手剩1张幺九，打掉打成）'], 'pon')
          == '✅推荐 ')
    check('S6 吃见"可做【成立役路】"仍 ✅推荐',
          V(['✅ 吃后可做【役牌】（副露后仍有役）'], 'chi') == '✅推荐 ')
    check('S6 吃救活且无 ⚠️（无损）⇒ ✅推荐',
          V(['✅ 吃后可做【三色同顺】（原本无役，这是唯一活路）'], 'chi')
          == '✅推荐 ')
    check('S6 只有 ⚠️ ⇒ ⚠️谨慎；只有 📌 ⇒ 中性',
          V(['⚠️ 客风牌，碰后无役'], 'pon') == '⚠️谨慎 '
          and V(['📌 碰后丧失门清（1翻）'], 'pon') == '')

    # ---- S7 源码级：裁决收敛到唯一入口 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('S7 裁决逻辑收敛到 _meld_verdict（4 处调用：碰/杠/吃/面板）',
          src.count('self._meld_verdict(') >= 4
          and 'def _meld_verdict(tips, action):' in src)
    check('S7 旧的 route_now["dead"] 误判分支已删除',
          "elif route_now['dead']:" not in src)


def group_t_defense_reading():
    """防守：按对手读牌 + 危险度 + 攻守判断（2026-10-16 用户反馈第五轮）

    用户原话：
      > "我发现我们这个老被点炮，也赢不了，我觉得最大的问题是没有根据别家的
      >  出牌来推算他要的牌，然后纳入算法的考虑范围，来明确做牌和弃牌策略"

    诊断（.workbuddy/tmp/diag_defense.py）确认三个结构性缺陷：
      ① 筋牌口径错 —— 旧 `_evaluate_safety` 把**全场**舍牌混成一个池子算筋，
         实测"4万是闲家打的"与"4万是立直者自己打的"两种情况安全度**完全相同**，
         于是给出虚假安全感；
      ② 危险度不分对手 —— 旧函数体里 `riichi_players` 出现 0 次；
      ③ 舍牌顺序完全没用 —— `public_discards` 保序存着，却只被 `[-1]` 取过。

    修法：新增 `_read_opponent_profile`（读牌）/ `_danger_against`（单对手危险度）
    / `_evaluate_tile_danger_by_opponent` / `_assess_defense_state`（攻守判断），
    并在**存在立直者**时用"按对手危险度"替换原来的通用安全度项。
    无立直者的局面走原路径，行为不变（这是 Top1 18/20 零翻转的原因）。
    """
    print('\n[组 T] 防守读牌（按对手危险度 / 筋口径 / 攻守判断）')

    import re as _re
    import tkinter as tk
    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MahjongTile = mod.MahjongTile
    from collections import Counter

    def mk(s, v):
        return MahjongTile(s, v)

    class _Var:
        def __init__(self, v=''):
            self.v = v

        def get(self):
            return self.v

        def set(self, v):
            self.v = v

    class _Overlay:
        def is_visible(self):
            return False

        def update_log(self, *a, **k):
            pass

        def update_hand(self, *a, **k):
            pass

        def update_recommend(self, *a, **k):
            pass

        def update_win_rate(self, *a, **k):
            pass

        def clear_all(self):
            pass

        def hide(self):
            pass

        def show(self):
            pass

    POS = {0: 'west', 1: 'north', 2: 'east', 3: 'south'}

    def make_gui():
        g = GUI.__new__(GUI)
        g.root = tk.Tk()
        g.root.withdraw()
        g.turn_manager = type('TM', (), {
            'wind_names': {'east': '东', 'south': '南', 'west': '西', 'north': '北'},
            'player_wind': '东',
            'get_my_position': lambda self=None: 'east',
            'get_relative_positions': lambda self=None: {
                'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'},
            'set_player_wind': lambda *a, **k: None,
            'set_dealer_status': lambda *a, **k: None,
        })()
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.round_wind_var = _Var('东')
        g.player_wind_var = _Var('东')
        g.is_dealer_var = _Var(False)
        g.current_dora_indicators = []
        g.is_sanma = False
        g.player_count = 4
        g.mini_overlay = _Overlay()
        g.riichi_players = set()
        g._riichi_turn = {}
        g.north_tiles_drawn = {}
        g._is_my_turn = True
        g._analysis_thread = None
        g._last_hand_snapshot = None
        g._analysis_loading_active = False
        g._my_last_discard = None
        g._my_discard_hand_before = None
        g._meld_alert = None
        g._meld_alert_ttl = 9.0
        g._meld_alert_blink = 0
        g._meld_alert_running = False
        g._meld_alert_job = None
        g._stop_analysis_loading = lambda: None
        g._update_work_log = lambda m: None
        g._stop_meld_flash = lambda: None
        g._start_mini_meld_flash = lambda *a, **k: None
        g._start_win_rate_calculation = lambda *a, **k: None
        g._update_hand_display = lambda: None
        g._update_discard_combo = lambda: None
        g._update_meld_display = lambda: None
        g._update_other_players_display = lambda: None
        g._update_wind_relations_display = lambda: None
        g._update_current_position_display = lambda: None
        g._sync_current_to_overlay = lambda: None
        g.analysis_text = tk.Text(g.root)
        g.rec_text = tk.Text(g.root)
        g.rec_highlight_lbl = tk.Label(g.root)
        g.work_log_text = _Var('')
        g._get_my_abs_seat_num = lambda: 2
        g._build_abs_to_relative_seat_map = lambda: dict(POS)
        # 【r57.47 测试桩补齐】`_opp_tsumogiri` 是 r57.39 去重时引入的
        # （`__init__` L2012 初始化），本组 make_gui 没跟着补 ⇒ 组 T 一进门
        # 就在 `_read_opponent_profile` 抛 AttributeError，后面整组跑不到。
        # 这里补上空 dict（"没观察到摸切信息"的合法初值）。
        g._opp_tsumogiri = {}
        g.root.after = lambda ms, fn=None, *a: (fn(*a) if fn else None)
        return g

    # ================= T1 读牌画像 =================
    g = make_gui()
    g.public_discards['south'] = [mk('man', 4), mk('pin', 9), mk('pin', 3),
                                  mk('pin', 6), mk('pin', 8), mk('pin', 2)]
    g.player_melds['south'] = [{'tiles': [mk('sou', 5)] * 3,
                                'type': 'pon', 'is_ankan': False}]
    prof = g._read_opponent_profile('south')
    check('T1 舍牌按时间序保留（第0张是最早打的）',
          prof['discards'][0] == mk('man', 4) and prof['n_discard'] == 6,
          f"n={prof['n_discard']}")
    check('T1 绝对安全牌 = 他自己的舍牌 + 他副露里的牌',
          mk('man', 4) in prof['safe_tiles']
          and mk('sou', 5) in prof['safe_tiles'],
          f"{sorted(str(t) for t in prof['safe_tiles'])}")
    check('T1 花色倾向：他一直打筒子 ⇒ 筒子占比高',
          prof['suit_ratio']['pin'] > 0.7
          and prof['suit_ratio']['sou'] == 0.0,
          f"{prof['suit_ratio']}")
    check('T1 副露花色被识别（他碰过条子）',
          'sou' in prof['meld_suits'] and prof['meld_count'] == 1,
          f"{prof['meld_suits']}")

    # ================= T2 筋只看对手自己（核心修复）=================
    g2 = make_gui()
    g2.riichi_players = {3}           # 南家（seat 3）立直
    # 场景 A：4万是「闲家西家」打的，立直者南家从没打过 4万
    g2.public_discards['west'] = [mk('man', 4)]
    g2.public_discards['south'] = []
    danger_A = g2._evaluate_tile_danger_by_opponent(mk('man', 1))['south']
    # 场景 B：4万是「立直者南家自己」打的
    g2.public_discards['west'] = []
    g2.public_discards['south'] = [mk('man', 4)]
    danger_B = g2._evaluate_tile_danger_by_opponent(mk('man', 1))['south']
    check('T2 筋只认"该对手自己打过"：闲家打的 4万不算对立直者的筋',
          danger_A > danger_B,
          f'闲家打的={danger_A} vs 立直者自己打的={danger_B}')
    check('T2 这正是不打补丁时两个场景完全相同的那个 bug',
          danger_A != danger_B, f'{danger_A} == {danger_B}？')

    # ================= T3 现物 / 副露牌 = 绝对安全 =================
    g3 = make_gui()
    g3.riichi_players = {3}
    g3.public_discards['south'] = [mk('man', 5)]
    d_own = g3._evaluate_tile_danger_by_opponent(mk('man', 5))['south']
    check('T3 立直者自己打过的牌 ⇒ 危险度 0（绝对现物）', d_own == 0, f'{d_own}')
    g3.player_melds['south'] = [{'tiles': [mk('sou', 7)] * 3,
                                 'type': 'pon', 'is_ankan': False}]
    d_meld = g3._evaluate_tile_danger_by_opponent(mk('sou', 7))['south']
    check('T3 他副露里的牌 ⇒ 危险度 0', d_meld == 0, f'{d_meld}')

    # ================= T4 立直放大 vs 闲家 =================
    g4 = make_gui()
    g4.public_discards['south'] = [mk('pin', 1)]      # 立直者
    g4.public_discards['north'] = [mk('pin', 1)]      # 闲家
    g4.riichi_players = {3}                            # 只有南家立直
    dd = g4._evaluate_tile_danger_by_opponent(mk('pin', 5))
    check('T4 同一张生张，对**立直者**的危险度高于对闲家',
          dd['south'] > dd['north'], f"南(立直)={dd['south']} 北(闲)={dd['north']}")
    check('T4 危险度逐个对手给出（不是单一分数）',
          set(dd.keys()) == {'south', 'west', 'north'}, f"{list(dd.keys())}")

    # ================= T5 攻守判断 =================
    g5 = make_gui()
    g5.riichi_players = {3}
    g5.public_discards['south'] = [mk('man', 1)]
    ugly = [mk('man', 2), mk('man', 5), mk('man', 8),
            mk('pin', 2), mk('pin', 5), mk('pin', 8),
            mk('sou', 2), mk('sou', 5), mk('sou', 8),
            mk('honor', 1), mk('honor', 2), mk('honor', 3), mk('honor', 4)]
    _t, folding_ugly, _w = g5._assess_defense_state(ugly, 3)
    check('T5 有人立直 + 我 3 向听 ⇒ 判定转入全弃',
          folding_ugly is True, f'{folding_ugly}')
    _t2, folding_big, _w2 = g5._assess_defense_state(
        [mk('man', 2)] * 3 + [mk('sou', 3)] * 3 + [mk('pin', 4)] * 3
        + [mk('pin', 5)] * 3 + [mk('man', 9)] * 1, 0)
    check('T5 有人立直但我已听牌且有刻子(有打点) ⇒ 不弃和，仍可进攻',
          folding_big is False, f'{folding_big}')
    g5b = make_gui()
    _t3, folding_none, _w3 = g5b._assess_defense_state(ugly, 3)
    check('T5 没人立直 ⇒ 不进入全弃模式',
          folding_none is False, f'{folding_none}')

    # ================= T6 端到端：立直后安全牌被顶上来 =================
    # 手牌：456万 / 789筒 / 22条 / 55条 / 34条 + 孤张 2万、5筒
    HAND = [mk('man', 4), mk('man', 5), mk('man', 6),
            mk('pin', 7), mk('pin', 8), mk('pin', 9),
            mk('sou', 2), mk('sou', 2), mk('sou', 5), mk('sou', 5),
            mk('sou', 3), mk('sou', 4),
            mk('man', 2), mk('pin', 5)]

    def run_analysis(riichi, south_disc, label):
        gg = make_gui()
        gg.player_hands['east'] = list(HAND)
        gg.player_melds['east'] = []
        gg.public_discards['south'] = list(south_disc)
        gg.public_discards['north'] = []
        gg.public_discards['west'] = []
        gg.riichi_players = set(riichi)
        gg._last_hand_snapshot = None
        gg._smart_discard_analysis_core()
        txt = gg.analysis_text.get('1.0', 'end')
        m = _re.search(r'出 (\S+?)（手中', txt)
        top = m.group(1) if m else None
        try:
            gg.root.destroy()
        except Exception:
            pass
        return top, txt

    top_plain, txt_plain = run_analysis(set(), [], '无立直')
    top_riichi, txt_riichi = run_analysis({3}, [mk('pin', 5)], '南家立直')

    check('T6 无立直时首选按牌效（孤张 2万 先走）',
          top_plain == '2万', f'实际 {top_plain}')
    check('T6 南家立直后，他的现物 5筒 被顶到首选（安全优先）',
          top_riichi == '5筒', f'实际 {top_riichi}')
    check('T6 立直场景的报告里出现逐张危险度标注',
          '危险' in txt_riichi or '现物' in txt_riichi,
          txt_riichi[-260:].replace('\n', ' / '))
    check('T6 立直场景报告里有攻守判断结论',
          '攻守判断' in txt_riichi, txt_riichi[:200].replace('\n', ' / '))
    check('T6 一向听面对立直不再整手交枪（r57.82："防有点高"⇒ 向听1 交加权评分）',
          '(全弃)' not in txt_riichi,
          [l for l in txt_riichi.split('\n') if '(全弃)' in l][:1])
    check('T6 无立直场景不带危险度标注（行为与旧版一致）',
          '危险' not in txt_plain and '攻守判断' not in txt_plain)

    # ================= T9 读牌结论：推算"他要什么牌" =================
    # 用户原话点名要"根据别家的出牌来推算他要的牌" —— 不能只给一个危险分，
    # 要把推理链（副露花色/舍牌倾向/一门没打过）摊开。
    gg = make_gui()
    gg.player_hands['east'] = list(HAND)
    gg.public_discards['south'] = [mk('pin', 1), mk('pin', 3), mk('pin', 7),
                                   mk('pin', 8), mk('man', 2), mk('man', 3)]
    gg.riichi_players = {3}
    gg._last_hand_snapshot = None
    gg._smart_discard_analysis_core()
    txt9 = gg.analysis_text.get('1.0', 'end')
    try:
        gg.root.destroy()
    except Exception:
        pass
    check('T9 有立直者 ⇒ 报告给出"读牌"结论行（不只一个危险分）',
          '🔍 读牌' in txt9, txt9[:300].replace('\n', ' / '))
    check('T9 立直者舍牌以筒为主 ⇒ 提示"筒子相对安全"',
          '筒子相对安全' in txt9,
          [l for l in txt9.split('\n') if '读牌' in l][:1])
    check('T9 立直者一张条都没打过 ⇒ 提示"条最可疑"',
          '条最可疑' in txt9,
          [l for l in txt9.split('\n') if '读牌' in l][:1])

    gg2 = make_gui()
    gg2.player_hands['east'] = list(HAND)
    gg2.public_discards['south'] = [mk('man', 1), mk('man', 2), mk('man', 3)]
    gg2.player_melds['south'] = [{'tiles': [mk('sou', 6)] * 3,
                                  'type': 'pon', 'is_ankan': False}]
    gg2.riichi_players = set()
    gg2._last_hand_snapshot = None
    gg2._smart_discard_analysis_core()
    txt9b = gg2.analysis_text.get('1.0', 'end')
    try:
        gg2.root.destroy()
    except Exception:
        pass
    check('T9 别家副露条子 ⇒ 读牌提示"副露碰1条（刻子方向）⇒ 条危险"（无立直也给）',
          '🔍 读牌' in txt9b and '副露碰1' in txt9b
          and '刻子方向' in txt9b and '条危险' in txt9b,
          [l for l in txt9b.split('\n') if '读牌' in l][:1])
    check('T9 无立直也无副露 ⇒ 不出现读牌行（避免噪音）',
          '读牌' not in txt_plain,
          txt_plain[:160].replace('\n', ' / '))

    # ================= T7 立直巡目记录 =================
    g7 = make_gui()
    g7.public_discards['south'] = [mk('pin', 1), mk('pin', 2), mk('pin', 3)]
    mod7 = _load_gui_module()
    check('T7 _riichi_turn 容器已初始化',
          hasattr(g7, '_riichi_turn') and isinstance(g7._riichi_turn, dict))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('T7 立直成功时记录"立直时已舍牌数"',
          "self._riichi_turn[_rp] = len(" in src)
    check('T7 换局时清空立直巡目记录',
          src.count('self._riichi_turn = {}') >= 2)

    # ================= T8 源码级：防守模块在位 =================
    check('T8 读牌画像与按对手危险度方法在位',
          'def _read_opponent_profile(' in src
          and 'def _danger_against(' in src
          and 'def _evaluate_tile_danger_by_opponent(' in src
          and 'def _assess_defense_state(' in src
          and 'def _riichi_pos_set(' in src)
    check('T8 评分里"有立直者 ⇒ 用按对手危险度"的分支在位',
          'defense_term = (danger_score * w_danger' in src
          and 'shanten_weight = 8.0 if fold_mode else 50.0' in src)

    # ================= U 吃碰杠读牌（第六轮） =================
    print('\n[组 U] 别家吃碰杠读牌（记录 → 画像 → 危险度 → 评分 → 显示）')

    # ---- U1 画像导出副露细节 ----
    gU = make_gui()
    gU.player_melds['south'] = [
        {'tiles': [mk('man', 1), mk('man', 2), mk('man', 3)],
         'type': 'chi', 'is_ankan': False, 'turn': 3},
        {'tiles': [mk('honor', 7)] * 3, 'type': 'pon', 'is_ankan': False, 'turn': 4},
    ]
    pu = gU._read_opponent_profile('south')
    check('U1 画像导出 meld_types（吃/碰各几组）',
          pu['meld_types'].get('chi') == 1 and pu['meld_types'].get('pon') == 1,
          f"{dict(pu['meld_types'])}")
    check('U1 画像导出 meld_tiles（副露的具体牌，供读"数字段"）',
          len(pu['meld_tiles']) == 6
          and mk('man', 1) in pu['meld_tiles'] and mk('honor', 7) in pu['meld_tiles'],
          f"{len(pu['meld_tiles'])} 张")
    check('U1 画像识别"副露含字牌"（役牌/混一色方向）',
          pu['meld_honor'] is True, f"{pu['meld_honor']}")
    check('U1 画像识别"副露含幺九"（⇒不做断幺九）',
          pu['meld_yaochu'] is True, f"{pu['meld_yaochu']}")
    check('U1 画像识别"早巡副露"（第3巡就吃 ⇒ 速攻信号）',
          pu['meld_early'] is True and pu['meld_chow_turn'] == 3,
          f"turn={pu['meld_chow_turn']} early={pu['meld_early']}")
    gU.player_melds['west'] = [
        {'tiles': [mk('pin', 4), mk('pin', 5), mk('pin', 6)],
         'type': 'chi', 'is_ankan': False, 'turn': 12}]
    pw = gU._read_opponent_profile('west')
    check('U1 晚巡副露不算速攻（第12巡）',
          pw['meld_early'] is False, f"turn={pw['meld_chow_turn']}")

    # ---- U2 暗杠不透露"在做这门" ----
    gU2 = make_gui()
    gU2.player_melds['south'] = [
        {'tiles': [mk('sou', 8)] * 4, 'type': 'kan', 'is_ankan': True, 'turn': 2}]
    pu2 = gU2._read_opponent_profile('south')
    check('U2 暗杠不进 meld_suits（暗杠不等于"在做这门"，避免误判）',
          'sou' not in pu2['meld_suits'], f"{pu2['meld_suits']}")
    check('U2 暗杠的 4 张仍算进"绝对安全牌"',
          mk('sou', 8) in pu2['safe_tiles'])
    gU2.player_melds['north'] = [
        {'tiles': [mk('sou', 8)] * 3, 'type': 'pon', 'is_ankan': False, 'turn': 2}]
    check('U2 明碰则进 meld_suits（明副露才暴露在做这门）',
          'sou' in gU2._read_opponent_profile('north')['meld_suits'])

    # ---- U3 数字段方向性：吃123万 vs 吃789万 ----
    gA = make_gui()
    gA.player_melds['south'] = [
        {'tiles': [mk('man', 1), mk('man', 2), mk('man', 3)],
         'type': 'chi', 'is_ankan': False, 'turn': 3}]
    gB = make_gui()
    gB.player_melds['south'] = [
        {'tiles': [mk('man', 7), mk('man', 8), mk('man', 9)],
         'type': 'chi', 'is_ankan': False, 'turn': 3}]
    pA = gA._read_opponent_profile('south')
    pB = gB._read_opponent_profile('south')
    # 探针用 4万/6万（不在这两组副露里，只反映"邻域方向性"）
    mr_A_4 = gA._meld_risk_component(mk('man', 4), pA)
    mr_A_6 = gA._meld_risk_component(mk('man', 6), pA)
    mr_B_4 = gB._meld_risk_component(mk('man', 4), pB)
    mr_B_6 = gB._meld_risk_component(mk('man', 6), pB)
    check('U3 吃低张(123万) ⇒ 4万比"他吃789万"时更危险（数字段有方向性）',
          mr_A_4 > mr_B_4, f'吃123:{mr_A_4} vs 吃789:{mr_B_4}')
    check('U3 吃高张(789万) ⇒ 6万比"他吃123万"时更危险',
          mr_B_6 > mr_A_6, f'吃789:{mr_B_6} vs 吃123:{mr_A_6}')
    check('U3 副露里那几张牌本身 ⇒ 读牌项为 0（他已拿走，绝对安全）',
          gA._meld_risk_component(mk('man', 2), pA) == 0.0
          and gA._evaluate_tile_danger_by_opponent(mk('man', 1))['south'] == 0
          and gA._evaluate_tile_danger_by_opponent(mk('man', 3))['south'] == 0)

    # ---- U4 类型语义：碰/杠 vs 吃 ----
    gC = make_gui()
    gC.player_melds['south'] = [
        {'tiles': [mk('man', 5)] * 3, 'type': 'pon', 'is_ankan': False, 'turn': 4}]
    pC = gC._read_opponent_profile('south')
    check('U4 碰数牌 ⇒ 该花色中张判"刻子方向"（危险 ≥2）',
          gC._meld_risk_component(mk('man', 4), pC) >= 2.0
          and gC._meld_risk_component(mk('man', 6), pC) >= 2.0,
          f"4m={gC._meld_risk_component(mk('man', 4), pC)}")
    check('U4 碰过的牌本身 ⇒ 绝对安全（他不要了）',
          gC._evaluate_tile_danger_by_opponent(mk('man', 5))['south'] == 0)
    check('U4 与他副露无关的花色 ⇒ 读牌项为 0（不冤枉别的花色）',
          gC._meld_risk_component(mk('pin', 4), pC) == 0.0
          and gC._meld_risk_component(mk('sou', 5), pC) == 0.0)

    # ---- U5 碰字牌 ⇒ 其余字牌也危险 ----
    gE = make_gui()
    gE.player_melds['south'] = [
        {'tiles': [mk('honor', 5)] * 3, 'type': 'pon', 'is_ankan': False, 'turn': 2}]
    pE = gE._read_opponent_profile('south')
    check('U5 碰过白 ⇒ 其余字牌(发/中)读牌项 > 0（役牌/混一色方向）',
          gE._meld_risk_component(mk('honor', 6), pE) > 0
          and gE._meld_risk_component(mk('honor', 7), pE) > 0,
          f"发={gE._meld_risk_component(mk('honor', 6), pE)}")
    check('U5 碰过白 ⇒ 数牌不受这套字牌规则影响',
          gE._meld_risk_component(mk('pin', 5), pE) == 0.0)

    # ---- U6 端到端：报告里出现吃碰杠读牌 ----
    HAND2 = [mk('man', 4), mk('man', 5), mk('man', 6),
             mk('pin', 7), mk('pin', 8), mk('pin', 9),
             mk('sou', 2), mk('sou', 2), mk('sou', 5), mk('sou', 5),
             mk('sou', 3), mk('sou', 4),
             mk('man', 2), mk('pin', 5)]

    def run_u(melds_south, label):
        gg = make_gui()
        gg.player_hands['east'] = list(HAND2)
        gg.public_discards['south'] = [mk('pin', 3), mk('pin', 4),
                                       mk('pin', 6), mk('man', 1),
                                       mk('man', 9), mk('sou', 1)]
        gg.player_melds['south'] = melds_south
        gg.riichi_players = set()
        gg._last_hand_snapshot = None
        gg._smart_discard_analysis_core()
        t = gg.analysis_text.get('1.0', 'end')
        try:
            gg.root.destroy()
        except Exception:
            pass
        return t

    tU = run_u([{'tiles': [mk('man', 4), mk('man', 5), mk('man', 6)],
                 'type': 'chi', 'is_ankan': False, 'turn': 3}], '吃456万')
    check('U6 别家吃万子 ⇒ 读牌行出现"副露吃1万…（顺子方向）"',
          '副露吃1万' in tU and '顺子方向' in tU,
          [l for l in tU.split('\n') if '读牌' in l][:1])
    tU2 = run_u([{'tiles': [mk('sou', 5)] * 3,
                  'type': 'pon', 'is_ankan': False, 'turn': 10}], '碰5条')
    check('U6 别家碰条子 ⇒ 读牌行出现"副露碰1条（刻子方向）"',
          '副露碰1条' in tU2 and '刻子方向' in tU2,
          [l for l in tU2.split('\n') if '读牌' in l][:1])
    tU3 = run_u([], '无副露')
    check('U6 别家没有副露 ⇒ 不出现副露读牌行（避免噪音）',
          '副露吃' not in tU3 and '副露碰' not in tU3 and '刻子方向' not in tU3,
          [l for l in tU3.split('\n') if '读牌' in l][:1])

    # A/B 对照：同一手牌，唯一变量是"别家吃了456万"
    # 期望：落在对手副露牌段里的 2万 被降权、掉出 Top2（防守闸门生效）
    def _tops(t):
        return _re.findall(r'[🥇🥈] 出 (\S+?)（手中', t)
    check('U6 落在他副露牌段里的牌被降权掉出 Top2（A/B 对照）',
          '2万' in _tops(tU3) and '2万' not in _tops(tU),
          f"无副露={_tops(tU3)} vs 吃456万={_tops(tU)}")
    # 【r58.18 口径更新】原来这里钉死 '5筒' 进 Top2。r58.18 的「守门漏兜底」
    # 在**同一场景**里发现 5筒 危险 9 而 9筒 危险 6（差 3 档），于是允许退
    # 一手向听把 9筒 顶上来 —— Top2 变成 ['9筒','5条']，5筒 被挤出。
    # 这不是回归，是本次补丁的**设计行为**（关掉 `ZSMJ_SAFETY_GATE_DROP_TENPAI`
    # 立刻回到 ['5筒','5条']，已实测）。本断言的**原意**是"他没在做的花色
    # （筒）有牌补位上来"，对具体是哪一张没有要求 ⇒ 改成按花色断言，
    # 收窄的部分由 `probe_r5818` 单独钉死（那里断言 9筒 危险6 顶替 5筒 危险9）。
    check('U6 他没在做的花色（筒）的牌补位上来',
          any(t.endswith('筒') for t in _tops(tU)), f"{_tops(tU)}")
    check('U6 有人副露时该牌被打上"疑似对手牌/在副露花色内"标记（若进 Top2）',
          ('在他副露的花色内' in tU or '疑似对手牌' in tU
           or '2万' not in _tops(tU)),
          [l for l in tU.split('\n') if '🔸' in l or '疑似' in l][:1]
          or ['(该牌已被降出 Top2，标记在候选中生效)'])
    # 早期对局（3向听+，不做好形率分层）⇒ 落在对手副露花色内的牌可能仍进 Top2，
    # 此时逐张标记要打出来（"你必须打它，但它在对手副露的花色里"）。
    gU6 = make_gui()
    gU6.player_hands['east'] = [
        mk('man', 1), mk('man', 9), mk('pin', 1), mk('pin', 9),
        mk('sou', 2), mk('sou', 5), mk('sou', 8),
        mk('honor', 3), mk('honor', 4), mk('honor', 5),
        mk('honor', 6), mk('honor', 7), mk('honor', 2), mk('honor', 1)]
    gU6.public_discards['south'] = [mk('pin', 1), mk('pin', 2), mk('pin', 3),
                                    mk('pin', 4), mk('pin', 5)]
    gU6.public_discards['west'] = [mk('man', 1), mk('man', 2),
                                   mk('man', 3), mk('man', 4)]
    gU6.public_discards['north'] = [mk('sou', 1), mk('sou', 2), mk('sou', 3)]
    gU6.player_melds['south'] = [{'tiles': [mk('sou', 6), mk('sou', 7), mk('sou', 8)],
                                  'type': 'chi', 'is_ankan': False, 'turn': 2}]
    gU6.riichi_players = set()
    gU6._last_hand_snapshot = None
    gU6._smart_discard_analysis_core()
    tU5 = gU6.analysis_text.get('1.0', 'end')
    try:
        gU6.root.destroy()
    except Exception:
        pass
    check('U6 早期对局：进 Top2 的"在副露花色内"的牌被打 🔸 标记',
          '在他副露的花色内' in tU5,
          [l for l in tU5.split('\n') if '🔸' in l][:1]
          or _re.findall(r'[🥇🥈] 出 (\S+?)（手中', tU5))

    # ---- U7 源码级 ----
    check('U7 副露读牌方法在位（_meld_risk_component 供两处共用）',
          'def _meld_risk_component(' in src
          and 'base += self._meld_risk_component(tile, prof)' in src
          and 'meld_read = 0.0' in src)
    check('U7 副露时点被记录（meld 分支写入 turn 字段）',
          src.count("'turn': _turn_now") >= 1
          and "'turn': _turn_rb" in src)
    check('U7 非立直副露者也有评分权重（此前完全没进排序）',
          'elif _meld_profiles:' in src
          and 'meld_read_score * MELD_READ_W' in src)
    check('U7 加杠升级时保留原有副露信息（用 dict 复制而非重建）',
          '_up = dict(m)' in src and "_up['turn']" not in src)
    check('U7 近听档"好形率优先"对已明确危险的牌加了防守闸门（两个分层分支都要）',
          'def _defense_blocked(x):' in src
          and "x.get('meld_read', 0) >= 2.5" in src
          and src.count('not _defense_blocked(x)') >= 2)


def group_v_field_status():
    """组 V：场况数据接入（点数 / 顺位 / 局数 / 剩余牌）

    2026-10-16 背景：用户问"能不能根据实际情况决定走最速听牌还是做大番"。
    诊断（.workbuddy/tmp/diag_strategy_mode.py）实测抓包层**完整解析**了
    ActionNewRound 的 chang/ju/scores/left_tile_count，但主程序对
    scores/chang/ju/left_tile_count **各 0 处引用** —— 于是同一手牌无论
    场况，推荐完全相同。本组钉死"接入"这件事，防止再次退化成死数据。

    覆盖：
      V1 真实 protobuf new_round 消息 → 主程序状态（端到端，走 wire）
      V2 deal 消息刷新剩余牌数
      V3 _get_my_points / _get_field_status 的顺位与分差算法（含 3 人场）
      V4 报告 📍 场况 行真的显示了局数/点数/顺位/剩余牌
      V5 没拿到场况时的向后兼容（旧行为逐字不变、不崩）
      V6 源码级
    """
    print('\n[组 V] 场况数据接入（点数 / 顺位 / 局数 / 剩余牌）')

    import re
    import tkinter as tk

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    mod.messagebox = type('M', (), {
        'showinfo': staticmethod(lambda *a, **k: None),
        'showwarning': staticmethod(lambda *a, **k: None),
        'showerror': staticmethod(lambda *a, **k: None)})

    def mk(s, v):
        return mod.MahjongTile(s, v)

    class _Var:
        def __init__(self, v=''):
            self._v = v

        def get(self):
            return self._v

        def set(self, v):
            self._v = v

    class _Overlay:
        def is_visible(self):
            return False

        def update_log(self, *a, **k):
            pass

        def update_hand(self, *a, **k):
            pass

        def update_recommend(self, *a, **k):
            pass

        def update_game_info(self, *a, **k):
            pass

        def clear_all(self):
            pass

        def hide(self):
            pass

        def show(self):
            pass

        def set_game_mode(self, *a, **k):
            pass

    def make_gui():
        g = GUI.__new__(GUI)
        g.root = tk.Tk()
        g.root.withdraw()
        # 探测器对象（同一实例贯穿，座位由 authGame 锚定）
        g.majsoul_game_state = MajsoulGameStateExtractor()
        g.turn_manager = type('TM', (), {
            'wind_names': {'east': '东', 'south': '南', 'west': '西', 'north': '北'},
            'player_wind': '东',
            'get_my_position': lambda self=None: 'east',
            'get_relative_positions': lambda self=None: {
                'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'},
            'set_player_wind': lambda *a, **k: None,
            'set_dealer_status': lambda *a, **k: None,
        })()
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.round_wind_var = _Var('东')
        g.player_wind_var = _Var('东')
        g.is_dealer_var = _Var(False)
        g.current_dora_indicators = []
        g.is_sanma = False
        g.player_count = 4
        g.mini_overlay = _Overlay()
        g.riichi_players = set()
        g._riichi_turn = {}
        g.north_tiles_drawn = {}
        g._is_my_turn = True
        g._analysis_thread = None
        g._last_hand_snapshot = None
        g._analysis_loading_active = False
        g._my_last_discard = None
        g._my_discard_hand_before = None
        g._meld_alert = None
        g._meld_alert_ttl = 9.0
        g._meld_alert_blink = 0
        g._meld_alert_running = False
        g._meld_alert_job = None
        # 场况默认值（真实 __init__ 里也是这套）
        g.game_scores = []
        g.game_chang = 0
        g.game_ju = 0
        g.tiles_left = 0
        g._last_score_snapshot = None
        g._stop_analysis_loading = lambda: None
        g._update_work_log = lambda m: None
        g._stop_meld_flash = lambda: None
        g._start_mini_meld_flash = lambda *a, **k: None
        g._start_win_rate_calculation = lambda *a, **k: None
        g._update_hand_display = lambda: None
        g._update_discard_combo = lambda: None
        g._update_meld_display = lambda: None
        g._update_other_players_display = lambda: None
        g._update_wind_relations_display = lambda: None
        g._update_current_position_display = lambda: None
        g._sync_current_to_overlay = lambda: None
        g._clear_meld_alert = lambda: None
        g.analysis_text = tk.Text(g.root)
        g.rec_text = tk.Text(g.root)
        g.rec_highlight_lbl = tk.Label(g.root)
        g.work_log_text = _Var('')
        # 探针里的 after：ms==0 立即执行（主线程排的立即回调），
        # ms>0 只入队不执行 —— 否则 _try_analysis_if_needed 的 after(500)
        # 自排队会变成无限递归（组 Q 踩过）。
        g.after_jobs = []

        def _rec_after(ms, func=None, *a):
            g.after_jobs.append((ms, func))
            if ms == 0 and func is not None:
                func(*a)
            return len(g.after_jobs)
        g.root.after = _rec_after
        return g

    def gfeed(g, method, payload, msg_type=MSG_NOTICE):
        game_data = extract_game_data(
            {'method': method, 'data': payload, 'msg_type': msg_type})
        if not game_data:
            raise AssertionError(f'{method} 解析失败')
        g._process_majsoul_data(game_data)
        return game_data

    # ---- V1 真实 protobuf new_round 端到端 ----
    g = make_gui()
    # 座位锚定：我自己 = 绝对座号 2（西家）
    seat_list = [111, 333, 222, 555]
    gfeed(g, 'lq.FastTest.authGame', msg_auth_request(222), msg_type=MSG_REQUEST)
    gfeed(g, 'lq.FastTest.authGame', msg_auth_response(seat_list),
          msg_type=MSG_RESPONSE)
    check('V1 座位锚定（AuthGame seat_list → my_seat=2）',
          g.majsoul_game_state.my_seat == 2,
          f"实际 {g.majsoul_game_state.my_seat}")
    gfeed(g, 'lq.FastTest.ActionNewRound',
          msg_new_round(['1m', '9m', '1p', '9p', '2s', '5s', '8s',
                         '1z', '2z', '3z', '4z', '5z', '6z', '7z'],
                        chang=1, ju=3, ben=2,
                        scores=(25000, 41200, 15000, 18800),
                        liqibang=1, left_tile_count=54))
    check('V1 真实 new_round 消息 ⇒ 主程序拿到四家点数（wire→状态机→GUI）',
          g.game_scores == [25000, 41200, 15000, 18800],
          f"{g.game_scores}")
    check('V1 场风/局数被存下（chang=1 南、ju=3 第4局）',
          g.game_chang == 1 and g.game_ju == 3,
          f"chang={g.game_chang} ju={g.game_ju}")
    check('V1 剩余牌数被存下', g.tiles_left == 54, f"{g.tiles_left}")

    # ---- V2 deal 消息刷新剩余牌数 ----
    gfeed(g, 'lq.FastTest.ActionDealTile', msg_deal(2, '5p', 41))
    check('V2 摸牌消息刷新剩余牌数（54 → 41）',
          g.tiles_left == 41, f"{g.tiles_left}")

    # ---- V3 顺位 / 分差算法 ----
    # 我 = idx2 = 15000；比我高的有 2 人（25000、41200）⇒ 3 位
    # 紧邻上方的 25000 - 15000 = 10000；第一名 41200 - 15000 = 26200
    g.game_scores = [25000, 41200, 15000, 14000]
    st = g._get_field_status()
    check('V3 我的点数按绝对座号取',
          st['points'] == 15000, f"{st['points']}")
    check('V3 顺位：比我高的有 2 人 ⇒ 3 位/4',
          st['rank'] == 3 and st['n_players'] == 4, f"{st['rank']}")
    check('V3 落后第一 = 41200 - 15000 = 26200',
          st['gap_leader'] == 26200, f"{st['gap_leader']}")
    check('V3 落后上方一名 = 25000 - 15000 = 10000',
          st['gap_above'] == 10000, f"{st['gap_above']}")
    check('V3 局数文字 = 南4局', st['stage'] == '南4局', f"{st['stage']}")
    check('V3 终盘判定（剩余 41 > 30 ⇒ 非终盘）', st['is_endgame'] is False)

    # 领先局面
    g.game_scores = [50000, 20000, 15000, 10000]
    g.majsoul_game_state.my_seat = 0
    st2 = g._get_field_status()
    check('V3 领先第一 ⇒ 顺位 1 且分差 ≤ 0（显示"暂居第一"）',
          st2['rank'] == 1 and st2['gap_leader'] == 0 and st2['gap_above'] == 0,
          f"rank={st2['rank']} gap={st2['gap_leader']}")

    # 3 人场（scores 长度 3，不能越界）
    g3s = make_gui()
    g3s.majsoul_game_state.my_seat = 2
    g3s.game_scores = [30000, 20000, 40000]
    st3 = g3s._get_field_status()
    check('V3 3 人场（scores 长度 3）不越界且顺位正确',
          st3['points'] == 40000 and st3['rank'] == 1 and st3['n_players'] == 3,
          f"pts={st3['points']} rank={st3['rank']} n={st3['n_players']}")

    # 终盘
    g.tiles_left = 22
    check('V3 剩余 22 ≤ 30 ⇒ 终盘', g._get_field_status()['is_endgame'] is True)

    # ---- V4 报告 📍 场况 行 ----
    HAND = [mk('man', 4), mk('man', 5), mk('man', 6),
            mk('pin', 7), mk('pin', 8), mk('pin', 9),
            mk('sou', 2), mk('sou', 2), mk('sou', 5), mk('sou', 5),
            mk('sou', 3), mk('sou', 4),
            mk('man', 2), mk('pin', 5)]
    gR = make_gui()
    gR.majsoul_game_state.my_seat = 2
    gR.player_hands['east'] = list(HAND)
    gR.game_scores = [25000, 41200, 15000, 14000]
    gR.game_chang = 1
    gR.game_ju = 3
    gR.tiles_left = 42
    gR._last_hand_snapshot = None
    gR._smart_discard_analysis_core()
    tR = gR.analysis_text.get('1.0', 'end')
    _line = [ln for ln in tR.split('\n') if '📍 场况' in ln]
    check('V4 报告出现"场况"行且含局数 南4局',
          bool(_line) and '南4局' in _line[0],
          _line[:1])
    check('V4 场况行含我的点数与顺位（15000点·3位/4）',
          '15000点' in tR and '3位/4' in tR,
          _line[:1])
    check('V4 场况行含落后第一的差值（26200）',
          '落后第一26200' in tR, _line[:1])
    check('V4 场况行含剩余牌数（42，且 42>30 不打终盘标）',
          '剩余牌42' in tR and '剩余牌42(终盘)' not in tR,
          _line[:1])
    try:
        gR.root.destroy()
    except Exception:
        pass

    # ---- V5 向后兼容：没有场况时不显示、不崩 ----
    gN = make_gui()
    gN.player_hands['east'] = list(HAND)
    gN.game_scores = []      # 没拿到 scores
    gN.tiles_left = 0
    gN._last_hand_snapshot = None
    gN._smart_discard_analysis_core()
    tN = gN.analysis_text.get('1.0', 'end')
    check('V5 未拿到场况 ⇒ 不出现点数/顺位（旧行为不变，不崩）',
          '落后第一' not in tN and '位/4' not in tN and '剩余牌' not in tN,
          [ln for ln in tN.split('\n') if '📍' in ln][:1])
    check('V5 未拿到场况 ⇒ 场况行仍可用（至少不含新字段）',
          tN.count('📍 场况') <= 1)
    try:
        gN.root.destroy()
    except Exception:
        pass

    # ---- V6 源码级 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('V6 new_round 分支把 scores/chang/ju/left_tile_count 存进主程序状态',
          "self.game_scores = list(game_data.get('scores', [])" in src
          and "self.game_chang = game_data.get('chang', 0)" in src
          and "self.game_ju = game_data.get('ju', 0)" in src
          and "self.tiles_left = game_data.get('left_tile_count', 0) or 0" in src)
    check('V6 deal 分支持续刷新剩余牌数',
          "if 'left_tile_count' in game_data:" in src
          and "self.tiles_left = game_data['left_tile_count'] or 0" in src)
    check('V6 场况翻译只此一处（_get_field_status / _get_my_points）',
          'def _get_field_status(self) -> dict:' in src
          and 'def _get_my_points(self):' in src)
    check('V6 报告场况行接入局数/点数/剩余牌（不再是死数据）',
          '_field = self._get_field_status()' in src
          and "game_status_parts.append(_field['stage'])" in src
          and "game_status_parts.append(_seg)" in src)
    check('V6 新游戏重置场况（防串局）',
          src.count('self.game_scores = []') >= 2
          and src.count('self.tiles_left = 0') >= 2)


def group_w_strategy_tier():
    """组 W：手牌驱动的策略档位（速听 / 平衡 / 大番）

    2026-10-16 用户需求：
      "我们是不是可以根据实际情况判断，来决定走最速听牌策略或者尽量大番数"
    用户确认的三个口径：
      ① 场况全部接入（点数/局数/剩余牌）—— 第八轮已接
      ② 切换依据 = **手牌驱动：潜力高就追**
      ③ 大番档**允许放弃立直/门清**（副露做大牌）
      ④ **向听是硬约束**（绝不用大番换速度）

    覆盖：
      W1 档位判定（大番潜力驱动 + 结构定型保护）
      W2 场况覆盖（终盘 / 宝牌已足 ⇒ 速听档）
      W3 分差调整大番档门槛
      W4 权重缩放（big 放大 / speed 压低 / balanced 严格不动）
      W5 A/B 实测：同手牌只改档位 ⇒ 推荐真的朝大番方向移动
      W6 报告 🎯 策略 行
      W7 副露口径（大番档给 🀄 提示但**不改裁决**）
      W8 源码级
    """
    print('\n[组 W] 策略档位（手牌驱动的速听/平衡/大番）')

    import re
    import tkinter as tk

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    mod.messagebox = type('M', (), {
        'showinfo': staticmethod(lambda *a, **k: None),
        'showwarning': staticmethod(lambda *a, **k: None),
        'showerror': staticmethod(lambda *a, **k: None)})

    def mk(s, v):
        return mod.MahjongTile(s, v)

    class _Var:
        def __init__(self, v=''):
            self._v = v

        def get(self):
            return self._v

        def set(self, v):
            self._v = v

    class _Overlay:
        def is_visible(self):
            return False

        def update_log(self, *a, **k):
            pass

        def update_hand(self, *a, **k):
            pass

        def update_recommend(self, *a, **k):
            pass

        def update_game_info(self, *a, **k):
            pass

        def clear_all(self):
            pass

        def set_game_mode(self, *a, **k):
            pass

    def make_gui():
        g = GUI.__new__(GUI)
        g.root = tk.Tk()
        g.root.withdraw()
        g.majsoul_game_state = type('S', (), {'my_seat': 0})()
        g.turn_manager = type('TM', (), {
            'wind_names': {'east': '东', 'south': '南', 'west': '西', 'north': '北'},
            'player_wind': '东',
            'get_my_position': lambda self=None: 'east',
            'get_relative_positions': lambda self=None: {
                'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'},
            'set_player_wind': lambda *a, **k: None,
            'set_dealer_status': lambda *a, **k: None,
        })()
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.round_wind_var = _Var('东')
        g.player_wind_var = _Var('东')
        g.is_dealer_var = _Var(False)
        g.current_dora_indicators = []
        g.is_sanma = False
        g.player_count = 4
        g.mini_overlay = _Overlay()
        g.riichi_players = set()
        g._riichi_turn = {}
        g.north_tiles_drawn = {}
        g._is_my_turn = True
        g._analysis_thread = None
        g._last_hand_snapshot = None
        g._analysis_loading_active = False
        g._my_last_discard = None
        g._my_discard_hand_before = None
        g._meld_alert = None
        g.game_scores = []
        g.game_chang = 0
        g.game_ju = 0
        g.tiles_left = 0
        g._last_score_snapshot = None
        g.analysis_text = tk.Text(g.root)
        g.rec_text = tk.Text(g.root)
        g.rec_highlight_lbl = tk.Label(g.root)
        g.work_log_text = _Var('')
        g.after_jobs = []

        def _rec_after(ms, func=None, *a):
            g.after_jobs.append((ms, func))
            if ms == 0 and func is not None:
                func(*a)
            return len(g.after_jobs)
        g.root.after = _rec_after
        for name in ('_stop_analysis_loading', '_update_work_log',
                     '_stop_meld_flash', '_start_mini_meld_flash',
                     '_start_win_rate_calculation', '_update_hand_display',
                     '_update_discard_combo', '_update_meld_display',
                     '_update_other_players_display',
                     '_update_wind_relations_display',
                     '_update_current_position_display',
                     '_sync_current_to_overlay', '_clear_meld_alert'):
            setattr(g, name, lambda *a, **k: None)
        return g

    # 两向听·混一色方向（万子 10 张 + 筒 2 + 白）
    MIX13 = [mk('man', 4), mk('man', 4), mk('man', 5), mk('man', 5),
             mk('man', 6), mk('man', 7), mk('man', 8), mk('man', 8),
             mk('man', 9), mk('man', 9), mk('pin', 5), mk('pin', 7),
             mk('honor', 5)]

    def tier_of(g, hand):
        exp = []
        for m in g.player_melds.get('east', []):
            mt = m.get('tiles', [])
            exp.extend(mt[:3] if len(mt) >= 4 else mt)
        sh = g._calculate_precise_shanten(list(hand) + exp)
        return g._assess_strategy_tier(hand, exp, bool(exp), sh)

    # ---- W1 档位判定（手牌驱动）----
    g = make_gui()
    i1 = tier_of(g, MIX13)
    check('W1 两向听·混一色方向 ⇒ 大番档（手牌驱动：潜力高就追）',
          i1['tier'] == 'big' and i1['potential'] >= 4.0,
          f"tier={i1['tier']} 潜力={i1['potential']:.1f}")
    check('W1 大番档导出潜力路线（供报告解释）',
          '混一色' in i1['routes'], f"{i1['routes']}")
    # 一向听同名手牌（多一张成型牌）⇒ 结构定型，不回退追大番
    ONE = MIX13[:10] + [mk('man', 3), mk('man', 6), mk('man', 7)]
    i2 = tier_of(g, ONE)
    check('W1 结构定型（向听<=1）⇒ 不搏大番（"绝不用大番换速度"）',
          i2['tier'] == 'balanced', f"tier={i2['tier']} 向听={g._calculate_precise_shanten(ONE)}")
    check('W1 结构定型时理由要说明"不冒险退向听"',
          '退向听' in (i2['reason'] or ''), f"{i2['reason']}")
    PLAIN = [mk('man', 2), mk('man', 3), mk('man', 5), mk('man', 7), mk('man', 9),
             mk('pin', 2), mk('pin', 4), mk('pin', 6), mk('pin', 8),
             mk('sou', 1), mk('sou', 3), mk('sou', 5), mk('sou', 7), mk('sou', 9)]
    i3 = tier_of(g, PLAIN)
    check('W1 无大番潜力的散牌 ⇒ 平衡档',
          i3['tier'] == 'balanced', f"tier={i3['tier']} 潜力={i3['potential']}")

    # ---- W2 场况覆盖 ----
    g2 = make_gui()
    g2.tiles_left = 22
    i4 = tier_of(g2, MIX13)
    check('W2 牌山仅剩 22 张（终盘）⇒ 即便大番潜力高也切速听档',
          i4['tier'] == 'speed' and '终盘' in i4['reason'],
          f"tier={i4['tier']} {i4['reason']}")
    g3 = make_gui()
    g3.current_dora_indicators = [mk('man', 1)]      # dora = 2万
    # 3 张宝牌 + 三向听（还没定型）：打点已足 ⇒ 追速度而非追番
    DORA3 = [mk('man', 2), mk('man', 2), mk('man', 2), mk('man', 5),
             mk('man', 6), mk('man', 8), mk('man', 9),
             mk('pin', 3), mk('pin', 4), mk('sou', 1), mk('sou', 6),
             mk('sou', 7), mk('sou', 9)]
    i5 = tier_of(g3, DORA3)
    check('W2 手里 3 张宝牌且未听牌（打点已足）⇒ 速听档（追番反而拖速度）',
          i5['tier'] == 'speed' and i5['dora_cnt'] == 3,
          f"tier={i5['tier']} 宝牌={i5['dora_cnt']} 理由={i5['reason']}")
    check('W2 手动输入手牌（无场况 tiles_left=0）不触发终盘速听档',
          tier_of(g, MIX13)['tier'] == 'big',
          '说明：档位判断只在场况可用时才用终盘规则')

    # ---- W3 分差调整大番档门槛 ----
    g4 = make_gui()
    g4.game_scores = [12000, 48000, 30000, 24000]    # 我=idx0 落后第一 36000
    i6 = tier_of(g4, MIX13)
    check('W3 大幅落后（>=12000）⇒ 大番档门槛降低',
          i6['threshold'] == 2.5 and i6['tier'] == 'big',
          f"门槛={i6['threshold']} tier={i6['tier']}")
    g5 = make_gui()
    g5.game_scores = [58000, 20000, 12000, 10000]    # 我=idx0 领先
    i7 = tier_of(g5, MIX13)
    check('W3 已领先 ⇒ 大番档门槛提高（不必强搏）',
          i7['threshold'] == 5.5, f"门槛={i7['threshold']}")

    # ---- W4 权重缩放 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('W4 大番档放大方向性权重（w_big_yaku ×2.2、w_yaku ×1.3）',
          "if _tier == 'big':" in src and 'w_big_yaku *= 2.2' in src
          and 'w_yaku *= 1.3' in src)
    check('W4 速听档压低大番方向、放大好形率/进张',
          "elif _tier == 'speed':" in src and 'w_big_yaku *= 0.35' in src
          and 'w_good_shape *= 1.15' in src and 'w_ukeire *= 1.15' in src)
    check('W4 平衡档严格不动权重（保证已调优行为零翻转）',
          '# balanced：不动任何权重' in src)
    # 向听是硬约束：缩放段绝不能出现 shanten_weight —— 否则就是"用大番换速度"
    _seg = src.split("if _tier == 'big':", 1)[1].split('# balanced', 1)[0]
    check('W4 向听权重不参与档位缩放（绝不用大番换速度）',
          'shanten_weight' not in _seg, _seg.strip()[:80])

    # ---- W5 A/B 实测：同手牌只改档位 ⇒ 推荐朝大番方向移动 ----
    MIX14 = [mk('man', 1), mk('man', 1), mk('man', 2), mk('man', 3),
             mk('man', 4), mk('man', 4), mk('man', 5), mk('man', 5),
             mk('man', 6), mk('man', 8), mk('man', 9),
             mk('pin', 3), mk('honor', 7), mk('honor', 3)]

    def tops_forced(hand, tier):
        gg = make_gui()
        real = gg._assess_strategy_tier

        def fake(h, e, o, sh):
            r = dict(real(h, e, o, sh))
            r['tier'] = tier
            return r
        gg._assess_strategy_tier = fake
        gg.player_hands['east'] = list(hand)
        gg.public_discards['south'] = [mk('pin', 9), mk('pin', 9)]
        gg._last_hand_snapshot = None
        gg._smart_discard_analysis_core()
        t = gg.analysis_text.get('1.0', 'end')
        try:
            gg.root.destroy()
        except Exception:
            pass
        tops = re.findall(r'[🥇🥈] 出 (\S+?)（手中', t)
        scores = dict(re.findall(
            r'出 (\S+?)（手中\d+张）[^\n]*?\[评分:(-?[\d.]+)\]', t))
        return tops, scores

    tb, sb = tops_forced(MIX14, 'balanced')
    tg, sg = tops_forced(MIX14, 'big')
    ts, ss = tops_forced(MIX14, 'speed')
    # 【第四十四轮】断言从"平衡 Top2 不含中"改为"大番档把非本花色牌的
    # 评分整体压低"—— 旧 safety 引擎给生张三元打 0 分（全场最危险），
    # 统一逐对手引擎后按真实危险度给分（中张 9 险 > 三元 8 险，符合何切
    # 理论），平衡档 Top2 因此本就含"中"；大番档的推动力改由分数差验证
    # （diag_w5 实测：西 -31.6→-35.4、中 -9.4→-13.2、3筒 -8.4→-14.0）。
    check('W5 同一手牌：大番档把"非本花色牌"评分整体压低（朝清一色方向）',
          all(float(sg.get(k, 0)) < float(sb.get(k, 0))
              for k in ('西', '中', '3筒') if k in sb and k in sg),
          f"平衡={sb} vs 大番={sg}")
    check('W5 大番档 Top1 是字牌/杂花色（先切清一色之外的牌）',
          bool(tg) and tg[0] in ('西', '中', '白', '发', '北', '东', '南'),
          f"大番={tg}")
    check('W5 大番档把"字牌/杂花色牌"的评分压得更低（=更该出）',
          float(sg.get('西', 0)) < float(sb.get('西', 0)),
          f"平衡西={sb.get('西')} 大番西={sg.get('西')}（越低越该出）")
    check('W5 速听档把大番方向压回去（评分明显高于大番档）',
          float(ss.get('西', 0)) > float(sg.get('西', 0)),
          f"速听西={ss.get('西')} 大番西={sg.get('西')}")
    check('W5 速听档 Top2 与平衡档更接近（不追番）',
          set(ts) & set(tb) or ts == tb, f"速听={ts} 平衡={tb}")

    # ---- W6 报告 🎯 策略 行 ----
    def report_of(scores=None, tiles_left=0):
        gg = make_gui()
        gg.player_hands['east'] = list(MIX13) + [mk('man', 1)]
        gg.public_discards['south'] = [mk('pin', 9), mk('pin', 9)]
        if scores:
            gg.game_scores = list(scores)
        gg.tiles_left = tiles_left
        gg._last_hand_snapshot = None
        gg._smart_discard_analysis_core()
        t = gg.analysis_text.get('1.0', 'end')
        try:
            gg.root.destroy()
        except Exception:
            pass
        return t

    tBig = report_of(tiles_left=0)
    check('W6 报告出现"🎯 策略: 大番档"并说明允许副露/放弃门清',
          '🎯 策略: 大番档' in tBig and '允许副露' in tBig,
          [ln for ln in tBig.split('\n') if '🎯 策略' in ln][:1])
    tSpd = report_of(tiles_left=20)
    check('W6 终盘报告出现"🎯 策略: 速听档"',
          '🎯 策略: 速听档' in tSpd and '终盘' in tSpd,
          [ln for ln in tSpd.split('\n') if '🎯 策略' in ln][:1])
    # 平衡档：无大番潜力、无场况（PLAIN 是 14 张散牌）
    gBal = make_gui()
    gBal.player_hands['east'] = list(PLAIN)
    gBal.public_discards['south'] = [mk('pin', 9), mk('pin', 9)]
    gBal._last_hand_snapshot = None
    gBal._smart_discard_analysis_core()
    tBal = gBal.analysis_text.get('1.0', 'end')
    try:
        gBal.root.destroy()
    except Exception:
        pass
    check('W6 平衡档也有策略行（信息完整，不留空档）',
          '🎯 策略: 平衡档' in tBal,
          [ln for ln in tBal.split('\n') if '🎯 策略' in ln][:1])
    check('W6 策略行排在攻守判断/读牌之前（先讲策略再讲风险）',
          tBig.find('🎯 策略') < tBig.find('🔍 读牌')
          if '🔍 读牌' in tBig else True)

    # ---- W7 副露口径：大番档给 🀄 提示但**不改裁决** ----
    gM = make_gui()
    MIX13P = [mk('man', 1), mk('man', 1), mk('man', 2), mk('man', 3),
              mk('man', 3), mk('man', 3), mk('man', 8), mk('man', 9),
              mk('man', 9), mk('pin', 1), mk('honor', 3),
              mk('honor', 5), mk('honor', 5)]
    tips_big = gM._meld_yaku_tips(MIX13P, [], mk('honor', 5), 'pon')
    check('W7 大番档副露 ⇒ 额外给出 🀄"丢门清正是做大牌方向"提示',
          any(t.startswith('🀄') for t in tips_big), tips_big)
    check('W7 原有 📌 门清丧失提示仍保留（客观事实不隐藏）',
          any(t.startswith('📌') and '丧失门清' in t for t in tips_big))
    _real = gM._assess_strategy_tier
    gM._assess_strategy_tier = lambda h, e, o, sh: {
        **_real(h, e, o, sh), 'tier': 'balanced'}
    tips_bal = gM._meld_yaku_tips(MIX13P, [], mk('honor', 5), 'pon')
    check('W7 非大番档不给 🀄 提示',
          not any(t.startswith('🀄') for t in tips_bal), tips_bal)
    check('W7 🀄 行不参与裁决 ⇒ 两档裁决完全一致（口径不漂移）',
          gM._meld_verdict(tips_big, 'pon') == gM._meld_verdict(tips_bal, 'pon'),
          f"大番={gM._meld_verdict(tips_big, 'pon')!r} "
          f"平衡={gM._meld_verdict(tips_bal, 'pon')!r}")

    # ---- W8 源码级 ----
    check('W8 策略档位方法是唯一入口（_assess_strategy_tier）',
          'def _assess_strategy_tier(self, hand, meld_tiles_expanded, '
          'is_open_hand,' in src)
    check('W8 三档常量：speed / balanced / big',
          "'tier': 'balanced'" in src and "out['tier'] = 'speed'" in src
          and "out['tier'] = 'big'" in src)
    check('W8 判定只在分析核心做一次（不逐候选重复算）',
          src.count('_strategy = self._assess_strategy_tier(') == 1
          and '_tier = _strategy[\'tier\']' in src)
    check('W8 档位判定复用手牌大番潜力与场况两处既有能力',
          'self._evaluate_big_yaku_strength(\n                full, is_open_hand, known_used=_kp)' in src
          and 'field = self._get_field_status()' in src)


def group_x_strategy_badge():
    """组 X：做牌方向（速听/大番）在小浮窗与主窗口小面板里的显示

    2026-10-16 用户反馈："这个现在的做牌方向是快速听还是大番能不能小小显示一下"。
    排查结论（两处都漏）：
      - 报告里的 `🎯 策略: ...` 行**一直存在**，但小浮窗走
        MajsoulMiniOverlay._simplify() 过滤，该行不在任何白名单里 ⇒ 被丢掉；
      - 主窗口小面板是 show_result 里另建的精简面板，压根没插这一行。
    修复：
      - 新增 _shorten_strategy：报告原行长 60~80 字，浮窗只有 46 字符宽、
        小面板 56 字符宽，必须压成单行（档位 + 最短理由），否则折行会把
        推荐位挤走；
      - _simplify 白名单加入 🎯 行（放在 in_rec 判断之前，避免被
        "做牌方向/场况"终止逻辑吞掉）；
      - 浮窗 + 小面板按档位配色：大番档=金 / 速听档=青 / 平衡档=灰。

    覆盖：
      X1 _shorten_strategy 压缩（大番 / 速听 / 平衡 与边界）
      X2 _simplify 浮窗过滤链路（含策略行、位置对、无策略行不凭空造）
      X3 真实 Tk 浮窗渲染与 tag 配色
      X4 主窗口小面板（方法单独测 + 端到端真跑分析核心的两个分支）
      X5 源码级
    """
    print('\n[组 X] 做牌方向（速听/大番）在浮窗/小面板里的显示')

    import tkinter as tk

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    OVL = mod.MajsoulMiniOverlay
    mod.messagebox = type('M', (), {
        'showinfo': staticmethod(lambda *a, **k: None),
        'showwarning': staticmethod(lambda *a, **k: None),
        'showerror': staticmethod(lambda *a, **k: None)})

    def mk(s, v):
        return mod.MahjongTile(s, v)

    class _Var:
        def __init__(self, v=''):
            self._v = v

        def get(self):
            return self._v

        def set(self, v):
            self._v = v

    class _Overlay:
        def is_visible(self):
            return False

        def update_log(self, *a, **k):
            pass

        def update_hand(self, *a, **k):
            pass

        def update_recommend(self, *a, **k):
            pass

        def update_game_info(self, *a, **k):
            pass

        def clear_all(self):
            pass

        def set_game_mode(self, *a, **k):
            pass

    def make_gui():
        g = GUI.__new__(GUI)
        g.root = tk.Tk()
        g.root.withdraw()
        g.majsoul_game_state = type('S', (), {'my_seat': 0})()
        g.turn_manager = type('TM', (), {
            'wind_names': {'east': '东', 'south': '南', 'west': '西', 'north': '北'},
            'player_wind': '东',
            'get_my_position': lambda self=None: 'east',
            'get_relative_positions': lambda self=None: {
                'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'},
            'set_player_wind': lambda *a, **k: None,
            'set_dealer_status': lambda *a, **k: None,
        })()
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.round_wind_var = _Var('东')
        g.player_wind_var = _Var('东')
        g.is_dealer_var = _Var(False)
        g.current_dora_indicators = []
        g.is_sanma = False
        g.player_count = 4
        g.mini_overlay = _Overlay()
        g.riichi_players = set()
        g._riichi_turn = {}
        g.north_tiles_drawn = {}
        g._is_my_turn = True
        g._analysis_thread = None
        g._last_hand_snapshot = None
        g._analysis_loading_active = False
        g._my_last_discard = None
        g._my_discard_hand_before = None
        g._meld_alert = None
        g.game_scores = []
        g.game_chang = 0
        g.game_ju = 0
        g.tiles_left = 0
        g._last_score_snapshot = None
        g.analysis_text = tk.Text(g.root)
        g.rec_text = tk.Text(g.root)
        g.rec_highlight_lbl = tk.Label(g.root)
        g.work_log_text = _Var('')
        g.after_jobs = []

        def _rec_after(ms, func=None, *a):
            g.after_jobs.append((ms, func))
            if ms == 0 and func is not None:
                func(*a)
            return len(g.after_jobs)
        g.root.after = _rec_after
        for name in ('_stop_analysis_loading', '_update_work_log',
                     '_stop_meld_flash', '_start_mini_meld_flash',
                     '_start_win_rate_calculation', '_update_hand_display',
                     '_update_discard_combo', '_update_meld_display',
                     '_update_other_players_display',
                     '_update_wind_relations_display',
                     '_update_current_position_display',
                     '_sync_current_to_overlay', '_clear_meld_alert'):
            setattr(g, name, lambda *a, **k: None)
        return g

    # ---- X1 压缩函数（报告原行长 60~80 字 → 浮窗单行）----
    S = OVL._shorten_strategy
    CASES = [
        ('🎯 策略: 大番档 —— 大番潜力6.2（混一色/三色同顺）'
         '｜往大番方向做牌（允许副露/放弃门清，但不退向听）',
         ['🎯 策略: 大番档', '潜力6.2', '混一色/三色同顺'],
         ['往大番方向做牌', '允许副露']),
        ('🎯 策略: 速听档 —— 牌山仅剩28张(终盘) ⇒ 不做大番，抢速度'
         '｜好形率与进张优先，大番方向降权',
         ['🎯 策略: 速听档', '牌山仅剩28张'],
         ['好形率与进张优先']),
        ('🎯 策略: 速听档 —— 宝牌3张打点已足 ⇒ 追速度而非追番'
         '｜好形率与进张优先，大番方向降权',
         ['🎯 策略: 速听档', '宝牌3张打点已足'],
         ['追速度而非追番']),
        ('🎯 策略: 平衡档',
         ['🎯 策略: 平衡档'],
         ['——']),
        ('🎯 策略: 平衡档 —— 落后第一15000，但手牌暂无大番潜力 ⇒ 平衡推进',
         ['🎯 策略: 平衡档', '落后第一15000'],
         ['平衡推进']),
        ('🎯 策略: 大番档 —— 大番潜力5.5（混一色），已落后第一12000',
         ['🎯 策略: 大番档', '潜力5.5', '混一色'],
         ['已落后']),
    ]
    for line_in, must, must_not in CASES:
        out = S(line_in)
        bad = [x for x in must if x not in out] + [x for x in must_not if x in out]
        check(f'X1 压缩报告原文({len(line_in)}字) → {out[:18]}…', not bad,
              repr(out) + (f' 不满足={bad}' if bad else ''))
        check('X1 压缩后单行放得下（<=40 字）', len(out) <= 40, f'len={len(out)}')
    check('X1 档位名一个不少（大番/速听/平衡 都能识别）',
          S(CASES[0][0]).startswith('🎯 策略: 大番档')
          and S(CASES[1][0]).startswith('🎯 策略: 速听档')
          and S(CASES[3][0]).startswith('🎯 策略: 平衡档'))
    check('X1 空输入/None 返回空串（不炸）', S('') == '' and S(None) == '')
    check('X1 非策略文本退化为截断（不误伤）',
          S('随便一行没有策略字样的文本') == '随便一行没有策略字样的文本')
    check('X1 超长垃圾输入截断到 40 字内', len(S('这是一段非常长的文本，' * 10)) <= 40)

    # ---- X2 _simplify：报告原文 → 浮窗精简行 ----
    FULL = (
        '=============================================\n'
        '📊 我(东家) 手牌分析\n'
        '=============================================\n'
        '手牌(14张):\n'
        '万: [2万 2万 2万 5万 6万 8万 9万]\n'
        '筒: [3筒 4筒]\n'
        '条: [1条 6条 7条 9条]\n'
        '\n'
        '🌟 宝牌: 3筒  (手中1张)\n'
        '向听数: 两向听  当前进张数: 32枚\n'
        '📍 场况: 东1局 | 庄家 | 我 25000点(2位/4) 落后第一6200 | 剩余牌54 | 立直1人\n'
        '🎯 策略: 大番档 —— 大番潜力6.2（混一色/三色同顺）'
        '｜往大番方向做牌（允许副露/放弃门清，但不退向听）\n'
        '⚔️ 攻守判断: 南家立直 —— 仍可进攻，但危险牌会明显降权\n'
        '\n'
        '── 推荐出牌（Top 2）──\n'
        '\n'
        '🥇 打9条  (评分: -27)\n'
        '  安全度最高，别家已舍\n'
        '🥈 打西  (评分: -32)\n'
        '  字牌浮牌，价值最低\n'
        '\n'
        '── 役种分析 ──\n'
        '  ✅ 混一色(2翻)\n'
        '── 做牌方向 ──\n'
        '  早巡(3巡): 优先处理孤立浮牌\n'
        '── 碰杠吃建议 ──\n'
        '  🔔 可碰: 2万（手中2张，南家刚出）\n')

    class _Shim:
        """只借用 OVL._simplify 的过滤逻辑（该方法不依赖 Tk）"""
        _shorten_strategy = staticmethod(S)

    simp = OVL._simplify(_Shim(), FULL)
    check('X2 浮窗精简结果出现了做牌方向', '🎯 策略: 大番档' in simp,
          repr([x for x in simp.split('\n') if '🎯' in x][:1]))
    check('X2 精简结果里已是压缩形式（没有长尾巴）',
          '往大番方向做牌' not in simp)
    check('X2 做牌方向排在向听之后、推荐出牌之前（先讲方向再看打法）',
          simp.index('🎯 策略') > simp.index('向听数')
          and simp.index('🎯 策略') < simp.index('推荐出牌'))
    check('X2 长场况行仍不进浮窗（浮窗只放关键行）', '📍 场况' not in simp)
    check('X2 该有的推荐内容一个没丢', '🥇' in simp and '🥈' in simp)
    no_strat = FULL.replace(
        '🎯 策略: 大番档 —— 大番潜力6.2（混一色/三色同顺）'
        '｜往大番方向做牌（允许副露/放弃门清，但不退向听）\n', '')
    check('X2 报告无策略行时浮窗不凭空造 🎯（旧日志重放安全）',
          '🎯' not in OVL._simplify(_Shim(), no_strat))
    check('X2 只有策略行也能正常输出（不为空）',
          OVL._simplify(_Shim(), '🎯 策略: 速听档 —— 牌山仅剩28张(终盘)')
          == '🎯 策略: 速听档 · 牌山仅剩28张(终盘)')

    # ---- X3 真实 Tk 浮窗：渲染 + 配色 ----
    try:
        _root = tk.Tk()
        _root.withdraw()
        ovl = OVL(_root, callbacks={})
        ovl.window.withdraw()
        ovl.update_recommend(FULL, freshness='fresh')
        rendered = ovl.rec_text.get('1.0', tk.END)
        check('X3 浮窗渲染出做牌方向行', '🎯 策略: 大番档' in rendered,
              repr(rendered.strip().split('\n')[:4]))
        check('X3 浮窗仍保留新鲜度标记与 Top1',
              '✅ 最新分析' in rendered and '🥇' in rendered)
        tags = ovl.rec_text.tag_names()
        check('X3 已注册三档配色 tag',
              'strategy_big' in tags and 'strategy_speed' in tags
              and 'strategy_bal' in tags, repr(tags))
        rng = ovl.rec_text.tag_ranges('strategy_big')
        applied = ovl.rec_text.get(rng[0], rng[1]) if rng else ''
        check('X3 大番档用的是 strategy_big（金）', '大番档' in applied,
              repr(applied))
        ovl.update_recommend(
            '向听数: 两向听  当前进张数: 12枚\n'
            '📍 场况: 东1局\n'
            '🎯 策略: 速听档 —— 牌山仅剩28张(终盘) ⇒ 不做大番，抢速度'
            '｜好形率与进张优先\n', freshness='stale')
        rng2 = ovl.rec_text.tag_ranges('strategy_speed')
        applied2 = ovl.rec_text.get(rng2[0], rng2[1]) if rng2 else ''
        check('X3 速听档用的是 strategy_speed（青）', '速听档' in applied2,
              repr(applied2))
        check('X3 过期标注同时还在', '⚠️ 手牌已变' in ovl.rec_text.get('1.0', tk.END))
        _root.destroy()
    except Exception as e:
        check('X3 真实 Tk 浮窗渲染/配色', False, repr(e))

    # ---- X4 主窗口小面板 ----
    try:
        _r2 = tk.Tk()
        _r2.withdraw()
        gx = GUI.__new__(GUI)
        bx = tk.Text(_r2, height=6, width=56)
        gx._insert_strategy_badge(
            bx, '🎯 策略: 大番档 —— 大番潜力6.2（混一色/三色同顺）'
                '｜往大番方向做牌（允许副露/放弃门清，但不退向听）')
        got = bx.get('1.0', tk.END)
        check('X4 小面板插入大番档行', '🎯 策略: 大番档' in got, repr(got))
        check('X4 大番档配色=金 #ffcc44',
              bx.tag_cget('strategy_tag', 'foreground') == '#ffcc44',
              repr(bx.tag_cget('strategy_tag', 'foreground')))
        bx.delete('1.0', tk.END)
        gx._insert_strategy_badge(bx, '🎯 策略: 速听档 —— 牌山仅剩28张(终盘)')
        check('X4 速听档配色=青 #66d9ef',
              bx.tag_cget('strategy_tag', 'foreground') == '#66d9ef',
              repr(bx.tag_cget('strategy_tag', 'foreground')))
        bx.delete('1.0', tk.END)
        gx._insert_strategy_badge(bx, '🎯 策略: 平衡档 —— 落后第一15000')
        check('X4 平衡档配色=灰 #bbbbbb',
              bx.tag_cget('strategy_tag', 'foreground') == '#bbbbbb',
              repr(bx.tag_cget('strategy_tag', 'foreground')))
        bx.delete('1.0', tk.END)
        gx._insert_strategy_badge(bx, '')
        gx._insert_strategy_badge(bx, None)
        check('X4 空/None 策略行不报错也不写入', bx.get('1.0', tk.END).strip() == '')
        _r2.destroy()
    except Exception as e:
        check('X4 主窗口小面板插入/配色', False, repr(e))

    # ---- X4b 端到端：真跑分析核心，两个分支都要有做牌方向 ----
    MIX14 = [mk('man', 1), mk('man', 1), mk('man', 2), mk('man', 3),
             mk('man', 4), mk('man', 4), mk('man', 5), mk('man', 5),
             mk('man', 6), mk('man', 8), mk('man', 9),
             mk('pin', 3), mk('honor', 7), mk('honor', 3)]
    MIX13 = [mk('man', 4), mk('man', 4), mk('man', 5), mk('man', 5),
             mk('man', 6), mk('man', 7), mk('man', 8), mk('man', 8),
             mk('man', 9), mk('man', 9), mk('pin', 5), mk('pin', 7),
             mk('honor', 5)]

    def run_core(hand):
        gg = make_gui()
        gg.player_hands['east'] = list(hand)
        gg.public_discards['south'] = [mk('pin', 9), mk('pin', 9)]
        gg._last_hand_snapshot = None
        gg._smart_discard_analysis_core()
        panel = gg.rec_text.get('1.0', 'end')
        report = gg.analysis_text.get('1.0', 'end')
        rngp = gg.rec_text.tag_ranges('strategy_tag')
        tagged = gg.rec_text.get(rngp[0], rngp[1]) if rngp else ''
        try:
            gg.root.destroy()
        except Exception:
            pass
        return panel, report, tagged

    panel14, report14, tagged14 = run_core(MIX14)
    # 【r58.7x 三档重开后的语义钉子】MIX14 是 14 张首巡分析：此时
    # _round_start_shanten 尚未钉住 ⇒ _start_tier()=None ⇒ 档位仍走
    # 手牌驱动（混一色潜力 10.0 ⇒ 大番档，与三档关闭时一致）。
    # MIX13（13 张待摸牌）时起手已钉住（2 向听）⇒ sprint 接管 ⇒ 速听档。
    check('X4b 报告里有完整策略行（大番档）', '🎯 策略: 大番档' in report14,
          repr([x for x in report14.split('\n') if '🎯' in x][:1]))
    check('X4b 14 张（该出牌）小面板显示做牌方向',
          '🎯 策略: 大番档' in panel14, repr(panel14[:160]))
    check('X4b 小面板用的是压缩形式（不折行挤走推荐位）',
          '往大番方向做牌' not in panel14)
    check('X4b 小面板策略行带 strategy_tag（能按档位配色）',
          '🎯 策略: 大番档' in tagged14, repr(tagged14))
    panel13, report13, tagged13 = run_core(MIX13)
    check('X4b 13 张（待摸牌）面板既要报向听也要报方向',
          '待摸牌' in panel13 and '🎯 策略: 速听档' in panel13,
          repr(panel13[:160]))

    # ---- X5 源码级 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('X5 压缩函数是静态方法（两处面板共用同一口径）',
          'def _shorten_strategy(text):' in src
          and '@staticmethod\n    def _shorten_strategy(text):' in src)
    check('X5 报告把策略行存进 _strategy_line（供小面板复用）',
          '_strategy_line = ' in src and 'tier_txt' in src)
    check('X5 浮窗白名单接住 🎯 行且做了压缩',
          "startswith('🎯')" in src
          and 'result.append(self._shorten_strategy(s))' in src)
    check('X5 🎯 分支排在推荐段解析之前（否则会被 in_rec 吞掉）',
          src.index("if s.startswith('🎯'):")
          < src.index("elif '推荐出牌' in s:"))
    check('X5 浮窗渲染按档位选 tag',
          "elif line.startswith('🎯'):" in src
          and "'strategy_big'" in src and "'strategy_speed'" in src)
    check('X5 主窗口两个面板分支都插了做牌方向',
          src.count('self._insert_strategy_badge(self.rec_text, _strategy_line)') == 2,
          f"count={src.count('self._insert_strategy_badge(self.rec_text, _strategy_line)')}")


def group_y_babei_sanma():
    """组 Y：三人麻将的「拔北」—— 手牌计数 & 提醒槽位（吃 → 拔北）

    2026-10-16 用户原话："三人麻将没有吃，可以换成推不推荐拔北，
    这个拔北不要算在手牌里"。

    诊断（.workbuddy/tmp/diag_babei.py）实测两个问题：
      ① `majsoul_interceptor.py` 的 `babei` 分支只累加 north_tiles_drawn、
         **完全不碰 current_hand** ⇒ 拔北后那张北还挂在手里，再摸岭上牌
         手牌变 15 张，报告顶部一直喊"⚠️ 手牌张数异常：共 15 张"；
      ② 3 人场"吃"这个槽位空转：idle 文案还是"等待碰/杠/吃"，而"拔北"
         既没有提醒（大字位）也没有建议行（推荐区/浮窗）。

    覆盖：
      Y1 抓包层：拔北把北移出手牌、不当副露、别家拔北不影响我、计数
      Y2 主程序 wire 端到端：13→14→(拔北)13→(岭上)14，张数不变式成立
      Y3 拔北评估（**默认「见北即拔」**：国士/四喜 ❌、七对子拆听 ⚠️、
         其余含多张北一律 ✅）+ 裁决映射
      Y4 建议行与标题（sanma 出"可拔北"、不出"可吃"；4 人场相反）
      Y5 大字位提醒（摸牌后有北 ⇒ 闪，且用 priority 0 = 原吃的槽位）
      Y6 idle 文案按场地分流（等待碰/杠/吃 ↔ 等待碰/杠/拔北）
      Y7 源码级
      Y8 拔北提醒脱离 state_update 依赖（第十九轮："有时候不显示推不推荐"）
    """
    print('\n[组 Y] 三人麻将拔北（手牌计数 + 吃→拔北提醒）')

    import tkinter as tk

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    mod.messagebox = type('M', (), {
        'showinfo': staticmethod(lambda *a, **k: None),
        'showwarning': staticmethod(lambda *a, **k: None),
        'showerror': staticmethod(lambda *a, **k: None)})

    def mk(s, v):
        return mod.MahjongTile(s, v)

    SAN13 = ['1m', '9m', '1p', '2p', '3p', '4p',
             '5s', '6s', '7s', '2z', '2z', '3z', '4z']   # 含 1 张北

    # ---- Y1 抓包层 ----
    ex = MajsoulGameStateExtractor()
    feed(ex, 'lq.FastTest.authGame', msg_auth_request(999), msg_type=MSG_REQUEST)
    feed(ex, 'lq.FastTest.authGame', msg_auth_response([999, 888, 777]),
         msg_type=MSG_RESPONSE)
    feed(ex, 'ActionNewRound',
         msg_new_round(SAN13, scores=(25000, 25000, 25000), left_tile_count=54))
    check('Y1 3 人场判定（scores 长度 3 ⇒ sanma）',
          ex.is_sanma is True and ex.player_count == 3,
          f"sanma={ex.is_sanma} n={ex.player_count}")
    check('Y1 起手 13 张（含 1 张北）',
          len(ex.current_hand) == 13 and ex.current_hand.count('4z') == 1,
          f'{len(ex.current_hand)} 张 北×{ex.current_hand.count("4z")}')

    feed(ex, 'ActionDealTile', msg_deal(0, '4z', 53))
    check('Y1 摸到第 2 张北 ⇒ 14 张',
          len(ex.current_hand) == 14 and ex.current_hand.count('4z') == 2,
          f'{len(ex.current_hand)} 张 北×{ex.current_hand.count("4z")}')

    feed(ex, 'ActionBaBei', msg_babei(0))
    check('Y1 ★ 拔北后手牌 13 张（拔出的北不再算在手牌里）',
          len(ex.current_hand) == 13,
          f'{len(ex.current_hand)} 张 {ex.current_hand}')
    check('Y1 被拔走的是北（手里只剩 1 张）',
          ex.current_hand.count('4z') == 1,
          f'北×{ex.current_hand.count("4z")}')
    check('Y1 拔北不计为副露（my_melds 仍为空 —— 张数不变式靠它）',
          ex.my_melds == [], f'{ex.my_melds}')
    check('Y1 拔北计数 +1', ex.north_tiles_drawn.get(0) == 1,
          f'{ex.north_tiles_drawn}')

    feed(ex, 'ActionDealTile', msg_deal(0, '3p', 52))
    check('Y1 岭上摸牌后 14 张（不变式 13/14 成立）',
          len(ex.current_hand) == 14 and '3p' in ex.current_hand,
          f'{len(ex.current_hand)} 张 {ex.current_hand}')

    # 第二圈：再摸北再拔 ⇒ 计数 2
    feed(ex, 'ActionDiscardTile', msg_discard(0, '9m'))
    feed(ex, 'ActionDealTile', msg_deal(0, '4z', 51))
    feed(ex, 'ActionBaBei', msg_babei(0))
    check('Y1 连拔 2 次 ⇒ 计数 2（每次都能拔）',
          ex.north_tiles_drawn.get(0) == 2,
          f'{ex.north_tiles_drawn}')
    check('Y1 连拔后暗手仍回到 13 张（9m 已打掉）',
          len(ex.current_hand) == 13, f'{len(ex.current_hand)} 张')

    # 别家拔北
    before = list(ex.current_hand)
    feed(ex, 'ActionBaBei', msg_babei(1))
    check('Y1 别家拔北不动我的手牌（张数与内容都不变）',
          ex.current_hand == before,
          f'{len(ex.current_hand)} 张')
    check('Y1 别家拔北只加他的计数', ex.north_tiles_drawn.get(1) == 1,
          f'{ex.north_tiles_drawn}')

    # 手里没北时拔北（异常/漏消息路径）不能崩
    ex2 = MajsoulGameStateExtractor()
    feed(ex2, 'ActionNewRound',
         msg_new_round(['1m', '9m', '1p', '2p', '3p', '4p',
                        '5s', '6s', '7s', '2z', '2z', '3z', '5z'],
                       scores=(25000, 25000, 25000), left_tile_count=54))
    ex2.my_seat = 0
    ex2.my_seat_confirmed = True
    feed(ex2, 'ActionBaBei', msg_babei(0))
    check('Y1 手里没北时收到 babei 不崩（只记告警）',
          len(ex2.current_hand) == 13 and ex2.north_tiles_drawn.get(0) == 1,
          f'{len(ex2.current_hand)} 张')

    # ---- Y2 主程序 wire 端到端 ----
    def mk_var(v=''):
        class _V:
            def __init__(self, x):
                self._v = x

            def get(self):
                return self._v

            def set(self, x):
                self._v = x
        return _V(v)

    class _Overlay:
        def __init__(self, label=None):
            if label is not None:
                self.rec_highlight_lbl = label

        def is_visible(self):
            return False

        def update_log(self, *a, **k):
            pass

        def update_hand(self, *a, **k):
            pass

        def update_recommend(self, *a, **k):
            pass

        def update_game_info(self, *a, **k):
            pass

        def clear_all(self):
            pass

        def hide(self):
            pass

        def show(self):
            pass

        def set_game_mode(self, *a, **k):
            pass

    def make_gui(sanma=True):
        g = GUI.__new__(GUI)
        g.root = tk.Tk()
        g.root.withdraw()
        g.majsoul_game_state = MajsoulGameStateExtractor()
        g.turn_manager = type('TM', (), {
            'wind_names': {'east': '东', 'south': '南', 'west': '西', 'north': '北'},
            'player_wind': '东',
            'get_my_position': lambda self=None: 'east',
            'get_relative_positions': lambda self=None: {
                'self': 'east', 'next': 'south',
                'opposite': 'west', 'prev': 'north'},
            'set_player_wind': lambda *a, **k: None,
            'set_dealer_status': lambda *a, **k: None,
        })()
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.round_wind_var = mk_var('东')
        g.player_wind_var = mk_var('东')
        g.is_dealer_var = mk_var(False)
        g.current_dora_indicators = []
        g.is_sanma = sanma
        g.player_count = 3 if sanma else 4
        g.mini_hl = tk.Label(g.root)
        g.mini_overlay = _Overlay(g.mini_hl)
        g.riichi_players = set()
        g._riichi_turn = {}
        g.north_tiles_drawn = {}
        g._is_my_turn = True
        g._analysis_thread = None
        g._last_hand_snapshot = None
        g._analysis_loading_active = False
        g._my_last_discard = None
        g._my_discard_hand_before = None
        # 提醒状态（真实 __init__ 里的那一套，**不 stub** —— Y5 要验真实行为）
        g._meld_alert = None
        g._meld_alert_ttl = 9.0
        g._meld_alert_blink = 0
        g._meld_alert_running = False
        g._meld_alert_job = None
        g.game_scores = []
        g.game_chang = 0
        g.game_ju = 0
        g.tiles_left = 0
        g._last_score_snapshot = None
        g.logs = []
        g._update_work_log = lambda m: g.logs.append(m)
        g._stop_analysis_loading = lambda: None
        g._stop_meld_flash = lambda: None
        g._start_mini_meld_flash = lambda *a, **k: None
        g._start_win_rate_calculation = lambda *a, **k: None
        g._update_hand_display = lambda: None
        g._update_discard_combo = lambda: None
        g._update_meld_display = lambda: None
        g._update_other_players_display = lambda: None
        g._update_wind_relations_display = lambda: None
        g._update_current_position_display = lambda: None
        g._sync_current_to_overlay = lambda: None
        g.analysis_text = tk.Text(g.root)
        g.rec_text = tk.Text(g.root)
        g.rec_highlight_lbl = tk.Label(g.root)
        g.work_log_text = mk_var('')
        g.after_jobs = []

        def _rec_after(ms, func=None, *a):
            g.after_jobs.append((ms, func))
            if ms == 0 and func is not None:
                func(*a)
            return len(g.after_jobs)
        g.root.after = _rec_after
        return g

    def gfeed(g, method, payload, msg_type=MSG_NOTICE):
        game_data = extract_game_data(
            {'method': method, 'data': payload, 'msg_type': msg_type})
        if not game_data:
            raise AssertionError(f'{method} 解析失败')
        g._process_majsoul_data(game_data)
        return game_data

    g = make_gui(sanma=True)
    gfeed(g, 'lq.FastTest.authGame', msg_auth_request(999), msg_type=MSG_REQUEST)
    gfeed(g, 'lq.FastTest.authGame', msg_auth_response([999, 888, 777]),
          msg_type=MSG_RESPONSE)
    gfeed(g, 'ActionNewRound',
          msg_new_round(SAN13, scores=(25000, 25000, 25000), left_tile_count=54))
    check('Y2 主程序识别 3 人场', g.is_sanma is True and g.player_count == 3,
          f"sanma={g.is_sanma} n={g.player_count}")
    check('Y2 新局后暗手 13 张', len(g.player_hands['east']) == 13,
          f"{len(g.player_hands['east'])} 张")

    gfeed(g, 'ActionDealTile', msg_deal(0, '4z', 53))
    check('Y2 摸到第 2 张北 ⇒ 暗手 14 张',
          len(g.player_hands['east']) == 14,
          f"{len(g.player_hands['east'])} 张")

    gfeed(g, 'ActionBaBei', msg_babei(0))
    check('Y2 ★ 拔北后暗手 13 张（北不算在手牌里）',
          len(g.player_hands['east']) == 13,
          f"{len(g.player_hands['east'])} 张 "
          f"{[str(t) for t in g.player_hands['east']]}")
    check('Y2 拔北没有生成副露面子', g.player_melds['east'] == [],
          f"{g.player_melds['east']}")
    check('Y2 拔北计数同步到主程序', g.north_tiles_drawn.get(0) == 1,
          f"{g.north_tiles_drawn}")

    gfeed(g, 'ActionDealTile', msg_deal(0, '3p', 52))
    total = (len(g.player_hands['east'])
             + sum(len(m.get('tiles', [])) for m in g.player_melds['east']))
    check('Y2 拔北 + 岭上摸牌后 暗手+副露面子 = 14（张数不变式成立）',
          total == 14, f'total={total} 暗手={len(g.player_hands["east"])}')

    # ---- Y3 拔北评估（第十二轮修正后：默认"见北即拔"）----
    # 用户原话："一般都是有北就拔了的吧" —— **用户是对的**。旧口径把
    # "手里 ≥2 张北" 判成 ⚠️ 谨慎是错的：北在三麻永远是客风、不成役，
    # 留在手里 0 番、想凑刻子也几乎等不到，而拔一张就是白拿 1 番。
    g3 = make_gui(sanma=True)
    ONE_NORTH = [mk('man', 2), mk('man', 3), mk('man', 5), mk('man', 7),
                 mk('pin', 2), mk('pin', 4), mk('pin', 6), mk('pin', 8),
                 mk('sou', 1), mk('sou', 3), mk('sou', 5), mk('sou', 7),
                 mk('honor', 4)]
    t_one = g3._meld_yaku_tips(ONE_NORTH, [], mk('honor', 4), 'babei')
    check('Y3 单张北 ⇒ ✅推荐（纯浮牌，拔掉白拿 1 番）',
          any(t.startswith('✅') for t in t_one), t_one)
    check('Y3 单张北的 ✅ 里点明"拔北不算副露、门清/立直都保留"',
          any('不算副露' in t and '立直' in t for t in t_one), t_one)
    check('Y3 单张北 ⇒ 裁决 ✅推荐',
          GUI._meld_verdict(t_one, 'babei') == '✅推荐 ',
          repr(GUI._meld_verdict(t_one, 'babei')))
    check('Y3 拔北评估里**不出现**"丧失门清"（拔北不是副露）',
          not any('丧失门清' in t for t in t_one), t_one)
    check('Y3 ✅ 里点明"只加番、不能当起和番"（无役时拔了也和不了解）',
          any('不能当起和番' in t for t in t_one), t_one)

    # 【第十二轮修正】≥2 张北从 ⚠️ 改成 ✅ —— 与用户直觉一致（见北即拔）
    TWO_NORTH = list(ONE_NORTH) + [mk('honor', 4)]
    t_two = g3._meld_yaku_tips(TWO_NORTH, [], mk('honor', 4), 'babei')
    check('Y3 手里 2 张北 ⇒ ✅推荐（不再是 ⚠️：留着 0 番，拔 2 张白拿 2 番）',
          any(t.startswith('✅') for t in t_two)
          and not any(t.startswith('⚠️') or t.startswith('❌') for t in t_two),
          t_two)
    check('Y3 2 张北的 ✅ 说清"白拿 2 番"（张数写进理由）',
          any(t.startswith('✅') and '2 番' in t for t in t_two), t_two)
    check('Y3 2 张北 ⇒ 裁决 ✅推荐',
          GUI._meld_verdict(t_two, 'babei') == '✅推荐 ',
          repr(GUI._meld_verdict(t_two, 'babei')))

    THREE_NORTH = list(ONE_NORTH) + [mk('honor', 4), mk('honor', 4)]
    t_three = g3._meld_yaku_tips(THREE_NORTH, [], mk('honor', 4), 'babei')
    check('Y3 手里 3 张北 ⇒ ✅推荐（"可暗刻"不再算风险）',
          any(t.startswith('✅') for t in t_three)
          and not any(t.startswith('⚠️') for t in t_three), t_three)

    # 国士方向：门清 + 10 种以上幺九/字牌 ⇒ ❌（和种需要北）
    KOKUSHI = [mk('man', 1), mk('man', 9), mk('pin', 1), mk('pin', 9),
               mk('sou', 1), mk('sou', 9), mk('honor', 1), mk('honor', 2),
               mk('honor', 3), mk('honor', 4), mk('honor', 5),
               mk('honor', 6), mk('honor', 7)]
    t_koku = g3._meld_yaku_tips(KOKUSHI, [], mk('honor', 4), 'babei')
    check('Y3 国士无双方向 ⇒ ❌不推荐（北是十三种之一）',
          any(t.startswith('❌') and '国士' in t for t in t_koku), t_koku)
    check('Y3 国士方向 ⇒ 裁决 ❌不推荐',
          GUI._meld_verdict(t_koku, 'babei') == '❌不推荐 ',
          repr(GUI._meld_verdict(t_koku, 'babei')))
    check('Y3 ❌ 分支绝不掺 ✅（其他面板用 any("✅") 判推荐）',
          not any(t.startswith('✅') for t in t_koku), t_koku)

    # 四喜和方向：東/南/西 三门风牌都已有刻子 ⇒ 北很关键 ⇒ ❌
    SHISUI = [mk('honor', 1), mk('honor', 1), mk('honor', 1),
              mk('honor', 2), mk('honor', 2), mk('honor', 2),
              mk('honor', 3), mk('honor', 3), mk('honor', 3),
              mk('honor', 4), mk('man', 1), mk('man', 9), mk('pin', 1)]
    t_shisui = g3._meld_yaku_tips(SHISUI, [], mk('honor', 4), 'babei')
    check('Y3 四喜和方向（東南西三门刻子）⇒ ❌不推荐',
          any(t.startswith('❌') and '四喜' in t for t in t_shisui), t_shisui)
    check('Y3 四喜和方向 ⇒ 裁决 ❌不推荐',
          GUI._meld_verdict(t_shisui, 'babei') == '❌不推荐 ',
          repr(GUI._meld_verdict(t_shisui, 'babei')))

    # 七对子已听牌且北是一对 ⇒ ⚠️（拔掉会拆听）
    CHIITOITSU_TENPAI = [mk('man', 1), mk('man', 1), mk('man', 3), mk('man', 3),
                         mk('man', 5), mk('man', 5), mk('pin', 1), mk('pin', 1),
                         mk('pin', 3), mk('pin', 3), mk('honor', 4), mk('honor', 4),
                         mk('sou', 5)]
    t_chiitoi = g3._meld_yaku_tips(CHIITOITSU_TENPAI, [], mk('honor', 4), 'babei')
    check('Y3 七对子听牌且北是一对 ⇒ ⚠️谨慎（拔北会拆听）',
          any(t.startswith('⚠️') and '拆' in t for t in t_chiitoi), t_chiitoi)
    check('Y3 七对子那一档 ⇒ 裁决 ⚠️谨慎',
          GUI._meld_verdict(t_chiitoi, 'babei') == '⚠️谨慎 ',
          repr(GUI._meld_verdict(t_chiitoi, 'babei')))

    # 立直中：只能拔"刚摸到的"，手里原有的不能拔（规则说明，走 📌 不进裁决）
    g3r = make_gui(sanma=True)
    g3r._get_my_abs_seat_num = lambda: 2
    g3r.riichi_players = {2}
    t_riichi = g3r._meld_yaku_tips(ONE_NORTH, [], mk('honor', 4), 'babei')
    check('Y3 自己已立直 ⇒ 额外给 📌（只能拔刚摸到的，原有的不能拔）',
          any(t.startswith('📌') and '刚摸到' in t for t in t_riichi), t_riichi)
    check('Y3 立直说明走 📌 中性，**不进** ⚠️ 裁决（仍是 ✅推荐）',
          any(t.startswith('✅') for t in t_riichi)
          and GUI._meld_verdict(t_riichi, 'babei') == '✅推荐 ',
          repr(GUI._meld_verdict(t_riichi, 'babei')))

    # 手里没北 ⇒ 空列表（不该凭空给建议）
    check('Y3 手里没有北 ⇒ 拔北评估返回空',
          g3._meld_yaku_tips([mk('man', 2), mk('pin', 3)],
                             [], mk('honor', 4), 'babei') == [])

    # ---- Y4 建议行与报告标题 ----
    hand14 = [mk('man', 1), mk('man', 9), mk('pin', 1), mk('pin', 2),
              mk('pin', 3), mk('pin', 4), mk('sou', 5), mk('sou', 6),
              mk('sou', 7), mk('honor', 2), mk('honor', 2),
              mk('honor', 3), mk('honor', 4), mk('honor', 4)]
    from collections import Counter
    adv_s = g3._analyze_meld_suggestions(hand14, Counter(hand14), False)
    check('Y4 3 人场建议里出现"可拔北"',
          any('可拔北' in a for a in adv_s), adv_s)
    check('Y4 3 人场建议里**不出现**"可吃"',
          not any('可吃' in a for a in adv_s), adv_s)
    check('Y4 拔北建议带裁决前缀（推不推荐一眼看到）',
          any(a.startswith('🔔 ✅') or a.startswith('🔔 ⚠️')
              or a.startswith('🔔 ❌') for a in adv_s if '可拔北' in a), adv_s)

    g4p = make_gui(sanma=False)
    adv_4 = g4p._analyze_meld_suggestions(hand14, Counter(hand14), False)
    check('Y4 4 人场同手牌**不出**拔北建议（4 人场没有拔北）',
          not any('拔北' in a for a in adv_4), adv_4)

    def report_of(gui):
        gui.player_hands['east'] = list(hand14)
        gui.public_discards['south'] = [mk('pin', 9), mk('pin', 9)]
        gui._last_hand_snapshot = None
        gui._smart_discard_analysis_core()
        t = gui.analysis_text.get('1.0', 'end')
        try:
            gui.root.destroy()
        except Exception:
            pass
        return t

    rep_s = report_of(make_gui(sanma=True))
    rep_4 = report_of(make_gui(sanma=False))
    check('Y4 3 人场报告标题是「碰杠拔北建议」',
          '碰杠拔北建议' in rep_s, [ln for ln in rep_s.split('\n') if '建议' in ln][:3])
    check('Y4 3 人场报告里没有「碰杠吃建议」这个段标题',
          '── 碰杠吃建议 ──' not in rep_s)
    check('Y4 4 人场报告标题仍是「碰杠吃建议」（不回归）',
          '碰杠吃建议' in rep_4)

    # _simplify 必须能把 3 人场的建议段带进小浮窗
    class _Shim:
        _shorten_strategy = staticmethod(
            lambda x: x)

    shim = mod.MajsoulMiniOverlay.__new__(mod.MajsoulMiniOverlay)
    shim._shorten_strategy = staticmethod(lambda x: x)
    simp_s = mod.MajsoulMiniOverlay._simplify(shim, rep_s)
    check('Y4 小浮窗精简结果带出了拔北建议段',
          '可拔北' in simp_s, [ln for ln in simp_s.split('\n') if '拔北' in ln][:2])

    # ---- Y5 大字位提醒 ----
    ga = make_gui(sanma=True)
    ga.majsoul_game_state.my_seat = 0
    ga.majsoul_game_state.my_seat_confirmed = True
    ga.player_hands['east'] = [mk('man', 1), mk('man', 2), mk('man', 3),
                               mk('pin', 4), mk('pin', 5), mk('pin', 6),
                               mk('sou', 7), mk('sou', 8), mk('sou', 9),
                               mk('honor', 1), mk('honor', 1),
                               mk('honor', 2), mk('honor', 2),
                               mk('honor', 4)]
    ga._maybe_set_babei_alert()
    alert = ga._meld_alert or {}
    check('Y5 3 人场手里有北 ⇒ 登记提醒',
          ga._meld_alert_active() and '拔北' in alert.get('text', ''),
          repr(alert))
    check('Y5 拔北提醒用 priority 0（顶替 4 人场的"吃"槽位）',
          alert.get('priority') == 0, f"priority={alert.get('priority')}")
    check('Y5 提醒文案已压缩成单行（含"可拔北"，不含长尾巴理由）',
          alert.get('text', '').startswith('✅') and '可拔北' in alert.get('text', '')
          and '→' not in alert.get('text', ''),
          repr(alert.get('text')))
    check('Y5 大字位显示"✅推荐 可拔北 …"',
          ga.rec_highlight_lbl.cget('text').startswith('✅推荐 可拔北'),
          repr(ga.rec_highlight_lbl.cget('text')))
    check('Y5 小浮窗大字位同步（有 rec_highlight_lbl 时）',
          ga.mini_hl.cget('text').startswith('✅推荐 可拔北'),
          repr(ga.mini_hl.cget('text')))

    # 不推荐（国士方向）也要闪 —— 与"只要有机会就一定闪"的既定口径一致
    gk = make_gui(sanma=True)
    gk.player_hands['east'] = list(KOKUSHI)
    gk._maybe_set_babei_alert()
    check('Y5 不推荐拔北（国士方向）时仍然登记提醒（只是慢闪）',
          gk._meld_alert_active()
          and (gk._meld_alert or {}).get('recommended') is False,
          repr(gk._meld_alert))
    # 国士方向拔北是"拔了就断路线"的硬损失 ⇒ 走 ❌ 档（不是 ⚠️）
    check('Y5 不推荐时大字位标 ❌不推荐',
          gk.rec_highlight_lbl.cget('text').startswith('❌不推荐 可拔北'),
          repr(gk.rec_highlight_lbl.cget('text')))

    # 4 人场同手牌 ⇒ 不登记
    g4 = make_gui(sanma=False)
    g4.player_hands['east'] = [mk('man', 1), mk('man', 2), mk('man', 3),
                               mk('pin', 4), mk('pin', 5), mk('pin', 6),
                               mk('sou', 7), mk('sou', 8), mk('sou', 9),
                               mk('honor', 1), mk('honor', 1),
                               mk('honor', 2), mk('honor', 4)]
    g4._maybe_set_babei_alert()
    check('Y5 4 人场手里有北也不登记拔北提醒（4 人场没有拔北）',
          not g4._meld_alert_active(), repr(g4._meld_alert))

    # 3 人场但手里没北 ⇒ 不登记
    gn = make_gui(sanma=True)
    gn.player_hands['east'] = [mk('man', 1), mk('man', 2), mk('man', 3),
                               mk('pin', 4), mk('pin', 5), mk('pin', 6),
                               mk('sou', 7), mk('sou', 8), mk('sou', 9),
                               mk('honor', 1), mk('honor', 1),
                               mk('honor', 2), mk('honor', 2)]
    gn._maybe_set_babei_alert()
    check('Y5 3 人场手里没北 ⇒ 不登记提醒',
          not gn._meld_alert_active(), repr(gn._meld_alert))

    # ---- Y6 idle 文案按场地分流 ----
    g6s = make_gui(sanma=True)
    g6f = make_gui(sanma=False)
    check('Y6 3 人场 idle = 等待碰/杠/拔北',
          g6s._meld_idle_text() == '⏳ 等待碰/杠/拔北机会'
          and g6s._meld_idle_text(mini=True) == '⏳ 等待碰/杠/拔北',
          f'{g6s._meld_idle_text()!r}')
    check('Y6 4 人场 idle 保持原样（不回归）',
          g6f._meld_idle_text() == GUI._MELD_IDLE_TEXT_MAIN
          and g6f._meld_idle_text(mini=True) == GUI._MELD_IDLE_TEXT_MINI,
          f'{g6f._meld_idle_text()!r}')
    check('Y6 3 人场 idle 文案里没有"吃"字',
          '吃' not in g6s._meld_idle_text()
          and '吃' not in g6s._meld_idle_text(mini=True))
    g6s._render_meld_alert_idle()
    check('Y6 _render_meld_alert_idle 把 3 人场文案写进两处大字位',
          '拔北' in g6s.rec_highlight_lbl.cget('text')
          and '拔北' in g6s.mini_hl.cget('text'),
          repr(g6s.rec_highlight_lbl.cget('text')))
    g6f._render_meld_alert_idle()
    check('Y6 4 人场 idle 渲染仍是"吃"',
          '吃' in g6f.rec_highlight_lbl.cget('text'),
          repr(g6f.rec_highlight_lbl.cget('text')))

    # ---- Y7 源码级 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           'majsoul_interceptor.py'), encoding='utf-8') as f:
        isrc = f.read()
    babei_seg = isrc.split("elif msg_type == 'babei':")[1].split('elif msg_type')[0]
    check('Y7 抓包层拔北分支移除手牌中的北', 'current_hand.pop(idx)' in babei_seg
          and "find_tile_in_hand('4z'" in babei_seg)
    check('Y7 抓包层拔北分支不写 my_melds（拔北不是副露）',
          'my_melds.append' not in babei_seg)
    check('Y7 主程序有 _maybe_set_babei_alert 且挂在 deal 之后（第十九轮起不依赖 state_update）',
          'def _maybe_set_babei_alert(self, extra_tile_strs=None):' in src
          and "if msg_type == 'deal':" in src
          and 'self._maybe_set_babei_alert(extra_tile_strs=_babei_extra)' in src
          and 'if not state_update:' in src)
    check('Y7 拔北评估独立成 _babei_yaku_tips（不套副露役路那套）',
          'def _babei_yaku_tips(self, hand, melds, tile):' in src
          and "if action == 'babei':\n            return self._babei_yaku_tips(" in src)
    # 注意：`if action == 'babei':` 在源码里有两处（_meld_yaku_tips 分发 +
    # _meld_verdict 三档）。所以要先用 _meld_verdict 的函数头锚定，避免切到
    # 错的那一段（否则切片窗口内根本没有 return 行 ⇒ 假失败）。
    _bv = src.split('def _meld_verdict(tips, action):', 1)[1]
    _bv_babei = _bv.split("if action in ('babei', 'ankan', 'kakan'):", 1)[1][:400]
    check('Y7 裁决对 babei 三档互斥（❌ 优先，其次 ✅，最后 ⚠️）',
          "return '❌不推荐 '" in _bv_babei
          and "return '✅推荐 '" in _bv_babei
          and "return '⚠️谨慎 '" in _bv_babei)
    check('Y7 报告标题按场地分流',
          "_meld_title = ('碰杠拔北建议'" in src)
    check('Y7 小浮窗白名单认「碰杠拔北」',
          "'碰杠拔北建议' in s" in src)
    check('Y7 idle 文案按场地分流（新常量 + 取值方法）',
          '_MELD_IDLE_TEXT_MAIN_SANMA = "⏳ 等待碰/杠/拔北机会"' in src
          and 'def _meld_idle_text(self, mini=False):' in src)

    # ---- Y8（第十九轮）：拔北提醒不再依赖 state_update ----
    # 用户反馈："这个拔北有时候不会显示推不推荐"。根因：旧代码把拔北评估嵌在
    # `if state_update:` 里 —— 提取器偶发不产出 state_update（重复消息、
    # my_seat 尚未识别等）时整段跳过，刚摸的北又还没进手牌快照 ⇒ 无提醒。
    print('  [Y8] 拔北提醒脱离 state_update 依赖（第十九轮）')
    NO_NORTH_13 = [mk('man', 2), mk('man', 3), mk('man', 5), mk('man', 7),
                   mk('pin', 2), mk('pin', 4), mk('pin', 6), mk('pin', 8),
                   mk('sou', 1), mk('sou', 3), mk('sou', 5), mk('sou', 7),
                   mk('sou', 8)]
    g8 = make_gui(sanma=True)
    g8.is_sanma = True
    g8._meld_alert = None
    g8.player_hands['east'] = list(NO_NORTH_13)  # 快照还是摸牌前的 13 张
    g8._maybe_set_babei_alert(extra_tile_strs=['4z'])
    check('Y8 ★ 快照缺刚摸的北 ⇒ extras 兜底补算，提醒照样点亮（✅推荐）',
          g8._meld_alert is not None
          and '可拔北' in g8._meld_alert['text']
          and '✅推荐' in g8._meld_alert['text'],
          repr(g8._meld_alert))
    check('Y8 兜底牌只进评估、不写回 player_hands（快照仍 13 张）',
          len(g8.player_hands['east']) == 13,
          f"{len(g8.player_hands['east'])} 张")

    g8b = make_gui(sanma=True)
    g8b.is_sanma = True
    g8b._meld_alert = None
    g8b.player_hands['east'] = list(ONE_NORTH)  # 正常同步：北已在快照里
    g8b._maybe_set_babei_alert(extra_tile_strs=['4z'])
    check('Y8 北已在快照里 ⇒ extras 去重不重复计数（仍是 北×1）',
          g8b._meld_alert is not None and '北×1' in g8b._meld_alert['text'],
          repr(g8b._meld_alert))

    # wire 端到端：提取器完全不产出 state_update 的摸牌也能点亮提醒
    g8c = make_gui(sanma=True)
    g8c.is_sanma = True
    g8c._meld_alert = None
    g8c.majsoul_game_state = None
    g8c.player_hands['east'] = list(NO_NORTH_13)
    gfeed(g8c, 'ActionDealTile', msg_deal(0, '4z', 50))
    check('Y8 ★ wire 端到端：无 state_update 的摸牌照样点亮拔北提醒',
          g8c._meld_alert is not None
          and '✅推荐' in g8c._meld_alert['text'],
          repr(g8c._meld_alert))

    # 初始发牌路径：tiles_str 整手拆开作为 extras（快照为空也能识别出北）
    g8d = make_gui(sanma=True)
    g8d.is_sanma = True
    g8d._meld_alert = None
    g8d.player_hands['east'] = []
    g8d._maybe_set_babei_alert(extra_tile_strs=[
        '2m', '3m', '5m', '7m', '2p', '4p', '6p', '8p',
        '1s', '3s', '5s', '7s', '4z'])
    check('Y8 整手 extras（快照为空/初始发牌）也能识别出北并点亮提醒',
          g8d._meld_alert is not None and '北×1' in g8d._meld_alert['text'],
          repr(g8d._meld_alert))
    # 别家摸牌（tile 空、无 tiles_str）不触发
    g8e = make_gui(sanma=True)
    g8e.is_sanma = True
    g8e._meld_alert = None
    g8e.player_hands['east'] = list(ONE_NORTH)
    gfeed(g8e, 'ActionDealTile', msg_deal(1, '', 50))
    check('Y8 别家摸牌不触发拔北提醒',
          g8e._meld_alert is None, repr(g8e._meld_alert))


def group_z_meld_real_chain():
    """组 Z：**真实链路**的碰杠吃提示（不打桩分析函数）

    2026-10-16 用户反馈："这个吃碰杠怎么又不提示了"。

    诊断（.workbuddy/tmp/diag_meld_prompt.py）发现的最大问题不是某一行代码写错，
    而是**测试盲区**：组 I 用 `_make_discard_gui(advice)` 把
    `_analyze_meld_opportunities` **整体打桩**了，所以只验了
    "有建议时提醒能不能亮"，**从来没有验过"真实手牌 + 真实 wire 消息能不能
    产出建议"** —— 于是"不提示"这类故障在测试里永远绿。

    本组补上这条真实链路，并把诊断出的两条**静默失败路径**钉成可见行为：
      Z1 真实链路：别家出牌 + 我手里有对子 ⇒ 大字位真的亮起"可碰"
      Z2 真实链路：这张牌确实吃碰杠不了 ⇒ 不亮，且日志明写「无可碰/杠/吃」
      Z3 wire 消息缺 `tile` 字段 ⇒ 不亮，且日志有 WARNING（原来**完全静默**）
      Z4 三麻联动：拔北提醒（priority 0）会被碰提醒（priority 1）正常顶替
      Z5 真实早退：自己出的牌 ⇒ 直接空列表，不要给自己提示
      Z6 源码级：两条可见性日志存在（防以后被顺手删掉又变成静默）
    """
    print('\n[组 Z] 碰杠吃提示的真实链路（不打桩分析函数）')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    mod.messagebox = type('M', (), {
        'showinfo': staticmethod(lambda *a, **k: None),
        'showwarning': staticmethod(lambda *a, **k: None),
        'showerror': staticmethod(lambda *a, **k: None)})

    def mk(s, v):
        return mod.MahjongTile(s, v)

    class _FakeRoot:
        def __init__(self):
            self.jobs = []

        def after(self, delay, fn):
            self.jobs.append((delay, fn))     # 只登记不执行（闪烁是自排队循环）
            return len(self.jobs)

        def after_cancel(self, _j):
            pass

    class _FakeLabel:
        def __init__(self):
            self.kw = {}

        def config(self, **kw):
            self.kw.update(kw)

        def cget(self, k, _d=None):
            return self.kw.get(k, '')

    class _FakeText:
        def __init__(self):
            self.buf = ''

        def config(self, **kw):
            pass

        def delete(self, *_a):
            self.buf = ''

        def get(self, *_a):
            return self.buf

        def insert(self, _i, s, *_t):
            self.buf += s

    class _FakeOverlay:
        def __init__(self):
            self.rec_highlight_lbl = _FakeLabel()
            self.rec_text = _FakeText()

        def is_visible(self):
            return True

        def update_log(self, _m):
            pass

        def update_hand(self, *_a, **_k):
            pass

    class _FakeTM:
        player_wind = '东'

        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    def make_gui(hand, my_seat=2, player_count=4):
        """真链路 GUI：**不**打桩 _analyze_meld_opportunities"""
        g = GUI.__new__(GUI)
        g.root = _FakeRoot()
        g.rec_highlight_lbl = _FakeLabel()
        g.rec_text = _FakeText()
        g.mini_overlay = _FakeOverlay()
        g.logs = []
        g._update_work_log = lambda m: g.logs.append(m)
        g._meld_alert = None
        g._meld_alert_ttl = 9.0
        g._meld_alert_blink = 0
        g._meld_alert_running = False
        g._meld_alert_job = None
        g.majsoul_game_state = None
        g.turn_manager = _FakeTM()
        g.player_count = player_count
        g.is_sanma = (player_count == 3)
        g._get_my_abs_seat_num = lambda: my_seat
        g._build_abs_to_relative_seat_map = (
            lambda: {0: 'west', 1: 'north', 2: 'east', 3: 'south'})
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_hands = {'east': list(hand), 'south': [],
                          'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g._update_other_players_display = lambda: None
        g._is_my_turn = False
        return g

    def _hl(g):
        return g.rec_highlight_lbl.kw.get('text', '')

    # seat=1 → 'north'，而我(my_seat=2)是 'east'，prev='north' ⇒ 上家，可吃可碰
    HAND_PAIR5P = [mk('man', 1), mk('man', 2), mk('man', 3),
                   mk('pin', 4), mk('pin', 6), mk('pin', 7),
                   mk('sou', 7), mk('sou', 8), mk('sou', 9),
                   mk('honor', 1), mk('honor', 1),
                   mk('pin', 5), mk('pin', 5)]

    # ---- Z1 真实链路：有对子 ⇒ 真的亮 ----
    g1 = make_gui(HAND_PAIR5P)
    adv1 = g1._analyze_meld_opportunities(mk('pin', 5), 1)
    check('Z1 真实分析函数能产出建议（不是打桩）',
          len(adv1) >= 1 and any('可碰' in a for a in adv1),
          f'{adv1!r}')
    g1._process_majsoul_data({'type': 'discard', 'seat': 1,
                              'tile': '5p', 'tile_str': '5筒'})
    check('Z1 真实 wire 消息后大字位真的亮起',
          g1._meld_alert_active() and '可碰' in _hl(g1),
          f'活跃={g1._meld_alert_active()} 大字位={_hl(g1)!r}')
    check('Z1 大字位文案很短（标记不会被裁掉）',
          len(_hl(g1)) <= 30, f'{len(_hl(g1))} 字: {_hl(g1)!r}')
    check('Z1 P0：标记前置（✅/⚠️/❌ 一定在最前）',
          _hl(g1)[:1] in ('✅', '⚠️', '❌'), repr(_hl(g1)))

    # ---- Z2 真实链路：确实吃碰杠不了 ⇒ 不亮 + 日志可见 ----
    HAND_NONE = [mk('man', 1), mk('man', 3), mk('man', 5),
                 mk('pin', 1), mk('pin', 3), mk('pin', 5),
                 mk('sou', 1), mk('sou', 3), mk('sou', 5),
                 mk('honor', 1), mk('honor', 2),
                 mk('honor', 3), mk('honor', 5)]
    g2 = make_gui(HAND_NONE)
    g2._process_majsoul_data({'type': 'discard', 'seat': 1,
                              'tile': '9s', 'tile_str': '9条'})
    check('Z2 吃碰杠不了 ⇒ 不亮',
          not g2._meld_alert_active(), f'{g2._meld_alert!r}')
    check('Z2 但日志明写「无可碰/杠/吃」（不再静默）',
          any('无可碰/杠/吃' in x for x in g2.logs),
          f'{g2.logs!r}')

    # ---- Z3 wire 消息缺 tile 字段 ⇒ 原来完全静默 ----
    g3 = make_gui(HAND_PAIR5P)
    g3._process_majsoul_data({'type': 'discard', 'seat': 1,
                              'tile_str': '5筒'})     # 注意：没有 tile
    check('Z3 缺 tile 字段 ⇒ 不亮（闸门仍在，防误判成 1万）',
          not g3._meld_alert_active(), f'{g3._meld_alert!r}')
    check('Z3 但日志有 WARNING（原来这条路径一行日志都没有）',
          any('缺少 tile 字段' in x for x in g3.logs), f'{g3.logs!r}')
    g3b = make_gui(HAND_PAIR5P)
    g3b._process_majsoul_data({'type': 'discard', 'seat': 1, 'tile': '',
                               'tile_str': '5筒'})
    check('Z3 tile 为空串 ⇒ 同样有 WARNING 可查',
          any('缺少 tile 字段' in x for x in g3b.logs), f'{g3b.logs!r}')

    # ---- Z4 三麻联动：拔北提醒(0) 被 碰提醒(1) 正常顶替 ----
    HAND_SANMA = [mk('man', 1), mk('man', 2), mk('man', 3),
                  mk('pin', 4), mk('pin', 5), mk('pin', 6),
                  mk('sou', 7), mk('sou', 8), mk('sou', 9),
                  mk('honor', 1), mk('honor', 1),
                  mk('honor', 4), mk('pin', 5)]     # 北×1 + 5筒×2（可碰）
    g4 = make_gui(HAND_SANMA, player_count=3)
    g4._maybe_set_babei_alert()
    check('Z4 摸到北 ⇒ 先亮拔北提醒（priority 0）',
          g4._meld_alert_active()
          and (g4._meld_alert or {}).get('priority') == 0
          and '拔北' in _hl(g4),
          f'{g4._meld_alert!r} / {_hl(g4)!r}')
    g4._process_majsoul_data({'type': 'discard', 'seat': 1,
                              'tile': '5p', 'tile_str': '5筒'})
    check('Z4 别家出可碰牌 ⇒ 碰提醒(priority 1)正常顶替拔北，不被吞掉',
          g4._meld_alert_active()
          and (g4._meld_alert or {}).get('priority') == 1
          and '可碰' in _hl(g4),
          f'{g4._meld_alert!r} / {_hl(g4)!r}')

    # ---- Z5 真实早退：自己出的牌 ----
    g5 = make_gui(HAND_PAIR5P, my_seat=1)
    check('Z5 自己出的牌 ⇒ 真实分析函数直接空列表',
          g5._analyze_meld_opportunities(mk('pin', 5), 1) == [])

    # ---- Z6 源码级：可见性日志 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('Z6 源码保留「无可碰/杠/吃」日志（防又变回静默）',
          '🔕 无可碰/杠/吃' in src)
    check('Z6 源码保留「缺少 tile 字段」WARNING',
          '出牌消息缺少 tile 字段' in src)
    check('Z6 缺 tile 的分支挂在 discard 的 elif 上（不是乱挂）',
          'elif seat >= 0:' in src and '缺少 tile 字段' in src)
    check('Z7 提醒 TTL 留足余量（≥11s，防"用思考时间时提醒先消失"）',
          'self._meld_alert_ttl = 12.0' in src)
    check('Z7 TTL 只是兜底：正常路径仍各自主动收提醒（源码有这些调用）',
          src.count('_clear_meld_alert(') >= 6 and
          'self._clear_meld_alert("自己已完成副露")' in src and
          'self._clear_meld_alert("自己已完成杠")' in src)


def group_aa_overlay_attrs():
    """组 AA：浮窗「从最小化恢复后背景直接透明」的回归

    2026-10-16 用户原话："每次从最小化窗口放大出来，这个浮窗的背景就直接
    透明了"。

    根因（诊断 .workbuddy/tmp/diag_overlay_alpha.py 实测复现）：
      `MajsoulMiniOverlay._minimize()` 之后从任务栏恢复走
      `_on_restore_from_taskbar()`，那里**只有它一处**写了

          attributes('-alpha', 1.0)                        # 丢掉设计的 0.82
          attributes('-transparentcolor', self._bg_color)  # 抠色 = 背景色!

      而 `_bg_color = '#0d1b2a'` 正是浮窗自身 / 内容区 / 大量 Label 的底色
      ⇒ 抠色把**整个背景**抠成透明，穿透到桌面/游戏画面，只剩文字。
      同时实测：iconify/deiconify **本身不会丢** -alpha（Tk 会保留），
      所以这不是"最小化导致属性丢失"，而是恢复回调**主动写坏**。

    修法：抽出唯一出口 `_apply_window_attrs()`（置顶 + 半透明 + 清残留抠色），
    让 `__init__` / `show()` / `_on_restore_from_taskbar()` 三处统一走它。

    覆盖：
      AA1 真实浮窗初始属性 = 设计值（alpha 0.82、无抠色、置顶）
      AA2 真实浮窗：手工设成"抠色=背景色"能复现 ⇒ 再 _apply 一次能收拾干净
      AA3 真实浮窗：_minimize → deiconify → 恢复回调之后属性仍正确
      AA4 真实浮窗：hide/show 往返后属性仍正确
      AA5 源码级（AST 精确定位，不被注释/文档字符串误报）
    """
    print('\n[组 AA] 浮窗窗口属性（最小化恢复后背景透明）')

    import ast
    import tkinter as tk

    mod = _load_gui_module()
    OVL = mod.MajsoulMiniOverlay
    mod.messagebox = type('M', (), {
        'showinfo': staticmethod(lambda *a, **k: None),
        'showwarning': staticmethod(lambda *a, **k: None),
        'showerror': staticmethod(lambda *a, **k: None)})

    def _attr(win, name):
        try:
            return win.attributes(name)
        except tk.TclError:
            return None

    def _no_punch(win):
        """抠色为空 —— 这是"背景不被抠穿"的机器可判据"""
        return not str(_attr(win, '-transparentcolor') or '').strip()

    def _is_alpha(win, want):
        try:
            return abs(float(_attr(win, '-alpha')) - want) < 1e-6
        except (TypeError, ValueError):
            return False

    root = tk.Tk()
    root.withdraw()
    ov = None
    try:
        ov = OVL(root, {})
        ov.window.update()

        # ---- AA1 初始属性 ----
        check('AA1 浮窗初始 alpha = 设计值 0.82（半透明）',
              _is_alpha(ov.window, ov._alpha) and abs(ov._alpha - 0.82) < 1e-9,
              f'实际 {_attr(ov.window, "-alpha")}')
        check('AA1 浮窗初始无抠色（背景绝不能被抠穿）',
              _no_punch(ov.window),
              f'实际 {_attr(ov.window, "-transparentcolor")!r}')
        check('AA1 浮窗初始置顶',
              bool(int(_attr(ov.window, '-topmost'))),
              f'实际 {_attr(ov.window, "-topmost")}')

        # ---- AA2 复现 + 收拾 ----
        ov.window.attributes('-alpha', 1.0)
        ov.window.attributes('-transparentcolor', ov._bg_color)
        ov.window.update()
        check('AA2 把抠色设成背景色 ⇒ 成功复现"背景整块透明"',
              '0d1b2a' in str(_attr(ov.window, '-transparentcolor')),
              f'实际 {_attr(ov.window, "-transparentcolor")!r}')
        ov._apply_window_attrs()
        ov.window.update()
        check('AA2 _apply_window_attrs() 把残留抠色清掉',
              _no_punch(ov.window),
              f'实际 {_attr(ov.window, "-transparentcolor")!r}')
        check('AA2 _apply_window_attrs() 把 alpha 写回 0.82',
              _is_alpha(ov.window, 0.82),
              f'实际 {_attr(ov.window, "-alpha")}')

        # ---- AA3 最小化 → 从任务栏恢复（用户报的那条路径）----
        ov._minimize()
        root.update()
        check('AA3 最小化时临时恢复原生边框（为了任务栏图标）',
              not ov.window.overrideredirect())
        ov.window.deiconify()
        root.update()
        ov._on_restore_from_taskbar()
        root.update()
        check('AA3 恢复后 alpha 仍是 0.82（旧实现会变成 1.0）',
              _is_alpha(ov.window, 0.82),
              f'实际 {_attr(ov.window, "-alpha")}')
        check('AA3 恢复后抠色仍为空（旧实现会设成背景色 ⇒ 背景透明）',
              _no_punch(ov.window),
              f'实际 {_attr(ov.window, "-transparentcolor")!r}')
        check('AA3 恢复后去掉标题栏且置顶且标记可见',
              ov.window.overrideredirect()
              and bool(int(_attr(ov.window, '-topmost')))
              and ov._visible is True)

        # ---- AA4 hide / show 往返 ----
        ov.hide()
        check('AA4 hide 后 is_visible=False', ov.is_visible() is False)
        ov.show()
        root.update()
        check('AA4 show 后 alpha 仍 0.82 且无抠色',
              _is_alpha(ov.window, 0.82) and _no_punch(ov.window),
              f'alpha={_attr(ov.window, "-alpha")} '
              f'抠色={_attr(ov.window, "-transparentcolor")!r}')
    finally:
        try:
            if ov is not None:
                ov.window.destroy()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    # ---- AA5 源码级（AST 精确判定，避免被注释/文档字符串误报）----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    _tree = ast.parse(src)
    _cls = next(n for n in ast.walk(_tree)
                if isinstance(n, ast.ClassDef) and n.name == 'MajsoulMiniOverlay')
    _fns = {n.name: n for n in _cls.body if isinstance(n, ast.FunctionDef)}
    check('AA5 有统一的窗口属性出口 _apply_window_attrs',
          '_apply_window_attrs' in _fns)
    for label in ('__init__', 'show', '_on_restore_from_taskbar'):
        _body = _fns.get(label)
        check(f'AA5 {label}() 统一走 _apply_window_attrs',
              _body is not None
              and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                      and n.func.attr == '_apply_window_attrs'
                      for n in ast.walk(_body)))
    check('AA5 _apply_window_attrs 恰好被三处调用（__init__/show/恢复）',
          sum(1 for n in ast.walk(_cls)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and n.func.attr == '_apply_window_attrs') == 3)

    def _const_str(node):
        return (node.value if isinstance(node, ast.Constant)
                and isinstance(node.value, str) else None)

    _calls = []
    for _n in ast.walk(_tree):
        if (isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute)
                and _n.func.attr == 'attributes' and _n.args):
            _calls.append((_const_str(_n.args[0]), _n))
    _tc = [n for v, n in _calls if v == '-transparentcolor']
    _al = [n for v, n in _calls if v == '-alpha']

    check('AA5 全项目没有任何地方把抠色设成 self._bg_color（钉死回归）',
          not any(len(n.args) >= 2 and isinstance(n.args[1], ast.Attribute)
                  and n.args[1].attr == '_bg_color' for n in _tc))
    check('AA5 全项目没有任何地方把 alpha 写死成 1.0（钉死回归）',
          not any(len(n.args) >= 2 and isinstance(n.args[1], ast.Constant)
                  and n.args[1].value == 1.0 for n in _al))
    _tc_r = [n for n in _tc if len(n.args) == 1]
    _tc_w = [n for n in _tc if len(n.args) >= 2]
    check('AA5 抠色只允许「读一次 + 写一次（空串）」',
          len(_tc_r) == 1 and len(_tc_w) == 1
          and _const_str(_tc_w[0].args[1]) == '',
          f'读 {len(_tc_r)} / 写 {len(_tc_w)}')
    check('AA5 alpha 只允许写 self._alpha，不允许字面量',
          not [n for n in _al
               if len(n.args) >= 2 and _const_str(n.args[1]) is not None])


def group_ab_opponent_kan_and_wall():
    """别家的杠必须被完整记录（"这张牌没了"）+ "3 张已见"的安全口径

    2026-10-16 用户反馈（第十五轮）：
      > "这个也没有识别别人杠的，就是说明这个牌没有了，然后这个还是容易被点炮啊"

    诊断（.workbuddy/tmp/diag_opponent_kan.py）证实两个真缺陷：

      ① **type 语义写反**：`ActionAnGangAddGang.type` 实为
             **2 = 加杠(kakan) / 3 = 暗杠(ankan)**
         （Akagi/majsoul2mjai.py: `class OperationAnGangAddGang: AnGang=3; AddGang=2`；
           mahjong-helper 抓包样本：加杠 {"type":2,"tiles":"3z"}、暗杠 {"type":3,"tiles":"3s"}）。
         旧代码按 2=暗杠/3=加杠 处理 ⇒ 别家**暗杠**走"加杠"分支 → 找前置碰 →
         找不到 → **什么都不记**（静默吞掉）⇒ 这 4 张公开牌没进 player_melds，
         "这张牌没了"判不出来，本该绝对安全的牌被判成危险。

      ② `_danger_against` 的 `if seen >= 3: return 0` 对**数牌**是错的：
         字牌只有单骑/双碰两种听法（对手必须**持有**该牌）⇒ 3 张已见即安全；
         数牌还有**顺子听**（46 等 5 / 45 等 3、6），不需要对手持有 ⇒
         而 `seen >= 3` 恰恰只可能发生在我握着最后 1 张、正要打出去时。
    """
    print('\n[组 AB] 别家杠的识别（type 语义）+ "3 张已见"安全口径')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MahjongTile = mod.MahjongTile

    class _Var:
        def __init__(self, v='东'):
            self.v = v

        def get(self):
            return self.v

        def set(self, v):
            self.v = v

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '东'

        def get_my_position(self):
            return 'east'

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    class _NoopRoot:
        def after(self, *a, **kw):
            return 0

        def after_cancel(self, *a, **kw):
            pass

    def mk(s, v):
        return MahjongTile(s, v)

    def make_light_gui(hand=None):
        """轻量 GUI：只需要 _process_majsoul_data + 防守读牌那套纯函数"""
        g = GUI.__new__(GUI)
        g.turn_manager = _TM()
        g.root = _NoopRoot()
        g.majsoul_game_state = MajsoulGameStateExtractor()
        g.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        g.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        g.player_hands['east'] = list(hand or [])
        g.round_wind_var = _Var("东")
        g.player_wind_var = _Var("东")
        g.is_dealer_var = _Var(False)
        g.current_dora_indicators = []
        g.is_sanma = False
        g.player_count = 4
        g.mini_overlay = None
        g.riichi_players = set()
        g._riichi_turn = {}
        g.north_tiles_drawn = {}
        g._is_my_turn = False
        g._meld_alert = None
        g._meld_alert_ttl = 12.0
        g._meld_alert_running = False
        g._meld_alert_job = None
        g._meld_alert_blink = 0
        g._last_hand_snapshot = None
        g.logs = []
        g._update_work_log = lambda m: g.logs.append(str(m))
        g._update_other_players_display = lambda: None
        g._update_hand_display = lambda: None
        g._update_discard_combo = lambda: None
        g._update_meld_display = lambda: None
        return g

    def wfeed(g, method, payload, label=''):
        """走真实 wire 解析（覆盖抓包层的 type 解析）→ _process_majsoul_data"""
        try:
            gd = extract_game_data(
                {'method': method, 'data': payload, 'msg_type': MSG_NOTICE})
            if not gd:
                raise AssertionError(f'{method} 解析失败')
            g._process_majsoul_data(gd)
            return True
        except Exception as e:            # noqa: BLE001
            check(f'AB 链路无异常（{label or method}）', False,
                  f'{type(e).__name__}: {e}')
            return False

    def omelds(g):
        """非我方的副露 → [(pos, melds)]。

        座位未锚定（messagebox 打桩的轻量 GUI 不做 AuthGame）时
        绝对座位→方位名的映射是引擎按默认值给的，不能硬编码方位名，
        只看"是不是记到了**敌方**身上"。
        """
        my = g.turn_manager.get_my_position()
        return [(p, ms) for p, ms in g.player_melds.items() if p != my and ms]

    def one_meld(g):
        """唯一一组敌方副露（没有/多于一组都返回 None）"""
        om = omelds(g)
        if len(om) != 1 or len(om[0][1]) != 1:
            return None
        return om[0][1][0]

    def mdesc(g):
        return str([(p, [(m.get('type'), len(m.get('tiles', [])),
                          m.get('is_ankan')) for m in ms])
                    for p, ms in omelds(g)])

    # ================= AB1 大明杠（type=2，4 张）=================
    g1 = make_light_gui()
    wfeed(g1, 'ActionChiPengGang',
          msg_chi_peng_gang(1, 2, ['5s', '5s', '5s', '5s'], [3, 1, 1, 1]),
          label='other daiminkan')
    m1 = one_meld(g1)
    check('AB1 别家大明杠记入 player_melds（1 组 4 张）',
          m1 is not None and len(m1.get('tiles', [])) == 4
          and m1.get('type') == 'kan',
          mdesc(g1))
    check('AB1 大明杠是明杠（is_ankan=False ⇒ 副露读牌要认这门）',
          m1 is not None and m1.get('is_ankan') is False,
          mdesc(g1))
    check('AB1 known_used[5条]=4（"这张牌没了"）',
          g1._get_known_used_counter('east').get(mk('sou', 5), 0) == 4,
          f"{g1._get_known_used_counter('east').get(mk('sou', 5), 0)}")

    # ================= AB2 大明杠只带 3 张 tile（按 wire type 补足）=========
    g2 = make_light_gui()
    wfeed(g2, 'ActionChiPengGang',
          msg_chi_peng_gang(1, 2, ['5s', '5s', '5s'], [3, 1, 1]),
          label='daiminkan 3 tiles')
    m2 = one_meld(g2)
    check('AB2 大明杠只带 3 张时按 wire 的 type=2 补足为 4 张',
          m2 is not None and len(m2.get('tiles', [])) == 4,
          mdesc(g2))

    # ================= AB3 暗杠（type=3）—— 旧代码这里恒为空 =================
    g3 = make_light_gui()
    wfeed(g3, 'ActionAnGangAddGang', msg_angang_addgang(1, 3, '7p'),
          label='other ankan')
    m3 = one_meld(g3)
    check('AB3 别家暗杠(type=3)记入 player_melds（旧代码静默吞掉 ⇒ 恒为空）',
          m3 is not None and len(m3.get('tiles', [])) == 4,
          mdesc(g3))
    check('AB3 暗杠标记 is_ankan=True',
          m3 is not None and m3.get('is_ankan') is True,
          mdesc(g3))
    check('AB3 known_used[7筒]=4',
          g3._get_known_used_counter('east').get(mk('pin', 7), 0) == 4,
          f"{g3._get_known_used_counter('east').get(mk('pin', 7), 0)}")

    # ================= AB4 加杠（type=2）有前置碰 ⇒ 原地升级 =================
    g4 = make_light_gui()
    wfeed(g4, 'ActionChiPengGang', msg_chi_peng_gang(1, 1,
                                                     ['3p', '3p', '3p'],
                                                     [0, 1, 1]),
          label='other pon for kakan')
    wfeed(g4, 'ActionAnGangAddGang', msg_angang_addgang(1, 2, '3p'),
          label='other kakan')
    m4 = one_meld(g4)
    check('AB4 加杠把前置碰**升级**为 4 张（不是 3+4=7 张两组）',
          m4 is not None and len(m4.get('tiles', [])) == 4
          and m4.get('type') == 'kan',
          mdesc(g4))
    check('AB4 known_used[3筒]=4',
          g4._get_known_used_counter('east').get(mk('pin', 3), 0) == 4,
          f"{g4._get_known_used_counter('east').get(mk('pin', 3), 0)}")

    # ================= AB5 加杠没有前置碰（暗刻加杠）⇒ 必须补记 =============
    g5 = make_light_gui()
    wfeed(g5, 'ActionAnGangAddGang', msg_angang_addgang(1, 2, '9s'),
          label='kakan without pon')
    m5 = one_meld(g5)
    check('AB5 找不到前置碰时**补记** 4 张（旧代码静默吞掉）',
          m5 is not None and len(m5.get('tiles', [])) == 4,
          mdesc(g5))
    check('AB5 补记时有可见日志（不再是静默路径）',
          any('补记' in l for l in g5.logs),
          f'{[l for l in g5.logs if "杠" in l][:2]}')

    # ================= AB6 加杠不能把"吃"误升级成"杠" =================
    g6 = make_light_gui()
    wfeed(g6, 'ActionChiPengGang', msg_chi_peng_gang(1, 0,
                                                     ['3m', '4m', '5m'],
                                                     [3, 1, 1]),
          label='other chi')
    wfeed(g6, 'ActionAnGangAddGang', msg_angang_addgang(1, 2, '3m'),
          label='kakan 3m vs chi')
    om6 = omelds(g6)
    m6 = om6[0][1] if len(om6) == 1 else []
    check('AB6 首张同牌的**吃**不被加杠误升级（顺子保持 3 张）',
          len(m6) == 2
          and m6[0].get('type') == 'chi' and len(m6[0]['tiles']) == 3
          and m6[1].get('type') == 'kan' and len(m6[1]['tiles']) == 4,
          mdesc(g6))

    # ================= AB7 危险度：杠过的牌 = 绝对安全 =================
    g7 = make_light_gui()
    wfeed(g7, 'ActionAnGangAddGang', msg_angang_addgang(1, 3, '5s'),
          label='other ankan 5s')
    om7 = omelds(g7)
    pos7 = om7[0][0] if om7 else 'north'
    prof7 = g7._read_opponent_profile(pos7)
    kc7 = g7._build_known_counter()
    check('AB7 对手杠过的牌 ⇒ 对他是绝对安全（危险度 0）',
          g7._danger_against(mk('sou', 5), prof7, kc7) == 0,
          f"{g7._danger_against(mk('sou', 5), prof7, kc7)}")
    d4 = g7._danger_against(mk('sou', 4), prof7, kc7)
    check('AB7 相邻牌因"5条 4 张全见"降级（壁生效，低于默认 9）',
          d4 < 9, f'{d4}')

    # ================= AB8 "3 张已见"：数牌 ≠ 安全，字牌 = 安全 =============
    g8 = make_light_gui()
    # 3 张 5条 由**别人**（西家/北家）打出 —— 不含被评估的南家
    g8.public_discards['west'] = [mk('sou', 5), mk('sou', 5)]
    g8.public_discards['north'] = [mk('sou', 5)]
    d_num = g8._evaluate_tile_danger_by_opponent(mk('sou', 5))['south']
    check('AB8 数牌 3 张已见 ≠ 绝对安全（顺子听仍可能荣和最后 1 张）',
          d_num > 0, f'危险度={d_num}（旧实现恒为 0）')
    g8b = make_light_gui()
    g8b.public_discards['west'] = [mk('honor', 5), mk('honor', 5)]
    g8b.public_discards['north'] = [mk('honor', 5)]
    d_honor = g8b._evaluate_tile_danger_by_opponent(mk('honor', 5))['south']
    check('AB8 字牌 3 张已见 = 绝对安全（只有单骑/双碰，必须持有该牌）',
          d_honor == 0, f'危险度={d_honor}')

    # ================= AB9 源码级 =================
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           'majsoul_interceptor.py'), encoding='utf-8') as f:
        isrc = f.read()
    check('AB9 主程序按 2=加杠 / 3=暗杠 分流',
          'is_kakan = (gang_kind == 2)' in src)
    check('AB9 主程序加杠找不到前置碰时补记（不静默吞掉）',
          '按明杠补记 4 张' in src)
    check('AB9 主程序 meld 分支以 wire 的 type 判大明杠',
          '_kind == 2 or len(meld_tiles) >= 4' in src)
    check('AB9 抓包层同步修正（2=加杠 kakan）',
          'if gang_kind == 2:                      # 加杠 kakan' in isrc)
    check('AB9 抓包层把大明杠补足为公开的 4 张',
          'meld_type == 2 and len(tiles) == 3' in isrc)
    check('AB9 seen>=3 按花色分流（字牌安全 / 数牌降级不归零）',
          "if tile.suit == 'honor':" in src
          and 'base -= 5.0           # 数牌：只可能被顺子听荣和' in src)


def group_ac_chiitoi_direction():
    """七对子方向显式判定（2026-10-16 第十六轮）

    用户问："这个算法对什么时候做 7 对子之类有没有判断的"。
    旧实现只在 pairs>=4 时打一行「💡 七对子潜力：已有N个对子」——
    既不进做牌方向路线行，也不提七对子特有的风险。

    新口径（三层，且只在门清时给 —— 七对子是门清专役）：
      · 4 对  ⇒ 💡 潜力提示（二向听）
      · 5 对  ⇒ 🏆 七对子路线（一向听）**进做牌方向**
      · 6 对+ ⇒ 🏆 + ⚠️ 听牌型易被对家碰/吃破坏、且不能副露
    另外「🎯 策略」行也挂上「七对子路线(N对)」，并保证小浮窗压缩后仍可见。
    """
    print('\n[组 AC] 七对子方向显式判定 + 听牌型风险提示')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    MahjongTile = mod.MahjongTile

    class _Var:
        def __init__(self, v='东'):
            self.v = v
        def get(self):
            return self.v
        def set(self, v):
            self.v = v

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '东'
        def get_my_position(self):
            return 'east'
        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    def mk(s, v):
        return MahjongTile(s, v)

    def lite(hand, melds=None):
        x = GUI.__new__(GUI)
        x.turn_manager = _TM()
        x.majsoul_game_state = MajsoulGameStateExtractor()
        x.player_hands = {'east': list(hand), 'south': [], 'west': [], 'north': []}
        x.player_melds = {'east': list(melds or []), 'south': [], 'west': [], 'north': []}
        x.round_wind_var = _Var('东')
        x.player_wind_var = _Var('东')
        x.is_sanma = False
        x.player_count = 4
        return x

    h4 = [mk('man', 1), mk('man', 1), mk('man', 2), mk('man', 2),
          mk('man', 3), mk('man', 3), mk('man', 4), mk('man', 4),
          mk('man', 5), mk('man', 6), mk('man', 7), mk('man', 8), mk('man', 9)]
    h5 = [mk('pin', 1), mk('pin', 1), mk('pin', 2), mk('pin', 2),
          mk('pin', 3), mk('pin', 3), mk('pin', 4), mk('pin', 4),
          mk('pin', 5), mk('pin', 5), mk('pin', 6), mk('pin', 7), mk('pin', 8)]
    h6 = [mk('sou', 1), mk('sou', 1), mk('sou', 2), mk('sou', 2),
          mk('sou', 3), mk('sou', 3), mk('sou', 4), mk('sou', 4),
          mk('sou', 5), mk('sou', 5), mk('sou', 6), mk('sou', 6), mk('sou', 7)]

    # ---- AC1 4 对：潜力提示 ----
    a4 = '\n'.join(lite(h4)._analyze_yaku_potential(h4))
    check('AC1 4 对 ⇒ 七对子潜力（二向听）',
          '七对子' in a4 and '二向听' in a4, a4.replace('\n', ' | '))

    # ---- AC2 5 对：进做牌方向 ----
    a5 = '\n'.join(lite(h5)._analyze_yaku_potential(h5))
    check('AC2 5 对 ⇒ 「七对子路线」（一向听）', '七对子路线' in a5 and '一向听' in a5,
          a5.replace('\n', ' | '))
    check('AC2 5 对 ⇒ 说明是门清专役', '门清' in a5)

    # ---- AC3 6 对：听牌型 + 风险 ⚠️ ----
    a6 = '\n'.join(lite(h6)._analyze_yaku_potential(h6))
    check('AC3 6 对 ⇒ 「七对子路线」', '七对子路线' in a6)
    check('AC3 6 对 ⇒ ⚠️ 听牌型易被破坏提示',
          '⚠️' in a6 and '破坏' in a6, a6.replace('\n', ' | '))
    check('AC3 6 对 ⇒ 提示不能副露', '不能副露' in a6)

    # ---- AC4 副露后不给（门清专役）----
    a5o = '\n'.join(lite(h5, melds=[{'tiles': [mk('honor', 5)] * 3, 'type': 'pon',
                                     'is_ankan': False}])._analyze_yaku_potential(h5))
    check('AC4 已副露（碰）⇒ 不给七对子路线', '七对子' not in a5o,
          a5o.replace('\n', ' | '))

    # ---- AC5 暗杠不算副露（仍给路线）----
    a5k = '\n'.join(lite(h5, melds=[{'tiles': [mk('honor', 5)] * 4, 'type': 'kan',
                                     'is_ankan': True}])._analyze_yaku_potential(h5))
    check('AC5 暗杠不算门清丧失 ⇒ 七对子路线仍在', '七对子路线' in a5k,
          a5k.replace('\n', ' | '))

    # ---- AC6 策略行 + 小浮窗压缩 ----
    s = "🎯 策略: 平衡档 —— 大番潜力5.2（混一色/七对子）｜七对子路线(5对)"
    out = mod.MajsoulMiniOverlay._shorten_strategy(s)
    check('AC6 小浮窗压缩后仍能看到「七对子」', '七对子' in out, out)
    check('AC6 压缩结果长度 ≤ 40', len(out) <= 40, str(len(out)))

    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('AC7 策略行注入了「七对子路线」',
          '_strategy_line += f"｜七对子路线({_ct_pairs_s}对)"' in src)
    check('AC7 路线行判定用 is_ankan 排除副露',
          "any(not m.get('is_ankan', False) for m in _my_pm)" in src)


def group_ad_wire_intel():
    """对局中"能抓到但以前丢掉"的信息全部喂给算法（2026-10-16 第十六轮）

    用户原话："直接把在对局中能抓到的东西直接都让算法知道"。

    抓包层此前**整批丢弃**这些线上每条动作消息都带着的字段（诊断：
    .workbuddy/tmp/diag_wire_extra_fields.py / diag_state_extras.py /
    diag_main_intel.py）。本轮全部接通：

      抓包层（majsoul_interceptor.extract_game_data）
        · zhenting  振听（影响"能不能荣和"）
        · tingpais  听牌信息（tile/count/fu）—— 服务器算好的听牌
        · operation OptionalOperationList —— 服务器说"你此刻能做什么"
          （type: 1打牌 2吃 3碰 4暗杠 5大明杠 6加杠 7立直 8自摸 9荣和
                 10九种九牌 11拔北；打牌的 combination = 禁打的振听牌）
        · scores/liqibang 实时点数
      状态机（MajsoulGameStateExtractor）→ zhenting_by_seat / my_operations /
        my_tingpais / server_scores，并由 _get_state_summary 透出
      主程序 → 落账、报告「服务器情报」段、与服务器权威可行动作对账
    """
    print('\n[组 AD] 对局内可抓字段全部喂给算法（振听/可行动作/服务器听牌/实时点数）')

    import majsoul_interceptor as _mi
    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    def s(f, t):
        return _mi._pb_bytes_field(f, t.encode('utf-8'))

    def u(f, v):
        return _mi._pb_uint_field(f, v)

    def msg(f, p):
        return _mi._pb_bytes_field(f, p)

    def wrap(name, payload):
        return u(1, 1) + s(2, name) + msg(3, payload)

    def ext(name, payload):
        return extract_game_data({'method': 'lq.ActionPrototype',
                                  'data': wrap(name, payload),
                                  'msg_type': MSG_NOTICE},
                                 action_data_obfuscated=False)

    def op(op_type, combos=None):
        out = u(1, op_type)
        for c in (combos or []):
            out += s(2, c)
        return out

    def op_list(seat, ops, time_fixed=5000):
        out = u(1, seat)
        for o in ops:
            out += msg(2, o)
        return out + u(5, time_fixed)

    def tingpai(tile, count, fu):
        return s(1, tile) + u(2, 1) + u(4, count) + u(5, fu)

    def packed(vals):
        out = b''
        for v in vals:
            x = v & 0xFFFFFFFF if v < 0 else v
            while True:
                b = x & 0x7F
                x >>= 7
                if x:
                    out += bytes([b | 0x80])
                else:
                    out += bytes([b])
                    break
        return out

    # ---- AD1 抓包层：discard 里的振听/听牌/可行动作/实时点数 ----
    gd = ext('ActionDiscardTile',
             u(1, 2) + s(2, '5p') + u(3, 0)
             + msg(4, op_list(2, [op(1, ['3m', '7s'])]))
             + u(5, 1) + u(6, 1)
             + msg(7, tingpai('3m', 2, 40))
             + msg(13, packed([-1000, 26000, 25000, 25000])) + u(14, 2))
    check('AD1 旧字段不回归（seat/tile/moqie）',
          gd.get('seat') == 2 and gd.get('tile') == '5p' and gd.get('moqie') is True)
    check('AD1 zhenting 被解出', gd.get('zhenting') is True)
    check('AD1 tingpais 被解出（tile/count/fu）',
          (gd.get('tingpais') or [{}])[0].get('count') == 2
          and (gd.get('tingpais') or [{}])[0].get('fu') == 40, str(gd.get('tingpais')))
    check('AD1 scores 打包 int32（含负数）解出',
          gd.get('scores') == [-1000, 26000, 25000, 25000], str(gd.get('scores')))
    check('AD1 liqibang 解出', gd.get('liqibang') == 2)
    check('AD1 打牌的 combination = 禁打牌（每张一条）',
          gd['operation']['operations'][0]['combination'] == [['3m'], ['7s']],
          str(gd['operation']['operations'][0]['combination']))

    # ---- AD2 操作类型语义（权威：majsoulrpa）----
    expect = {1: 'discard', 2: 'chi', 3: 'pon', 4: 'ankan', 5: 'daiminkan',
              6: 'kakan', 7: 'riichi', 8: 'tsumo', 9: 'ron', 10: 'kyuushu',
              11: 'babei'}
    check('AD2 OptionalOperation 1..11 语义正确',
          all(_mi.OPERATION_TYPE_NAMES.get(k) == v for k, v in expect.items()),
          str(_mi.OPERATION_TYPE_NAMES))
    gd2 = ext('ActionDealTile',
              u(1, 0) + s(2, '1m') + u(3, 1)
              + msg(4, op_list(0, [op(t) for t in range(1, 12)])))
    check('AD2 11 种操作同时解出且顺序正确',
          gd2['operation']['types'] == list(range(1, 12)),
          str(gd2['operation']['types']))
    gd3 = ext('ActionChiPengGang',
              u(1, 0) + u(2, 0) + s(3, '3m') + s(3, '4m') + s(3, '5m')
              + u(4, 0) + u(4, 0)
              + msg(6, op_list(0, [op(2, ['3m|4m', '4m|5m'])])))
    check('AD2 吃组合 "3m|4m" 拆成两张',
          gd3['operation']['operations'][0]['combination'] == [['3m', '4m'], ['4m', '5m']],
          str(gd3['operation']['operations'][0]['combination']))
    gd4 = ext('ActionHule',
              msg(1, u(4, 1) + s(3, '5m') + u(5, 1) + u(19, 8000))
              + msg(3, packed([-8000, 0, 0, 8000])))
    check('AD2 ActionHule：和牌张/自摸/delta 解出',
          gd4['hules'][0]['hu_tile'] == '5m' and gd4['hules'][0]['zimo'] is True
          and gd4.get('delta_scores') == [-8000, 0, 0, 8000], str(gd4.get('hules')))
    gd5 = ext('ActionLiuJu', u(1, 1) + u(3, 2) + s(6, '1m') + s(6, '2m'))
    check('AD2 ActionLiuJu：allplayertiles 解出',
          gd5.get('allplayertiles') == ['1m', '2m'], str(gd5.get('allplayertiles')))

    # ---- AD3 状态机透传 ----
    ex = MajsoulGameStateExtractor()
    ex.my_seat, ex.my_seat_confirmed = 1, True
    ex.process_message({'type': 'discard', 'seat': 1, 'tile': '5p', 'zhenting': True,
                        'operation': {'seat': 1, 'types': [1], 'names': ['discard'],
                                      'operations': []},
                        'tingpais': [{'tile': '3m', 'count': 2, 'fu': 40}],
                        'scores': [25000, 24000, 26000, 25000]})
    ex.process_message({'type': 'discard', 'seat': 3, 'tile': '1m', 'zhenting': False})
    check('AD3 zhenting_by_seat 按座位记录', ex.zhenting_by_seat == {1: True, 3: False},
          str(ex.zhenting_by_seat))
    check('AD3 is_my_zhenting() 正确', ex.is_my_zhenting() is True)
    check('AD3 my_operations / my_tingpais / server_scores 均已存',
          ex.my_operations is not None and len(ex.my_tingpais) == 1
          and ex.server_scores == [25000, 24000, 26000, 25000])
    summ = ex._get_state_summary()
    for k in ('zhenting_by_seat', 'my_zhenting', 'my_operations',
              'my_tingpais', 'server_scores'):
        check(f'AD3 _get_state_summary 透出 {k}', k in summ)
    check('AD3 旧键仍在（hand / riichi_declared）',
          'hand' in summ and 'riichi_declared' in summ)
    ex2 = MajsoulGameStateExtractor()
    ex2.process_message({'type': 'new_round', 'chang': 0, 'ju': 0,
                         'tiles': ['1m'] * 13, 'scores': [25000] * 4,
                         'player_count': 4, 'zhenting': True})
    check('AD3 new_round 重置 zhenting/tingpais',
          ex2.zhenting_by_seat == {} and ex2.my_tingpais == [])

    # ---- AD4 主程序消费 ----
    class _Var2:
        def __init__(self, v='东'):
            self.v = v
        def get(self):
            return self.v
        def set(self, v):
            self.v = v

    class _TM2:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '东'
        def get_my_position(self):
            return 'east'
        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    def glite(seat=1):
        x = GUI.__new__(GUI)
        x.turn_manager = _TM2()
        x.majsoul_game_state = MajsoulGameStateExtractor()
        x.majsoul_game_state.my_seat = seat
        x.majsoul_game_state.my_seat_confirmed = True
        x.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        x.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        x.round_wind_var = _Var2('东')
        x.player_wind_var = _Var2('东')
        x.is_sanma = False
        x.player_count = 4
        x.game_scores = []
        x._my_zhenting = False
        x._zhenting_forbidden = []
        x._server_operations = None
        x._server_tingpais = []
        x._last_op_names = None
        x.logs = []
        x._update_work_log = lambda m: x.logs.append(str(m))
        return x

    op_discard = {'seat': 1, 'types': [1], 'names': ['discard'],
                  'operations': [{'type': 1, 'name': 'discard',
                                  'combination': [['3m'], ['7s']],
                                  'raw_combination': ['3m', '7s']}],
                  'time_add': 0, 'time_fixed': 5000}
    op_call = {'seat': 1, 'types': [2, 3], 'names': ['chi', 'pon'],
               'operations': [], 'time_add': 0, 'time_fixed': 5000}

    gx = glite(1)
    gx._absorb_wire_intel({'type': 'discard', 'seat': 1, 'tile': '5p',
                           'zhenting': True, 'operation': op_discard,
                           'tingpais': [{'tile': '3m', 'count': 2, 'fu': 40}],
                           'scores': [25000, 24000, 26000, 25000]})
    check('AD4 主程序落账：振听/可行动作/听牌/实时点数',
          gx._my_zhenting is True
          and gx._server_operations.get('types') == [1]
          and gx._zhenting_forbidden == ['3m', '7s']
          and len(gx._server_tingpais) == 1
          and gx.game_scores == [25000, 24000, 26000, 25000])
    check('AD4 振听有可见日志', any('振听' in m for m in gx.logs))
    check('AD4 牌编码→中文（1m→1万 / 5z→白）',
          gx._tile_cn('1m') == '1万' and gx._tile_cn('5z') == '白')
    intel = gx._build_server_intel_lines()
    check('AD4 服务器情报段含 振听/禁打牌/允许/听牌',
          '服务器情报' in intel and '振听' in intel and '禁打牌' in intel
          and '服务器允许' in intel and '服务器听牌' in intel
          and '2枚/40符' in intel, repr(intel))
    check('AD4 什么都没抓到 ⇒ 情报段为空（不占位）',
          glite(1)._build_server_intel_lines() == '')

    # 与服务器权威判定对账
    gc = glite(1)
    gc._absorb_wire_intel({'type': 'discard', 'seat': 0, 'operation': op_call})
    gc.logs = []
    gc._cross_check_meld_with_server(None)
    check('AD4 服务器可鸣但我们没提示 ⇒ 写日志',
          any('服务器判定本张可' in m for m in gc.logs), str(gc.logs))
    gc2 = glite(1)
    gc2._absorb_wire_intel({'type': 'discard', 'seat': 0, 'operation': op_discard})
    gc2.logs = []
    gc2._cross_check_meld_with_server(['🔔 ✅推荐 可碰: 5筒'])
    check('AD4 我们有提示但服务器无操作 ⇒ 写日志',
          any('服务器未给对应操作' in m for m in gc2.logs), str(gc2.logs))
    gc3 = glite(1)
    gc3._absorb_wire_intel({'type': 'discard', 'seat': 0, 'operation': op_call})
    gc3.logs = []
    gc3._cross_check_meld_with_server(['🔔 ✅推荐 可碰: 5筒'])
    check('AD4 两边一致 ⇒ 不写日志', gc3.logs == [], str(gc3.logs))

    # ---- AD5 源码级接线 ----
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           'majsoul_interceptor.py'), encoding='utf-8') as f:
        isrc = f.read()
    check('AD5 _process_majsoul_data 调用了 _absorb_wire_intel',
          'self._absorb_wire_intel(game_data, state_update)' in src)
    check('AD5 报告插入「服务器情报」段',
          'analysis_text += self._build_server_intel_lines()' in src)
    check('AD5 出牌分支有与服务器对账（≥2 处）',
          src.count('self._cross_check_meld_with_server(') >= 2)
    check('AD5 抓包层解码 zhenting/operation/tingpais',
          "result['zhenting'] = bool(_decode_uint32" in isrc
          and '_parse_optional_operation_list' in isrc
          and '_parse_tingpai_list' in isrc)
    check('AD5 抓包层把新字段并进状态（统一入口）',
          'def _absorb_wire_extras' in isrc
          and 'self.zhenting_by_seat' in isrc
          and 'self.my_operations' in isrc)
    check('AD5 状态摘要透出新键',
          "'my_zhenting': self.is_my_zhenting()" in isrc
          and "'my_operations': self.my_operations" in isrc)


def group_ae_riichi():
    """立直判断 + 已立直显示 + 三麻/四麻分流（2026-10-16 第十七轮）

    用户原话："三人麻将和四人的没有共用一种逻辑吧，四人里是有2-8万的，
    还有对立直的判断，就是要显示推不推荐立直，因为有些役是要求立直的，
    这个要判断好，然后立直要显示已立直"

    本组覆盖三件事：
      AE1 三麻/四麻进张分流：三麻把 2万~8万 记为已消耗 ⇒ 进张自动排除
      AE2~AE4 立直判断（✅推荐 / ⚠️谨慎 / ❌不推荐 / 📌状态）
      AE5~AE8 "已立直"显示（自己/别家分开写、报告段、小浮窗、抓包日志）
    """
    print('\n[组 AE] 立直判断（推不推荐）+ 已立直显示 + 三麻/四麻分流')

    mod = _load_gui_module()
    GUI = mod.CompleteMahjongRecordEnhancedGUI
    Overlay = mod.MajsoulMiniOverlay
    MahjongTile = mod.MahjongTile

    class _Var:
        def __init__(self, v='东'):
            self.v = v
        def get(self):
            return self.v
        def set(self, v):
            self.v = v

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '东'
        def get_my_position(self):
            return 'east'
        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south',
                    'opposite': 'west', 'prev': 'north'}

    class _Root:
        def after(self, *a, **k):
            return 0
        def after_cancel(self, *a, **k):
            pass

    def mk(s, v):
        return MahjongTile(s, v)

    def lite(hand, melds=None, is_sanma=False, seat=0):
        x = GUI.__new__(GUI)
        x.turn_manager = _TM()
        x.root = _Root()
        x.majsoul_game_state = MajsoulGameStateExtractor()
        x.majsoul_game_state.my_seat = seat
        n = 3 if is_sanma else 4
        names = ['east', 'south', 'west', 'north'][:n]
        x.player_hands = {p: [] for p in names}
        x.player_melds = {p: [] for p in names}
        x.public_discards = {p: [] for p in names}
        x.player_hands['east'] = list(hand or [])
        x.player_melds['east'] = list(melds or [])
        x.round_wind_var = _Var('东')
        x.player_wind_var = _Var('东')
        x.is_dealer_var = _Var(True)
        x.current_dora_indicators = []
        x.is_sanma = is_sanma
        x.player_count = n
        x.riichi_players = set()
        x._riichi_turn = {}
        x._my_zhenting = False
        x._server_tingpais = []
        x._server_operations = None
        x.game_scores = []
        x.game_chang = 0
        x.game_ju = 0
        x.tiles_left = 0
        x.mini_overlay = None
        x.logs = []
        x._update_work_log = lambda m: x.logs.append(str(m))
        return x

    def ev(x, hand, melds=None):
        """跑 _evaluate_riichi（自动算 base_shanten / is_open_hand）"""
        melds = melds if melds is not None else x.player_melds['east']
        is_open = any(not m.get('is_ankan', False) for m in melds)
        exp = []
        for m in melds:
            mt = m.get('tiles', [])
            exp.extend(mt[:3] if len(mt) >= 4 else mt)
        base = x._calculate_shanten_exact(list(hand) + exp)
        known = x._get_known_used_counter('east')
        return x._evaluate_riichi(hand, exp, is_open, base, known)

    # ---- 牌型 ----
    def h_noyaku():
        """1m1m1m 4m5m6m 2p3p4p 5p6p 西西 + 9s ⇒ 打 9s 听 4p/7p，和了无役"""
        return [mk('man', 1), mk('man', 1), mk('man', 1),
                mk('man', 4), mk('man', 5), mk('man', 6),
                mk('pin', 2), mk('pin', 3), mk('pin', 4),
                mk('pin', 5), mk('pin', 6),
                mk('honor', 3), mk('honor', 3),
                mk('sou', 9)]

    def h_ok():
        """2m3m4m 5m6m7m 2p3p4p 5p6p 2s2s + 9s ⇒ 打 9s 听 4p/7p，和了平和+断幺"""
        return [mk('man', 2), mk('man', 3), mk('man', 4),
                mk('man', 5), mk('man', 6), mk('man', 7),
                mk('pin', 2), mk('pin', 3), mk('pin', 4),
                mk('pin', 5), mk('pin', 6),
                mk('sou', 2), mk('sou', 2),
                mk('sou', 9)]

    def h_single():
        """2m3m4m 5m6m7m 2p3p4p 5p6p7p 5s + 9m ⇒ 打 9m 单骑听 5s（愚形）"""
        return [mk('man', 2), mk('man', 3), mk('man', 4),
                mk('man', 5), mk('man', 6), mk('man', 7),
                mk('pin', 2), mk('pin', 3), mk('pin', 4),
                mk('pin', 5), mk('pin', 6), mk('pin', 7),
                mk('sou', 5),
                mk('man', 9)]

    def h_mix():
        """孤张 1m + 3 面子 + 雀头 + 孤张 5p（测 1m↔2m/3m 搭子）"""
        return [mk('man', 1),
                mk('man', 4), mk('man', 5), mk('man', 6),
                mk('pin', 2), mk('pin', 3), mk('pin', 4),
                mk('sou', 7), mk('sou', 8), mk('sou', 9),
                mk('honor', 2), mk('honor', 2),
                mk('pin', 5)]

    def h_far():
        """两向听以上：全是散搭"""
        return [mk('man', 2), mk('man', 3), mk('man', 5), mk('man', 6),
                mk('pin', 2), mk('pin', 3), mk('pin', 5), mk('pin', 6),
                mk('sou', 2), mk('sou', 3), mk('honor', 1),
                mk('pin', 9), mk('sou', 8)]

    # ================= AE1 三麻 / 四麻 进张分流 =================
    g4 = lite(h_mix(), is_sanma=False)
    k4 = g4._get_known_used_counter('east')
    u4 = g4._count_ukeire(g4.player_hands['east'], k4)
    g3 = lite(h_mix(), is_sanma=True)
    k3 = g3._get_known_used_counter('east')
    u3 = g3._count_ukeire(g3.player_hands['east'], k3)
    check('AE1 三麻把 2万~8万 记为已消耗（全 4 张）',
          all(k3.get(mk('man', v), 0) == 4 for v in range(2, 9)))
    check('AE1 四麻 2万/3万 能进张，三麻不能',
          u3 < u4, f'三麻{u3}枚 vs 四麻{u4}枚')
    check('AE1 三麻有效牌种 = 27（34 - 7 张中张万子）',
          sum(1 for t in g3._all_tile_kinds() if k3.get(t, 0) < 4) == 27)

    # ================= AE2 立直判断：核心四态 =================
    r = ev(lite(h_noyaku()), h_noyaku())
    check('AE2 门清听牌无役 ⇒ ✅推荐立直（唯一活路）',
          r['state'] == 'noyaku' and r['verdict'] == '✅推荐立直'
          and r['need_riichi'] is True, f"{r['state']}/{r['verdict']}")
    check('AE2 无役时明说"不立直荣和不成立"+自摸保底【r56.63】',
          any(('无役' in x and '荣和不成立' in x and '自摸' in x)
              for x in r['reasons']),
          ' | '.join(r['reasons'])[:90])
    check('AE2 无役时给出"先打哪张再立直"', r['best_discard'] is not None,
          str(r['best_discard']))

    r = ev(lite(h_ok()), h_ok())
    check('AE2 有役好形 ⇒ ✅推荐立直',
          r['state'] == 'ok' and '✅' in r['verdict'], f"{r['state']}/{r['verdict']}")
    check('AE2 有役时 need_riichi=False（立直只是加番）',
          r['need_riichi'] is False and len(r['yaku_now']) > 0, str(r['yaku_now']))

    mel = [{'tiles': [mk('honor', 1)] * 3, 'type': 'pon', 'is_ankan': False}]
    h11 = [mk('man', 1)] * 3 + [mk('pin', 2), mk('pin', 3), mk('pin', 4),
                                mk('sou', 5), mk('sou', 6), mk('sou', 7),
                                mk('pin', 9), mk('pin', 9)]
    r = ev(lite(h11, mel), h11, mel)
    check('AE2 已副露 ⇒ ❌不可立直（须门清）',
          r['state'] == 'open_hand' and '❌' in r['verdict'], r['verdict'])

    r = ev(lite(h_far()), h_far())
    check('AE2 未听牌 ⇒ 📌未听牌（中性状态，不进 ✅/⚠️）',
          r['state'] == 'not_tenpai' and '📌' in r['verdict'], r['verdict'])

    # ================= AE3 ⚠️谨慎 的三种情形 =================
    x = lite(h_ok())
    x._my_zhenting = True
    r = ev(x, h_ok())
    check('AE3 振听 ⇒ ⚠️谨慎立直',
          r['state'] == 'zhenting' and '⚠️' in r['verdict'], r['verdict'])

    x = lite(h_ok())
    x.tiles_left = 10
    r = ev(x, h_ok())
    check('AE3 终盘（牌山剩 10）⇒ ⚠️谨慎立直',
          r['state'] == 'endgame' and '⚠️' in r['verdict'], r['verdict'])

    r = ev(lite(h_single()), h_single())
    check('AE3 愚形单骑 ⇒ ⚠️谨慎立直',
          r['state'] == 'bad_shape' and '⚠️' in r['verdict'],
          f"{r['state']}/{r['verdict']} wait={r['wait_count']}")

    # ================= AE4 ❌不推荐 =================
    x = lite(h_ok())
    x.game_scores = [500, 30000, 30000, 25000]
    r = ev(x, h_ok())
    check('AE4 点数不足 1000 ⇒ ❌不可立直',
          r['state'] == 'no_points' and '❌' in r['verdict'], r['verdict'])

    # ================= AE5 已立直 =================
    x = lite(h_ok(), seat=0)
    x.riichi_players = {0}
    r = ev(x, h_ok())
    check('AE5 我已在立直集合里 ⇒ 📌已立直',
          r['state'] == 'already' and '📌已立直' in r['verdict'], r['verdict'])
    check('AE5 已立直时不再给 ✅/⚠️ 裁决',
          '✅' not in r['verdict'] and '⚠️' not in r['verdict'])

    # ================= AE6 报告段 + 小浮窗压缩 =================
    x = lite(h_noyaku())
    txt = x._build_riichi_lines(h_noyaku(), [], False, 0,
                                x._get_known_used_counter('east'))
    check('AE6 报告含「立直判断」段 + 🎲 行',
          '── 立直判断 ──' in txt and '🎲' in txt, repr(txt[:80]))
    check('AE6 报告给出"先打哪张再宣告立直"', '先打' in txt)

    report = ("🎯 策略: 平衡档\n"
              "── 立直判断 ──\n"
              "  🎲 ✅推荐立直（无役，立直是唯一活路）\n"
              "     门清听牌【无役】：不立直的话荣和不成立\n"
              "👉 推荐出牌\n🥇 打 9条\n")
    ov = Overlay.__new__(Overlay)
    simp = Overlay._simplify(ov, report)
    check('AE6 小浮窗精简后仍保留「🎲 立直」行',
          '🎲 立直: ✅推荐立直' in simp, repr(simp[:140]))
    check('AE6 压缩后每行 ≤40 字符',
          all(len(l) <= 40 for l in simp.split('\n') if l.startswith('🎲')),
          str([l for l in simp.split('\n') if l.startswith('🎲')]))

    # ================= AE7 场况行区分"我 / 别家" =================
    x = lite(h_ok(), seat=0)
    x.riichi_players = {0, 2}
    rp = x._riichi_pos_set()
    check('AE7 我(east) + 别家(west) 的立直方位都能解析',
          'east' in rp and 'west' in rp, str(rp))
    check('AE7 源码级：场况行分开写"我已立直 / X家已立直"',
          '我已立直' in open(os.path.join(
              os.path.dirname(os.path.abspath(__file__)),
              '日麻记牌器增强版.py'), encoding='utf-8').read())

    # ================= AE8 抓包：自己立直要显式喊出来 =================
    def _lite_msg(seat):
        """给 liqi_success 用的轻量替身（打桩掉手牌 UI 刷新）"""
        x = lite(h_ok(), seat=seat)
        x._apply_majsoul_hand_to_ui = lambda *a, **k: None
        return x

    x = _lite_msg(seat=0)
    x._process_majsoul_data({'type': 'liqi_success', 'seat': 0})
    joined = '\n'.join(x.logs)
    check('AE8 自己立直 ⇒ 日志出现「我已立直」', '我已立直' in joined, joined[:130])
    check('AE8 自己立直不再写成"N家宣告立直"',
          '家宣告立直' not in joined, joined[:130])
    check('AE8 自己立直会进 riichi_players',
          0 in getattr(x, 'riichi_players', set()))

    x2 = _lite_msg(seat=0)
    x2._process_majsoul_data({'type': 'liqi_success', 'seat': 2})
    j2 = '\n'.join(x2.logs)
    check('AE8 别家立直 ⇒ 仍是"X家宣告立直"',
          '宣告立直' in j2 and '我已立直' not in j2, j2[:130])

    # ============ AE9 无役显示 + 算法感知（2026-10-16 第十八轮） ============
    # 用户原话："无役也要有显示，也要让算法知道"
    _SRC = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             '日麻记牌器增强版.py'), encoding='utf-8').read()
    check('AE9 源码级：_listen_no_yaku/_assess_no_yaku/noyaku_guard 在位',
          all(k in _SRC for k in ('def _listen_no_yaku', 'def _assess_no_yaku',
                                  'noyaku_guard')))
    x = lite(h_noyaku())
    h13 = [t for t in h_noyaku()]
    h13.remove(mk('sou', 9))
    _wts, _hy = x._listen_no_yaku(h13)
    check('AE9 无役听牌形判为无役（1m刻+客风西雀头）',
          bool(_wts) and not _hy, f"win={[str(t) for t in _wts]}")
    check('AE9 无役手 ⇒ 🚨 警告（给出立直/役牌/断幺九救济）',
          x._assess_no_yaku(h_noyaku(), [], []).startswith('🚨'),
          x._assess_no_yaku(h_noyaku(), [], [])[:60])
    x_ok = lite(h_ok())
    check('AE9 有役手（平和+断幺）⇒ 无警告',
          x_ok._assess_no_yaku(h_ok(), [], []) == '')
    _simp2 = Overlay._simplify(Overlay.__new__(Overlay),
                               "👉 推荐出牌\n🥇 打 9条\n🚨 无役警告：测试\n")
    check('AE9 小浮窗原样保留 🚨 行', '🚨 无役警告：测试' in _simp2)


def main():
    print('=' * 62)
    print('雀魂手牌同步回归测试（离线合成消息）')
    print('=' * 62)

    group_a_authgame()
    group_b_fallback()
    group_c_red_five()
    group_d_reconnect()
    group_e_lazy_start()
    group_f_restart()
    group_g_active_sync()
    group_h_refresh_layers()
    group_i_meld_alert()
    group_j_no_snapshot_restore()
    group_k_gang_handling()
    group_l_new_game_seat_lock()
    group_m_discard_reconcile_idempotent()
    group_n_meld_no_yaku()
    group_o_auto_analysis_entry()
    group_p_big_yaku_direction()
    group_q_full_chain()
    group_r_meld_verdict_precision()
    group_s_meld_rescue()
    group_t_defense_reading()
    group_v_field_status()
    group_w_strategy_tier()
    group_x_strategy_badge()
    group_y_babei_sanma()
    group_z_meld_real_chain()
    group_aa_overlay_attrs()
    group_ab_opponent_kan_and_wall()
    group_ac_chiitoi_direction()
    group_ad_wire_intel()
    group_ae_riichi()
    group_af_riichi_align()
    group_ag_wind_kan()

    # 【体检修复】汇总必须在 main() 里：原来这段长在最后一个组的尾部，
    # main() 本身没有 return ⇒ `sys.exit(0 if main() else 1)` 恒退出 1，
    # 全绿也当失败（任何按退出码判断的自动化都会被它骗）。
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    total = len(RESULTS)
    print('\n' + '=' * 62)
    print(f'结果: {passed}/{total} 通过')
    if passed != total:
        print('失败项：')
        for name, ok, detail in RESULTS:
            if not ok:
                print(f'  - {name}  ({detail})')
    print('=' * 62)
    return passed == total


def group_af_riichi_align():
    """组 AF：立直打法对齐（2026-10-16 第二十轮）

    用户原话："有时候会面临系统说可以立直，但是推荐是出其他牌，这种是有优化吗"。

    根因：立直判断的"先打哪张"（best_discard，按"有役 + 和牌枚数最多"选）与
    出牌推荐 Top1（按完整评分模型：进张/好形/安全…）是两套口径，✅推荐立直时
    两者可能指向不同的牌 —— 用户不知道该跟谁。

    修复：门清 14 张近听时先跑一次 _evaluate_riichi，✅推荐立直 ⇒ 给
    "切 best_discard"的候选 riichi_align=-6 加分（与 noyaku_guard 对称），
    Top1 与立直打法一致；⚠️/📌（振听/终盘/愚形/未听/已立直）不对齐。

    AF1~AF3 源码级钉死接线与条件；行为级验证在
    .workbuddy/tmp/diag_riichi_align.py（15/15，真 Tk 完整分析链路）。
    """
    print('\n[组 AF] 立直打法对齐（✅立直 ⇒ Top1 与"先打哪张"同牌）')
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('AF1 riichi_align 进 total_score（与 noyaku_guard 相邻）',
          'noyaku_guard +                  # 无役守门' in src
          and 'riichi_align +                  # 立直打法对齐' in src
          and 'riichi_align = -6.0' in src)
    check('AF2 触发条件在位（门清 + 等效14张 + 近听 + can_recommend；r56.8 暗杠手）',
          'not is_open_hand and base_shanten <= 1 and _eff_tiles == 14' in src
          and '_eff_tiles = len(hand) + len(meld_tiles_expanded)' in src
          and 'riichi_align_tile = None' in src)
    check('AF3 core 真实调用 _evaluate_riichi（接线在位，非打桩）',
          "_ri = self._evaluate_riichi(hand, meld_tiles_expanded," in src
          and "str(_ri.get('verdict', '')).startswith('✅')" in src
          and '_ri.get(\'best_discard\') is not None' in src)
    check('AF4 理由文案与 results 字段在位',
          '🎲 立直打法对齐' in src and "'riichi_align': riichi_align" in src)
    check('AF5 ⚠️/📌 不对齐（verdict 必须以 ✅ 开头才给 best_discard）',
          "startswith('✅')" in src.split('riichi_align_tile = None', 1)[1]
          .split('except Exception:', 1)[0])


def group_ag_wind_kan():
    """组 AG：三麻场风纠错 + 服务器权威杠提醒（2026-10-16 第二十一轮）

    用户原话："这个三日麻将明明是厂风东风自风东风，却显示厂风南风，能杠也没有提示"。

    根因（两个都是"依赖链"类）：
      ① 场风设置嵌在 `if state_update and state_update.get('my_wind'):` 里 ——
         state_update 缺席时场风停留在上一局残留值（上一局南场 ⇒ 显示南）；
      ② 暗杠/加杠是**自回合**操作，旧提醒链只在"别家出牌"时评估碰/杠 ——
         自回合能杠从来没有提示；响应窗口自家读牌漏判也没有兜底。

    修复：
      ① new_round 无条件按抓包 chang 设置场风 + 清残留服务器情报；
        每条 deal 用 _reconcile_round_wind() 对账自愈（chang 是权威）；
      ② _maybe_set_kan_alert()：服务器 operations（4=暗杠 5=大明杠 6=加杠）
        是权威 —— 自回合（deal 后）直接亮；响应窗口（discard 后）只补缺。
    行为级验证在 .workbuddy/tmp/diag_sanma_wind_kan.py（16/16）。
    """
    print('\n[组 AG] 三麻场风纠错 + 权威杠提醒')
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           '日麻记牌器增强版.py'), encoding='utf-8') as f:
        src = f.read()
    check('AG1 场风设置移出 state_update 依赖（new_round 无条件设置）',
          '场风设置**不再依赖 state_update**' in src
          and 'if hasattr(self, \'round_wind_var\'):\n                self.round_wind_var.set(round_wind)' in src)
    check('AG2 场风对账自愈挂在 deal（chang 权威）',
          'def _reconcile_round_wind(self):' in src
          and 'self._reconcile_round_wind()' in src
          and "_cn = {0: '东', 1: '南', 2: '西', 3: '北'}" in src)
    check('AG3 权威杠提醒在位（4=暗杠 5=大明杠 6=加杠）',
          'def _maybe_set_kan_alert(self, fallback_only=False):' in src
          and 'if t not in (4, 5, 6):' in src)
    check('AG4 两处触发（自回合直亮 + 响应窗口补缺）',
          'self._maybe_set_kan_alert()' in src
          and 'self._maybe_set_kan_alert(fallback_only=True)' in src)
    check('AG5 new_round 清残留服务器情报',
          'self._server_operations = None' in src
          and 'self._server_tingpais = []' in src
          and 'self._zhenting_forbidden = []' in src)
    # ---- AG6~AG8（第二十二轮）：暗杠/加杠走算法裁决 ----
    check('AG6 暗杠/加杠评估函数在位且被 _meld_yaku_tips 分发',
          'def _kan_self_yaku_tips(self, hand, melds, tile, action):' in src
          and "if action in ('ankan', 'kakan'):\n            return self._kan_self_yaku_tips(" in src)
    check('AG7 暗杠三档（向听退步 ⚠️ / 听牌 ⚠️ / 不退 ✅）',
          '暗杠后向听退步' in src and '已经听牌 —— 暗杠会重排听牌形' in src
          and '推荐暗杠：白拿 1 番宝牌' in src)
    check('AG8 加杠三档（拆搭子 ⚠️ / 抢杠 ⚠️ / 孤张 ✅）+ verdict 扩展',
          '与手里邻张组成搭子' in src and '抢杠风险' in src
          and "if action in ('babei', 'ankan', 'kakan'):" in src)


if __name__ == '__main__':
    sys.exit(0 if main() else 1)
