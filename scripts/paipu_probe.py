#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""雀魂牌谱/人机对手核查器 (r68)

用途：打开雀魂网页版（复用 browser_data 登录态），通过页面已有的 WebSocket 注入
lq.Lobby.fetchGameRecordListV2 → lq.Lobby.fetchNextGameRecordList → lq.Lobby.fetchGameRecord，
解码 RecordGame.head（accounts / robots / config）并判定最近对局是否含机器人或 VS_AI。

用法：
  python paipu_probe.py --watch 25        # 只看 25 秒 WS 帧（确认自动登录/大厅连接）
  python paipu_probe.py --limit 10        # 拉取最近 10 场牌谱并核查 robots
  python paipu_probe.py --uuid <paipu>    # 只查某一局牌谱
  python paipu_probe.py --headless        # 无头模式（默认有头，方便看画面）
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import liqi_pb2  # type: ignore
import majsoul_interceptor as mi
import bot_audit as ba

PROFILE = str(BASE / "browser_data")
WEB_URL = "https://game.maj-soul.com/1/"
CLIENT_VERSION = "WebGL_2022-0.16.299"
OUT_DIR = BASE / "logs"
OUT_DIR.mkdir(exist_ok=True)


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


def _field_bytes(no: int, data: bytes) -> bytes:
    return _varint((no << 3) | 2) + _varint(len(data)) + data


def build_request(seq: int, method: str, body: bytes) -> bytes:
    """[0x02][seq u16le][Wrapper{1: method, 2: body}]"""
    w = _field_bytes(1, method.encode('utf-8')) + _field_bytes(2, body)
    return b'\x02' + struct.pack('<H', seq & 0xFFFF) + w


def _unwrap_response(frame: bytes) -> Tuple[Optional[int], Optional[str], bytes]:
    """解析响应帧 -> (seq, method_from_wrapper, data)"""
    if not frame or frame[0] != 0x03 or len(frame) < 3:
        return None, None, b''
    seq = struct.unpack('<H', frame[1:3])[0]
    rest = frame[3:]
    fields = ba.parse_fields(rest)
    name = ''
    if 1 in fields:
        v = fields[1]
        if isinstance(v, list):
            v = v[0] if v else b''
        if isinstance(v, (bytes, bytearray)):
            name = bytes(v).decode('utf-8', 'replace')
    data = b''
    if 2 in fields:
        v = fields[2]
        if isinstance(v, list):
            v = v[-1] if v else b''
        if isinstance(v, (bytes, bytearray)):
            data = bytes(v)
        else:
            data = rest
    else:
        data = rest
    return seq, name, data


def _unwrap_request(frame: bytes) -> Tuple[Optional[int], Optional[str], bytes]:
    if not frame or frame[0] != 0x02 or len(frame) < 3:
        return None, None, b''
    seq = struct.unpack('<H', frame[1:3])[0]
    fields = ba.parse_fields(frame[3:])
    name = ''
    if 1 in fields:
        v = fields[1]
        if isinstance(v, list):
            v = v[0] if v else b''
        if isinstance(v, (bytes, bytearray)):
            name = bytes(v).decode('utf-8', 'replace')
    data = b''
    if 2 in fields:
        v = fields[2]
        if isinstance(v, list):
            v = v[-1] if v else b''
        if isinstance(v, (bytes, bytearray)):
            data = bytes(v)
    return seq, name, data


