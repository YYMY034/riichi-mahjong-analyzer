# -*- coding: utf-8 -*-
"""r57.86 探针：对局中途启动时座位校正（手牌恒为 13 张的根因）

用户 2026-10-31 16:46：「为啥没法自动分析了」

## 现象链（实盘日志取证）

  16:39:55 上一半庄结束 → 16:41:32 重启程序 → 16:42:38 匹配新半庄
  → 16:43 起 `[PLAY]`/`[TRACE]`/`[DEFENSE]`/`[UKEIRE]` **全部归零**
  → 只剩 `[LAYOUT]`/`[WAIT]`/`[NOSCHED]`（不依赖"我的手牌"）
  → 9 次 syncGame 回放，手牌**恒为 13 张**（3n+1 = 待摸牌态）
  → `show_result` 走「⏳ 待摸牌」分支直接 return
  ⇒ 分析链路根本不启动。

## 根因

摸牌要 `seat == self.my_seat` 才进 `current_hand`。
对局中途启动时漏收 `ActionNewRound`（那一刻 WS 钩子还没装好），
new_round 的「东1局释放座位锁定」没执行 ⇒ `my_seat` 停在**上一半庄**的座位；
之后每次 syncGame 回放又因 `_in_restore=True` 被禁止释放（那是对的）
⇒ 座位永远纠正不回来 ⇒ 我的摸牌全被当成"别家摸牌"丢弃。

## 修复

回放前**无条件**用 actions 里「唯一带牌摸牌者」校正座位；
但快照的 `index_player` 是服务器权威，有它就不覆盖。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

import majsoul_interceptor as MI

C = MI.MajsoulGameStateExtractor
SNIFF = MI._sniff_my_seat_from_actions

_ok = 0
_tot = 0


def ck(name, cond, extra=''):
    global _ok, _tot
    _tot += 1
    if cond:
        _ok += 1
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f'  {extra}' if extra else ''))


# ---------------- 极简 protobuf 编码 ----------------
def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _tag(field, wire):
    return _varint((field << 3) | wire)


def _pb_uint(field, val):
    return _tag(field, 0) + _varint(int(val))


def _pb_str(field, s):
    b = s.encode('utf-8') if isinstance(s, str) else bytes(s)
    return _tag(field, 2) + _varint(len(b)) + b


def make_action(name, inner=b''):
    """构造一条 ActionPrototype：field2=name, field3=data"""
    return _pb_str(2, name) + (_pb_str(3, inner) if inner else b'')


def make_deal(seat, tile=''):
    """构造 ActionDealTile：field1=seat, field2=tile"""
    inner = _pb_uint(1, seat)
    if tile:
        inner += _pb_str(2, tile)
    return make_action('ActionDealTile', inner)


def make_sync(actions, snapshot=None):
    return {
        'type': 'sync',
        'game_restore': {
            'actions': list(actions),
            'snapshot': snapshot or {},
        },
    }


def main():
    print('=' * 72)
    print('r57.86 探针：对局中途启动的座位校正')
    print('=' * 72)

    # ---------- T1 _sniff_my_seat_from_actions ----------
    print('\n--- T1 座位嗅探判据 ---')
    ck('T1.1 单条带牌摸牌 seat=2 ⇒ 2',
       SNIFF([make_deal(2, '5p')]) == 2)
    ck('T1.2 单条无牌摸牌 ⇒ None',
       SNIFF([make_deal(1, '')]) is None)
    ck('T1.3 先无牌后带牌 ⇒ 取带牌那条的 seat',
       SNIFF([make_deal(0, ''), make_deal(3, '1s')]) == 3)
    ck('T1.4 多条带牌 ⇒ 取第一条',
       SNIFF([make_deal(1, '2m'), make_deal(2, '3p')]) == 1)
    ck('T1.5 空 actions ⇒ None', SNIFF([]) is None)
    ck('T1.6 非 bytes 元素被跳过',
       SNIFF(['not-bytes', make_deal(2, '5p')]) == 2)

    # ---------- T2 sync 分支座位校正（核心） ----------
    print('\n--- T2 sync 时校正残留座位 ---')
    g = C()
    g.my_seat = 2                 # 模拟上一半庄的残留值
    g.my_seat_confirmed = True
    g.game_initialized = True
    logs = []
    g.log_callback = lambda m: logs.append(str(m))
    acts = [make_deal(0, ''), make_deal(0, '5p'), make_deal(1, '')]
    try:
        g.process_message(make_sync(acts))
    except Exception as e:
        print(f'    （process_message 抛异常，已记录: {type(e).__name__}: {e}）')
    ck('T2.1 my_seat 由残留 2 修正为 0', g.my_seat == 0, f'= {g.my_seat}')
    ck('T2.2 修正后仍保持已锁定', g.my_seat_confirmed is True)
    ck('T2.3 打了「座位修正」告警',
       any('座位修正' in m for m in logs),
       next((m for m in logs if '座位修正' in m), '')[:80])

    # ---------- T3 快照权威优先 ----------
    print('\n--- T3 快照 index_player 优先，不被 sniff 覆盖 ---')
    g3 = C()
    g3.my_seat = 2
    g3.my_seat_confirmed = True
    g3.log_callback = lambda m: None
    snap = {'index_player': 3, 'chang': 0, 'ju': 0, 'players': [], 'hands': []}
    try:
        g3.process_message(make_sync([make_deal(0, '5p')], snapshot=snap))
    except Exception as e:
        print(f'    （异常: {type(e).__name__}: {e}）')
    ck('T3.1 用快照的 3，不用 actions 的 0', g3.my_seat == 3, f'= {g3.my_seat}')

    # ---------- T4 无带牌摸牌时不动 ----------
    print('\n--- T4 没有带牌摸牌 ⇒ 不瞎改 ---')
    g4 = C()
    g4.my_seat = 1
    g4.my_seat_confirmed = True
    g4.log_callback = lambda m: None
    try:
        g4.process_message(make_sync([make_deal(0, ''), make_deal(2, '')]))
    except Exception:
        pass
    ck('T4.1 my_seat 保持 1（无判据不覆盖）', g4.my_seat == 1, f'= {g4.my_seat}')

    # ---------- T5 现场复现：残留座位导致手牌不加 ----------
    print('\n--- T5 现场复现：座位错 ⇒ 摸牌丢弃 ---')
    g5 = C()
    g5.my_seat = 2
    g5.my_seat_confirmed = True
    g5.current_hand = ['1m'] * 13
    g5.log_callback = lambda m: None
    # 我实际坐 0 号，摸到 5p
    g5.process_message({'type': 'deal', 'seat': 0, 'tile': '5p'})
    ck('T5.1 座位错时手牌仍是 13 张（复现 bug）',
       len(g5.current_hand) == 13, f'= {len(g5.current_hand)}')
    # 校正后应能加上
    g5.my_seat = 0
    g5.process_message({'type': 'deal', 'seat': 0, 'tile': '5p'})
    ck('T5.2 座位修正后手牌变 14 张',
       len(g5.current_hand) == 14, f'= {len(g5.current_hand)}')

    # ---------- T6 源码在位 ----------
    print('\n--- T6 源码 ---')
    src = open(os.path.join(ROOT, 'majsoul_interceptor.py'),
               encoding='utf-8').read()
    ck('T6.1 无条件嗅探（不再受 my_seat_confirmed 限制）',
       '_seat_sniff = _sniff_my_seat_from_actions(actions)' in src)
    ck('T6.2 快照权威判定在位',
       "_snap_has_seat = isinstance((snap or {}).get('index_player'), int)" in src)
    ck('T6.3 修正时打 WARNING 留痕',
       '座位修正: my_seat' in src)
    ck('T6.4 摸牌诊断日志在位',
       '摸牌诊断: seat=' in src)
    ck('T6.5 旧的「仅未确认才嗅探」已被替换',
       'if not self.my_seat_confirmed:\n                    seat = _sniff_my_seat_from_actions'
       not in src)

    print('-' * 72)
    print(f'结果: {_ok}/{_tot} PASS')
    return 0 if _ok == _tot else 1


if __name__ == '__main__':
    sys.exit(main())
