#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
.lq.FastTest.syncGame 主动同步诊断工具

回答一个问题：我们注入的同步请求，雀魂服务器到底认不认？

思路（关键）：不要去猜。雀魂客户端在"断线重连 / 重新进入进行中的对局"时，
自己就会发一次真正的 `.lq.FastTest.syncGame`。本脚本先把它抓下来当"标准答案"
（请求的 seq / round_id / step 原值，以及服务器的响应结构），再拿本程序构造的
帧往同一条连接上注入，比较两者的结果。

用法：
    cd <项目目录>
    python diag_syncgame.py

它会：
    1) 用 Playwright 打开雀魂网页版（复用 browser_data 里的登录态）
    2) 等你登录并进入一局（实时显示识别到的对局连接与抓到的 syncGame）
       —— 如果一直没抓到客户端自己的 syncGame，会提示你按 F5 重载页面强制触发一次
    3) 用本程序构造的帧注入同一条对局连接
    4) 打印对比结论，并把完整 hex + 解码结果写到 syncgame_diag_report.txt

注意：
    · 运行前请先关掉正在跑的「日麻记牌器」（它占着同一个浏览器数据目录）；
    · 3 人场 / 4 人场都行，旁观（观战）可能拿不到自己的手牌，请用真实对局。
"""

import io
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    # write_through=True 很关键：否则 TextIOWrapper 默认块缓冲，进度提示要等进程
    # 结束才一次性吐出来 —— 这个脚本要"等玩家进对局"，看不到进度等于没法用。
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)
except Exception:
    pass

from majsoul_interceptor import (          # noqa: E402
    BROWSER_USER_DATA_DIR,
    MAJSOUL_WEB_URL,
    MSG_KIND_REQUEST,
    MSG_KIND_RESPONSE,
    SYNC_GAME_METHOD,
    SYNC_GAME_REQ_SEQ,
    SYNC_GAME_ROUND_ID,
    SYNC_GAME_STEP,
    WS_SEND_INIT_SCRIPT,
    build_sync_game_frame,
    parse_majsoul_websocket_message,
)

REPORT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           'syncgame_diag_report.txt')
MAX_FRAMES = 4000          # 环形缓存上限
WAIT_GAME_SECONDS = 240    # 等待"进入对局并抓到客户端 syncGame"
INJECT_WAIT_SECONDS = 8    # 注入后等响应的秒数


# ======================================================================
# 极简 protobuf 扫描器（只做字段级读取，不依赖 .proto 编译产物）
# ======================================================================
def scan_pb(data):
    """把 protobuf 字节扫成 {field_number: [value, ...]}

    value 为 int（varint / fixed）或 bytes（length-delimited）。
    遇到解析不了的结构就返回已经扫到的部分（诊断工具，不求完整）。
    """
    fields = {}
    i, n = 0, len(data)
    while i < n:
        key = 0
        shift = 0
        while True:
            if i >= n:
                return fields
            b = data[i]
            i += 1
            key |= (b & 0x7F) << shift
            shift += 7
            if not (b & 0x80):
                break
        fnum, wt = key >> 3, key & 7
        if fnum == 0:
            return fields
        if wt == 0:
            val = 0
            shift = 0
            while True:
                if i >= n:
                    return fields
                b = data[i]
                i += 1
                val |= (b & 0x7F) << shift
                shift += 7
                if not (b & 0x80):
                    break
            fields.setdefault(fnum, []).append(val)
        elif wt == 2:
            ln = 0
            shift = 0
            while True:
                if i >= n:
                    return fields
                b = data[i]
                i += 1
                ln |= (b & 0x7F) << shift
                shift += 7
                if not (b & 0x80):
                    break
            if i + ln > n:
                return fields
            fields.setdefault(fnum, []).append(bytes(data[i:i + ln]))
            i += ln
        elif wt == 5:
            if i + 4 > n:
                return fields
            fields.setdefault(fnum, []).append(struct.unpack('<I', data[i:i + 4])[0])
            i += 4
        elif wt == 1:
            if i + 8 > n:
                return fields
            fields.setdefault(fnum, []).append(struct.unpack('<Q', data[i:i + 8])[0])
            i += 8
        else:
            return fields
    return fields


def _s(v):
    if isinstance(v, (bytes, bytearray)):
        try:
            return v.decode('utf-8', 'replace')
        except Exception:
            return repr(bytes(v))
    return v


def _first(fields, num, default=None):
    vals = fields.get(num)
    return vals[0] if vals else default


# ---- ReqSyncGame { string round_id = 1; uint32 step = 2; } ----
def decode_req_sync(data):
    f = scan_pb(data)
    return {'round_id': _s(_first(f, 1, '')), 'step': _first(f, 2, None)}


# ---- ResSyncGame { Error error=1; bool is_end=2; uint32 step=3; GameRestore game_restore=4; } ----
def decode_res_sync(data):
    f = scan_pb(data)
    out = {
        'has_error': False, 'error_code': None, 'error_message': None,
        'error_json': None, 'is_end': None, 'step': None, 'has_snapshot': False,
        'game_state': None, 'action_count': 0, 'hand_count': None,
        'left_tile_count': None, 'index_player': None, 'round': None, 'dora_count': None,
    }
    err_raw = _first(f, 1)
    if isinstance(err_raw, (bytes, bytearray)):
        ef = scan_pb(err_raw)
        # Error 全 0 时 protobuf 可能编码成空串 → 视作"无错误"
        if ef:
            out['has_error'] = True
            out['error_code'] = _first(ef, 1)
            out['error_message'] = _s(_first(ef, 6, ''))
            out['error_json'] = _s(_first(ef, 4, ''))
    if 2 in f:
        out['is_end'] = bool(_first(f, 2))
    if 3 in f:
        out['step'] = _first(f, 3)
    gr_raw = _first(f, 4)
    if isinstance(gr_raw, (bytes, bytearray)):
        gr = scan_pb(gr_raw)
        if 4 in gr:
            out['game_state'] = _first(gr, 4)
        out['action_count'] = len(gr.get(2, []))
        snap_raw = _first(gr, 1)
        if isinstance(snap_raw, (bytes, bytearray)):
            out['has_snapshot'] = True
            sp = scan_pb(snap_raw)
            out['index_player'] = _first(sp, 4)
            out['left_tile_count'] = _first(sp, 5)
            out['hand_count'] = len(sp.get(6, []))
            out['dora_count'] = len(sp.get(7, []))
            out['round'] = 'chang=%s ju=%s ben=%s liqibang=%s' % (
                _first(sp, 1), _first(sp, 2), _first(sp, 3), _first(sp, 8))
    return out


def hex_pretty(data, per_line=32):
    if not data:
        return '(空)'
    lines = []
    for i in range(0, len(data), per_line):
        chunk = data[i:i + per_line]
        lines.append('%04x  %s' % (i, ' '.join('%02x' % b for b in chunk)))
    return '\n'.join(lines)


def first_diff(a, b):
    """返回第一个不同的字节下标；完全相同返回 -1"""
    for i in range(min(len(a), len(b))):
        if a[i] != b[i]:
            return i
    return -1 if len(a) == len(b) else min(len(a), len(b))


def build_response_frame(msg_index, payload):
    """按线上信封造一帧 Response： [0x03] + uint16_le(idx) + Wrapper{1:name, 2:data}"""
    from majsoul_interceptor import _pb_bytes_field, _pb_uint_field
    wrapper = _pb_bytes_field(1, b'') + _pb_bytes_field(2, payload)
    return b'\x03' + struct.pack('<H', msg_index) + wrapper


def frame_payload(raw):
    """从完整 WS 帧里剥出内层业务负载（Wrapper.data）

    帧结构： [kind:1B] + (Request/Response 才有 2B msg_index) + Wrapper{1:name, 2:data}
    注意不能简单 raw[3:] —— 那拿到的是 Wrapper 本身，不是 ResSyncGame。
    """
    p = parse_majsoul_websocket_message(raw)
    if not p:
        return b''
    data = p.get('data')
    return data if isinstance(data, (bytes, bytearray)) else b''


# ======================================================================
# 诊断主体
# ======================================================================
class SyncGameDiag:
    def __init__(self):
        self.frames = []            # {'dir','t','raw','parsed','phase'}
        self.req_map = {}           # seq -> method（客户端自己发的请求）
        self.game_urls = set()
        self.phase = 'boot'
        self.page = None
        self._context = None
        self._playwright = None

    # ---- 帧回调 ----
    def _on_frame(self, payload, direction, ws_url):
        raw = payload if isinstance(payload, bytes) else str(payload).encode('utf-8', 'replace')
        try:
            parsed = parse_majsoul_websocket_message(raw)
        except Exception:
            parsed = None
        rec = {
            'dir': direction, 't': time.time(), 'raw': raw,
            'parsed': parsed, 'phase': self.phase, 'url': ws_url,
        }
        if parsed:
            method = parsed.get('method') or ''
            idx = parsed.get('msg_index')
            if parsed.get('msg_type') == MSG_KIND_REQUEST and idx is not None:
                self.req_map[idx] = method
            elif parsed.get('msg_type') == MSG_KIND_RESPONSE and idx is not None:
                rec['req_method'] = self.req_map.get(idx)
                if not method:
                    method = rec['req_method'] or ''
            if ws_url and 'lq.FastTest' in method:
                self.game_urls.add(ws_url)
        self.frames.append(rec)
        if len(self.frames) > MAX_FRAMES:
            del self.frames[:MAX_FRAMES // 4]

        # 实时提示：抓到 syncGame 就立刻说一声
        m = (rec.get('parsed') or {}).get('method') or rec.get('req_method') or ''
        if 'syncGame' in m:
            dir_cn = '客户端发出' if direction == 'sent' else '服务器回传'
            print('   [实时] %s syncGame  seq=%s len=%d' % (
                dir_cn, (rec['parsed'] or {}).get('msg_index'), len(raw)))

    def _attach(self, page):
        def on_ws(ws):
            url = ws.url
            print('   [WS] 新连接: %s' % url)
            url_box = {'u': url}

            def on_sent(p):
                try:
                    self._on_frame(p, 'sent', url_box['u'])
                except Exception:
                    pass

            def on_recv(p):
                try:
                    self._on_frame(p, 'recv', url_box['u'])
                except Exception:
                    pass

            ws.on('framesent', on_sent)
            ws.on('framereceived', on_recv)

        page.on('websocket', on_ws)

    def pump(self, seconds):
        """在 Playwright 线程里跑事件循环 N 秒（不阻塞事件回调）"""
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.page.evaluate("() => new Promise(r => setTimeout(r, 100))")
            except Exception:
                time.sleep(0.1)

    # ---- 抓取结果 ----
    def client_sync_requests(self):
        out = []
        for r in self.frames:
            p = r.get('parsed') or {}
            if r['dir'] == 'sent' and p.get('msg_type') == MSG_KIND_REQUEST \
                    and 'syncGame' in (p.get('method') or ''):
                out.append(r)
        return out

    def responses_for(self, seq):
        out = []
        for r in self.frames:
            p = r.get('parsed') or {}
            if r['dir'] == 'recv' and p.get('msg_type') == MSG_KIND_RESPONSE \
                    and p.get('msg_index') == seq:
                out.append(r)
        return out

    # ---- 主流程 ----
    def run(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print('!! 未安装 playwright：pip install playwright && playwright install chromium')
            return 2

        report = []
        def say(line=''):
            print(line)
            report.append(line)

        say('=' * 66)
        say('  .lq.FastTest.syncGame 主动同步诊断')
        say('=' * 66)
        say('')

        if not self._launch(sync_playwright):
            return 2

        try:
            # ---- 阶段 1：等进入对局 + 抓客户端自己的 syncGame ----
            self.phase = 'wait'
            say('[阶段1] 请在浏览器里登录雀魂并进入一局（3人/4人都行）...')
            say('        如果已经在对局里，按 F5 重载页面最省事 —— 客户端重连时会自己')
            say('        发一次真正的 syncGame，我们正好把它抓下来当"标准答案"。')
            say('')
            client_reqs = self._wait_for_client_sync(WAIT_GAME_SECONDS)

            # ---- 阶段 2：注入我们构造的帧 ----
            self.phase = 'inject'
            say('')
            say('[阶段2] 用本程序构造的帧注入同一条对局连接...')
            seq = SYNC_GAME_REQ_SEQ
            frame = build_sync_game_frame(seq)
            urls = sorted(self.game_urls)
            probe = self._probe()
            say('        对局连接 URL：%s' % (urls if urls else '(暂未识别到 lq.FastTest 流量)'))
            say('        __mjWsProbe()：%s' % probe)
            say('        注入帧 hex：%s' % frame.hex())
            say('        注入帧解码：method=%s  round_id=%r  step=%r  seq=%d'
                % (SYNC_GAME_METHOD, SYNC_GAME_ROUND_ID, SYNC_GAME_STEP, seq))

            sent = -1
            try:
                sent = self.page.evaluate(
                    "([hex, urls]) => (window.__mjWsSend ? window.__mjWsSend(hex, urls) : -1)",
                    [frame.hex(), urls])
            except Exception as e:
                say('        注入异常：%s' % e)
            say('        __mjWsSend 返回：%s（>0 表示真的发出去了）' % sent)
            say('        等待响应 %d 秒...' % INJECT_WAIT_SECONDS)
            self.pump(INJECT_WAIT_SECONDS)

            our_resp = self.responses_for(seq)

            # ---- 阶段 3：出结论 ----
            say('')
            say('=' * 66)
            say('  结论')
            say('=' * 66)
            verdict, detail = self._verdict(sent, client_reqs, our_resp)
            say('')
            say(verdict)
            if detail:
                for ln in detail:
                    say('  ' + ln)

            # ---- 附录：原始帧 ----
            say('')
            say('=' * 66)
            say('  附录：原始帧（供进一步排查）')
            say('=' * 66)
            self._dump_appendix(say, client_reqs, our_resp, seq)

            with open(REPORT_PATH, 'w', encoding='utf-8') as fp:
                fp.write('\n'.join(report) + '\n')
            print('')
            print('报告已写入: %s' % REPORT_PATH)
            return 0
        finally:
            self._cleanup()

    def _launch(self, sync_playwright):
        try:
            self._playwright = sync_playwright().start()
            os.makedirs(BROWSER_USER_DATA_DIR, exist_ok=True)
            self._context = self._playwright.chromium.launch_persistent_context(
                user_data_dir=BROWSER_USER_DATA_DIR,
                headless=False,
                no_viewport=True,
                args=[
                    '--disable-blink-features=AutomationControlled',
                    '--no-first-run',
                    '--no-default-browser-check',
                    '--start-maximized',
                ],
            )
            self.page = self._context.new_page()
            # 必须在导航前注册：既装发送能力，也装接收回调
            self.page.add_init_script(WS_SEND_INIT_SCRIPT)
            self._attach(self.page)
            print('[启动] 正在打开雀魂网页版 ...')
            self.page.goto(MAJSOUL_WEB_URL, wait_until='domcontentloaded', timeout=90000)
            self.page.evaluate(WS_SEND_INIT_SCRIPT)
            print('[启动] 已打开: %s' % self.page.url)
            return True
        except Exception as e:
            print('!! 启动浏览器失败: %s' % e)
            print('   常见原因：另一个「日麻记牌器」还开着，占着同一个浏览器数据目录。')
            print('   请先关掉它再运行本诊断。')
            return False

    def _cleanup(self):
        for closer in ('_context', '_playwright'):
            obj = getattr(self, closer, None)
            if obj is None:
                continue
            try:
                obj.close() if closer == '_context' else obj.stop()
            except Exception:
                pass
            setattr(self, closer, None)

    def _probe(self):
        try:
            return self.page.evaluate(
                "() => (window.__mjWsProbe ? window.__mjWsProbe() : null)")
        except Exception:
            return None

    def _wait_for_client_sync(self, max_seconds):
        """等进入对局，并尽量抓到客户端自己发的 syncGame"""
        deadline = time.time() + max_seconds
        last_note = 0.0
        hint_once = False
        while time.time() < deadline:
            self.pump(2)
            got = self.client_sync_requests()
            if got:
                print('   ✔ 已抓到客户端自己的 syncGame（seq=%s）'
                      % (got[-1].get('parsed') or {}).get('msg_index'))
                return got
            now = time.time()
            if now - last_note > 10:
                last_note = now
                left = int(deadline - now)
                n_game = len(self.game_urls)
                print('   等待中... 剩余 %ds | 已识别对局连接 %d 条 | 累计帧 %d'
                      % (left, n_game, len(self.frames)))
                if n_game and not hint_once:
                    hint_once = True
                    print('   提示：已看到对局流量但还没抓到 syncGame。')
                    print('         请在浏览器里按 F5 重载页面（会重新进对局），')
                    print('         客户端重连时必然自己发一次 syncGame。')
        print('   !! 超时：%d 秒内没抓到客户端自己的 syncGame' % max_seconds)
        return []

    def _verdict(self, sent, client_reqs, our_resp):
        """给出明确结论"""
        if sent == -1:
            return ('【结论】发都没发出去 —— 注入脚本没生效。\n'
                    '  这不是"服务器认不认"的问题。请重新点「🚀启动网页版」后再试。', [])
        if sent == 0:
            probe = self._probe() or {}
            return ('【结论】发都没发出去 —— 页面上没有可用的连接。\n'
                    '  服务器还没"看到"我们的请求，无从谈认不认。', [
                        '页面已知连接 %s 条，其中已打开 %s 条'
                        % (probe.get('total'), probe.get('opened')),
                        'urls = %s' % (probe.get('urls'),),
                    ])

        if our_resp:
            dec = decode_res_sync(frame_payload(our_resp[-1]['raw']))
            if dec['has_error']:
                return ('【结论】❌ 服务器【认这个接口但拒绝了我们的参数】。\n'
                        '  也就是说 syncGame 是存在的，但我们给的 round_id/step 不对'
                        '（或当前不满足调用条件）。', [
                            'error.code = %s' % dec['error_code'],
                            'error.message = %r' % dec['error_message'],
                            'error.json_param = %r' % dec['error_json'],
                            '→ 下一步：拿附录里"客户端自己的请求帧"逐字节对比，'
                            '按它的原值改 SYNC_GAME_ROUND_ID / SYNC_GAME_STEP。',
                        ])
            if dec['has_snapshot']:
                return ('【结论】✅ 服务器【认得】我们注入的 syncGame，并且回传了快照。\n'
                        '  那么"刷新手牌"就该走注入这条路，你之前看到的重载是别的原因。', [
                            'is_end=%s step=%s game_state=%s' % (
                                dec['is_end'], dec['step'], dec['game_state']),
                            '快照手牌 %s 张 | 剩余牌 %s | actions %s 条' % (
                                dec['hand_count'], dec['left_tile_count'], dec['action_count']),
                        ])
            return ('【结论】✅ 服务器【认得】我们注入的 syncGame，也回了重建数据。\n'
                    '  注意：回的是"纯动作日志"，GameRestore 里【没有 snapshot】。', [
                        'is_end=%s step=%s game_state=%s' % (
                            dec['is_end'], dec['step'], dec['game_state']),
                        'actions %s 条，无 snapshot（field 1 缺失）' % dec['action_count'],
                        '→ 客户端必须靠"回放 actions 从开局重建"，不能等快照。',
                        '  如果你的程序只认 snapshot，就会误报"服务器没回传快照"'
                        '并一直刷不出手牌。',
                    ])

        # 无响应
        if client_reqs:
            return ('【结论】⚠️ 服务器【不认】我们注入的 syncGame（8 秒无任何响应）。\n'
                    '  对比数据已经有了：附录里客户端自己发的帧是标准答案，'
                    '逐字节比一下就知道我们哪里编错了。', [
                        '把 syncgame_diag_report.txt 发我，我按客户端原值改编码器。',
                    ])
        return ('【结论】⚠️ 我们注入的 syncGame 8 秒内没得到任何响应。\n'
                '  同时也没抓到客户端自己的 syncGame，缺"标准答案"。', [
                    '建议：重新跑一次本诊断，进入对局后按 F5 强制触发一次客户端重连，'
                    '确保抓到客户端自己的 syncGame 帧。',
                ])

    def _dump_appendix(self, say, client_reqs, our_resp, our_seq):
        say('')
        say('--- A. 客户端自己发的 syncGame（标准答案）---')
        if not client_reqs:
            say('  (没抓到。可重跑本诊断，进入对局后按 F5 强制触发)')
        for r in client_reqs[-2:]:
            p = r['parsed'] or {}
            data = p.get('data') or b''
            say('  seq=%s  len=%d' % (p.get('msg_index'), len(r['raw'])))
            say('  请求体解码: %s' % decode_req_sync(data))
            say('  完整 hex:')
            say('    ' + hex_pretty(r['raw']).replace('\n', '\n    '))
            seq = p.get('msg_index')
            resp = self.responses_for(seq)
            if resp:
                rr = resp[-1]['raw']
                say('  ← 服务器对它的响应 len=%d 解码: %s'
                    % (len(rr), decode_res_sync(frame_payload(rr))))
                say('    完整 hex:')
                say('      ' + hex_pretty(rr).replace('\n', '\n      '))
            else:
                say('  ← 没抓到对应响应')

        say('')
        say('--- B. 本程序构造并注入的帧 ---')
        ours = build_sync_game_frame(our_seq)
        say('  seq=%d  len=%d' % (our_seq, len(ours)))
        say('  请求体解码: %s' % decode_req_sync(frame_payload(ours)))
        say('  完整 hex:')
        say('    ' + hex_pretty(ours).replace('\n', '\n    '))

        if client_reqs:
            c = client_reqs[-1]['raw']
            say('')
            say('--- C. 逐字节对比（客户端 vs 我们）---')
            say('  客户端 len=%d / 我们 len=%d' % (len(c), len(ours)))
            say('  客户端 seq=%s / 我们 seq=%s'
                % ((client_reqs[-1]['parsed'] or {}).get('msg_index'), our_seq))
            d = first_diff(c, ours)
            if d < 0:
                say('  两帧完全相同（那问题就不在编码上）')
            else:
                say('  首个不同字节位于 offset %d：客户端 0x%02x / 我们 0x%02x'
                    % (d, c[d], ours[d]))
                lo = max(0, d - 12)
                hi = min(max(len(c), len(ours)), d + 24)
                say('  客户端[%d:%d] %s' % (lo, hi, c[lo:hi].hex()))
                say('  我们  [%d:%d] %s' % (lo, hi, ours[lo:hi].hex()))

        try:
            p = self._probe()
            say('')
            say('--- D. 页面连接现场 ---')
            say('  %s' % (p,))
        except Exception:
            pass

        say('')
        say('--- E. 本程序使用的哨兵常量 ---')
        say('  SYNC_GAME_METHOD   = %r' % SYNC_GAME_METHOD)
        say('  SYNC_GAME_ROUND_ID = %r' % SYNC_GAME_ROUND_ID)
        say('  SYNC_GAME_STEP     = %r' % SYNC_GAME_STEP)
        say('  SYNC_GAME_REQ_SEQ  = %d (0x%x)' % (SYNC_GAME_REQ_SEQ, SYNC_GAME_REQ_SEQ))


def selftest():
    """离线自检：不连浏览器，只验"构造 → 解析 → 解码"这条链路是否自洽

    用法： python diag_syncgame.py --selftest
    """
    from majsoul_interceptor import _pb_bytes_field, _pb_uint_field
    ok = True

    def chk(name, cond, extra=''):
        nonlocal ok
        if not cond:
            ok = False
        print('  [%s] %s %s' % ('OK ' if cond else 'FAIL', name, extra))

    print('=' * 66)
    print('  离线自检（不连浏览器）')
    print('=' * 66)

    # 1) 我们构造的帧能不能被自己的解析器正确读出
    frame = build_sync_game_frame(SYNC_GAME_REQ_SEQ)
    chk('帧首字节 = 0x02 (Request)', frame[0] == 0x02, hex(frame[0]))
    parsed = parse_majsoul_websocket_message(frame)
    chk('解析出 method', parsed and parsed['method'] == SYNC_GAME_METHOD.lstrip('.'),
        repr(parsed and parsed.get('method')))
    chk('解析出 msg_index = 0x%x' % SYNC_GAME_REQ_SEQ,
        parsed and parsed['msg_index'] == SYNC_GAME_REQ_SEQ)
    req = decode_req_sync(parsed['data'])
    chk('round_id == %r' % SYNC_GAME_ROUND_ID, req['round_id'] == SYNC_GAME_ROUND_ID,
        repr(req['round_id']))
    chk('step == %r' % SYNC_GAME_STEP, req['step'] == SYNC_GAME_STEP, repr(req['step']))

    # 2) 造一个"成功"的 ResSyncGame 看能不能解出来
    snap = (_pb_uint_field(1, 1) + _pb_uint_field(2, 2) + _pb_uint_field(3, 0)
            + _pb_uint_field(4, 2) + _pb_uint_field(5, 54)
            + _pb_bytes_field(6, b'1m') + _pb_bytes_field(6, b'2m')
            + _pb_bytes_field(7, b'8s'))
    actions = _pb_bytes_field(2, _pb_bytes_field(1, b'x')) + _pb_bytes_field(2, _pb_bytes_field(1, b'y'))
    restore = _pb_bytes_field(1, snap) + actions + _pb_uint_field(4, 1)
    success = _pb_uint_field(2, 0) + _pb_uint_field(3, 2) + _pb_bytes_field(4, restore)
    d = decode_res_sync(success)
    chk('成功响应：无 error', d['has_error'] is False)
    chk('成功响应：has_snapshot = True', d['has_snapshot'] is True, repr(d['has_snapshot']))
    chk('成功响应：step = 2', d['step'] == 2, repr(d['step']))
    chk('成功响应：game_state = 1', d['game_state'] == 1, repr(d['game_state']))
    chk('成功响应：快照手牌 2 张', d['hand_count'] == 2, repr(d['hand_count']))
    chk('成功响应：剩余牌 54', d['left_tile_count'] == 54, repr(d['left_tile_count']))
    chk('成功响应：actions 2 条', d['action_count'] == 2, repr(d['action_count']))

    # 3) 造一个"带错误码"的 ResSyncGame
    err = _pb_uint_field(1, 1002) + _pb_bytes_field(6, '参数错误'.encode('utf-8'))
    fail = _pb_bytes_field(1, err)
    d2 = decode_res_sync(fail)
    chk('错误响应：识别出 has_error', d2['has_error'] is True)
    chk('错误响应：error.code = 1002', d2['error_code'] == 1002, repr(d2['error_code']))
    chk('错误响应：error.message 可读', d2['error_message'] == '参数错误',
        repr(d2['error_message']))

    # 3.5) 【本版本服务器的真实行为】GameRestore 只带 actions、不带 snapshot
    only_actions = _pb_bytes_field(2, _pb_bytes_field(1, b'x')) + _pb_uint_field(4, 1)
    no_snap = _pb_uint_field(3, 36) + _pb_bytes_field(4, only_actions)
    d5 = decode_res_sync(no_snap)
    chk('无快照响应：has_snapshot = False', d5['has_snapshot'] is False,
        repr(d5['has_snapshot']))
    chk('无快照响应：action_count = 1', d5['action_count'] == 1, repr(d5['action_count']))
    chk('无快照响应：step = 36', d5['step'] == 36, repr(d5['step']))

    # 4) hex_pretty / first_diff 的小自检
    chk('hex_pretty 不为空', hex_pretty(b'\x01\x02\x03').strip() != '')
    chk('first_diff 能定位差异', first_diff(b'\x01\x02', b'\x01\x03') == 1)
    chk('first_diff 相同返回 -1', first_diff(b'\x01\x02', b'\x01\x02') == -1)

    # 5) frame_payload 必须剥到内层负载（不能拿 Wrapper 当负载用）
    #    用真实信封包一个 ResSyncGame，走一遍解析→剥壳→解码
    inner_res = build_response_frame(SYNC_GAME_REQ_SEQ, success)   # [0x03]+seq+Wrapper
    payload = frame_payload(inner_res)
    chk('frame_payload 剥出的负载 ≠ 原始帧', payload != inner_res and len(payload) < len(inner_res),
        'len %d vs %d' % (len(payload), len(inner_res)))
    d3 = decode_res_sync(payload)
    chk('frame_payload 后仍能解出 step = 2', d3['step'] == 2, repr(d3['step']))
    chk('frame_payload 后仍能解出快照手牌 2 张', d3['hand_count'] == 2, repr(d3['hand_count']))
    # 错误响应走同一路径
    inner_err = build_response_frame(SYNC_GAME_REQ_SEQ, fail)
    d4 = decode_res_sync(frame_payload(inner_err))
    chk('frame_payload 后错误码仍可读', d4['error_code'] == 1002, repr(d4['error_code']))
    # 客户端请求帧也一样
    chk('frame_payload 对请求帧同样有效',
        decode_req_sync(frame_payload(frame))['round_id'] == SYNC_GAME_ROUND_ID)

    print('')
    print('自检结果: %s' % ('全部通过' if ok else '有失败项'))
    return 0 if ok else 1


def main():
    if '--selftest' in sys.argv or '-t' in sys.argv:
        return selftest()
    diag = SyncGameDiag()
    try:
        return diag.run()
    except KeyboardInterrupt:
        print('\n已中断')
        return 130


if __name__ == '__main__':
    sys.exit(main())