class Probe:
    def __init__(self) -> None:
        self.lobby_ws: List[str] = []
        self.responses: Dict[int, Tuple[float, bytes]] = {}
        self.request_methods: Dict[int, str] = {}
        self.sent_log: List[Tuple[float, str, str]] = []
        self.recv_log: List[Tuple[float, str, str]] = []
        self._seq = 0x7000
        self._page = None

    def next_seq(self) -> int:
        self._seq = (self._seq + 1) & 0xFFFF
        if self._seq < 0x7000:
            self._seq = 0x7000
        return self._seq

    # ---- Playwright callbacks ----
    def on_ws(self, ws) -> None:
        url = ws.url
        print(f'[WS] connected: {url}')
        if 'gateway' in url and 'game-gateway' not in url:
            self.lobby_ws.append(url)

        def on_sent(payload):
            try:
                raw = payload if isinstance(payload, (bytes, bytearray)) else str(payload).encode('utf-8')
                seq, name, data = _unwrap_request(bytes(raw))
                if seq is not None:
                    self.request_methods[seq] = name or ''
                    self.sent_log.append((time.time(), name or '', url))
            except Exception:
                pass

        def on_recv(payload):
            try:
                raw = payload if isinstance(payload, (bytes, bytearray)) else str(payload).encode('utf-8')
                raw = bytes(raw)
                seq, name, data = _unwrap_response(raw)
                if seq is not None:
                    self.responses[seq] = (time.time(), data)
                self.recv_log.append((time.time(), self.request_methods.get(seq, '') if seq is not None else '', url))
            except Exception:
                pass

        ws.on('framesent', on_sent)
        ws.on('framereceived', on_recv)

    def send(self, method: str, body: bytes, timeout: float = 12.0) -> Optional[bytes]:
        """通过页面内 __mjWsSend 把请求发到大厅 WS，并等待对应 seq 的响应。"""
        seq = self.next_seq()
        wire_method = method if method.startswith('.') else ('.' + method)
        frame = build_request(seq, wire_method, body)
        urls = list(self.lobby_ws)
        sent = self._page.evaluate(
            "([hex, urls]) => (window.__mjWsSend ? window.__mjWsSend(hex, urls) : -1)",
            [frame.hex(), urls])
        print(f'[REQ] seq={seq} method={method} bytes={len(body)} -> sent={sent} urls={len(urls)}')
        if not isinstance(sent, int) or sent <= 0:
            return None
        deadline = time.time() + timeout
        while time.time() < deadline:
            if seq in self.responses:
                _, data = self.responses.pop(seq)
                return data
            self._page.wait_for_timeout(100)
        print(f'[TIMEOUT] seq={seq} method={method}')
        return None

    def wait_login(self, timeout: float = 45.0) -> bool:
        """等待大厅连接 + 登录完成（看到 oauth2Login / fetchInfo 或 lobby WS 稳定）。"""
        deadline = time.time() + timeout
        login_seen = False
        while time.time() < deadline:
            self._page.wait_for_timeout(250)
            if not self.lobby_ws:
                continue
            for ts, name, url in self.sent_log:
                if 'oauth2Login' in name or 'fetchInfo' in name or 'loginBeat' in name:
                    login_seen = True
                    break
            if login_seen:
                # 再等 2 秒让后续初始化消息走完
                self._page.wait_for_timeout(2000)
                return True
        print('[LOGIN] lobby_ws=', self.lobby_ws, 'login_seen=', login_seen)
        return bool(self.lobby_ws)


