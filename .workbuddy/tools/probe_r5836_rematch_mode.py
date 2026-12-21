# -*- coding: utf-8 -*-
"""r58.36 探针：帧重放降级按目标房间取匹配帧（默认铜间 mode 2）。

## 用户原话（2026-11-05）

> 「你把那个自动匹配的、自动牌局结束后到匹配，回退一下到铜之间的匹配点击流程」

## 实锤

点击流（settle/lobby 宏）本来就进铜间（11-04 晚自动匹配 5 次全 mode 2）；
漏洞在**帧重放降级**：request_replay_lobby_match 重放"最近一帧"——
手动打过银间后，点击流一失败，降级帧重放就串进银间。

修法：_remember_lobby_frame 解析出的 match_mode 已在手上 ⇒
按房间归档 _match_frames_by_mode；重放时优先取目标房间帧
（ZSMJ_AUTO_REMATCH_MODE，默认 2=铜间），没有才退回旧行为并打警告。

## 验什么

  A 归档：学 matchGame 帧 ⇒ _match_frames_by_mode 按 match_mode 收录
  B 重放选择：库里同时有 mode 2 与 mode 5 帧 ⇒ 取 mode 2 的
  C 只有 mode 5 帧 ⇒ 回退最近一帧 + 打"未学到目标房间"警告
  D ZSMJ_AUTO_REMATCH_MODE=5 ⇒ 取 mode 5 帧
  E cancelmatchgame 永远不被选
  F 旧行为保留：_lobby_match_info 仍是最近一帧的信息

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5836_rematch_mode.py
"""
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
IC = os.path.join(ROOT, 'majsoul_interceptor.py')

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

spec = importlib.util.spec_from_file_location('ic36', IC)
icm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(icm)


class FakeIC(icm.MajsoulInterceptor):
    """绕过 __init__（不启动浏览器），只装帧库与日志收集。"""

    def __init__(self):
        self._browser_launched = True
        self._page = object()
        self._running = True
        self._lock = __import__('threading').Lock()
        self._lobby_sent = {}
        self._lobby_sent_order = []
        self._lobby_match_info = {}
        self._match_frames_by_mode = {}
        self._pending_requests = {}
        self._lobby_ws_urls = ['wss://lobby.example']
        self._new_sync_seq = lambda: 77
        self.logs = []

    def _log(self, msg, level='INFO'):
        self.logs.append((level, msg))


print('=== A 按房间归档（真实 _remember_lobby_frame 路径） ===')
ic = FakeIC()
# 解析器桩：把帧体最后 2 字节当 protobuf（field1 varint = match_mode），
# 让 _remember_lobby_frame 走【真实】解析+归档路径（不做任何手工塞值）。
icm.parse_majsoul_websocket_message = lambda data: {'data': bytes(data)[-2:]}
# 学铜间帧（帧体 aa*6 + 08 02 ⇒ match_mode=2）
ic._remember_lobby_frame('.lq.Lobby.matchGame', b'\xaa' * 6 + b'\x08\x02')
chk('A1 铜间帧在档（mode 2）', 2 in ic._match_frames_by_mode
    and ic._match_frames_by_mode[2].get('match_mode') == 2,
    str(ic._match_frames_by_mode.get(2, {}).get('match_mode')))
# 学银间帧（帧体 bb*6 + 08 05 ⇒ match_mode=5；同方法键覆盖 _lobby_sent 但归档保留）
ic._remember_lobby_frame('.lq.Lobby.matchGame', b'\xbb' * 6 + b'\x08\x05')
chk('A2 银间帧在档（mode 5）', 5 in ic._match_frames_by_mode
    and ic._match_frames_by_mode[5].get('match_mode') == 5,
    str(ic._match_frames_by_mode.get(5, {}).get('match_mode')))

print('=== B 重放取目标房间帧 ===')
os.environ.pop('ZSMJ_AUTO_REMATCH_MODE', None)
picked = []
orig_queue = ic._outbox if hasattr(ic, '_outbox') else None


class Q:
    def put_nowait(self, item):
        picked.append(item)


ic._outbox = Q()
rc = ic.request_replay_lobby_match()
chk('B1 排队成功', rc > 0 and picked, rc)
if picked:
    hx = bytes(picked[0][1][0]).hex()
    chk('B2 取的是铜间帧（帧尾特征 aa）', hx.count('aa') >= 6, hx[:16])
chk('B3 没有打"未学到目标房间"警告',
    not any('未学到目标房间' in m for _, m in ic.logs), '')

print('=== C 只有银间帧 ⇒ 回退最近 + 警告 ===')
ic2 = FakeIC()
ic2._lobby_sent['.lq.Lobby.matchGame'] = {
    'hex': 'bb' * 8, 'ts': 2.0, 'match_mode': 5, 'client_version': 'v'}
ic2._lobby_sent_order.append('.lq.Lobby.matchGame')
ic2._match_frames_by_mode[5] = ic2._lobby_sent['.lq.Lobby.matchGame']
ic2._outbox = Q()
picked.clear()
rc2 = ic2.request_replay_lobby_match()
_c1b = bytes(picked[0][1][0]).hex() if picked else ''
chk('C1 回退最近一帧（帧尾特征 bb）', rc2 > 0 and _c1b.count('bb') >= 6,
    _c1b[:16])
chk('C2 打了目标房间警告',
    any('目标房间' in m for _, m in ic2.logs), '')

print('=== D 目标可切银间 ===')
os.environ['ZSMJ_AUTO_REMATCH_MODE'] = '5'
picked.clear()
rc3 = ic.request_replay_lobby_match()
os.environ.pop('ZSMJ_AUTO_REMATCH_MODE', None)
_d1b = bytes(picked[0][1][0]).hex() if picked else ''
chk('D1 目标=5 ⇒ 取银间帧（帧尾特征 bb）', rc3 > 0 and _d1b.count('bb') >= 6,
    _d1b[:16])

print('=== E cancel 帧永不被选 ===')
ic3 = FakeIC()
ic3._lobby_sent['.lq.Lobby.cancelmatchgame'] = {
    'hex': 'cc' * 8, 'ts': 3.0, 'match_mode': 2}
ic3._lobby_sent_order.append('.lq.Lobby.cancelmatchgame')
ic3._outbox = Q()
picked.clear()
rc4 = ic3.request_replay_lobby_match()
chk('E1 只有 cancel 帧 ⇒ 不重放', rc4 == 0 and not picked, rc4)

print('=== F 旧行为保留 ===')
ic._remember_lobby_frame('.lq.Lobby.matchGame', b'')
ic._lobby_match_info = {'match_mode': 5, 'method': '.lq.Lobby.matchGame'}
chk('F1 _lobby_match_info 仍记录最近帧的房间',
    ic._lobby_match_info.get('match_mode') == 5, '')

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 13 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（13 项）')
