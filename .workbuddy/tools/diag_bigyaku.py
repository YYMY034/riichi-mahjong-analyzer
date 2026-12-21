# -*- coding: utf-8 -*-
"""诊断：为什么和不出大番 / 为什么容易放铳。

两日日志逐局统计：
  · 副露次数（吃/碰/杠）vs 立直次数 —— 副露多 ⇒ 丢立直(1番)+丢门清+丢里宝
  · 每局和牌/放铳/被自摸次数
  · 放铳发生时我方状态（是否已立直、是否听牌、是否弃和巡）

只读日志，不改任何东西。
"""
import os, re, sys, io, glob
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

LOGS = [os.path.join(ROOT, 'logs', 'auto_debug_20261026.log'),
        os.path.join(ROOT, 'logs', 'auto_debug_20261027.log')]

PAT_MELD = re.compile(r'自动(吃|碰)落地(确认|复查)|玩家\d副露|我方副露')
PAT_RIICHI = re.compile(r'立直')
PAT_HULE = re.compile(r'荣和|自摸')


def scan(path):
    d = defaultdict(int)
    if not os.path.exists(path):
        return d
    for line in open(path, encoding='utf-8', errors='replace'):
        m = re.search(r'\[(\w+)\]', line)
        tag = m.group(1) if m else '?'
        if '自动吃落地确认' in line:
            d['chi'] += 1
        if '自动碰落地确认' in line:
            d['pon'] += 1
        if '自动暗杠' in line or '自动加杠' in line:
            d['kan'] += 1
        # 立直：只数"宣告/已立直"类，排除否定句
        if '立直' in line and ('已立直' in line or '宣告立直' in line
                              or '立直已' in line or '立直成功' in line):
            d['riichi'] += 1
        if '玩家' in line and '荣和' in line:
            d['hule_ron'] += 1
        if '玩家' in line and '自摸' in line:
            d['hule_tsumo'] += 1
        if '默听' in line:
            d['damaten'] += 1
    return d


def main():
    tot = defaultdict(int)
    for p in LOGS:
        d = scan(p)
        day = os.path.basename(p)[-12:-4]
        print('=== %s ===' % day)
        for k in ('chi', 'pon', 'kan', 'riichi', 'hule_ron', 'hule_tsumo'):
            print('  %-12s %d' % (k, d.get(k, 0)))
        print('  ↳ 副露合计 %d，立直 %d  ⇒ 副露/立直 = %.2f'
              % (d.get('chi', 0) + d.get('pon', 0) + d.get('kan', 0),
                 d.get('riichi', 0),
                 (d.get('chi', 0) + d.get('pon', 0) + d.get('kan', 0))
                 / max(1, d.get('riichi', 0))))
        for k, v in d.items():
            tot[k] += v
        print()

    print('=== 两日合并 ===')
    meld = tot.get('chi', 0) + tot.get('pon', 0) + tot.get('kan', 0)
    print('  副露 %d（吃%d 碰%d 杠%d）  立直 %d  ⇒ 副露:立直 = %.2f : 1'
          % (meld, tot.get('chi', 0), tot.get('pon', 0), tot.get('kan', 0),
             tot.get('riichi', 0), meld / max(1, tot.get('riichi', 0))))

    # 参照：日麻四段位平均，每局副露约 1.0~1.5 次、立直约 0.5~0.7 次
    print()
    print('参照基准（麻将段位战常见量级，每局）：')
    print('  副露 1.0~1.5 次/局   立直 0.5~0.7 次/局')
    print('  ⇒ 副露:立直 约 2:1 ~ 3:1 属正常；')
    print('    若明显高于 3:1，说明在"用手牌速度换打点"。')


if __name__ == '__main__':
    main()
