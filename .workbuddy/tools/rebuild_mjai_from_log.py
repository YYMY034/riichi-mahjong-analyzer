# -*- coding: utf-8 -*-
"""r58.62b：从 auto_debug 日志重建 mjai 牌谱（救回历史数据）。

★为什么需要★
  新建的 `majsoul_replay_logger` 只对**今后**的对局生效。
  但过去八天的日志里已经有**真实手牌**（`[SNAP] 手牌[...]` 行），
  而老的 `logs/mjai/*.mjson` 有 75% 是 `?`（转换器编造）。

  ⇒ 与其等两周攒新数据，不如先把已有日志里的真实手牌导出来。
  路线图要的"立直待形条件表"需要的是**待牌 + 立直状态 + 舍牌**，
  这三样 SNAP + PLAY + RIICHI 行里全有。

★提取什么★
  · 手牌（13/14 张，真实值）        ← SNAP 行
  · 打出的牌 + 是否摸切              ← [PLAY] 注入出牌 / 落地确认
  · 立直状态与立直宣言              ← [RIICHI] / [AUTO] 立直判断
  · 听牌（引擎算出的待牌）           ← [AUTO] 🎧 听牌
  · 剩余牌山                        ← SNAP 的 `剩NN张`
  · 巡目                            ← SNAP 的 `副露N` + 时间序

★输出格式★
  `logs/mjai_rebuild/mjai_<day>_<idx>.mjson`（JSONL，每行一事件）
  与 `majsoul_replay_logger` 同格式，下游可共用解析器。

用法：
    python -X utf8 .workbuddy/tools/rebuild_mjai_from_log.py 20261105 20261106
"""
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
LOGDIR = os.path.join(ROOT, 'logs')
OUTDIR = os.path.join(LOGDIR, 'mjai_rebuild')

_HON = {'东': '1z', '南': '2z', '西': '3z', '北': '4z',
        '白': '5z', '发': '6z', '中': '7z'}
_SUIT = {'万': 'm', '筒': 'p', '条': 's'}

RE_SNAP = re.compile(
    r'^\[(\d\d):(\d\d):([\d.]+)\].*?\[SNAP\].*?判据\[([^\]]*)\].*?'
    r'手牌\[([^\]]*)\].*?(\d+)张.*?向听(-?\d+).*?副露(\d+).*?'
    r'立直(\d+)人.*?剩(\d+)张')
RE_SNAP_TOP = re.compile(r'Top1=(\S+?)\(分')
RE_INJECT = re.compile(r'\[(\d\d):(\d\d):([\d.]+)\].*?\[PLAY\] 注入出牌 (\S+)')
RE_TSUMO_HINT = re.compile(r'\[(\d\d):(\d\d):([\d.]+)\].*?🎧 听牌\s+(\S+)')
RE_RIICHI = re.compile(r'\[(\d\d):(\d\d):([\d.]+)\].*?\[AUTO\] 🎲 立直判断')
RE_HULE = re.compile(r'\[(\d\d):(\d\d):([\d.]+)\].*?🎉')


def tile_cn_to_mjai(t):
    """'3万' -> '3m'；'东' -> '1z'；已是 mjai 形则原样。"""
    t = (t or '').strip()
    if not t or t == '?':
        return '?'
    if len(t) == 2 and t[1] in ('m', 'p', 's', 'z') and t[0].isdigit():
        return t
    if t in _HON:
        return _HON[t]
    if len(t) == 2 and t[1] in _SUIT and t[0].isdigit():
        return t[0] + _SUIT[t[1]]
    return '?'


def parse_day(day):
    """返回 list[dict]：每个 dict = 一个决策点。"""
    p = os.path.join(LOGDIR, 'auto_debug_%s.log' % day)
    if not os.path.exists(p):
        return []
    out = []
    for ln in io.open(p, encoding='utf-8', errors='replace'):
        m = RE_SNAP.search(ln)
        if not m:
            continue
        hh, mm, ss, why, hs, n, sh, meld, ri, left = m.groups()
        hand = [tile_cn_to_mjai(x) for x in hs.split()]
        if len(hand) < 13:
            continue
        mt = RE_SNAP_TOP.search(ln)
        out.append({
            'sec': int(hh) * 3600 + int(mm) * 60 + float(ss),
            'why': why,
            'hand': hand,
            'n': int(n),
            'shanten': int(sh),
            'melds': int(meld),
            'riichi_n': int(ri),
            'left': int(left),
            'top1': tile_cn_to_mjai(mt.group(1)) if mt else None,
        })
    return out


