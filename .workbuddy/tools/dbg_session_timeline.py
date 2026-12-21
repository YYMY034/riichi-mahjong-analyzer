# -*- coding: utf-8 -*-
"""重建会话时间线：每手牌的待牌 + 立直裁决 + 自动立直注入 + 我已立直。

用法: python dbg_session_timeline.py <session_json> [--from HH:MM:SS] [--to HH:MM:SS]
"""
import json, re, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dbg_wait_calc import parse_hand, waits_of_13, analyze_14, hand_str

HAND_RE = re.compile(r'手牌更新:\s*(\d+)张\s*([0-9mpsz][0-9mpsz ]*?)\s*\(回合=(\w+)\)')


def load(path):
    d = json.load(open(path, encoding='utf-8'))
    return d['events'], d.get('session_start', '')


def classify(msg):
    """返回 (kind, detail) 或 None。"""
    if '新局开始' in msg:
        return ('NEWGAME', msg[:80])
    if '自动立直：打' in msg and '已注入' in msg:
        return ('AUTO_RIICHI_INJECT', msg[:110])
    if '我已立直' in msg and '听牌形锁定' in msg:
        return ('I_RIICHI', msg[:60])
    if '立直后系统会自动摸切' in msg:
        return ('I_RIICI_NOTE', '')
    if '宣告立直' in msg and '家' in msg:
        return ('OPP_RIICHI', msg[:50])
    m = HAND_RE.search(msg)
    if m:
        n, hand, turn = m.group(1), m.group(2), m.group(3)
        if turn == 'True' and n == '14':
            return ('MYTURN14', hand)
        if turn == 'True' and n == '13':
            return ('MYTURN13', hand)
    if '服务器允许的操作' in msg:
        return ('SRV_OPS', msg[:70])
    if '振听' in msg:
        return ('FURITEN', msg[:90])
    if '快做立直' in msg:
        return ('TOP_BAR', msg[:90])
    if '推荐立直' in msg or '谨慎立直' in msg:
        return ('VERDICT', msg[:130])
    if '排程检查' in msg:
        return ('SCHED_CHK', msg[:80])
    if '未排程自动动作' in msg:
        return ('NOSCHED', msg[:110])
    if '舍弃' in msg or '打出' in msg:
        return ('DISCARD', msg[:70])
    return None


def main():
    path = sys.argv[1]
    t_from = t_to = None
    if '--from' in sys.argv:
        t_from = sys.argv[sys.argv.index('--from') + 1]
    if '--to' in sys.argv:
        t_to = sys.argv[sys.argv.index('--to') + 1]
    ev, sstart = load(path)
    rows = []
    for e in ev:
        msg = (e.get('details') or {}).get('message', '')
        if not msg:
            continue
        t = e['timestamp'][11:19]
        if t_from and t < t_from:
            continue
        if t_to and t > t_to:
            continue
        c = classify(msg)
        if c:
            rows.append((t, c[0], c[1]))
    # 输出
    last_newgame = None
    for t, kind, det in rows:
        if kind == 'NEWGAME':
            print(f'\n########## {t} {det}')
            last_newgame = t
        elif kind == 'MYTURN14':
            r = analyze_14(parse_hand(det))
            if not r:
                print(f'{t} MYTURN14 {det}  ⇒ 未听')
            else:
                print(f'{t} MYTURN14 {det}')
                for tile, w in r:
                    print(f'        切{tile} ⇒ 听 {"/".join(w)}')
        elif kind == 'MYTURN13':
            waits = waits_of_13(parse_hand(det))
            ws = ' '.join(waits) if waits else '(未听)'
            print(f'{t} MYTURN13 {det}  待牌: {ws}')
        elif kind in ('AUTO_RIICHI_INJECT', 'I_RIICHI', 'I_RIICHI_NOTE', 'OPP_RIICHI',
                      'SRV_OPS', 'FURITEN', 'TOP_BAR', 'VERDICT', 'NOSCHED'):
            print(f'{t} {kind:18s} {det}')


if __name__ == '__main__':
    main()
