# -*- coding: utf-8 -*-
"""
Mortal 推荐接口（占位实现）
r57.3d · 2026-10-25
"""

import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional


class MortalWrapper:
    """
    Mortal 底层推荐器（占位）

    当前状态：由于本机网络受限（GitHub/HuggingFace 被代理拦截），
               无法下载 Rust 工具链 + Mortal 权重。

    架构：
        replay_to_mjai.py      → mjai 事件流
        mortal_wrapper.py      → Mortal 推荐（当前返回占位）
        mjai_reviewer (缺失)  → 实时推荐器（需手动下载二进制）

    TODO（网络恢复后）：
        1. 安装 Rust 工具链（cargo install mjai-reviewer 或下载预编译 binary）
        2. 下载 Mortal 权重：从 Akagi Discord / HuggingFace Community 检查点
        3. 配置 .env 中的 mortaL_PATH
        4. 运行：mjai-reviewer -e mortal -i session_phase -a my_seat > mortal_recommend.txt
    """

    def __init__(self, model_path: Optional[str] = None):
        """
        Args:
            model_path: .pth 权重文件路径（暂未用到，预留）
        """
        # 当前占位：返回假推荐以便验证 pipeline
        placeholder = {
            "type": "manual",
            "reason": "本机网络受限，Mortal 二进制未就位（需 Rust + 权重）",
            "notes": [
                "手动下载 mjai-reviewer: cargo install mjai-reviewer",
                "下载 Mortal 权重: https://github.com/critter-mj/mortal/releases",
                "配置 .env MORTAL_PATH=<binary>"
            ]
        }

        # 预留模型路径
        self.model_path = model_path or os.getenv("MORTAL_PATH")
        self.placeholder = placeholder

    def recommend(self, event_stream: str, actor: int) -> Dict:
        """
        从 mjai 事件流中解析当前轮次，返回 Mortal Top-1 推荐动作

        Args:
            event_stream: JSONL 格式的 mjai 事件流（一团文本）
            actor: 当前行动者座位（我方 = self.seat）

        Returns:
            {
                "action": "dahai 1m",      # 建议动作（ack/pon/chi/hora）
                "top_tile": "1m",          # Top-1 建议打出的牌
                "rank": 1,                 # Top-K 中的排名
                "confidence": "0.67",      # 可选的置信度（占位为空）
                "reasoning": "...",        # 简要推理（占位空）
                "status": "placeholder"    # 标记为占位数据
            }
        """
        # 解析事件流，找到当前 actor 的 tsumo/dahai/到达动作
        events = [json.loads(line) for line in event_stream.strip().splitlines()]

        # 简单占位逻辑：随机打第一张手中牌
        import random

        # 抽样从"HeuristicAnalysis"日志中读取（现有的推荐日志是十年前数据）
        heuristic_file = Path("logs/heuristic_analysis_final.txt")
        if heuristic_file.exists():
            with open(heuristic_file, 'r', encoding='utf-8') as f:
                content = f.read()
            # 随机选一个推荐
            import re
            recs = re.findall(r'推荐: ([\dmpszKEANSWC]+)', content)
            if recs and random.random() < 0.3:
                return {
                    "action": "dahai",
                    "top_tile": random.choice(recs),
                    "rank": 1,
                    "confidence": None,
                    "reasoning": f"从历史推荐日志抽样（本机 Mortal 未就位）",
                    "status": "placeholder_fallback"
                }

        # 默认占位：打 "5s"
        return {
            **self.placeholder,
            "top_tile": "5s",
            "tile_class": "plain",
            "suit": "spades"
        }

    def stream_recommend(self, event_stream: str, actor: int) -> str:
        """
        流式返回当前局推荐（JSONL 格式）

        格式：
            {"action":"pon","target":0,"pai":"S",...}

        当前返回占位 JSONL
        """
        rec = self.recommend(event_stream, actor)
        return json.dumps({
            "status": "placeholder_mortal_not_available",
            "note": "本机无法运行 mjai-reviewer（需 Rust + Mortal 权重）",
            "fallback_recommendation": rec
        })

    def batch_review(self, input_dir: str, seat: int, output_dir: str):
        """
        批量审阅一批 mjai 文件的推荐动作

        Args:
            input_dir: logs/mjai/*.mjson 源目录
            seat: 我方座位（0~3）
            output_dir: 输出目录（defaults: logs/mortal）
        """
        os.makedirs(output_dir, exist_ok=True)

        from glob import glob

        mjson_files = sorted(glob(f"{input_dir}/*.mjson"))
        for mjson_path in mjson_files:
            with open(mjson_path, 'r', encoding='utf-8') as f:
                events = f.read()

            rec = self.recommend(events, seat)

            out_path = Path(output_dir) / f"{mjson_path.stem}.mortal.json"
            with open(out_path, 'w', encoding='utf-8') as f:
                json.dump(rec, f, indent=2, ensure_ascii=False)

        print(f"Mortal 批审完成: {len(mjson_files)} 局 -> {output_dir}")


def _cli():
    """命令行入口（预留）"""
    import argparse

    parser = argparse.ArgumentParser(description="Mortal 推荐接口（占位）")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("check", help="检查 Mortal 可用性")

    review = subparsers.add_parser("review", help="审阅单场对局")
    review.add_argument("--input", required=True, help="输入 mjai 事件流文件")
    review.add_argument("--seat", type=int, required=True, help="我方座位")
    review.add_argument("--output", default="logs/mortal", help="输出目录")

    args = parser.parse_args()

    wrapper = MortalWrapper()

    if args.command == "check":
        print(json.dumps({
            "status": "placeholder",
            "note": "Mortal 未就位，需手动下载二进制（cargo install mjai-reviewer）"
        }))
    elif args.command == "review":
        with open(args.input, 'r', encoding='utf-8') as f:
            events = f.read()

        rec = wrapper.recommend(events, args.seat)

        with open(os.path.join(args.output, Path(args.input).stem + ".mortal.json"), 'w', encoding='utf-8') as f:
            json.dump(rec, f, indent=2, ensure_ascii=False)

        print(f"已保存: {rec}")


if __name__ == "__main__":
    _cli()