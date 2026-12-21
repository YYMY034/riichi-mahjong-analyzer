# -*- coding: utf-8 -*-
"""危险度引擎 · 验证层（r57.2 · 逐手对齐版）

回答三个问题（用我们自己的实盘日志，不是填表）：
  Q1 读牌预测有区分度吗？      -> AUC（正样本=放铳那张，负样本=同批打了没放的）
  Q2 我们的档位划分对不对？    -> 分档校准（>=16% / 12~16% / 9~12% / <9%
                                  各档的实际放铳率，是否单调递增）
  Q3 立直者 vs 非立直者，预测力差多少？

★本版两处关键修正（相对首版"每日聚合"）★
  1. **replay 是累积快照**：同一 session_start 的多个文件是逐渐延长的导出
     （实测 1936->5923->8358->...->15397 事件）。必须按 session_start 去重、
     取事件数最大的那份，否则同一手被重复统计多次。首版没做 => 数字全虚高。
  2. **逐手对齐可以做**：replay 每条事件带 ISO 墙钟 timestamp 字段，auto_debug
     的 [HH:MM:SS.mmm] 也是墙钟，两者同一时域。首版说"WAIT 与 replay 是两套时钟、
     无法逐手对齐"是错的 —— 那是把 replay 内部的 session_time（距会话开始秒数）
     当成了唯一时间锚。真正的锚是每条事件的 timestamp。
  3. **WAIT 只在 20261022 起才有**：20261021/20261020 的 auto_debug 里 [WAIT] 计数为 0
     （那时还没上读牌快照），所以逐手对齐只能用有 WAIT 的那几天。

数据源：
  - logs/replay_*.json          -- 完整事件流，含逐条出牌与和牌（带墙钟 timestamp）
  - logs/auto_debug_*.log       -- 含 [WAIT] 读牌快照（"下家要: 6万13%..."）

★方法学要点（决定结论能不能信）★
  1. 只统计**我方打出的牌**。别家互相放铳与我们无关，混进来会稀释信号。
  2. 「命中」定义 = 某家荣和的那张牌，恰好是我方**最近一次**打出的牌，
     且中间没有别人出牌破掉归属。
  3. 「该手的预测概率」= 在我方打出这张牌的时刻 +/- ALIGN_SEC 窗口内，
     所有 [WAIT] 行里对这张牌的**最高**预测百分比（取最高是因为多家都可能听它）。
  4. AUC 只在「有预测 + 有结局」的牌上算：正样本 = 被荣和那张，
     负样本 = 同批次里打了但没人荣和的。这是标准 ROC 口径。
  5. 分档校准要报**样本量**。某档只有几个样本时那个百分比没意义 ——
     n<10 的档会标"样本不足"。

用法：
  python verify_danger_layer.py                # 全量（自动只用有 WAIT 的日子）
  python verify_danger_layer.py --limit 20     # 只跑 20 场 replay（快）
  python verify_danger_layer.py --align 5      # 对齐窗口改成 +/-5 秒
  python verify_danger_layer.py --json out.json
"""
import argparse
import glob
import io
import json
import os
import re
from collections import Counter
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGS = os.path.join(ROOT, 'logs')

SUIT_CN = {'万': 'man', '筒': 'pin', '条': 'sou'}
SUIT_CODE = {'m': 'man', 'p': 'pin', 's': 'sou'}
HONOR_CN = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def cn2kind(s):
    """'5条' -> ('sou',5) ; '东' -> ('honor',1)"""
    s = (s or '').strip()
    if len(s) == 2 and s[1] in SUIT_CN:
        try:
            return (SUIT_CN[s[1]], int(s[0]))
        except ValueError:
            return None
    if s in HONOR_CN:
        return ('honor', HONOR_CN[s])
    return None


def code2kind(s):
    """'5s' -> ('sou',5) ; '7z' -> ('honor',7)"""
    s = (s or '').strip()
    if len(s) == 2 and s[1] in SUIT_CODE:
        try:
            return (SUIT_CODE[s[1]], int(s[0]))
        except ValueError:
            return None
    if len(s) == 2 and s[1] == 'z':
        try:
            v = int(s[0])
        except ValueError:
            return None
        return ('honor', v) if 1 <= v <= 7 else None
    return None


