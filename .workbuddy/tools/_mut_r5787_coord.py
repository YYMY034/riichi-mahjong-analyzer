# r58.68-DISABLED: 该变异器原地改写产品文件且插入点会破坏语法，
# 已停用。要跑请手工确认后再用（或改写成 mkdtemp 模式）。
# -*- coding: utf-8 -*-
"""r57.87 协调补丁：Top1 退向听闸门与三个既有机制的边界。

1. 闸门放行"有意的退向听"：死待换听（r56.66 dead_swap，换活听）、
   做牌定向覆盖（craft_promote，换断幺九路线）——它们不是
   "理由写❌却照打"的事故，闸门不该碾过去（r5691 C1 / r5666 C3 实锤）。
2. 闸门的 _better 扫描跳过已被路线分区垫后的候选（kok_delta>0 /
   chiitoi_delta>0）——分区垫后是刻意决策，闸门不回调。
用法：python _mut_r5787_coord.py check | apply
"""
import sys

SRC = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py"

G_OLD = """            if top_recommend and TOP1_SHANTEN_GUARD:
                _t1r = top_recommend[0]
                _sh_t1 = _t1r.get('exact_shanten_after')
"""
G_NEW = """            if top_recommend and TOP1_SHANTEN_GUARD:
                _t1r = top_recommend[0]
                # 【r57.87 协调】死待换听（r56.66 dead_swap）/ 做牌定向
                # 覆盖（craft_promote）是**有意**的退向听决策（换活听/
                # 换断幺九路线），不是"理由写❌却照打"的事故 ⇒ 闸门放行
                if _t1r.get('dead_swap') or _t1r.get('craft_promote'):
                    _t1r = None
            if (top_recommend and TOP1_SHANTEN_GUARD
                    and _t1r is not None):
                _sh_t1 = _t1r.get('exact_shanten_after')
"""

L_OLD = """                    for _r in results:
                        if _r is _t1r or _r.get('fold_mode', False):
                            continue
"""
L_NEW = """                    for _r in results:
                        if _r is _t1r or _r.get('fold_mode', False):
                            continue
                        # 【r57.87 协调】国士/七对分区垫后的候选不回调
                        if (_r.get('kok_delta', 0) > 0
                                or _r.get('chiitoi_delta', 0) > 0):
                            continue
"""


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'check'
    with open(SRC, encoding='utf-8') as f:
        s = f.read()
    pairs = [('放行有意退向听', G_OLD, G_NEW),
             ('分区候选不回调', L_OLD, L_NEW)]
    if mode == 'check':
        for name, old, new in pairs:
            print(name, '已应用' if new in s else '命中 %d' % s.count(old))
        return
    for name, old, new in pairs:
        if new in s:
            print('SKIP(已应用)', name)
            continue
        n = s.count(old)
        assert n == 1, '%s 锚点命中 %d（应 1），中止' % (name, n)
        s = s.replace(old, new, 1)
    with open(SRC, 'w', encoding='utf-8') as f:
        f.write(s)
    print('协调补丁写入 OK')


if __name__ == '__main__':
    main()