def _decode_record_head(raw: bytes) -> Dict[str, Any]:
    """解析 ResGameRecord：1=error, 3=head(RecordGame), 4=data, 5=data_url"""
    f = ba.parse_fields(raw)
    out: Dict[str, Any] = {}
    if 1 in f:
        err = f[1]
        if isinstance(err, (bytes, bytearray)) and err:
            ef = ba.parse_fields(bytes(err))
            out['error'] = {'code': ba._u32(ef.get(1)), 'message': ba._str(ef.get(2))}
    if 3 in f:
        head_raw = f[3]
        if isinstance(head_raw, list):
            head_raw = head_raw[0] if head_raw else b''
        if isinstance(head_raw, (bytes, bytearray)):
            rg = liqi_pb2.RecordGame()
            try:
                rg.ParseFromString(bytes(head_raw))
                out['uuid'] = rg.uuid
                out['start_time'] = rg.start_time
                out['end_time'] = rg.end_time
                out['config'] = {
                    'category': rg.config.category,
                    'mode': {
                        'mode': rg.config.mode.mode,
                        'ai': bool(rg.config.mode.ai),
                        'ai_level': int(rg.config.mode.detail_rule.ai_level),
                    },
                    'meta': {
                        'room_id': rg.config.meta.room_id,
                        'mode_id': rg.config.meta.mode_id,
                        'contest_uid': rg.config.meta.contest_uid,
                    },
                }
                out['accounts'] = [
                    {'account_id': a.account_id, 'seat': a.seat, 'nickname': a.nickname,
                     'level': {'id': a.level.id, 'score': a.level.score},
                     'level3': {'id': a.level3.id, 'score': a.level3.score}}
                    for a in rg.accounts
                ]
                out['robots'] = [
                    {'account_id': a.account_id, 'seat': a.seat, 'nickname': a.nickname,
                     'level': {'id': a.level.id, 'score': a.level.score},
                     'level3': {'id': a.level3.id, 'score': a.level3.score}}
                    for a in rg.robots
                ]
            except Exception as e:
                out['parse_error'] = repr(e)
    return out


def _verdict_from_record(rec: Dict[str, Any], self_id: int = 23773735) -> Dict[str, Any]:
    accounts = rec.get('accounts') or []
    robots = rec.get('robots') or []
    mode = (rec.get('config') or {}).get('mode') or {}
    verdict = 'ALL_HUMAN' if accounts and not robots else ('HAS_ROBOT' if robots else 'UNKNOWN')
    names = ' | '.join(f"{a.get('seat')}:{a.get('account_id')}:{a.get('nickname')}" for a in accounts)
    rnames = ' | '.join(f"{a.get('seat')}:{a.get('account_id')}" for a in robots) or '无'
    summary = (f"[PAIPU-AUDIT] uuid={rec.get('uuid')} 判定={verdict} "
               f"mode={mode.get('mode')} ai={mode.get('ai')} ai_level={mode.get('ai_level')} "
               f"accounts={len(accounts)} robots={len(robots)} | 真人=[{names}] 机器人=[{rnames}]")
    return {'verdict': verdict, 'summary': summary}