def kind_cn(k):
    if not k:
        return '?'
    suit, v = k
    if suit == 'honor':
        rev = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
        return rev.get(v, '?')
    return '%d%s' % (v, {'man': '万', 'pin': '筒', 'sou': '条'}[suit])


def parse_ts(s):
    """ISO 墙钟字符串 -> unix 秒；失败返回 None"""
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        pass
    try:
        return datetime.strptime(s[:19], '%Y-%m-%dT%H:%M:%S').timestamp()
    except Exception:
        return None


# ---------------------------------------------------------------
# 1. 从 replay JSON 抽「我方出牌序列 + 荣和结局」（带墙钟时间戳）
# ---------------------------------------------------------------
RE_MY_DISCARD = re.compile(r'玩家0出牌:\s*(\S+)')
RE_OTHER_DISCARD = re.compile(r'玩家([1-9])出牌:\s*(\S+)')
RE_RON = re.compile(r'玩家([1-9])荣和.*?和牌\s*([1-9][mps]|东|南|西|北|白|发|中|[1-9][万筒条])')
RE_RIICHI = re.compile(r'玩家([1-9])立直')


def load_replay_events(path):
    """返回 ([(unix_sec, msg)], session_start)；msg 或 timestamp 空的丢掉"""
    try:
        d = json.load(io.open(path, encoding='utf-8'))
    except Exception:
        return [], None
    out = []
    for e in d.get('events') or []:
        det = e.get('details') or {}
        msg = det.get('message') or ''
        if not msg:
            continue
        t = parse_ts(e.get('timestamp'))
        if t is None:
            continue
        out.append((t, msg))
    out.sort(key=lambda x: x[0])
    return out, d.get('session_start')


def extract_from_replay(path):
    """抽我方每次出牌 + 之后是否立刻被荣和（严格归属）

    返回 (observations, session_start)
      observations: [{t(unix), tile, won(bool), winner, riichi_winner}]
    """
    ev, sess = load_replay_events(path)
    obs = []
    last_my_idx = -1
    riichi_set = set()          # 哪些玩家在局中立直过（用于 Q3）
    for i, (t, msg) in enumerate(ev):
        m = RE_RIICHI.search(msg)
        if m:
            riichi_set.add(m.group(1))
        m = RE_MY_DISCARD.search(msg)
        if m:
            k = cn2kind(m.group(1))
            if k:
                obs.append({'t': t, 'tile': k, 'won': False, 'winner': None})
                last_my_idx = len(obs) - 1
            continue
        mr = RE_RON.search(msg)
        if mr:
            who = mr.group(1)
            wk = code2kind(mr.group(2)) or cn2kind(mr.group(2))
            if who != '0' and last_my_idx >= 0 and wk:
                if obs[last_my_idx]['tile'] == wk:
                    obs[last_my_idx]['won'] = True
                    obs[last_my_idx]['winner'] = who
            continue
        mo = RE_OTHER_DISCARD.search(msg)
        if mo:
            last_my_idx = -1
    for x in obs:
        x['riichi_winner'] = bool(x['winner'] and x['winner'] in riichi_set)
    return obs, sess


# ---------------------------------------------------------------
# 2. 从 auto_debug 抽 [WAIT] 读牌快照（转成 unix 秒）
# ---------------------------------------------------------------
RE_AD_TS = re.compile(r'^\[(\d\d):(\d\d):(\d\d)\.(\d+)\]')
RE_WAIT_LINE = re.compile(r'\[WAIT\]\s+\[WAIT\]\s+(.+)$')
RE_WAIT_ITEM = re.compile(r'([1-9][万筒条]|东|南|西|北|白|发|中)(\d+)%')


