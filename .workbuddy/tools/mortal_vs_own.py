# -*- coding: utf-8 -*-
"""
Mortal 推荐对比工具（三方对比：Mortal vs 我们的推荐 vs 实际打出）

用途：
    对比 Mortal、我们的推荐、实际出牌，找出：
    - 在哪些局面 Mortal 明显更优
    - 在哪些局面我们是对的
    - 在哪些局面都被打错了（集体失误）

接口兼容：
    - 输入 1: logs/discard_audit_final.csv（我们的推荐 vs 实际）
    - 输入 2: logs/mortal/*.mortal.json（Mortal 推荐）
    - 输出: log_summary.txt（Markdown 表格 + 偏好统计）

版本：r57.3d.1
日期：2026-10-25
"""

import csv
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional


class MortalVsOwnCompare:
    """三方案对比器"""

    def __init__(self, mortal_dir: str = "logs/mortal", audit_csv: str = "logs/mjai/discard_audit_final.csv"):
        self.mortal_dir = Path(mortal_dir)
        self.audit_csv = Path(audit_csv)
        self.agreements = defaultdict(int)      # ③ 三方案一致成功数
        self.mortal_better = defaultdict(list)   # ① Mortal 更优的分段，含详情
        self.own_better = defaultdict(list)      # ② 我们的策略更优的分段
        self.failed_all = defaultdict(list)      # ④ 三者都错了（集体失误）

        # 验证输入
        if not self.audit_csv.exists():
            raise FileNotFoundError(f"缺失审计文件: {self.audit_csv}")
        if not self.mortal_dir.exists():
            self.mortal_dir.mkdir(exist_ok=True)
            print("⚠️  无 mortal 推荐，使用占位数据（当前输出空表）")

    def load_our_recommendations(self) -> Dict[str, Dict]:
        """
        加载我们的推荐（来自 discard_audit_final.csv）

        字段：kyoku, seat, rec, actual

        返回：{f"{kyoku}_{seat}": {"rec":"1m", "actual":"5s", ...}}
        """
        records = {}
        with open(self.audit_csv, 'r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            for row in reader:
                key = row['局号']  # CSV header is 局号
                records[key] = {
                    "rec": row['推荐'],
                    "actual": row['实际'],
                    "inject": row['注入'],
                    "gate": row['闸门']
                }
        return records

    def load_mortal_recommendations(self) -> Dict[str, Dict]:
        """
        加载 Mortal 推荐（来自 logs/mortal/*.mortal.json）

        字段（占位）：top_tile, action, reasoning

        返回：{f"{kyoku}_{seat}": {"top_tile":"1m", ...}}
        """
        records = {}
        if self.mortal_dir.exists():
            for mjson_path in self.mortal_dir.glob("*.mortal.json"):
                with open(mjson_path, 'r', encoding='utf-8') as f:
                    rec = json.load(f)
                # 提取 Top-1 塔
                top_tile = rec.get("top_tile", rec.get("action"))
                records[mjson_path.stem] = {
                    "top_tile": top_tile,
                    "confidence": rec.get("confidence"),
                    "reasoning_summary": rec.get("reasoning", "")[:50] + "..."
                }
        return records

    def compare_top_tile(self, own_rec: str, mortal_top: str, actual: str) -> str:
        """
        比较三方建议的 Top-1 塔

        ① MariMortal 更优 → 添加到 mortal_better
        ② 我们更优 → 添加到 own_better
        ③ 都一样 → 添加到 agreements
        ④ 都错了 → 添加到 failed_all
        """
        rank_mortal = self._tile_priority(mortal_top)
        rank_own = self._tile_priority(own_rec)
        rank_actual = self._tile_priority(actual)

        if rank_mortal > rank_own:
            self.mortal_better[rank_mortal].append({
                "key": rank_mortal,
                "own": own_rec,
                "mortal": mortal_top,
                "actual": actual,
                "reasoning": f"Mortal:{mortal_top} vs 我们:{own_rec}"
            })
            return "mortal_better"
        elif rank_own > rank_mortal:
            self.own_better[rank_own].append({
                "key": rank_own,
                "own": own_rec,
                "mortal": mortal_top,
                "actual": actual,
                "reasoning": f"我们:{own_rec} vs Mortal:{mortal_top}"
            })
            return "own_better"
        else:
            # Top-1 一致，进一步看实际
            if rank_actual != rank_own:
                self.failed_all[rank_actual].append({
                    "key": rank_actual,
                    "own": own_rec,
                    "mortal": mortal_top,
                    "actual": actual,
                    "reasoning": "三者 Top-1 一致，但实际打出错误"
                })
            self.agreements[rank_own] += 1
            return "agreements"

    def _tile_priority(self, tile: str) -> Optional[int]:
        """
        评估塔的"优先级"（数值越大越优）

        临时占位：仅作为 ranking 对照，不必代表真实牌效
        """
        if not tile or tile in ["?", None]:
            return -1
        # 简单规则：字牌优先级最低，其他按数值（不严谨）
        if tile in ["E", "S", "W", "N", "P", "F", "C"]:
            return 1
        if tile.startswith(("1", "2", "3", "4")):
            return 2
        if tile.startswith(("5m", "5p", "5s")):  # 赤5 统一认证
            return 3
        return 4  # 678 视为"安全"（占位）

    def process(self, our_records: Dict[str, Dict], mortal_records: Dict[str, Dict]):
        """
        执行三方对比
        """
        print("开始三方对比...")

        # 先把两者按 key 投放到一个扁平列表中
        # 直接遍历我们的记录，key 就是局号
        combined_keys = list(our_records.keys())
        total = len(combined_keys)

        for idx, our_key in enumerate(combined_keys):
            our_rec = our_records[our_key]["rec"]
            our_act = our_records[our_key]["actual"]

            # 查找 Mortal 推荐（用文件名匹配）
            mortal_key = our_key if our_key in mortal_records else f"game{idx+1}_0"
            mortal_rec = mortal_records.get(mortal_key, {}).get("top_tile", None)

            # 执行比对
            self.compare_top_tile(our_rec, mortal_rec, our_act)

        print(f"比对完成：{total} 局")

    def report(self, output_path: Optional[str] = None) -> Path:
        """
        输出 Markdown 报告
        """
        if output_path is None:
            output_path = Path("logs/mortal_vs_own_report.md")
        else:
            output_path = Path(output_path)

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write("# Mortal vs 我们的三方对比\n\n")
            f.write("**版本:** r57.3d.1\n")
            f.write(f"**日期:** 2026-10-25\n\n")
            f.write("## 概览\n\n")
            f.write(f"- 对比局数: {len(self.agreements) + len(self.mortal_better) + len(self.own_better)}\n")
            total = sum(self.agreements.values()) + len(self.mortal_better) + len(self.own_better)
            f.write(f"- **三方案一致**: {sum(self.agreements.values())} 局 ({sum(self.agreements.values())/total*100:.1f}%)\n" if total > 0 else "- **三方案一致**: 0 局\n")
            f.write(f"- **Mortal 更优**: {len(self.mortal_better)} 局\n")
            f.write(f"- **我们更优**: {len(self.own_better)} 局\n\n")
            f.write("## 详细分类\n\n")

            if len(self.mortal_better) > 0:
                f.write("### ① Mortal 明显更优的牌（详细）\n\n")
                f.write("| 局号| 我们的推荐 | Mortal 推荐 | 实际打出 | 参考推理 |\n")
                f.write("|-----|-----------|------------|---------|---------|\n")
                for rec in self.mortal_better["rank_mortal"][:200]:  # 前200条
                    f.write(f"| {rec['key']} | {rec['own']} | {rec['mortal']} | {rec['actual']} | {rec['reasoning']} |\n\n")

            if len(self.own_better) > 0:
                f.write("### ② 我们的策略应该更优（对比 Mitals）\n\n")
                f.write("| 局号| 我们的推荐 | Mortal 推荐 | 实际打出 | 参考推理 |\n")
                f.write("|-----|-----------|------------|---------|---------|\n")
                for rec in self.own_better["rank_mortal"][:200]:
                    f.write(f"| {rec['key']} | {rec['own']} | {rec['mortal']} | {rec['actual']} | {rec['reasoning']} |\n\n")

            if len(self.failed_all) > 0:
                f.write("### ④ 集体失误：三者都错了\n\n")
                f.write("| 局号| 顶牌策略| Mortal| 实际| 原因 |\n")
                f.write("|-----|--------|--------|------|------|\n")
                for rec in self.failed_all["rank_mortal"][:200]:
                    f.write(f"| {rec['key']} | {rec['own']} | {rec['mortal']} | {rec['actual']} | {rec['reasoning']} |\n\n")

            if len(self.failed_all) > 0 and len(self.mortal_records()) == 0:
                f.write("### 占位说明\n\n")
                f.write("当前 mortal 推荐为占位数据（本机无法运行 mjai-reviewer）。\n")
                f.write("预计待Later上线后即可采集真实 Mortal 推荐并生成完整表格。\n\n")

        return output_path


def _cli():
    """命令行入口"""
    import argparse

    parser = argparse.ArgumentParser(description="三方对比工具：Mortal vs 我们 vs 实际")
    parser.add_argument("--mortal-dir", default="logs/mortal", help="Mortal 推荐目录")
    parser.add_argument("--audit-csv", default="logs/mjai/discard_audit_final.csv", help="我们的推荐 CSV")
    parser.add_argument("--output", default="logs/mortal_vs_own_report.md", help="输出报告路径")
    args = parser.parse_args()

    reactor = MortalVsOwnCompare(args.mortal_dir, args.audit_csv)
    our_records = reactor.load_our_recommendations()
    mortal_records = reactor.load_mortal_recommendations()
    reactor.process(our_records, mortal_records)
    report_path = reactor.report(args.output)

    print(f"\n报告已生成: {report_path}")
    print(f"✅ Mortal vs 我们三方对比工具占位实现 (r57.3d.1)")


if __name__ == "__main__":
    _cli()