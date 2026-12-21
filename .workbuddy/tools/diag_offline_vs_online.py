# -*- coding: utf-8 -*-
"""离线 ≡ 在线 对拍：把 25 个百分点的差距拆到具体环节

背景：探针重放 Top1 == 实战 72.4%，而线上审计表 推荐 == 实战 98.1%。差 25pp。
若不查清，后续所有优化都可能优化错对象。本脚本把差距拆成三段：

    A. 状态环节：探针重建的手牌 == 线上日志里的实时手牌？
    B. 算法环节：在**手牌相同**的点上，探针 Top1 == 线上当时的推荐？
    C. 执行环节：线上推荐 == 实战切牌？（= 是否被注入/采纳）

拆完就知道该修哪里：
    A 低  ⇒ 修 replay_to_mjai（手牌/河/宝牌重建）
    B 低  ⇒ 修探针调用方式，或算法版本漂移
    C 低  ⇒ 与算法无关，是注入/时序问题

数据源：
    logs/mjai/*.mjson + *.meta.json   （meta.source = 原始 replay 文件）
    logs/replay_*.json                （details.message 里有实时手牌/推荐/注入）

用法：
    python diag_offline_vs_online.py --probe .workbuddy/tmp/probe_b440.json --limit 20
"""
import argparse
import collections
import difflib
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MJAI = os.path.join(ROOT, 'logs', 'mjai')

HONOR = {'E': 1, 'S': 2, 'W': 3, 'N': 4, 'P': 5, 'F': 6, 'C': 7}
SUIT = {'m': 'man', 'p': 'pin', 's': 'sou'}
SUIT_BACK = {'man': 'm', 'pin': 'p', 'sou': 'sou_'}
CN_HONOR = {'东': 'E', '南': 'S', '西': 'W', '北': 'N', '白': 'P', '发': 'F', '中': 'C'}
CN_SUIT = {'万': 'm', '筒': 'p', '条': 's'}

RE_HAND = re.compile(r'手牌更新:\s*(\d+)张\s*([0-9mpsz ]*)\(回合=(True|False)\)')
RE_REC = re.compile(r'智能分析完成\s*-\s*推荐:\s*([^\｜|]+)')
RE_INJ = re.compile(r'自动出牌：\s*(\S+)\s*已注入')


def canon(tokens):
    """统一规范化：排序后的 token 串（两侧同法，避免排序口径不一致）"""
    return '|'.join(sorted(tokens))


def parse_hand(text):
    """'1359m 24p 125568s 24z' -> ['1m','3m',...]"""
    out = []
    for grp in text.split():
        grp = grp.strip()
        if not grp:
            continue
        suit = grp[-1]
        for ch in grp[:-1]:
            if not ch.isdigit():
                continue
            if suit == 'z':
                v = int(ch)
                if 1 <= v <= 7:
                    out.append({1: 'E', 2: 'S', 3: 'W', 4: 'N',
                                5: 'P', 6: 'F', 7: 'C'}[v])
            else:
                out.append('%s%s' % (ch, suit))
    return out


def parse_handstr(s):
    """探针落盘的紧凑手牌串 -> token 列表
    '1m1s2p2s3m4p5m5s5s6s8s9mNS'（数字牌两位、字牌一位）
    """
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c.isdigit():
            out.append(s[i:i + 2])
            i += 2
        else:
            out.append(c)
            i += 1
    return out


def rec_to_tok(text):
    """'南' / '7筒' / '5万' -> mjson token"""
    text = (text or '').strip()
    if not text:
        return None
    if text in CN_HONOR:
        return CN_HONOR[text]
    m = re.match(r'^(\d)([万筒条])$', text)
    if m:
        return '%s%s' % (m.group(1), CN_SUIT[m.group(2)])
    return None


