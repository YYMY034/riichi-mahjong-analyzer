# -*- coding: utf-8 -*-
"""雀魂人机/AI 对手审计模块（r68）

从 lq.FastTest.authGame 响应里按 liqi.proto 解码：
  ResAuthGame {
    players        = 2  (repeated PlayerGameView)   真人玩家
    seat_list      = 3  (repeated uint32, packed)   按座位顺序的 participant id（真人+机器人）
    is_game_start  = 4
    game_config    = 5  (GameConfig: category/mode/meta)
    ready_id_list  = 6  (repeated uint32, packed)   VS_AI 时 = 全部 CPU 座位 id
    robots         = 7  (repeated PlayerGameView)   机器人（nickname 恒为空）
  }

判定规则（与 majsoulrpa_ref/screens/match/_metadata.py 实测一致）：
  1. seat_list 里的 id 若在 robots 中 -> 显式机器人
  2. robots 为空且 players 只有 1 人（自己），且 seat_list - {自己} == set(ready_id_list)
     -> VS_AI 隐式机器人（服务器不填 robots，用 ready_id_list 标出 CPU 座位）
  3. 其余在 players 中的座位 -> 真人
  4. 其余无法归属的座位 -> unknown

本模块只依赖标准库；可在拦截器内 import，也可命令行独立解码 hex 帧做自检。
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

# ============================================================
# 极简 protobuf 解析（与 majsoul_interceptor 同规则）
# ============================================================


def _parse_varint(data: bytes, offset: int) -> Tuple[int, int]:
    result = 0
    shift = 0
    while offset < len(data):
        b = data[offset]
        offset += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
    return result, offset


def parse_fields(data: bytes) -> Dict[int, Any]:
    """解析 protobuf 字段 -> {field_no: value 或 list}。

    wire_type 0 -> int
    wire_type 2 -> bytes（字符串/子消息/packed repeated）
    同一字段号重复出现时收集为 list。
    """
    fields: Dict[int, Any] = {}
    offset = 0
    n = len(data)
    while offset < n:
        try:
            tag, offset = _parse_varint(data, offset)
        except Exception:
            break
        field_no = tag >> 3
        wire_type = tag & 0x07
        try:
            if wire_type == 0:
                value, offset = _parse_varint(data, offset)
            elif wire_type == 2:
                length, offset = _parse_varint(data, offset)
                value = data[offset:offset + length]
                offset += length
            elif wire_type == 5:
                value = data[offset:offset + 4]
                offset += 4
            elif wire_type == 1:
                value = data[offset:offset + 8]
                offset += 8
            else:
                break
        except Exception:
            break
        if field_no in fields:
            if not isinstance(fields[field_no], list):
                fields[field_no] = [fields[field_no]]
            fields[field_no].append(value)
        else:
            fields[field_no] = value
    return fields


def _as_bytes_list(val: Any) -> List[bytes]:
    """把 repeated 消息字段统一成 bytes 列表（兼容单条/多条/空）。"""
    if val is None:
        return []
    if isinstance(val, list):
        return [bytes(v) for v in val if isinstance(v, (bytes, bytearray))]
    if isinstance(val, (bytes, bytearray)):
        return [bytes(val)]
    return []


def _varint_list(val: Any) -> List[int]:
    """repeated uint32：packed(bytes) / 非 packed(list) / 单值 都支持。"""
    out: List[int] = []
    if val is None:
        return out
    if isinstance(val, list):
        for v in val:
            if isinstance(v, (bytes, bytearray)):
                out.extend(_unpack_varints(bytes(v)))
            elif v is not None:
                out.append(int(v))
        return out
    if isinstance(val, (bytes, bytearray)):
        raw = bytes(val)
        if not raw:
            return out
        unpacked = _unpack_varints(raw)
        return unpacked if unpacked else [int.from_bytes(raw[:4], 'little')]
    return [int(val)]


def _unpack_varints(raw: bytes) -> List[int]:
    out: List[int] = []
    offset = 0
    while offset < len(raw):
        try:
            v, offset = _parse_varint(raw, offset)
        except Exception:
            break
        out.append(v)
    return out


def _str(val: Any) -> str:
    if isinstance(val, (bytes, bytearray)):
        try:
            return bytes(val).decode('utf-8', 'replace')
        except Exception:
            return ''
    if isinstance(val, list):
        for v in val:
            if isinstance(v, (bytes, bytearray)):
                return _str(v)
    return '' if val is None else str(val)


def _u32(val: Any, default: int = 0) -> int:
    if isinstance(val, list):
        for v in val:
            if isinstance(v, int):
                return v
            if isinstance(v, (bytes, bytearray)):
                return _u32(v, default)
        return default
    if isinstance(val, (bytes, bytearray)):
        raw = bytes(val)
        if len(raw) == 4:
            return int.from_bytes(raw, 'little')
        try:
            v, _ = _parse_varint(raw, 0)
            return v
        except Exception:
            return default
    if val is None:
        return default
    try:
        return int(val)
    except Exception:
        return default


# ============================================================
# liqi.proto 结构解码
# ============================================================

def decode_account_level(raw: Any) -> Dict[str, int]:
    """lq.AccountLevel { id=1, score=2 }"""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return {'id': 0, 'score': 0}
    f = parse_fields(bytes(raw))
    return {'id': _u32(f.get(1)), 'score': _u32(f.get(2))}


def decode_player_game_view(raw: Any) -> Dict[str, Any]:
    """lq.PlayerGameView（341 行）"""
    if not isinstance(raw, (bytes, bytearray)):
        return {'account_id': 0, 'nickname': '', '_error': 'not bytes'}
    f = parse_fields(bytes(raw))
    out: Dict[str, Any] = {
        'account_id': _u32(f.get(1)),
        'avatar_id': _u32(f.get(2)),
        'title': _u32(f.get(3)),
        'nickname': _str(f.get(4)),
        'avatar_frame': _u32(f.get(8)),
        'verified': _u32(f.get(9)),
    }
    if 6 in f:
        try:
            cf = parse_fields(f.get(6))
            out['character'] = {
                'charid': _u32(cf.get(1)),
                'level': _u32(cf.get(2)),
                'exp': _u32(cf.get(3)),
                'skin': _u32(cf.get(5)),
                'is_upgraded': bool(_u32(cf.get(6))),
            }
        except Exception:
            pass
    if 5 in f:
        out['level'] = decode_account_level(f.get(5))
    if 7 in f:
        out['level3'] = decode_account_level(f.get(7))
    if 11 in f:
        out['team_id'] = _u32(f.get(11))
    if 12 in f:
        out['team_name'] = _str(f.get(12))
    # 【r70】Profile 装扮槽 ViewSlot{slot, item_id, type, item_id_list}
    if 10 in f:
        views = []
        for vb in _as_bytes_list(f.get(10)):
            vf = parse_fields(vb)
            vlist = []
            for x in _as_bytes_list(vf.get(4)):
                i = 0
                while i < len(x):
                    v = 0; shift = 0
                    while i < len(x):
                        c = x[i]; i += 1
                        v |= (c & 0x7f) << shift
                        if not (c & 0x80):
                            break
                        shift += 7
                    vlist.append(v & 0xffffffff)
            views.append({
                'slot': _u32(vf.get(1)),
                'item_id': _u32(vf.get(2)),
                'type': _u32(vf.get(3)),
                'item_id_list': vlist,
            })
        out['views'] = views
    return out


def decode_player_views(val: Any) -> List[Dict[str, Any]]:
    return [decode_player_game_view(raw) for raw in _as_bytes_list(val)]


def decode_game_mode(raw: Any) -> Dict[str, Any]:
    """lq.GameMode（360 行）：mode=1, ai=4, extendinfo=5, detail_rule=6"""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return {'mode': 0, 'ai': False}
    f = parse_fields(bytes(raw))
    out: Dict[str, Any] = {
        'mode': _u32(f.get(1)),
        'ai': bool(_u32(f.get(4))),
    }
    if 5 in f:
        out['extendinfo'] = _str(f.get(5))
    if 6 in f:
        dr_raw = f.get(6)
        dr = parse_fields(dr_raw) if isinstance(dr_raw, (bytes, bytearray)) else {}
        out['detail_rule'] = {
            'time_fixed': _u32(dr.get(1)),
            'time_add': _u32(dr.get(2)),
            'shiduan': _u32(dr.get(4)),
            'init_point': _u32(dr.get(5)),
            'fandian': _u32(dr.get(6)),
            'ai_level': _u32(dr.get(38)),
        }
    return out


def decode_game_meta(raw: Any) -> Dict[str, int]:
    """lq.GameMetaData（290 行）：room_id=1, mode_id=2, contest_uid=3"""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return {'room_id': 0, 'mode_id': 0, 'contest_uid': 0}
    f = parse_fields(bytes(raw))
    return {
        'room_id': _u32(f.get(1)),
        'mode_id': _u32(f.get(2)),
        'contest_uid': _u32(f.get(3)),
    }


def decode_game_config(raw: Any) -> Dict[str, Any]:
    """lq.GameConfig（709 行）：category=1, mode=2, meta=3"""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return {}
    f = parse_fields(bytes(raw))
    out: Dict[str, Any] = {'category': _u32(f.get(1))}
    if 2 in f:
        out['mode'] = decode_game_mode(f.get(2))
    if 3 in f:
        out['meta'] = decode_game_meta(f.get(3))
    return out


def decode_res_auth_game(raw: bytes) -> Dict[str, Any]:
    """整帧解码 lq.ResAuthGame（4213 行），供离线 hex 帧分析。"""
    f = parse_fields(bytes(raw))
    return {
        'players': decode_player_views(f.get(2)),
        'seat_list': _varint_list(f.get(3)),
        'is_game_start': bool(_u32(f.get(4))),
        'game_config': decode_game_config(f.get(5)),
        'ready_id_list': _varint_list(f.get(6)),
        'robots': decode_player_views(f.get(7)),
    }


# ============================================================
# 判定
# ============================================================

def classify(parsed: Dict[str, Any], self_account_id: Optional[int] = None) -> Dict[str, Any]:
    """输入 decode_res_auth_game() 结构，输出每座位的 human/robot 判定与总结。"""
    seat_list: List[int] = list(parsed.get('seat_list') or [])
    players: List[Dict[str, Any]] = list(parsed.get('players') or [])
    robots: List[Dict[str, Any]] = list(parsed.get('robots') or [])
    ready_ids: List[int] = list(parsed.get('ready_id_list') or [])

    by_id_human = {int(p.get('account_id') or 0): p for p in players}
    by_id_robot = {int(r.get('account_id') or 0): r for r in robots}
    human_ids = set(by_id_human)
    explicit_robot_ids = set(by_id_robot)

    implicit_robot_ids = set()
    implicit_ok = False
    if not explicit_robot_ids and len(human_ids) == 1:
        candidate = set(seat_list) - human_ids
        if candidate and len(ready_ids) == len(set(ready_ids)) and set(ready_ids) == candidate:
            implicit_robot_ids = candidate
            implicit_ok = True

    robot_ids = explicit_robot_ids | implicit_robot_ids
    seats: List[Dict[str, Any]] = []
    for seat, aid in enumerate(seat_list):
        if aid in explicit_robot_ids:
            kind = 'robot'
            view = by_id_robot.get(aid) or {}
        elif aid in implicit_robot_ids:
            kind = 'robot_implicit'
            view = {}
        elif aid in human_ids:
            kind = 'human'
            view = by_id_human.get(aid) or {}
        else:
            kind = 'unknown'
            view = {}
        seats.append({
            'seat': seat,
            'account_id': aid,
            'kind': kind,
            'is_self': bool(self_account_id and aid == self_account_id),
            'nickname': view.get('nickname', ''),
            'level': view.get('level'),
            'level3': view.get('level3'),
            'avatar_id': view.get('avatar_id'),
            'title': view.get('title'),
        })

    # 无法按 account_id 归属的 robot 条目（account_id=0）兜底：座位里 unknown 的按 robot 算
    if len(robots) > len(explicit_robot_ids):
        extra = len(robots) - len(explicit_robot_ids)
        for s in seats:
            if s['kind'] == 'unknown' and extra > 0:
                s['kind'] = 'robot'
                extra -= 1

    kinds = [s['kind'] for s in seats]
    explicit_n = kinds.count('robot')
    implicit_n = kinds.count('robot_implicit')
    unknown_n = kinds.count('unknown')
    human_n = kinds.count('human')

    if explicit_n > 0:
        verdict = 'HAS_ROBOT'
    elif implicit_n > 0:
        verdict = 'VS_AI_IMPLICIT_ROBOTS'
    elif unknown_n > 0 or not seats:
        verdict = 'UNKNOWN'
    elif human_n == len(seats) and len(seats) in (3, 4):
        verdict = 'ALL_HUMAN'
    else:
        verdict = 'UNKNOWN'

    mode_cfg = (parsed.get('game_config') or {}).get('mode') or {}
    meta = (parsed.get('game_config') or {}).get('meta') or {}
    ai_mode = bool(mode_cfg.get('ai'))
    ai_level = int((mode_cfg.get('detail_rule') or {}).get('ai_level') or 0)

    # 生成单行中文摘要
    names = []
    for s in seats:
        tag = {'human': '真人', 'robot': '机器人', 'robot_implicit': '机器人(隐式)',
               'unknown': '未知'}[s['kind']]
        nm = s.get('nickname') or ''
        if s['is_self']:
            nm = (nm + '·你') if nm else '你'
        names.append(f"{s['seat']}号{s['account_id']}:{tag}{('(' + nm + ')') if nm else ''}")
    verdict_cn = {
        'ALL_HUMAN': '全员真人',
        'HAS_ROBOT': f'含机器人({explicit_n})',
        'VS_AI_IMPLICIT_ROBOTS': f'VS_AI隐式机器人({implicit_n})',
        'UNKNOWN': '无法判定',
    }[verdict]
    summary = (
        f"[BOT-AUDIT] 判定={verdict_cn} | 模式mode={mode_cfg.get('mode', 0)} "
        f"ai_mode={ai_mode} ai_level={ai_level} "
        f"room_id={meta.get('room_id', 0)} mode_id={meta.get('mode_id', 0)} "
        f"contest_uid={meta.get('contest_uid', 0)} | "
        f"座位={' ; '.join(names) if names else '空'} | "
        f"players={len(players)} robots={len(robots)} ready={ready_ids}"
    )
    return {
        'verdict': verdict,
        'seats': seats,
        'human_count': human_n,
        'explicit_robot_count': explicit_n,
        'implicit_robot_count': implicit_n,
        'unknown_count': unknown_n,
        'ai_mode': ai_mode,
        'ai_level': ai_level,
        'summary': summary,
    }


def build_audit_from_game_data(
    game_data: Dict[str, Any],
    self_account_id: Optional[int] = None,
    game_uuid: Optional[str] = None,
) -> Dict[str, Any]:
    """拦截器 extract_game_data 产出的 auth_game_response dict -> 审计记录。"""
    parsed = {
        'players': game_data.get('players') or [],
        'seat_list': game_data.get('seat_list') or [],
        'is_game_start': bool(game_data.get('is_game_start')),
        'game_config': game_data.get('game_config') or {},
        'ready_id_list': game_data.get('ready_id_list') or [],
        'robots': game_data.get('robots') or [],
    }
    res = classify(parsed, self_account_id=self_account_id)
    res.update({
        'ts': time.strftime('%Y-%m-%d %H:%M:%S'),
        'game_uuid': game_uuid or '',
        'self_account_id': self_account_id or 0,
        'raw': parsed,
    })
    return res


def audit_path() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs', 'bot_audit.jsonl')


def append_audit(record: Dict[str, Any], path: Optional[str] = None) -> str:
    p = path or audit_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, default=str)
        with open(p, 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')
    except Exception:
        pass
    return p


# ============================================================
# 自检 / 离线解码
# ============================================================

def _selftest() -> int:
    try:
        import liqi_pb2  # type: ignore
    except Exception as e:
        print('selftest 需要 liqi_pb2.py:', e)
        return 2

    def make_view(aid: int, nick: str) -> Any:
        v = liqi_pb2.PlayerGameView()
        v.account_id = aid
        v.nickname = nick
        v.avatar_id = 400001
        v.level.id = 10101
        v.level.score = 0
        return v

    def pack(resp: Any) -> Dict[str, Any]:
        return decode_res_auth_game(resp.SerializeToString())

    self_id = 23773735
    ok = True

    # 1) 段位场 4 真人
    r = liqi_pb2.ResAuthGame()
    r.players.extend([make_view(self_id, '我'), make_view(1001, '甲'),
                      make_view(1002, '乙'), make_view(1003, '丙')])
    r.seat_list.extend([self_id, 1001, 1002, 1003])
    r.game_config.mode.mode = 5
    r.game_config.meta.room_id = 0
    r.game_config.meta.mode_id = 5
    res = classify(pack(r), self_id)
    print('case1', res['verdict'], res['summary'])
    ok &= res['verdict'] == 'ALL_HUMAN'

    # 2) 友人房 2 真人 + 2 显式机器人（机器人 nickname 为空）
    r = liqi_pb2.ResAuthGame()
    r.players.extend([make_view(self_id, '我'), make_view(1001, '甲')])
    r.robots.extend([make_view(9001, ''), make_view(9002, '')])
    r.seat_list.extend([self_id, 9001, 1001, 9002])
    res = classify(pack(r), self_id)
    print('case2', res['verdict'], res['summary'])
    ok &= res['verdict'] == 'HAS_ROBOT' and res['explicit_robot_count'] == 2

    # 3) VS_AI：players 只有自己，robots 空，ready_id_list = 其余 3 个座位 id
    r = liqi_pb2.ResAuthGame()
    r.players.append(make_view(self_id, '我'))
    r.seat_list.extend([101, self_id, 102, 103])
    r.ready_id_list.extend([101, 102, 103])
    r.game_config.mode.mode = 1
    r.game_config.mode.ai = True
    r.game_config.mode.detail_rule.ai_level = 4
    res = classify(pack(r), self_id)
    print('case3', res['verdict'], res['summary'])
    ok &= res['verdict'] == 'VS_AI_IMPLICIT_ROBOTS' and res['ai_mode'] is True and res['ai_level'] == 4

    # 4) 缺 ready_id_list 一项 -> 不能误判
    r = liqi_pb2.ResAuthGame()
    r.players.append(make_view(self_id, '我'))
    r.seat_list.extend([101, self_id, 102, 103])
    r.ready_id_list.extend([101, 102])
    res = classify(pack(r), self_id)
    print('case4', res['verdict'], res['summary'])
    ok &= res['verdict'] == 'UNKNOWN'

    # 5) 混合：1 真人 + 1 机器人 + 1 真人 + 1 机器人（显式 robots 有 1 个）
    r = liqi_pb2.ResAuthGame()
    r.players.extend([make_view(self_id, '我'), make_view(1001, '甲')])
    r.robots.append(make_view(9001, ''))
    r.seat_list.extend([self_id, 9001, 1001, 0])
    res = classify(pack(r), self_id)
    print('case5', res['verdict'], res['summary'])
    ok &= res['verdict'] == 'HAS_ROBOT' and res['unknown_count'] == 1

    print('SELFTEST', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


def _main(argv: List[str]) -> int:
    if len(argv) >= 2 and argv[1] == '--selftest':
        return _selftest()
    if len(argv) >= 2 and argv[1] == '--decode-hex':
        raw = bytes.fromhex(''.join(argv[2:]))
        parsed = decode_res_auth_game(raw)
        res = classify(parsed)
        print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
        return 0
    print('用法: python bot_audit.py --selftest | --decode-hex <hex>')
    return 0


if __name__ == '__main__':
    raise SystemExit(_main(sys.argv))
