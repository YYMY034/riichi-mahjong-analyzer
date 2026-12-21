# r58.68-DISABLED: 该变异器原地改写产品文件且插入点会破坏语法，
# 已停用。要跑请手工确认后再用（或改写成 mkdtemp 模式）。
# -*- coding: utf-8 -*-
"""r57.86 七对子出牌守门：候选层算 chiitoi_delta，排序后稳定分区垫后拆对。

背景（2026-10-31 实盘 + 黑盒复现）：14 张 6 对手牌，评分层 φ['shanten']
对拆对候选罚 +50（七对感知正确），但第 2 层好形率分层是标准形中心，
把拆对候选抬回第一（推荐拆南南，理由行自己写着"❌出后向听数增加"）。
与国士路线守护（第五十二轮）同一手法。5 处锚点全部断言唯一命中。
用法：python _mut_r5786.py check | apply
"""
import sys

SRC = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py"

P_CONST_OLD = "KINGDOM_PUSH_1SHANTEN = True\n"
P_CONST_NEW = """KINGDOM_PUSH_1SHANTEN = True

# ---- 【2026-10-31 r57.86】七对子出牌守门 ----
# 实盘（2026-10-31 午场，同一手 8 局复现）：14 张 6 对手（1条1条2万2万3条3条
# 4筒4筒6筒6筒6筒7条南南），打 7条（孤张）即七对听牌，引擎却推荐拆南南，
# 理由行自己写着"❌出后向听数增加，不推荐"。黑盒复现：评分层 φ['shanten']
# 对拆对候选罚 +50（七对感知正确），但第 2 层"好形率分层"是标准形中心，
# 把拆对候选抬回第一。与国士路线守护（第五十二轮）同一手法：候选层算
# chiitoi_delta（打后七对向听变化），排序后稳定分区——拆对候选垫队尾。
# 触发条件：门清 + 对子 ≥5 种 + 七对向听 ≤ base_shanten（七对是当前
# 最优路线）。刻子拆一张不算拆对（c>=3 仍保对子）。
# CHIITOI_DISCARD_GUARD = False 退回 r57.85 行为。
CHIITOI_DISCARD_GUARD = True
"""

P_ROUTE_OLD = """        _kok_route = bool(_kok_info.get('kokushi_route'))
        _kok_base = _kok_info.get('kokushi_shanten')
"""
P_ROUTE_NEW = """        _kok_route = bool(_kok_info.get('kokushi_route'))
        _kok_base = _kok_info.get('kokushi_shanten')
        # 【r57.86】七对子路线检测（对称国士）：门清、对子 ≥5 种、
        # 七对向听 ≤ base_shanten（min 口径下七对是当前最优路线）
        _chiitoi_route = False
        _chiitoi_base = None
        try:
            if not is_open_hand:
                _ct_c = self._hand_to_counts(hand)
                _ct_pairs = sum(1 for c in _ct_c.values() if c >= 2)
                _chiitoi_base = 6 - _ct_pairs
                _chiitoi_route = (_ct_pairs >= 5
                                  and _chiitoi_base <= int(base_shanten))
        except Exception:
            _chiitoi_route = False
            _chiitoi_base = None
"""

P_DELTA_OLD = """            kok_delta = 0
            kok_after = _kok_base
"""
P_DELTA_NEW = """            chiitoi_delta = 0
            if (CHIITOI_DISCARD_GUARD and _chiitoi_route
                    and not fold_mode and len(sim_hand) >= 13):
                try:
                    _ctc = self._hand_to_counts(sim_hand)
                    chiitoi_delta = (
                        (6 - sum(1 for c in _ctc.values() if c >= 2))
                        - int(_chiitoi_base or 0))
                except Exception:
                    chiitoi_delta = 0
            kok_delta = 0
            kok_after = _kok_base
"""

P_PHI_OLD = "            'kok_delta': kok_delta,"
P_PHI_NEW = """            'chiitoi_delta': chiitoi_delta,   # 【r57.86】七对向听变化（>0=拆对）
            'kok_delta': kok_delta,"""

P_PART_OLD = """        if _kok_route and not _fold_sort:
            _kok_keep = [r for r in results if r.get('kok_delta', 0) <= 0]
            _kok_break = [r for r in results if r.get('kok_delta', 0) > 0]
            if _kok_keep and _kok_break:
                results[:] = _kok_keep + _kok_break
                _trace_mark('国士路线')
"""
P_PART_NEW = """        if _kok_route and not _fold_sort:
            _kok_keep = [r for r in results if r.get('kok_delta', 0) <= 0]
            _kok_break = [r for r in results if r.get('kok_delta', 0) > 0]
            if _kok_keep and _kok_break:
                results[:] = _kok_keep + _kok_break
                _trace_mark('国士路线')

        # 【r57.86】七对子路线守门（对称国士）：评分层已按七对罚拆对
        # （φ shanten=+50），但好形率分层会把拆对抬回第一 ⇒ 排序后分区。
        if CHIITOI_DISCARD_GUARD and _chiitoi_route and not _fold_sort:
            _ct_keep = [r for r in results if r.get('chiitoi_delta', 0) <= 0]
            _ct_break = [r for r in results if r.get('chiitoi_delta', 0) > 0]
            if _ct_keep and _ct_break:
                results[:] = _ct_keep + _ct_break
                _trace_mark('七对路线')
"""


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'check'
    with open(SRC, encoding='utf-8') as f:
        s = f.read()
    pairs = [('常量区', P_CONST_OLD, P_CONST_NEW),
             ('路线检测', P_ROUTE_OLD, P_ROUTE_NEW),
             ('候选delta', P_DELTA_OLD, P_DELTA_NEW),
             ('phi存储', P_PHI_OLD, P_PHI_NEW),
             ('排序分区', P_PART_OLD, P_PART_NEW)]
    if mode == 'check':
        for name, old, new in pairs:
            applied = new in s
            print(name, '已应用' if applied else '命中 %d' % s.count(old))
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
    print('r57.86 五处修改全部写入 OK')


if __name__ == '__main__':
    main()