def load_session(path, cache):
    """-> [{'hand': [...], 'rec': tok, 'inj': tok}]（只取 回合=True 的决策点）"""
    if path in cache:
        return cache[path]
    recs = []
    cur = None
    fp = path if os.path.isabs(path) else os.path.join(ROOT, 'logs', path)
    try:
        d = json.load(io.open(fp, encoding='utf-8'))
    except Exception:
        cache[path] = []
        return []
    for e in d.get('events') or []:
        msg = (e.get('details') or {}).get('message') or ''
        if not msg:
            continue
        m = RE_HAND.search(msg)
        if m:
            if m.group(3) == 'True':
                cur = {'hand': parse_hand(m.group(2)), 'rec': None, 'inj': None}
                recs.append(cur)
            continue
        if cur is None:
            continue
        m = RE_REC.search(msg)
        if m:
            t = rec_to_tok(m.group(1))
            if t:
                cur['rec'] = t          # 同巡多次推荐：以最后一条为准
            continue
        m = RE_INJ.search(msg)
        if m:
            cur['inj'] = rec_to_tok(m.group(1))
    cache[path] = recs
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--probe', required=True)
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()

    probe = json.load(io.open(args.probe, encoding='utf-8'))
    cache = {}

    # 按源会话分组
    by_session = collections.defaultdict(list)
    metas = {}
    for name in sorted(probe):
        mp = os.path.join(MJAI, name + '.meta.json')
        if not os.path.exists(mp):
            continue
        try:
            meta = json.load(io.open(mp, encoding='utf-8'))
        except Exception:
            continue
        src = meta.get('source')
        if not src:
            continue
        metas[name] = meta
        by_session[src].append((meta.get('game', 0), name))

    games = sorted(metas)
    if args.limit:
        games = games[:args.limit]

    st = collections.Counter()
    pairs = []          # (name, idx, live_hand, live_rec, live_inj, my1, my_hand, actual)
    for src, items in by_session.items():
        live = load_session(src, cache)
        if not live:
            continue
        live_keys = [canon(r['hand']) for r in live]
        for gi, name in sorted(items):
            recs = [r for r in probe.get(name) or []
                    if isinstance(r, dict) and not r.get('empty') and r.get('hand')]
            if not recs:
                continue
            # 每局的探针手牌序列 → 在会话序列里做子序列对齐
            mine = [canon(parse_handstr(r['hand'])) for r in recs]
            sm = difflib.SequenceMatcher(a=live_keys, b=mine, autojunk=False)
            for blk in sm.get_matching_blocks():
                for k in range(blk.size):
                    li, mi = blk.a + k, blk.b + k
                    lr, mr = live[li], recs[mi]
                    st['matched'] += 1
                    if lr.get('rec'):
                        st['has_live_rec'] += 1
                        if lr['rec'] == mr.get('my_top1'):
                            st['B_same'] += 1
                        if mr.get('actual') and lr['rec'] == (
                                mr['actual'][:-1] if mr['actual'].endswith('r')
                                else mr['actual']):
                            st['C_live_rec_eq_actual'] += 1
                    pairs.append((name, mi, lr, mr))
            st['games'] += 1

    print('=' * 74)
    print('离线 ≡ 在线 对拍')
    print('=' * 74)
    print('参与对拍：%d 局，按手牌序列对齐成功 %d 个决策点（手牌完全一致才算匹配）'
          % (st['games'], st['matched']))
    if not st['matched']:
        return
    print()
    print('【A 状态环节】按手牌序列对齐 ⇒ 匹配点上手牌 100%% 一致（本对齐口径的定义）')
    print('【B 算法环节】探针 Top1 == 线上当时推荐：%d/%d = %.1f%%'
          % (st['B_same'], st['has_live_rec'],
             st['B_same'] / max(st['has_live_rec'], 1) * 100))
    print('【C 执行环节】线上推荐 == 实战切牌：%d/%d = %.1f%%'
          % (st['C_live_rec_eq_actual'], st['has_live_rec'],
             st['C_live_rec_eq_actual'] / max(st['has_live_rec'], 1) * 100))

    # 差异抽样
    diff = [p for p in pairs if p[2].get('rec') and p[2]['rec'] != p[3].get('my_top1')]
    print('\n探针与线上推荐不一致的样例（最多 10 条）：')
    for name, mi, lr, mr in diff[:10]:
        print('  %-26s #%02d 手牌=%s' % (name, mi,
              ''.join(sorted(lr['hand']))))
        print('      线上推荐=%s  注入=%s  探针Top1=%s  Top3=%s  实战=%s'
              % (lr.get('rec'), lr.get('inj'), mr.get('my_top1'),
                 mr.get('my_top3'), mr.get('actual')))


if __name__ == '__main__':
    main()
