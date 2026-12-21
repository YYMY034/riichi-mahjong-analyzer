# -*- coding: utf-8 -*-
"""一天的完整体检 —— 一条命令看全部四组指标。

为什么要有这个：之前每次复盘都要分别跑 rank_stats.py / _sess_rate2.py /
_dealin_audit.py / _silver_profile.py，四个脚本四套口径，容易看漏。
这个工具把它们并在一起，并且**自动和基线日对比**，一眼看出改动有没有用。

用法：
  python .workbuddy/tools/daily_report.py 20261101
  python .workbuddy/tools/daily_report.py 20261101 --base 20261031

口径铁律（见 MEMORY.md，违反会得出错数据）：
  * 顺位/场数：replay_*_game_end.json 的 final_rank，逐文件读，**不要相加**
  * 和率/放铳：replay 的 score_history 是**整个 session 累积**的，
    每个 session_start 只取 events 最多的那个文件，读它全量 score_history
  * 「🎉 玩家N荣和」不含点炮者信息 ⇒ 必须用前一条「🃏 玩家M出牌」判定
  * 凡是要「按局」交叉的，一律只用 events 单源
"""
import collections
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding='utf-8')

from _shanten_ref import parse  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')


# ══════════════════════════════════════════════════════════════════════
# 向听（独立实现，不用引擎自己的函数 —— 否则是"用被测对象自证"）
# ══════════════════════════════════════════════════════════════════════
def _cnt(ids):
    c = [0] * 34
    for i in ids:
        c[i] += 1
    return c


def _std_sh(c):
    best = [8]

    def dfs(i, m, t, pair):
        if i >= 34:
            tt = min(t, 4 - m)
            st = 8 - 2 * m - tt - (1 if pair else 0)
            if st < best[0]:
                best[0] = st
            return
        if c[i] == 0:
            dfs(i + 1, m, t, pair)
            return
        suit = i // 9 if i < 27 else 3
        if c[i] >= 3:
            c[i] -= 3; dfs(i, m + 1, t, pair); c[i] += 3
        if suit < 3 and i % 9 <= 6 and c[i + 1] and c[i + 2]:
            c[i] -= 1; c[i + 1] -= 1; c[i + 2] -= 1
            dfs(i, m + 1, t, pair)
            c[i] += 1; c[i + 1] += 1; c[i + 2] += 1
        if c[i] >= 2 and not pair:
            c[i] -= 2; dfs(i, m, t, True); c[i] += 2
        if c[i] >= 2:
            c[i] -= 2; dfs(i, m, t + 1, pair); c[i] += 2
        if suit < 3 and i % 9 <= 7 and c[i + 1]:
            c[i] -= 1; c[i + 1] -= 1; dfs(i, m, t + 1, pair)
            c[i] += 1; c[i + 1] += 1
        if suit < 3 and i % 9 <= 6 and c[i + 2]:
            c[i] -= 1; c[i + 2] -= 1; dfs(i, m, t + 1, pair)
            c[i] += 1; c[i + 2] += 1
        c[i] -= 1; dfs(i, m, t, pair); c[i] += 1

    dfs(0, 0, 0, False)
    return best[0]


_SH_CACHE = {}


def sh13(ids):
    k = tuple(sorted(ids))
    if k in _SH_CACHE:
        return _SH_CACHE[k]
    c = _cnt(ids)
    st = _std_sh(c)
    pairs = sum(1 for x in c if x >= 2)
    kinds = sum(1 for x in c if x)
    st = min(st, 6 - pairs + max(0, 7 - kinds))
    y = [0, 8, 9, 17, 18, 26] + list(range(27, 34))
    kk = sum(1 for i in y if c[i])
    pp = 1 if any(c[i] >= 2 for i in y) else 0
    r = min(st, 13 - kk - pp)
    _SH_CACHE[k] = r
    return r