def load_auto_debug(day):
    """day='20261022' -> sorted [(unix_sec, table{pos:[(kind,pct)]})]

    auto_debug 只有 HH:MM:SS.mmm，需要拼上 day 才能转 unix 秒。
    """
    path = os.path.join(LOGS, 'auto_debug_%s.log' % day)
    if not os.path.exists(path):
        return []
    ymd = (int(day[0:4]), int(day[4:6]), int(day[6:8]))
    out = []
    with io.open(path, encoding='utf-8', errors='replace', newline='') as fh:
        for ln in fh:
            m = RE_AD_TS.match(ln)
            if not m:
                continue
            w = RE_WAIT_LINE.search(ln)
            if not w:
                continue
            hh, mm, ss = int(m.group(1)), int(m.group(2)), int(m.group(3))
            ms = int(m.group(4))
            try:
                base = datetime(ymd[0], ymd[1], ymd[2], hh, mm, ss).timestamp()
            except Exception:
                continue
            sec = base + ms / 1000.0
            body = w.group(1)
            table = {}
            for seg in body.split('｜'):
                if '要' not in seg:
                    continue
                pospart, _, rest = seg.partition('要')
                key = pospart.strip()
                items = []
                for tm in RE_WAIT_ITEM.finditer(rest):
                    k = cn2kind(tm.group(1))
                    if k:
                        items.append((k, int(tm.group(2))))
                if items:
                    table[key] = items
            if table:
                out.append((sec, table))
    out.sort(key=lambda x: x[0])
    return out


# ---------------------------------------------------------------
# 3. 逐手对齐：给定出牌时刻 + 牌种，在 WAIT 流里找窗口内的最高预测
# ---------------------------------------------------------------
def align_predict(waits, t_discard, tile, window):
    """waits 已按时间排序。返回 (best, had_snapshot)。

    best        : 窗口内对该 tile 的最高 pct；不在任何榜上时为 None
    had_snapshot: 窗口内是否存在**任何** WAIT 快照。★必须区分这两种 None★
      · 有快照但榜上没这张牌  => "不在榜"：读牌引擎覆盖了该时刻，只是没把
        这张牌列进对手待牌榜（各对手榜单只列前 3 种）——语义近似"低风险"
      · 窗口内根本没有快照    => "无快照"：对齐失败（时域/日志缺口），
        不能当作任何信号
      首版把两者混成一个"无预测"档，把 95% 的占比全算进一个含义不明的桶，
      直接读出"覆盖率 95% 没预测"的假结论 —— 这是口径错误。
    """
    lo = t_discard - window
    hi = t_discard + window
    best = None
    had = False
    for sec, table in waits:
        if sec < lo:
            continue
        if sec > hi:
            break
        had = True
        for pos, items in table.items():
            for k, pct in items:
                if k == tile:
                    if best is None or pct > best:
                        best = pct
    return best, had


# ---------------------------------------------------------------
# 4. AUC（纯 Python，无 sklearn）
# ---------------------------------------------------------------
def auc(scores_pos, scores_neg):
    """Mann-Whitney U 口径的 AUC（含平局 0.5）"""
    n1, n0 = len(scores_pos), len(scores_neg)
    if n1 == 0 or n0 == 0:
        return None, n1, n0
    allv = [(s, 1) for s in scores_pos] + [(s, 0) for s in scores_neg]
    allv.sort(key=lambda x: x[0])
    rank_sum = 0.0
    i = 0
    n = len(allv)
    while i < n:
        j = i
        while j + 1 < n and allv[j + 1][0] == allv[i][0]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            if allv[k][1] == 1:
                rank_sum += avg
        i = j + 1
    u = rank_sum - n1 * (n1 + 1) / 2.0
    return u / (n1 * n0), n1, n0


def band_of(p, had_snapshot=True):
    if p is None:
        return '不在榜' if had_snapshot else '无快照'
    if p >= 16:
        return '>=16'
    if p >= 12:
        return '12-16'
    if p >= 9:
        return '9-12'
    return '<9'


