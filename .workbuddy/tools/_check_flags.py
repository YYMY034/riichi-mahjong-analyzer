# -*- coding: utf-8 -*-
"""关键开关速查（1 秒，不加载 1.4MB 主程序）

为什么需要：2026-11-01 出现过「`TOP1_SHANTEN_GUARD` 被改回 `== 'never'`
恒 False」的静默地雷 —— 源码里闸门关死，只有跑着的旧进程里是开的。
`probe_r5787_guard.py` 的 T0 能抓到，但它要 import 整个模块（几秒）；
本脚本只读文本，可以在**每次跑完回归之后**立刻核对。

用法： <python314> .workbuddy/tools/_check_flags.py
退出码：0 全对 / 1 有偏差
"""
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')

# (常量名, 期望的正则, 说明)
WANT = [
    ('TOP1_SHANTEN_GUARD',
     r"TOP1_SHANTEN_GUARD = os\.environ\.get\('ZSMJ_TOP1_NO_REGRESS', '1'\) != '0'",
     'r57.87 向听后置闸门默认开（曾两次被写成 == \'never\' 而静默关死）'),
    ('TOP1_SAFETY_GATE',
     r"TOP1_SAFETY_GATE = os\.environ\.get\('ZSMJ_TOP1_SAFETY_GATE', '1'\) != '0'",
     'r57.96 守门漏终局闸门默认开'),
    ('VETO_TENPAI_STRICT',
     r"VETO_TENPAI_STRICT = os\.environ\.get\('ZSMJ_VETO_TENPAI_STRICT', '1'\) != '0'",
     'r57.95 已听牌时停用回落档9'),
    ('DEAD_WAIT_GUARD',
     r"DEAD_WAIT_GUARD = os\.environ\.get\('ZSMJ_DEAD_WAIT_GUARD', '1'\) != '0'",
     'r57.94b 死待换听'),
    ('SAFE_DANGER_THR',
     r"SAFE_DANGER_THR = int\(os\.environ\.get\('ZSMJ_SAFE_THR', '8'\)\)",
     'r57.97 守门安全线默认 8（7 档 A/B 否决）'),
    ('RIICHI_TANKI_GUARD_MIN',
     r"RIICHI_TANKI_GUARD_MIN = int\(os\.environ\.get\('ZSMJ_TANKI_GUARD_MIN', '3'\)\)",
     'r57.98 单骑/嵌张愚形门槛默认 3'),
    ('LATE_WALL_SPEED_GUARD',
     r"LATE_WALL_SPEED_GUARD = os\.environ\.get\('ZSMJ_LATE_WALL_SPEED', '0'\) == '1'",
     'r57.91 晚盘提速默认关'),
    ('KINGDOM_OPP_BIGMELD_GUARD',
     r"KINGDOM_OPP_BIGMELD_GUARD = True",
     '默认档副露大手闸门开（银间档才关）'),
    ('KOKUSHI_UKEIRE_STRICT',
     r"KOKUSHI_UKEIRE_STRICT = os\.environ\.get\('ZSMJ_KOKUSHI_UKEIRE', '1'\) != '0'",
     'r57.99 国士不许污染进张（默认开）'),
    ('AUTO_PLAY_FORB_FALLBACK',
     r"AUTO_PLAY_FORB_FALLBACK = os\.environ\.get\('ZSMJ_FORB_FALLBACK', '1'\) != '0'",
     'r58.0 禁打牌改挑次优（默认开）'),
    ('WAIT_RERANK_FURITEN',
     r"WAIT_RERANK_FURITEN = os\.environ\.get\('ZSMJ_WAIT_FURITEN', '1'\) != '0'",
     'r58.1 振听待牌不许按能荣和算和率（默认开）'),
    ('GANG_FAIL_GIVEUP',
     r"GANG_FAIL_GIVEUP = int\(os\.environ\.get\('ZSMJ_GANG_GIVEUP', '2'\) or 2\)",
     'r58.2 杠连续没落地就放弃、回落出牌（默认 2 次）'),
    ('RIICHI_TSUMOGIRI',
     r"RIICHI_TSUMOGIRI = os\.environ\.get\('ZSMJ_RIICHI_TSUMOGIRI', '1'\) != '0'",
     'r58.3 立直后也注入摸切（默认开；关掉=立直后整局不代打）'),
    ('DANGER_GAP_GUARD',
     r"DANGER_GAP_GUARD = os\.environ\.get\('ZSMJ_DANGER_GAP_GUARD', '1'\) != '0'",
     'r58.4 危险度差 1~2 档不许换掉听牌/活待（默认开）'),
    ('DANGER_GAP_MIN',
     r"DANGER_GAP_MIN = int\(os\.environ\.get\('ZSMJ_DANGER_GAP_MIN', '4'\)\)",
     'r58.4 "差多少档才算真被守门压下去" 默认 4'),
    ('LIFT_VETO_SHANTEN2_FLOOR',
     r"LIFT_VETO_SHANTEN2_FLOOR = int\(os\.environ\.get\('ZSMJ_LIFT_VETO_FLOOR2', '9'\)\)",
     'r58.5 2 向听及以上的否决门槛默认 9（= 守门线 8 + 1）'),
    ('DARK_TRIPLE_GUARD',
     r"DARK_TRIPLE_GUARD = os\.environ\.get\('ZSMJ_DARK_TRIPLE', '1'\) != '0'",
     'r58.6 暗刻骨架通道（三暗刻/四暗刻进大番评分，默认开）'),
    ('DARK_TRIPLE_DONE',
     r"DARK_TRIPLE_DONE = float\(os\.environ\.get\('ZSMJ_DARK_TRIPLE_DONE', '3\.0'\)\)",
     'r58.6 三暗刻已成立的路线分默认 3.0（同三色同顺）'),
    ('DARK_TRIPLE_NEAR',
     r"DARK_TRIPLE_NEAR = float\(os\.environ\.get\('ZSMJ_DARK_TRIPLE_NEAR', '2\.0'\)\)",
     'r58.6 三暗刻差一步的路线分默认 2.0（标定：让差一手越过 6.5）'),
    ('RIICHI_EARLY_WALL_MIN',
     r"RIICHI_EARLY_WALL_MIN = int\(os\.environ\.get\('ZSMJ_RIICHI_EARLY_WALL', '40'\)\)",
     'r58.6b 早巡的牌山下限默认 40（>= 此值按早巡放宽门槛）'),
    ('RIICHI_EARLY_POT_RELIEF',
     r"RIICHI_EARLY_POT_RELIEF = float\(\s*os\.environ\.get\('ZSMJ_RIICHI_EARLY_RELIEF', '1\.5'\)\)",
     'r58.6b 早巡大番门槛的放宽量默认 1.5（6.5 → 5.0）'),
    ('WAIT_RERANK_BIG',
     r"WAIT_RERANK_BIG = os\.environ\.get\('ZSMJ_WAIT_BIG', '1'\) != '0'",
     'r58.8 待牌和率重排不许拆掉已成立的大番（默认开）'),
    ('WAIT_RERANK_BIG_GAP',
     r"WAIT_RERANK_BIG_GAP = float\(\s*os\.environ\.get\('ZSMJ_WAIT_BIG_GAP', '1\.0'\)\)",
     'r58.8 大番分差多少档才让位默认 1.0（暗刻相邻档差正好 1.0）'),
    ('DEAD_SWAP_KEEP_SAFE',
     r"DEAD_SWAP_KEEP_SAFE = os\.environ\.get\('ZSMJ_DEAD_SWAP_KEEP', '1'\) != '0'",
     'r58.9 死待时「保听牌换听」优先于「退向听换听」并豁免守门（默认开）'),
    ('WAIT_RERANK_BIG_LIVE',
     r"WAIT_RERANK_BIG_LIVE = os\.environ\.get\('ZSMJ_WAIT_BIG_LIVE', '1'\) != '0'",
     'r58.13 大番档必须过「待牌活张」闸门（默认开）'),
    ('WAIT_RERANK_BIG_LIVE_RATIO',
     r"WAIT_RERANK_BIG_LIVE_RATIO = float\(\s*os\.environ\.get\('ZSMJ_WAIT_BIG_LIVE_RATIO', '0\.5'\)\)",
     'r58.13 活张低于最优的 50% 就不许拿大番 0 档'),
    ('ENDGAME_DROP_TENPAI',
     r"ENDGAME_DROP_TENPAI = os\.environ\.get\('ZSMJ_ENDGAME_DROP_TENPAI', '1'\) != '0'",
     'r58.16 终盘 + 保听牌比退听最安全危险 ≥5 档 ⇒ 退向听换安全（默认开）'),
    ('MELD_PAY_GATE',
     r"MELD_PAY_GATE = os\.environ\.get\('ZSMJ_MELD_PAY_GATE', '1'\) != '0'",
     'r58.17 副露打点闸门：门清别为役牌 1 番拆门清（默认开）'),
    ('SAFETY_GATE_DROP_TENPAI',
     r"SAFETY_GATE_DROP_TENPAI = os\.environ\.get\("
     r"\s*'ZSMJ_SAFETY_GATE_DROP_TENPAI', '0'\) != '0'",
     'r58.24 退向听兜底默认关（EV 负：+316 vs 0）'),
    ('FOLD_WARN_TP',
     r"FOLD_WARN_TP = int\(os\.environ\.get\('ZSMJ_FOLD_WARN_TP', '85'\)\)",
     'r58.23 预警档对齐实测 p50(85)，旧值 70 落在 p50 之下'),
    ('FOLD_HOT_TP',
     r"FOLD_HOT_TP = int\(os\.environ\.get\('ZSMJ_FOLD_HOT_TP', '99'\)\)",
     'r58.23 高危档对齐实测 p95(99)，旧值 85 落在 p50 之下'),
    ('NOYAKU_MENZEN_RON_GUARD',
     r"NOYAKU_MENZEN_RON_GUARD = float\(\s*os\.environ\.get\('ZSMJ_NOYAKU_RON_GUARD', '2\.0'\)\)",
     'r58.25 门清"荣和无役"罚分 6.0→2.0（自摸仍有 1 番）'),
    ('NOYAKU_PAIR_EXEMPT_TENPAI',
     r"NOYAKU_PAIR_EXEMPT_TENPAI = os\.environ\.get\(\s*'ZSMJ_NOYAKU_PAIR_EXEMPT_TENPAI', '1'\) != '0'",
     'r58.70 已听牌时役牌对豁免让位于直接和了判据（副露死听不再被洗白）'),
    ('TSUMOGIRI_ALIGN_SNAPSHOT',
     r"TSUMOGIRI_ALIGN_SNAPSHOT = os\.environ\.get\(\s*'ZSMJ_TSUMOGIRI_ALIGN', '1'\) != '0'",
     'r58.71b 读牌同步时摸切分子按分母长度对齐'),
    ('RIVER_MERGE_MODE',
     r"RIVER_MERGE_MODE = os\.environ\.get\('ZSMJ_RIVER_MERGE', '1'\) != '0'",
     'r58.72 牌河只补不删（快照滞后不许缩水）'),
    ('HOUJU_PROBE_ON',
     r"HOUJU_PROBE_ON = os\.environ\.get\('ZSMJ_HOUJU_PROBE', '1'\) != '0'",
     'r58.73 放铳归因埋点（只记录，不改决策）'),
    ('TSUMOGIRI_CLAMP_ON_READ',
     r"TSUMOGIRI_CLAMP_ON_READ = os\.environ\.get\(\s*'ZSMJ_TSUMOGIRI_CLAMP', '1'\) != '0'",
     'r58.80 读牌读取点把摸切标记截到牌河长度（被碰走的牌不留残影）'),
    ('HEARTBEAT_ON',
     r"HEARTBEAT_ON = os\.environ\.get\('ZSMJ_HEARTBEAT', '1'\) != '0'",
     'r58.81 崩溃定位心跳（独立线程每30秒一行 ALIVE）'),
    ('HEARTBEAT_SEC',
     r"HEARTBEAT_SEC = int\(os\.environ\.get\('ZSMJ_HEARTBEAT_SEC', '30'\)\)",
     'r58.81 心跳间隔秒数（默认 30）'),
    ('SAFETY_GATE_SAFE_MAX',
     r"SAFETY_GATE_SAFE_MAX = int\(os\.environ\.get\('ZSMJ_SAFETY_GATE_SAFE_MAX', '3'\)\)",
     'r58.21 拆听牌必须有安全证据（危险度 <= 3 或现物）'),
    ('RIICHI_EXPECT_HAN',
     r"RIICHI_EXPECT_HAN = float\(os\.environ\.get\('ZSMJ_RIICHI_EXPECT_HAN', '1\.6'\)\)",
     'r58.17b 门清立直等效番数 1.6（只在打点闸门内叠加，基线函数保持 +1.0）'),
]


def main():
    src = open(SRC, encoding='utf-8').read()
    bad = []
    for name, pat, why in WANT:
        ok = re.search(pat, src) is not None
        # 额外抓"同名常量存在但内容不符"的情况，避免拼错正则就静默通过
        present = re.search(r'^%s = ' % re.escape(name), src, re.M) is not None
        line = ''
        m = re.search(r'^%s = .*$' % re.escape(name), src, re.M)
        if m:
            line = m.group(0).strip()
        print('%s %-24s %s' % ('✅' if ok else '❌', name, why))
        if not ok:
            print('     实际: %s' % (line or '（找不到该常量）'))
            if not present:
                print('     ⚠️ 常量整个消失 —— 可能被别的补丁删掉了')
            bad.append(name)
    print('-' * 70)
    if bad:
        print('❌ %d 项不符：%s' % (len(bad), ', '.join(bad)))
        return 1
    print('✅ 全部 %d 项开关符合预期' % len(WANT))
    return 0


if __name__ == '__main__':
    sys.exit(main())