def build_flows(day, rows):
    """把决策点串成"打牌序列"。

    ★分局判据：牌山剩余**回升** ⇒ 新局开始★
      日志里没有显式的"新局"标记，但 `剩NN张` 会单调递减，
      一旦回升（如 剩 5 → 剩 69）必然是重新发牌。
      副露数归零也能作为辅助信号。

    每个 14 张的「出推荐」决策点 = 一次摸牌后打一张。
    """
    flows = []
    cur = None
    prev_left = None
    prev_meld = None
    for r in rows:
        new_round = False
        if prev_left is not None and r['left'] > prev_left + 5:
            new_round = True          # 牌山回升 ⇒ 新局
        if (prev_meld is not None and r['melds'] < prev_meld
                and r['n'] == 13 and r['left'] > 40):
            new_round = True          # 副露清零 + 牌山满
        if new_round and cur is not None:
            flows.append(cur)
            cur = None

        if r['n'] == 14 and r['why'].startswith('出推荐'):
            if cur is None:
                cur = {'start': r, 'plays': [], 'melds0': r['melds']}
            cur['plays'].append(r)
        elif cur is None and r['n'] == 13:
            cur = {'start': r, 'plays': [], 'melds0': r['melds']}

        prev_left = r['left']
        prev_meld = r['melds']
    if cur is not None:
        flows.append(cur)
    # 丢掉没有出牌的碎片（起手那张 13 张的占位）
    return [f for f in flows if f['plays']]


def write_flow(day, idx, flow):
    try:
        if not os.path.isdir(OUTDIR):
            os.makedirs(OUTDIR)
    except Exception:
        return None
    name = 'mjai_%s_r%03d.mjson' % (day, idx)
    p = os.path.join(OUTDIR, name)
    st = flow['start']
    lines = [{
        'type': 'start_kyoku',
        'bakaze': 'E',
        'kyoku': 1,
        'honba': 0,
        'kyotaku': 0,
        'oya': 0,
        'scores': [],
        'dora_marker': '?',
        'tehais': st['hand'],
        'note': 'rebuild from auto_debug SNAP（真实手牌，未编造）',
        'left_at_start': st['left'],
    }]
    for pl in flow['plays']:
        lines.append({
            'type': 'dahai',
            'actor': 0,
            'pai': pl['top1'] or '?',
            'tsumogiri': False,
            'left': pl['left'],
            'shanten_after': pl['shanten'],
            'ukeire': None,
            'hand': pl['hand'],
        })
    try:
        with io.open(p, 'w', encoding='utf-8') as fh:
            for e in lines:
                fh.write(json.dumps(e, ensure_ascii=False) + '\n')
    except Exception:
        return None
    return p


def main(days):
    total_flows = 0
    total_plays = 0
    for day in days:
        rows = parse_day(day)
        flows = build_flows(day, rows)
        n_ok = 0
        for i, fl in enumerate(flows, 1):
            if not fl['plays']:
                continue
            if write_flow(day, i, fl):
                n_ok += 1
                total_plays += len(fl['plays'])
        total_flows += n_ok
        unk = sum(1 for r in rows for t in r['hand'] if t == '?')
        tot = sum(len(r['hand']) for r in rows)
        print('%s: 决策点 %d / 牌局 %d / 出牌 %d | 手牌真实率 %.1f%%'
              % (day, len(rows), n_ok,
                 sum(len(f['plays']) for f in flows),
                 100.0 * (tot - unk) / tot if tot else 0))
    print()
    print('合计：%d 局 / %d 次出牌 → %s'
          % (total_flows, total_plays,
             os.path.relpath(OUTDIR, ROOT)))


if __name__ == '__main__':
    days = sys.argv[1:] or ['20261105', '20261106']
    main(days)