def run(args) -> int:
    from playwright.sync_api import sync_playwright

    probe = Probe()
    with sync_playwright() as p:
        _args = [
            '--disable-blink-features=AutomationControlled',
            '--no-first-run',
            '--no-default-browser-check',
            '--no-proxy-server',
            '--proxy-bypass-list=*',
        ]
        if not args.headless:
            # Unity WebGL 需要可见窗口才能完成渲染/初始化（离屏窗口会黑屏不登录）
            _args.append('--start-maximized')
        profile_dir = args.profile or PROFILE
        ctx = p.chromium.launch_persistent_context(
            profile_dir,
            headless=bool(args.headless),
            no_viewport=True,
            args=_args,
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        probe._page = page
        ctx.add_init_script(mi.WS_SEND_INIT_SCRIPT)
        page.on('websocket', probe.on_ws)
        page.goto(WEB_URL, wait_until='domcontentloaded', timeout=60000)

        if args.watch:
            t0 = time.time()
            while time.time() - t0 < args.watch:
                page.wait_for_timeout(500)
            print(f'[WATCH] lobby_ws={probe.lobby_ws}')
            for ts, name, url in probe.sent_log[:60]:
                print('  SENT', time.strftime('%H:%M:%S', time.localtime(ts)), name)
            for ts, name, url in probe.recv_log[:60]:
                print('  RECV', time.strftime('%H:%M:%S', time.localtime(ts)), name)
            if args.screenshot:
                page.screenshot(path=str(OUT_DIR / args.screenshot))
            ctx.close()
            return 0

        if not probe.wait_login(45):
            print('[FAIL] 未检测到大厅连接')
            if args.screenshot:
                page.screenshot(path=str(OUT_DIR / args.screenshot))
            ctx.close()
            return 2
        print('[LOGIN] lobby ready:', probe.lobby_ws)
        page.wait_for_timeout(1500)
        if args.screenshot:
            page.screenshot(path=str(OUT_DIR / args.screenshot))

        uuids: List[str] = []
        if args.uuid:
            uuids = [args.uuid]
        else:
            # 1) fetchGameRecordListV2：取 iterator
            req = liqi_pb2.ReqGameRecordListV2()
            req.tag = 0
            now = int(time.time())
            req.begin_time = now - args.days * 86400
            req.end_time = now
            resp_raw = probe.send('lq.Lobby.fetchGameRecordListV2', req.SerializeToString())
            if not resp_raw:
                print('[FAIL] fetchGameRecordListV2 无响应')
                ctx.close()
                return 3
            resp = liqi_pb2.ResGameRecordListV2()
            resp.ParseFromString(resp_raw)
            print('[LIST] error=', resp.error.code, resp.error.message,
                  'iterator=', resp.iterator[:40], 'expire=', resp.iterator_expire,
                  'range=', resp.actual_begin_time, resp.actual_end_time)
            if resp.error.code:
                ctx.close()
                return 3
            # 2) fetchNextGameRecordList：取 entries
            req2 = liqi_pb2.ReqNextGameRecordList()
            req2.iterator = resp.iterator
            req2.count = int(args.limit)
            resp2_raw = probe.send('lq.Lobby.fetchNextGameRecordList', req2.SerializeToString())
            if not resp2_raw:
                print('[FAIL] fetchNextGameRecordList 无响应')
                ctx.close()
                return 4
            resp2 = liqi_pb2.ResNextGameRecordList()
            resp2.ParseFromString(resp2_raw)
            print('[LIST] error=', resp2.error.code, resp2.error.message,
                  'next=', resp2.next, 'entries=', len(resp2.entries))
            for e in resp2.entries:
                uuids.append(e.uuid)
                print('  entry', e.uuid, 'start=', e.start_time, 'tag=', e.tag,
                      'players=', [(p.account_id, p.nickname) for p in e.players])

        results = []
        for u in uuids[:int(args.limit)]:
            head: Dict[str, Any] = {}
            for attempt in range(4):
                req3 = liqi_pb2.ReqGameRecord()
                req3.game_uuid = u
                req3.client_version_string = CLIENT_VERSION
                raw = probe.send('lq.Lobby.fetchGameRecord', req3.SerializeToString(), timeout=15)
                if not raw:
                    print('[FAIL] fetchGameRecord 无响应', u)
                    break
                head = _decode_record_head(raw)
                err = head.get('error') or {}
                if not err:
                    break
                # 1004 = 请求过快 / 牌谱尚未生成，退避重试
                wait = 5.0 * (attempt + 1)
                print(f'[RETRY] {u} code={err.get("code")} wait={wait}s')
                page.wait_for_timeout(int(wait * 1000))
            if not head:
                continue
            if head.get('error'):
                print('[ERR]', u, head['error'])
            v = _verdict_from_record(head)
            rec = {'uuid': u, 'head': head, 'verdict': v['verdict'], 'summary': v['summary']}
            results.append(rec)
            print(v['summary'])
            page.wait_for_timeout(int(args.sleep * 1000))

        outp = OUT_DIR / f'paipu_audit_{time.strftime("%Y%m%d_%H%M%S")}.json'
        outp.write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        print('[DONE]', outp)
        ctx.close()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--watch', type=float, default=0)
    ap.add_argument('--limit', type=int, default=10)
    ap.add_argument('--days', type=int, default=7)
    ap.add_argument('--uuid', default='')
    ap.add_argument('--sleep', type=float, default=4.0)
    ap.add_argument('--headless', action='store_true')
    ap.add_argument('--profile', default='')
    ap.add_argument('--screenshot', default='')
    return run(ap.parse_args())


if __name__ == '__main__':
    raise SystemExit(main())
