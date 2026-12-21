# -*- coding: utf-8 -*-
"""【r57.84 诊断】追踪「保向听组唯一的否决向听优先」实例的实战结局

对每个实例，往后追踪到本局结束，看：
  · 实际打出的牌
  · 这一局我方是否放铳 / 和了 / 流局
这样才能判断"拆听牌"在这些实例里到底是赚还是亏。

★用真实日志（唯一外部锚点）★ 不做模拟。
"""
import re
import sys
import os

RE_VETO = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 保向听组全是危险牌\((?P<keep>[^)]*)\)'
    r'且明显超线\(危险(?P<dk>\d+) >= 门槛(?P<thr>\d+)\)，'
    r'退向听里有安全牌\(危险(?P<dd>\d+)\) ⇒ 否决向听优先')
RE_PLAY = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[PLAY\] 注入出牌 (?P<tile>\S+) → (?P<disp>\S+)')
RE_HANDO = re.compile(r'\[(?P<t>[\d:.]+)\] \[HAND\] 进张护栏手牌：(?P<hand>.*)')
RE_UK = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[UKEIRE\] 进张护栏：Top1 (?P<a>\S+) → (?P<b>\S+)')
RE_TABLE = re.compile(
    r'\[(?P<t>[\d:.]+)\] \[DEFENSE\] 候选危险度全表\(阈值(?P<thr>\d+),'
    r' 共(?P<n>\d+)张\)：(?P<body>.*)')
RE_TENPAI = re.compile(r'\[(?P<t>[\d:.]+)\] \[AUTO\] 🎧 听牌')
RE_ROY = re.compile(r'(荣和|和牌|流局|荒牌|放铳|被荣和|自摸)')
RE_HU = re.compile(r'\[(?P<t>[\d:.]+)\] \[(?:HU|WIN|RESULT|MATCH|ROUND)\].{0,200}')
RE_SCORE = re.compile(r'\[(?P<t>[\d:.]+)\].{0,120}?(?:🎉|我方|最终|结算)')


def ts(t):
    try:
        h, m, s = t.split(':')
        return int(h) * 3600 + int(m) * 60 + float(s)
    except Exception:
        return None


def parse_table(body):
    out = {}
    for tok in body.split():
        if ':' not in tok:
            continue
        name, val = tok.split(':', 1)
        val = val.split('(')[0].strip()
        try:
            out[name] = int(val)
        except ValueError:
            pass
    return out


def find_end(lines, i0, max_sec=90):
    """从 i0 往后找本局结束的标志行（荣和/流局/荒牌 等）。"""
    t0 = ts(re.match(r'\[([\d:.]+)\]', lines[i0]).group(1))
    j = i0
    while j < len(lines):
        m = re.match(r'\[([\d:.]+)\]', lines[j])
        if m:
            tt = ts(m.group(1))
            if tt is not None and t0 is not None and tt - t0 > max_sec:
                return j, None
            if tt is not None and t0 is not None and tt - t0 < 0:
                return j, None
        if re.search(r'荣和|流局|荒牌|本场|结算|最终|和了', lines[j]):
            return j, lines[j]
        j += 1
    return j, None


def main():
    files = sys.argv[1:] or [
        'logs/auto_debug_20261028.log',
        'logs/auto_debug_20261029.log',
        'logs/auto_debug_20261030.log',
    ]
    for path in files:
        if not os.path.exists(path):
            continue
        lines = open(path, 'r', encoding='utf-8', errors='replace').read().splitlines()
        print('=' * 80)
        print(' %s' % os.path.basename(path))
        print('=' * 80)
        for i, ln in enumerate(lines):
            m = RE_VETO.search(ln)
            if not m:
                continue
            keep = [x for x in m.group('keep').split('/') if x]
            if len(keep) != 1:
                continue
            t0 = ts(m.group('t'))
            print('-' * 80)
            print(' 【%s】否决向听优先：保向听=%s 危险%s 门槛%s 退向听最安全%s'
                  % (m.group('t'), keep[0], m.group('dk'), m.group('thr'),
                     m.group('dd')))
            # 后续 90 秒内的动作
            acts = []
            for j in range(i + 1, min(i + 900, len(lines))):
                mm = re.match(r'\[([\d:.]+)\]', lines[j])
                if not mm:
                    continue
                tt = ts(mm.group(1))
                if tt is None or t0 is None or tt - t0 > 120 or tt < t0:
                    break
                p = RE_PLAY.search(lines[j])
                if p:
                    acts.append('  %s  出牌 %s' % (p.group('t'), p.group('disp')))
                h = RE_HANDO.search(lines[j])
                if h:
                    acts.append('  %s  手牌 %s' % (h.group('t'), h.group('hand')))
                u = RE_UK.search(lines[j])
                if u:
                    acts.append('  %s  进张护栏 %s→%s'
                                % (u.group('t'), u.group('a'), u.group('b')))
                if re.search(r'荣和|流局|荒牌|被荣和|我方和|自摸', lines[j]):
                    acts.append('  %s  ★%s' % (mm.group(1), lines[j][:170]))
                    break
            for a in acts[:14]:
                print(a)
        print()


if __name__ == '__main__':
    main()