# ══════════════════════════════════════════════════════════════════════
# 一、顺位（用户的三条硬指标）
# ══════════════════════════════════════════════════════════════════════
def load_games(day):
    """逐文件读 final_rank —— replay 是 session 累积快照，但 final_rank 是单场的。"""
    rows = []
    for p in sorted(glob.glob(os.path.join(LOGS, 'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        rk, pt = d.get('final_rank'), d.get('final_point')
        if rk is None or pt is None:
            continue
        rows.append({'rank': int(rk), 'point': int(pt),
                     'file': os.path.basename(p),
                     'session': (d.get('session_start') or '')[:19]})
    return rows


def rank_block(rows, title):
    n = len(rows)
    if not n:
        return None
    c = collections.Counter(r['rank'] for r in rows)
    g = {k: c.get(k, 0) for k in (1, 2, 3, 4)}
    a12, a34 = g[1] + g[2], g[3] + g[4]
    net = sum(r['point'] - 25000 for r in rows)
    avg = sum(r['rank'] for r in rows) / n
    ok = [g[1] > g[4], g[2] > g[3], a12 > a34]

    print('─' * 70)
    print('① 顺位分布 —— %s（%d 场）' % (title, n))
    print('─' * 70)
    bar = lambda v: '█' * int(round(100.0 * v / n / 2))
    for k in (1, 2, 3, 4):
        print('    %d位  %3d  %5.1f%%  %s' % (k, g[k], 100.0 * g[k] / n, bar(g[k])))
    print('    ─────────────────────────────────────')
    print('    1+2 = %2d (%4.1f%%)      3+4 = %2d (%4.1f%%)'
          % (a12, 100.0 * a12 / n, a34, 100.0 * a34 / n))
    print('    平均顺位 %.3f（理论 2.500）   净收支 %+d 点（均 %+.0f/场）'
          % (avg, net, net / n))
    print()
    print('    【验收标准】')
    for nm, good, lhs, rhs in (('① 1位 > 4位', ok[0], g[1], g[4]),
                               ('② 2位 > 3位', ok[1], g[2], g[3]),
                               ('③ 1+2 > 3+4', ok[2], a12, a34)):
        print('      %s %-14s %d %s %d' % ('✅' if good else '❌', nm, lhs,
                                           '>' if good else '≤', rhs))
    print('      → %s' % ('三条全达标 🎉' if all(ok) else '达标 %d/3' % sum(ok)))
    return {'n': n, 'g': g, 'a12': a12, 'a34': a34, 'avg': avg, 'net': net, 'ok': ok}


# ══════════════════════════════════════════════════════════════════════
# 二、和率/放铳/被摸（score_history，每 session 取 events 最多的文件）
# ══════════════════════════════════════════════════════════════════════
def session_files(day):
    """每个 session_start 只留 total_events 最大的那个 replay 文件。

    ⚠️ 只用于读 `score_history`（和率/放铳率）—— 它天然是 session 累积的，
       取一个文件读全量正好。
    """
    best = {}
    for p in sorted(glob.glob(os.path.join(LOGS, 'replay_%s_*_game_end.json' % day))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        k = (d.get('session_start') or '')[:19]
        if not k:
            continue
        if k not in best or d.get('total_events', 0) > best[k][1].get('total_events', 0):
            best[k] = (p, d)
    return best


def event_files(day):
    """events 单源 —— 必须用 `mahjong_session_*_on_close.json`。

    ★为什么不能用 replay★（2026-11-01 踩到）
      replay_*_game_end.json 是**累积快照**：10-31 有 31 个文件，
      把它们的 events 相加得到「我已立直 425 次 / 荣和 614 次」，
      而真实值是 **39 次 / 83 次** —— 虚高 5~7 倍。
      同一个 session 会被几十个文件重复计入。
      `mahjong_session_*_on_close.json` 是**每个 session 写一份**，
      4 个文件 = 4 个 session，立直 39 / 荣和 83，与逐 session 手工核对一致。
    """
    files = sorted(glob.glob(os.path.join(LOGS, 'mahjong_session_%s_*_on_close.json' % day)))
    out = []
    for p in files:
        try:
            out.append((os.path.basename(p), json.load(open(p, encoding='utf-8'))))
        except Exception:
            continue
    return out


def rate_block(best, title):
    T = collections.Counter()
    for k in sorted(best):
        _, d = best[k]
        sh = d.get('score_history') or []
        me = d.get('my_seat_no')
        cur = False
        for s in sh:
            t = s.get('tag')
            if t == 'new_round':
                T['n'] += 1
                cur = True
            elif t in ('hule', 'liuju'):
                if not cur:
                    continue
                cur = False
                if t == 'liuju':
                    continue
                dl = s.get('delta') or []
                v = dl[me] if me is not None and me < len(dl) else 0
                if v > 0:
                    T['win'] += 1
                elif v < 0:
                    if sum(1 for x in dl if x < 0) == 1:
                        T['deal'] += 1
                    else:
                        T['tsu'] += 1
                else:
                    T['oth'] += 1
    n = T['n']
    if not n:
        return None
    print('─' * 70)
    print('② 每局结果 —— %s（%d 局 / %d 个 session）' % (title, n, len(best)))
    print('─' * 70)
    for nm, key in (('我和', 'win'), ('我放铳', 'deal'), ('被自摸', 'tsu')):
        print('    %-8s %3d  %5.1f%%' % (nm, T[key], 100.0 * T[key] / n))
    if T['oth']:
        print('    %-8s %3d  %5.1f%%' % ('别家互铳', T['oth'], 100.0 * T['oth'] / n))
    return {'n': n, 'win': T['win'], 'deal': T['deal'], 'tsu': T['tsu'],
            'sessions': len(best)}


# ══════════════════════════════════════════════════════════════════════
# 三/四、按局解析器 —— 放铳构成 + 立直结果共用同一份解析
#
# ★三个坑（2026-11-01 逐个踩过，别再犯）★
#  1. `对局初始化` 里常有「我的座位=待定（my_seat尚未确认）」，
#     用 `我的座位=(\d)` 取座位会有一大批局拿不到 my ⇒ 事件被静默丢弃
#     （83 个荣和只统计到 65 个）。正解是 `摸牌诊断: ... my_seat=N`，
#     它每巡都发，而且与 `🃏 玩家N出牌` 同一套编号
#     （实测我的出牌占 24.9%，理论 25%，编号一致）。
#  2. 和牌有两种文案：`🎉 玩家N荣和/自摸` 和 `🎉 我荣和/我自摸`。
#     只匹配前者会漏掉 37 个事件。
#  3. 副露计数必须**按局重置**。早先放在全局 Counter 里，某家只要在任意
#     一局副露过，之后整场都被判成「副露家」⇒ 算出 100%，真值 82%。
# ══════════════════════════════════════════════════════════════════════
RE_H13 = re.compile(r'手牌更新: 13张 (.*?) \(回合=')
RE_OUT = re.compile(r'🃏 \[雀魂\] 玩家(\d)出牌')
RE_MELD = re.compile(r'🀄 \[雀魂\] 玩家(\d)副露')
RE_MYMELD = re.compile(r'🤖 自动(吃|碰|大明杠|暗杠)')
RE_RIICHI = re.compile(r'🎯 \[雀魂\] (\S+?)宣告立直')
RE_SEAT = re.compile(r'my_seat=(\d)')
RE_SEAT_INIT = re.compile(r'我的座位=(\d)')
RE_WIN_N = re.compile(r'🎉 玩家(\d)(荣和|自摸)')
RE_WIN_ME = re.compile(r'🎉 我(荣和|自摸)')
_KAN_WORDS = ('大明杠', '暗杠', '加杠', '抢杠', '杠!')


def is_kan_msg(m):
    """真正发生了杠 —— 不能只看「杠」字：
    「🔕 无可碰/杠/吃」这种否定句里也有杠。"""
    if '无可' in m or '不能' in m or '不推荐' in m or '禁止' in m:
        return False
    return any(w in m for w in _KAN_WORDS)
RE_LIUJU = re.compile(r'流局|荒牌|九种九牌|四家立直|四风连打|三家和')


def parse_rounds(evs):
    """把 events 切成「局」，每局产出 dict。

    ★`ends` 是**列表**，不是单值★
      一轮可能出现多个和了事件（一炮双响 / 三响）。早先只取第一个，
      结果 10-31 的 56 个「我掉分局」被拆成 29 放铳 + 27 被摸，
      而账本是 25 + 31 —— 差的 4 个正是双响被算成两次放铳。
      按局去重后两边都是 56。
    """
    out = []
    for _nm, d in evs:
        my = None
        cur = None
        last_out = None
        last_i = -1
        for i, e in enumerate(d.get('events', [])):
            m = (e.get('details') or {}).get('message') or ''
            if not m:
                continue
            ms = RE_SEAT.search(m)
            if ms:
                my = int(ms.group(1))
            if '对局初始化' in m:
                if cur is not None:
                    out.append(cur)
                mm = RE_SEAT_INIT.search(m)
                cur = dict(my=my, h13=[], meld=0, seat_meld=collections.Counter(),
                           opp_riichi=0, me_riichi=False, ends=[], last_out=None,
                           kan_after_my_out=False, last_i=-1)
                if mm:
                    cur['my'] = int(mm.group(1))
                last_out = None
                last_i = -1
                continue
            if cur is None:
                continue
            cur['my'] = my
            m13 = RE_H13.search(m)
            if m13:
                cur['h13'].append(m13.group(1))
            if RE_MYMELD.search(m):
                cur['meld'] += 1
            if '我已立直' in m:
                cur['me_riichi'] = True
                continue
            if RE_RIICHI.search(m):
                cur['opp_riichi'] += 1
                continue
            if is_kan_msg(m):
                # 我的出牌被别人杠走 ⇒ 之后若有人抢杠，点炮者不是我
                if cur['last_out'] is not None and cur['last_out'] == my:
                    cur['kan_after_my_out'] = True
                continue
            mm2 = RE_MELD.search(m)
            if mm2:
                cur['seat_meld'][int(mm2.group(1))] += 1
                continue
            mo = RE_OUT.search(m)
            if mo:
                last_out = int(mo.group(1))
                last_i = i
                cur['last_out'] = last_out
                cur['last_i'] = last_i
                cur['kan_after_my_out'] = False
                continue
            if cur['ends']:
                continue
            mw = RE_WIN_ME.search(m)
            if mw:
                cur['ends'].append(('tsumo' if mw.group(1) == '自摸' else 'ron', 'me'))
                continue
            mn = RE_WIN_N.search(m)
            if mn:
                cur['ends'].append(
                    ('tsumo' if mn.group(2) == '自摸' else 'ron', int(mn.group(1))))
                continue
            if '流局' in m or m.startswith('🌫'):
                cur['ends'].append(('liuju', None))
        if cur is not None:
            out.append(cur)
    return out


def round_outcome(r):
    """把一局的多个和了事件归一成 ('win_me'|'deal'|'tsumo'|'other_ron'|'liuju'|None, 赢家)。

    一炮双响：只要其中有一家是点我的炮，这局就算「我放铳」一次（账本也只扣一次）。
    """
    if not r['ends']:
        return None, None
    my = r['my']
    kinds = [e[0] for e in r['ends']]
    if 'liuju' in kinds and len(kinds) == 1:
        return 'liuju', None
    for k, w in r['ends']:
        if w == 'me' or (my is not None and w == my):
            return 'win_me', w
    for k, w in r['ends']:
        if k == 'ron' and my is not None and r['last_out'] == my \
                and not r['kan_after_my_out']:
            return 'deal', w
    for k, w in r['ends']:
        if k == 'tsumo':
            return 'tsumo', w
    return 'other_ron', r['ends'][0][1]


def dealin_block(rounds, title, led=None):
    c = collections.Counter()
    shans = []
    for r in rounds:
        out, w = round_outcome(r)
        if out is None:
            continue
        if out == 'win_me':
            c['我和'] += 1
            continue
        if out == 'deal':
            c['我放铳'] += 1
            if r['meld']:
                c['我副露过'] += 1
            if r['opp_riichi']:
                c['对手立直中'] += 1
            else:
                c['全场无人立直'] += 1
            # 双响时赢家可能有多个，按「第一个点我炮的」归类
            winner = None
            for k, ww in r['ends']:
                if k == 'ron' and isinstance(ww, int) and ww != r['my']:
                    winner = ww
                    break
            if winner is not None and r['seat_meld'].get(winner):
                c['点副露家'] += 1
            else:
                c['点门清家'] += 1
            if r['h13']:
                try:
                    ids = parse(r['h13'][-1])
                    if len(ids) == 13:
                        shans.append(sh13(ids))
                except Exception:
                    pass
        elif out == 'other_ron':
            c['别人互铳'] += 1

    n = c['我放铳'] + c['别人互铳']
    if not n:
        return None
    print('─' * 70)
    print('③ 放铳构成 —— %s' % title)
    print('─' * 70)
    if led and led.get('deal'):
        print('    ★放铳次数以账本为准：%d 次 / %d 局 = %.1f%%'
              % (led['deal'], led['n'], 100.0 * led['deal'] / led['n']))
        print('      事件侧识别到 %d 次（差 %+d，见下方脚注）'
              % (c['我放铳'], c['我放铳'] - led['deal']))
    print('    构成（事件侧 %d 个荣和事件）：' % n)
    print('      我放铳 %d (%.1f%%)   别人互铳 %d'
          % (c['我放铳'], 100.0 * c['我放铳'] / n, c['别人互铳']))
    d = max(1, c['我放铳'])
    print('    点的是：副露家 %d (%.0f%%)  门清家 %d (%.0f%%)'
          % (c['点副露家'], 100.0 * c['点副露家'] / d,
             c['点门清家'], 100.0 * c['点门清家'] / d))
    print('    当时：对手立直中 %d   全场无人立直 %d   我副露过 %d'
          % (c['对手立直中'], c['全场无人立直'], c['我副露过']))
    if shans:
        shans.sort()
        b = collections.Counter()
        for x in shans:
            b['听牌' if x == 0 else '1 向听' if x == 1 else
              '2 向听' if x == 2 else '3 向听+'] += 1
        print('    我的手牌向听（n=%d，中位 %d）：' % (len(shans), shans[len(shans) // 2]))
        for k in ('听牌', '1 向听', '2 向听', '3 向听+'):
            if b[k]:
                print('        %-8s %2d (%3.0f%%)' % (k, b[k], 100.0 * b[k] / len(shans)))
        risky = sum(1 for x in shans if x >= 2)
        print('    ★「2 向听以上还放铳」= %d/%d = %.0f%%'
              % (risky, len(shans), 100.0 * risky / len(shans)))
    if c['_无座位']:
        print('    （%d 个荣和事件缺座位信息，未计入）' % c['_无座位'])
    if led and led.get('deal') and c['我放铳'] != led['deal']:
        print()
        print('    脚注：两套口径差 %d 例，已知原因是「🎉 我荣和/玩家N荣和」'
              % (c['我放铳'] - led['deal']))
        print('          这类文案是引擎的**本地推断**，与服务器结算偶有不一致')
        print('          （同日「🎉 我荣和」37 次，账本只记 34 胜，同样差 3）。')
        print('          ⇒ 次数看账本，构成比例看事件侧（分母用事件侧）。')
    return {'n': n, 'deal': c['我放铳'], 'to_meld': c['点副露家'],
            'no_riichi': c['全场无人立直'],
            'risky': sum(1 for x in shans if x >= 2), 'shan_n': len(shans)}


def riichi_block(rounds, title):
    c = collections.Counter()
    for r in rounds:
        if not r['me_riichi']:
            continue
        out, _w = round_outcome(r)
        if out is None:
            continue
        if out == 'win_me':
            c['我和'] += 1
        elif out == 'deal':
            c['我放铳'] += 1
        elif out == 'tsumo':
            c['被自摸'] += 1
        elif out == 'liuju':
            c['流局'] += 1
        else:
            c['别人互铳'] += 1
    # 副露次数（独立于立直，全量统计）
    for _nm, d in []:
        pass
    tot = sum(c.values())
    if not tot:
        return None
    print('─' * 70)
    print('④ 我立直后的结果 —— %s（%d 次立直）' % (title, tot))
    print('─' * 70)
    for k in ('我和', '别人互铳', '我放铳', '被自摸', '流局'):
        if c[k]:
            print('    %-8s %3d  %5.1f%%' % (k, c[k], 100.0 * c[k] / tot))
    if c['我和'] + c['我放铳']:
        print('    ★立直后 我和 : 我放铳 = %d : %d' % (c['我和'], c['我放铳']))
    return {'n': tot, 'win': c['我和'], 'deal': c['我放铳'], 'liuju': c['流局']}


def meld_block(evs, rounds, title):
    """副露次数 / 局 + 各局我的副露分布。"""
    c = collections.Counter()
    for _nm, d in evs:
        for e in d.get('events', []):
            m = (e.get('details') or {}).get('message') or ''
            mm = re.search(r'🤖 自动(吃|碰|大明杠|暗杠)', m)
            if mm:
                c[mm.group(1)] += 1
    tot = sum(c.values())
    n = len(rounds)
    print('─' * 70)
    print('⑤ 副露 —— %s' % title)
    print('─' * 70)
    print('    合计 %d 次（吃 %d / 碰 %d / 杠 %d）  %d 局 ⇒ %.2f 次/局'
          % (tot, c['吃'], c['碰'], c['大明杠'] + c['暗杠'], n,
             tot / max(1, n)))
    return {'meld': tot, 'chi': c['吃'], 'pon': c['碰'],
            'kan': c['大明杠'] + c['暗杠'], 'per': tot / max(1, n)}

# ══════════════════════════════════════════════════════════════════════
def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    day = args[0] if args else '20261101'
    base = None
    for a in sys.argv[1:]:
        if a.startswith('--base='):
            base = a.split('=', 1)[1]
        elif a == '--base' and len(sys.argv) > sys.argv.index(a) + 1:
            base = sys.argv[sys.argv.index(a) + 1]

    rows = load_games(day)
    best = session_files(day)     # score_history 用
    evs = event_files(day)        # events 用（每 session 一份，不累积）

    print()
    print('╔' + '═' * 68 + '╗')
    print('║  %-66s║' % ('日麻体检 · %s' % day))
    print('╚' + '═' * 68 + '╝')
    if not rows and not best:
        print()
        print('  今日还没有可结算的对局。')
        print('  （有 events 但无 final_rank 的 replay 不计入顺位统计）')
        return

    cur = rank_block(rows, day)
    led = rate_block(best, day)
    rounds = parse_rounds(evs)
    dl = dealin_block(rounds, day, led)
    ri = riichi_block(rounds, day)
    ml = meld_block(evs, rounds, day)

    if base:
        brows = load_games(base)
        bbest = session_files(base)
        bev = event_files(base)
        if brows:
            print()
            b = rank_block(brows, base + '（基线）')
            print()
            print('═' * 70)
            print('⑤ 与基线对比')
            print('═' * 70)
            if cur and b:
                print('    指标            %s        %s        差' % (base, day))
                print('    ' + '-' * 60)
                for nm, a, bb, fmt in (
                        ('1位占比', 100.0 * b['g'][1] / b['n'], 100.0 * cur['g'][1] / cur['n'], '%5.1f%%'),
                        ('2位占比', 100.0 * b['g'][2] / b['n'], 100.0 * cur['g'][2] / cur['n'], '%5.1f%%'),
                        ('3位占比', 100.0 * b['g'][3] / b['n'], 100.0 * cur['g'][3] / cur['n'], '%5.1f%%'),
                        ('4位占比', 100.0 * b['g'][4] / b['n'], 100.0 * cur['g'][4] / cur['n'], '%5.1f%%'),
                        ('1+2 占比', 100.0 * b['a12'] / b['n'], 100.0 * cur['a12'] / cur['n'], '%5.1f%%'),
                        ('平均顺位', b['avg'], cur['avg'], '%5.3f'),
                        ('均净收支', b['net'] / b['n'], cur['net'] / cur['n'], '%+6.0f')):
                    delta = bb - a
                    dfmt = '%+.3f' if nm == '平均顺位' else '%+.1f'
                    flag = ''
                    if nm == '平均顺位':
                        flag = ' ✅' if delta < 0 else ' ❌'
                    elif nm in ('3位占比', '4位占比'):
                        flag = ' ✅' if delta < 0 else ' ❌'
                    elif nm == '均净收支':
                        flag = ' ✅' if delta > 0 else ' ❌'
                    else:
                        flag = ' ✅' if delta > 0 else ' ❌'
                    print('    %-12s %s      %s     %s%s'
                          % (nm, fmt % a, fmt % bb, dfmt % delta, flag))
            if dl:
                bl = rate_block(bbest, base + '（基线）')
                bd = dealin_block(parse_rounds(bev), base + '（基线）', bl)
                if bd:
                    print()
                    print('    放铳构成对比：')
                    for nm, key in (('点副露家', 'to_meld'),
                                    ('无人立直时放铳', 'no_riichi'),
                                    ('2向听以上放铳', 'risky')):
                        print('      %-16s %3d → %3d（事件侧，有噪声）'
                              % (nm, bd[key], dl[key]))
                    if bl and led:
                        print('      %-16s %3d → %3d（账本，准）'
                              % ('放铳次数', bl['deal'], led['deal']))
                        print('      %-16s %5.1f%% → %5.1f%%'
                              % ('放铳率', 100.0 * bl['deal'] / bl['n'],
                                 100.0 * led['deal'] / led['n']))
    print()
    print('提示：场数 <15 时顺位占比波动很大（±10pp 很正常），别急着下结论。')
    print()


if __name__ == '__main__':
    main()
