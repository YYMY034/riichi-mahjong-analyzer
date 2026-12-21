# -*- coding: utf-8 -*-
"""2026-10-22 22:26~22:40 实盘对局：算法可强化点挖掘

目的：把"推荐牌 + 理由 + 危险度提示"和"实际结果（和了/放铳/副露裁决）"对齐，
找出算法能从中学习/校准的地方。

只读分析，不改任何业务代码。
"""
import json
import re
import os
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPLAY = os.path.join(ROOT, 'logs', 'replay_20261022_224000_game_end.json')


def load_msgs():
    d = json.load(open(REPLAY, encoding='utf-8'))
    out = []
    for e in d['events']:
        msg = (e.get('details') or {}).get('message', '')
        out.append((e['timestamp'], msg))
    return out


def sec(ts):
    return ts[11:19]


def main():
    msgs = load_msgs()

    # ---------- 1. 推荐牌 vs 危险度提示（自相矛盾检测） ----------
    print('=' * 72)
    print('【1】推荐牌被判为危险牌 —— 推荐与危险度的自相矛盾')
    print('=' * 72)
    rec_danger = []
    for ts, m in msgs:
        mm = re.search(r'推荐:\s*([^｜|]+)', m)
        if not mm:
            continue
        rec = mm.group(1).strip()
        dm = re.search(r'🚨\s*危险[：:]\s*(\S+?)\s*正等这张（危险度(\d+)/10）', m)
        if dm:
            who = dm.group(1)
            lvl = int(dm.group(2))
            rec_danger.append((sec(ts), rec, who, lvl, m))
    print(f'  命中 {len(rec_danger)} 次')
    for ts, rec, who, lvl, m in rec_danger:
        print(f'  {ts}  推荐[{rec}]  但{who}正等它（危险度{lvl}/10）')
    if rec_danger:
        print(f'  ⚠️ 其中危险度>=8 的高危：{sum(1 for x in rec_danger if x[3] >= 8)} 次')

    # ---------- 2. 危险度分布 ----------
    print()
    print('=' * 72)
    print('【2】危险度提示的分布（能反映读牌通道是否在动）')
    print('=' * 72)
    lvls = [x[3] for x in rec_danger]
    if lvls:
        print('  危险度取值分布:', dict(sorted(Counter(lvls).items())))
        print('  最高:', max(lvls), ' 最低:', min(lvls))

    # ---------- 3. 副露裁决样本 ----------
    print()
    print('=' * 72)
    print('【3】副露裁决样本（四档覆盖度）')
    print('=' * 72)
    verdicts = defaultdict(list)
    for ts, m in msgs:
        if '碰杠吃机会' not in m:
            continue
        head = m[:60]
        vm = re.search(r'(✅推荐|⚠️不推荐\(仅提醒\)|⚠️谨慎|❌不推荐|🔔\s*([✅⚠️❌])[^\|]*?)\s*可(吃|碰|杠)', m)
        tag = '未分类'
        for k in ['✅推荐', '⚠️谨慎', '❌不推荐', '⚠️不推荐(仅提醒)']:
            if k in m[:120]:
                tag = k
                break
        verdicts[tag].append((sec(ts), m))
    for k, v in sorted(verdicts.items(), key=lambda x: -len(x[1])):
        print(f'  [{k}] {len(v)} 条')

    # ---------- 4. 吃/碰/杠 的分项理由（可学习点） ----------
    print()
    print('=' * 72)
    print('【4】副露理由链的构成（哪些理由被引用得最多）')
    print('=' * 72)
    reasons = Counter()
    for ts, m in msgs:
        if '碰杠吃机会' not in m:
            continue
        for r in re.findall(r'(✅|❌|⚠️|📌)\s*([^|｜]{2,40}?)(?=\s*[|｜]|$)', m):
            txt = r[1].strip()
            if txt:
                reasons[txt] += 1
    for k, v in reasons.most_common(25):
        print(f'  {v:3d}  {k[:44]}')

    # ---------- 5. 立直相关 ----------
    print()
    print('=' * 72)
    print('【5】立直链：权限 / 决策 / 结果')
    print('=' * 72)
    for kw in ['立直', '振听', '里宝']:
        hit = [(sec(ts), m) for ts, m in msgs if kw in m]
        print(f'  --- {kw} ({len(hit)}) ---')
        for ts, m in hit[:8]:
            print('   ', ts, m[:150].replace('\n', ' '))

    # ---------- 6. 和牌结果 ----------
    print()
    print('=' * 72)
    print('【6】和牌/得分结果（正向样本）')
    print('=' * 72)
    for ts, m in msgs:
        if any(k in m for k in ['🎉 我自摸', '🎉 玩家', '🎉 庄家']):
            print('  ', sec(ts), m[:220].replace('\n', ' '))

    # ---------- 7. 副露后打牌建议 vs 实际 ----------
    print()
    print('=' * 72)
    print('【7】"碰完建议打" 与 实际出牌（副露后打牌是否听建议）')
    print('=' * 72)
    for ts, m in msgs:
        sm = re.search(r'🃏\s*碰完建议打:\s*(\S+)', m)
        if sm:
            print(f'  {sec(ts)}  建议打[{sm.group(1)}]  {m[:150]}')

    # ---------- 8. DEFENSE 分区（守门是否频繁介入） ----------
    print()
    print('=' * 72)
    print('【8】防守分区介入频次')
    print('=' * 72)
    cnt = Counter()
    for ts, m in msgs:
        if 'DEFENSE' in m or '防守' in m:
            key = '极端危险档' if '极端危险档' in m else ('立直局面垫后' if '垫后' in m else '其他')
            cnt[key] += 1
    for k, v in cnt.most_common():
        print(f'  {v:3d}  {k}')


if __name__ == '__main__':
    main()