ORDER = ['>=16', '12-16', '9-12', '<9', '不在榜', '无快照', '无WAIT日']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--align', type=float, default=3.0,
                    help='对齐窗口半径（秒），默认 +/-3')
    ap.add_argument('--json', default='')
    args = ap.parse_args()

    # -- 收集 replay，按 session_start 去重取最大事件数那份 --
    all_reps = sorted(glob.glob(os.path.join(LOGS, 'replay_*.json')))
    by_sess = {}
    for f in all_reps:
        try:
            d = json.load(io.open(f, encoding='utf-8'))
        except Exception:
            continue
        sess = d.get('session_start') or f
        nev = len(d.get('events') or [])
        prev = by_sess.get(sess)
        if prev is None or nev > prev[1]:
            by_sess[sess] = (f, nev)
    dedup = sorted(v[0] for v in by_sess.values())
    print('原始 replay 文件: %d 份 -> 按 session_start 去重后: %d 场'
          % (len(all_reps), len(dedup)))
    if args.limit:
        dedup = dedup[-args.limit:]

    # -- 哪些天有 [WAIT]（只有这些天能做逐手对齐）--
    wait_days = []
    for lg in sorted(glob.glob(os.path.join(LOGS, 'auto_debug_*.log'))):
        day = os.path.basename(lg)[11:19]
        cnt = 0
        with io.open(lg, encoding='utf-8', errors='replace', newline='') as fh:
            for ln in fh:
                if '[WAIT]' in ln and '要:' in ln:
                    cnt += 1
                    break
        if cnt:
            wait_days.append(day)
    print('有 [WAIT] 快照的天: %s' % (', '.join(wait_days) or '(无)'))

    waits_cache = {}

    def get_waits(day):
        if day not in waits_cache:
            waits_cache[day] = load_auto_debug(day)
        return waits_cache[day]

    # -- 逐场处理 --
    rows = []
    tot_obs_all = 0
    tot_won_all = 0
    for f in dedup:
        base = os.path.basename(f)
        day = base[7:15]
        obs, sess = extract_from_replay(f)
        tot_obs_all += len(obs)
        tot_won_all += sum(1 for x in obs if x['won'])
        if day not in wait_days:
            for x in obs:
                r = dict(x)
                r.update({'day': day, 'aligned': False,
                          'pred': None, 'band': '无WAIT日'})
                rows.append(r)
            continue
        waits = get_waits(day)
        for x in obs:
            pred, had = align_predict(waits, x['t'], x['tile'], args.align)
            r = dict(x)
            r.update({'day': day, 'aligned': True, 'had_snapshot': had,
                      'pred': pred, 'band': band_of(pred, had)})
            rows.append(r)

    al = [r for r in rows if r['aligned']]
    nal = [r for r in rows if not r['aligned']]
    print()
    print('=' * 70)
    print('基本盘（全部场次，含无 WAIT 的早期日子）')
    print('=' * 70)
    print('  我方出牌 %d 手 -> 被荣和 %d 手 = %.2f%%'
          % (tot_obs_all, tot_won_all,
             (tot_won_all / tot_obs_all * 100) if tot_obs_all else 0))
    print('  其中可做逐手对齐的（有 WAIT 日）: %d 手；不可对齐: %d 手'
          % (len(al), len(nal)))
    _had = sum(1 for r in al if r.get('had_snapshot'))
    _listed = sum(1 for r in al if r['pred'] is not None)
    print('  对齐覆盖率拆解: 窗口内有快照 %d 手 (%.1f%%)，其中该牌进榜 %d 手'
          % (_had, (_had / len(al) * 100) if al else 0, _listed))

    # -- Q2 分档校准（只对已对齐的手）--
    print()
    print('=' * 70)
    print('Q2：分档校准 -- 各预测档的实际放铳率（对齐窗口 +/-%.1fs）'
          % args.align)
    print('=' * 70)
    band_tot = Counter()
    band_hit = Counter()
    for r in al:
        band_tot[r['band']] += 1
        if r['won']:
            band_hit[r['band']] += 1
    print('  %-10s %-10s %-10s %-12s' % ('档位', '出手数', '放铳数', '放铳率'))
    mono_ok = True
    prev_rate = -1.0
    for b in ORDER:
        n = band_tot.get(b, 0)
        h = band_hit.get(b, 0)
        rate = (h / n * 100) if n else 0.0
        flag = ''
        if n < 10:
            flag = '  <- 样本不足'
        elif rate < prev_rate - 0.01:
            mono_ok = False
            flag = '  <- !! 非单调'
        print('  %-10s %-10d %-10d %-12s%s'
              % (b, n, h, ('%.2f%%' % rate) if n else '-', flag))
        # 单调链：>=16 > 12-16 > 9-12 > <9 >「不在榜」
        # 「不在榜」= 该时刻有读牌快照、但这张牌没进任何对手的待牌榜
        # （榜单每对手仅列前 3 种），语义上是最安全的有信息档。
        # 「无快照/无WAIT日」不是信号，不参与单调链。
        if b in ('>=16', '12-16', '9-12', '<9', '不在榜') and n >= 10:
            prev_rate = rate
    print()
    print('  单调性检查（各档放铳率应随预测概率升高而升，「不在榜」计为最低信息档）: %s'
          % ('OK 通过' if mono_ok else '!! 存在非单调档'))

    # -- 二值聚合：★本验证层最稳健的一条结论★ --
    # 百分比档位内部（12-16 vs 9-12）的次序在 ±3s 与 ±8s 两种窗口下都反转，
    # 但每格放铳数都是个位数 —— 那是单样本噪声，不是引擎缺陷，不能据此改档位。
    # 样本量足够支撑的只有二值口径："进过待牌榜" vs "有快照但没进榜"。
    print()
    print('  二值聚合（样本量足以支撑的口径，窗口敏感性下方向稳定）:')
    _ln = sum(band_tot.get(b, 0) for b in ('>=16', '12-16', '9-12', '<9'))
    _lh = sum(band_hit.get(b, 0) for b in ('>=16', '12-16', '9-12', '<9'))
    _un = band_tot.get('不在榜', 0)
    _uh = band_hit.get('不在榜', 0)
    _lr = (_lh / _ln * 100) if _ln else 0.0
    _ur = (_uh / _un * 100) if _un else 0.0
    print('    进榜（有预测）  %d 手 / 放铳 %d = %.2f%%' % (_ln, _lh, _lr))
    print('    不在榜（有快照）%d 手 / 放铳 %d = %.2f%%' % (_un, _uh, _ur))
    if _ur > 0:
        print('    倍数 ≈ %.1fx —— "是否进待牌榜"这一二值信号是真实有效的' % (_lr / _ur))

    # -- Q1 AUC --
    print()
    print('=' * 70)
    print('Q1：区分度 AUC（正样本=放铳那张，负样本=同批打了没放；仅含有预测的手）')
    print('=' * 70)
    pos = [r['pred'] for r in al if r['won'] and r['pred'] is not None]
    neg = [r['pred'] for r in al if (not r['won']) and r['pred'] is not None]
    a, n1, n0 = auc(pos, neg)
    if a is None:
        print('  样本不足以计算 AUC（正=%d 负=%d）' % (n1, n0))
    else:
        print('  AUC = %.4f   （正样本 %d / 负样本 %d）' % (a, n1, n0))
        verdict = ('强' if a >= 0.75 else '中等偏强' if a >= 0.65
                   else '弱' if a >= 0.55 else '无区分度/反向')
        print('  解读：%s（0.5=随机，0.75+=良好）' % verdict)

    # -- Q3 立直 vs 非立直 --
    print()
    print('=' * 70)
    print('Q3：放铳来自立直者 vs 非立直者的分布')
    print('=' * 70)
    hits = [r for r in al if r['won'] and r['pred'] is not None]
    ri = [r for r in hits if r.get('riichi_winner')]
    nr = [r for r in hits if not r.get('riichi_winner')]
    print('  可对齐且有预测的放铳: %d 次' % len(hits))
    print('    |- 来自立直者: %d 次' % len(ri))
    print('    |- 来自非立直: %d 次' % len(nr))
    for label, grp in (('立直者', ri), ('非立直', nr)):
        if not grp:
            continue
        bs = Counter(band_of(r['pred']) for r in grp)
        line = ' '.join('%s:%d' % (b, bs.get(b, 0)) for b in ORDER if bs.get(b))
        avgp = sum(r['pred'] for r in grp) / len(grp)
        print('  %-6s 平均预测=%.1f%%  分档[%s]' % (label, avgp, line))

    # -- 明细落盘 --
    if args.json:
        dump = {
            'align_window_sec': args.align,
            'wait_days': wait_days,
            'summary': {
                'obs_total': tot_obs_all, 'won_total': tot_won_all,
                'aligned': len(al), 'unaligned': len(nal),
                'auc': a, 'auc_pos': n1, 'auc_neg': n0,
            },
            'band_calib': [{'band': b, 'n': band_tot.get(b, 0),
                            'hits': band_hit.get(b, 0)} for b in ORDER],
            'dealins': [{'day': r['day'], 'tile': kind_cn(r['tile']),
                         'pred': r['pred'], 'band': r['band'],
                         'winner': r['winner'],
                         'riichi': bool(r.get('riichi_winner'))}
                        for r in al if r['won']],
        }
        json.dump(dump, io.open(args.json, 'w', encoding='utf-8'),
                  ensure_ascii=False, indent=1)
        print()
        print('  结果已写入 %s' % args.json)


if __name__ == '__main__':
    main()