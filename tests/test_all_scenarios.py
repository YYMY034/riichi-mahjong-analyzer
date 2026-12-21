#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试场景参考库 自动化测试脚本
逐个验证19个场景的出牌推荐是否正确
"""

import sys
import os
import time

# 导入主程序中的类
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 确保stdout不缓冲
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', write_through=True)

# 先尝试直接导入
try:
    from 日麻记牌器增强版 import MahjongTile, MahjongHandOrganizer
    print("✅ 导入成功")
except ImportError as e:
    print(f"❌ 导入失败: {e}")
    sys.exit(1)

# 测试场景数据
SCENARIOS = [
    {
        "name": "场景1: 四枚畸形块",
        "hand": [("man",4),("man",5),("man",6),("man",7),("man",9),("man",9),
                 ("pin",6),("pin",8),
                 ("sou",4),("sou",4),("sou",6),("sou",8),("sou",9),("sou",9)],
        "dora_indicator": ("sou",8),  # dora=9条
        "answer": ("sou",4),  # 切4条
        "shanten": 1,
    },
    {
        "name": "场景2: 双亚两面复合体",
        "hand": [("pin",3),("pin",4),("pin",5),("pin",6),("pin",7),
                 ("sou",1),("sou",1),("sou",2),("sou",3),("sou",7),("sou",8),("sou",8),("sou",9),("sou",9)],
        "dora_indicator": ("pin",4),  # dora=5筒
        "answer": ("sou",8),  # 切8条
        "shanten": 1,
    },
    {
        "name": "场景3: 相离两坎含dora瞄准",
        "hand": [("man",2),("man",4),("man",5),("man",6),("man",7),("man",9),("man",9),
                 ("pin",6),("pin",7),("pin",8),
                 ("sou",1),("sou",1),("sou",4),("sou",5)],
        "dora_indicator": ("man",2),  # dora=3万
        "answer": ("man",9),  # 切9万
        "shanten": 1,
    },
    {
        "name": "场景4: 三雀头最弱",
        "hand": [("man",3),("man",3),("man",5),("man",7),("man",8),("man",9),
                 ("pin",1),("pin",1),("pin",3),("pin",5),
                 ("sou",6),("sou",7),
                 ("honor",4),("honor",4)],  # 北北
        "dora_indicator": ("honor",3),  # dora=北(西指示)
        "answer": ("pin",1),  # 切1筒
        "shanten": 1,
    },
    {
        "name": "场景5: 孤立老头牌",
        "hand": [("man",7),("man",9),("man",9),
                 ("pin",6),("pin",7),
                 ("sou",1),("sou",2),("sou",2),("sou",2),("sou",4),("sou",5),("sou",6),("sou",8),("sou",9)],
        "dora_indicator": ("sou",7),  # dora=8条
        "answer": ("sou",1),  # 切1条
        "shanten": 1,
    },
    {
        "name": "场景6: 对子溢出拆愚型",
        "hand": [("man",2),("man",3),("man",6),("man",7),
                 ("pin",3),("pin",4),("pin",4),("pin",9),("pin",9),
                 ("sou",3),("sou",3),("sou",5),
                 ("honor",7),("honor",7)],  # 中中
        "dora_indicator": ("man",7),  # dora=8万
        # ---- 2026-10-15 参考正解已更正（原为「切9筒」，来自旧版五块理论）----
        # 该手牌 4 个对子：44p / 99p / 33s / 中中，另有搭子 23m / 67m / 34p 与浮牌 5s。
        #   - 七对子路线：6 - 4 = 2 向听（打出 5s 即可保持 4 对，3 张可成对共 18 枚进张）
        #   - 标准路线：0 面子 + 3 搭子 → 8 - 0 - 3... = **3 向听**
        #   → 手牌真实向听数 = min(2, 3) = **2**
        # 因此「切9筒」拆掉一对、把向听从 2 抬到 3（进张 15 → 7），是**劣化打出**；
        # 正解为「切5条」：保留 4 对，维持 2 向听。
        # 旧参考正解基于"对子溢出 6组>5组 → 拆愚型降至5组"的五块理论，且旧引擎把这里
        # 误判为 1 向听（使 shanten_change 恰为 0，绕开了向听惩罚）。
        # 引擎侧已补「七对子路线」维度（_evaluate_pair_structure：门清且对子数 >= 4 时
        # 保护真对子），不再依赖 shanten 惩罚"偶然"得到正确结论。
        "answer": ("sou",5),  # 切5条
        "shanten": 2,
    },
    {
        "name": "场景7: 拆客风暗刻激活断幺九",
        "hand": [("man",8),("man",8),
                 ("pin",4),("pin",4),("pin",6),("pin",7),
                 ("sou",3),("sou",4),("sou",6),("sou",8),("sou",8),
                 ("honor",4),("honor",4),("honor",4)],  # 北北北
        "dora_indicator": ("man",1),  # dora=2万
        "answer": ("honor",4),  # 切北
        "shanten": 1,
    },
    {
        "name": "场景8: 双坎张负担孤张端",
        "hand": [("man",4),("man",5),("man",5),("man",7),
                 ("pin",3),("pin",5),("pin",6),("pin",6),("pin",7),("pin",8),("pin",8),
                 ("sou",2),("sou",3),("sou",4)],
        "dora_indicator": ("sou",1),  # dora=2条
        "answer": ("pin",3),  # 切3筒
        "shanten": 1,
    },
    {
        "name": "场景9: 宝牌对子冗余",
        "hand": [("man",3),("man",4),("man",4),("man",7),("man",8),("man",9),
                 ("pin",7),("pin",8),("pin",8),("pin",9),
                 ("sou",3),("sou",4),("sou",5),("sou",6)],
        "dora_indicator": ("pin",7),  # dora=8筒
        "answer": ("pin",8),  # 切8筒
        "shanten": 1,
    },
    {
        "name": "场景10: 亚两面端点拆",
        "hand": [("man",4),("man",5),("man",6),("man",7),
                 ("pin",3),("pin",4),("pin",5),("pin",6),("pin",6),("pin",7),
                 ("sou",3),("sou",4),("sou",5),("sou",5)],
        "dora_indicator": ("pin",1),  # dora=2筒
        "answer": ("sou",5),  # 切5条
        "shanten": 1,
    },
    {
        "name": "场景11: 双对子长连畸形块",
        "hand": [("pin",5),("pin",6),("pin",7),("pin",7),("pin",8),
                 ("sou",1),("sou",1),("sou",2),("sou",2),("sou",3),("sou",4),("sou",5),
                 ("honor",7),("honor",7)],  # 中中
        "dora_indicator": ("honor",2),  # dora=西(南指示)
        "answer": ("sou",2),  # 切2条
        "shanten": 1,
    },
    {
        "name": "场景12: 坎张连暗刻保护 vs 顺子冗余牌",
        "hand": [("pin",3),("pin",5),("pin",5),("pin",5),("pin",6),("pin",7),
                 ("sou",5),("sou",6),("sou",7),("sou",5),("sou",7),("sou",7),("sou",8),("sou",8)],
        "dora_indicator": ("pin",2),  # dora=3筒
        "answer": ("sou",5),  # 切5条
        "shanten": 1,
    },
    {
        "name": "场景13: 456三色诱惑 vs 速立直",
        "hand": [("man",1),("man",2),("man",3),("man",1),("man",4),("man",5),("man",6),("man",4),
                 ("pin",4),("pin",5),
                 ("sou",1),("sou",1),("sou",2),("sou",4)],
        "dora_indicator": ("man",7),  # dora=8万
        "answer": ("sou",4),  # 切4条
        "shanten": 1,
    },
    {
        "name": "场景14: 好型听牌概率 > 单纯进张枚数",
        "hand": [("man",6),("man",7),("man",8),("man",9),
                 ("pin",1),("pin",1),("pin",1),("pin",2),("pin",4),
                 ("sou",4),("sou",5),("sou",7),("sou",7),("sou",7)],
        "dora_indicator": ("honor",2),  # dora=西(南指示)
        "answer": ("pin",4),  # 切4筒
        "shanten": 1,
    },
    {
        "name": "场景15: 四连复合型保护",
        "hand": [("man",1),("man",1),("man",3),("man",3),
                 ("pin",1),("pin",2),("pin",3),("pin",4),("pin",7),("pin",9),
                 ("sou",4),("sou",5),("sou",6),("sou",7)],
        "dora_indicator": ("man",9),  # dora=1万
        "answer": ("pin",1),  # 切1筒
        "shanten": 1,
    },
    {
        "name": "场景16: 副露后无役，完整顺子保护",
        "hand": [("man",7),("man",8),("man",9),
                 ("sou",2),("sou",3),("sou",4),
                 ("sou",6),("sou",7),("sou",8),
                 ("sou",6),("sou",9)],
        "dora_indicator": ("pin",4),  # dora=5筒
        "answer": ("sou",6),  # 切6条
        "shanten": 3,
        "melds": [{"tiles": [("pin",6),("pin",6),("pin",6)], "type": "pon"}],
    },
    {
        "name": "场景17: 中膨型冗余牌 vs 碰听对子保护",
        "hand": [("man",3),("man",4),
                 ("pin",2),("pin",2),("pin",5),("pin",6),("pin",6),("pin",7),
                 ("sou",3),("sou",3),("sou",5),("sou",6),("sou",6),("sou",7)],
        "dora_indicator": ("man",8),  # dora=9万
        "answer": ("sou",6),  # 切6条
        "shanten": 1,
    },
    {
        "name": "场景18: 天凤好形率优先",
        "hand": [("man",6),("man",7),("man",8),
                 ("pin",3),("pin",4),("pin",4),
                 ("sou",2),("sou",2),("sou",3),("sou",3),("sou",4),("sou",5),("sou",5),("sou",7)],
        "dora_indicator": ("man",6),  # dora=7万
        "answer": ("pin",4),  # 切4筒
        "shanten": 1,
    },
    {
        "name": "场景19: 2向听手牌有效进张总枚数",
        "hand": [("man",6),("man",7),
                 ("pin",6),("pin",6),("pin",8),
                 ("sou",2),("sou",3),("sou",4),("sou",2),("sou",3),("sou",5),("sou",7),("sou",7),("sou",8)],
        "dora_indicator": ("man",6),  # dora=7万
        "answer": ("pin",8),  # 切8筒
        "shanten": 1,
    },
    {
        # 用户 2026-10-15 实战反馈："为什么是推荐出9筒不是出白来立直"
        # 万456 / 筒89 / 条234567 / 西西 / 白 —— 已经**听牌**（打白即听7筒边张）。
        # 打9筒会把 89筒 搭子拆散、向听退到 1，是明确的劣化。
        # 修复前引擎把 9筒 排成 🥇（理由里甚至自带"❌ 出后向听数增加，不推荐"），
        # 根因是听牌档的"好形率优先分层"没排除向听劣化的候选：9筒 的
        # good_shape_rate=50% 来自**更高向听档**，与听牌档的 14% 不可比，
        # 却凭它压过了自带 +50 惩罚的总分。
        "name": "场景20: 听牌退向听的诱惑（用户实战）",
        "hand": [("man",4),("man",5),("man",6),
                 ("pin",8),("pin",9),
                 ("sou",2),("sou",3),("sou",4),("sou",5),("sou",6),("sou",7),
                 ("honor",3),("honor",3),("honor",5)],  # 西西 + 白
        "dora_indicator": ("man",1),  # dora=2万（手中没有）
        "answer": ("honor",5),  # 切白 → 听 7筒
        "shanten": 0,
    },
]


def make_tiles(tile_list):
    """从(suit, value)列表创建MahjongTile列表"""
    return [MahjongTile(s, v) for s, v in tile_list]


def run_tests():
    """运行所有测试场景"""
    # 创建一个模拟的分析器实例
    # 我们需要直接调用_smart_discard_analysis_core，但这需要完整的GUI类实例
    # 所以我们用最小化模拟

    print("=" * 60)
    print("测试场景参考库 自动化测试")
    print("=" * 60)

    # 检查是否有完整的GUI类可以导入
    try:
        import importlib
        mod = importlib.import_module("日麻记牌器增强版")

        # 查找GUI类
        gui_class = None
        for name in dir(mod):
            obj = getattr(mod, name)
            if isinstance(obj, type) and hasattr(obj, '_smart_discard_analysis_core'):
                gui_class = obj
                break

        if gui_class is None:
            print("❌ 未找到包含 _smart_discard_analysis_core 的类")
            return

        print(f"✅ 找到分析类: {gui_class.__name__}")

        # 创建实例（需要mock tkinter）
        # 由于完整的__init__需要tkinter，我们尝试更轻量的方式
        # 直接实例化并注入必要属性

        # 检查是否可以不调用__init__创建实例
        instance = gui_class.__new__(gui_class)

        # 设置必要的属性
        from collections import Counter

        # turn_manager mock
        class MockTurnManager:
            def __init__(self):
                self.wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
                self.player_wind = '东'
            def get_my_position(self):
                return 'east'
            def set_player_wind(self, w):
                self.player_wind = w
            def set_dealer_status(self, d):
                pass
            def get_relative_positions(self):
                return {'self': 'east', 'next': 'south', 'opposite': 'west', 'prev': 'north'}

        instance.turn_manager = MockTurnManager()

        # 基本属性
        import tkinter as tk
        instance.root = tk.Tk()
        instance.root.withdraw()  # 隐藏窗口

        instance.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
        instance.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        instance.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        instance.round_wind_var = tk.StringVar(value="东")
        instance.player_wind_var = tk.StringVar(value="东")
        instance.is_dealer_var = tk.BooleanVar(value=False)
        instance.current_dora_indicators = []
        instance.is_sanma = False
        instance.mini_overlay = None
        instance.riichi_players = set()
        instance._is_my_turn = True
        instance._analysis_thread = None
        instance._last_hand_snapshot = None
        instance._analysis_loading_active = False

        # Monkey-patch root.after 使其同步执行回调（避免mainloop依赖）
        _original_after = instance.root.after
        def _sync_after(ms, func=None, *args):
            if func is not None:
                try:
                    func(*args)
                except Exception:
                    pass  # 忽略UI异常
                return 0  # 返回假的after_id
            return _original_after(ms)
        instance.root.after = _sync_after
        
        # 同时patch _stop_analysis_loading 避免UI依赖
        instance._stop_analysis_loading = lambda: None
        instance._update_work_log = lambda msg: None
        instance._stop_meld_flash = lambda: None
        instance._start_mini_meld_flash = lambda *a, **kw: None

        # 分析文本区域
        instance.analysis_text = tk.Text(instance.root)

        # 推荐区
        instance.rec_text = tk.Text(instance.root)
        instance.rec_highlight_lbl = tk.Label(instance.root)

        # 工作日志
        instance.work_log_text = tk.StringVar()

        # north_tiles_drawn (3人麻将)
        instance.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}

        print("✅ 实例创建成功，开始测试...\n")

    except Exception as e:
        print(f"❌ 创建实例失败: {e}")
        import traceback
        traceback.print_exc()
        return

    passed = 0
    failed = 0
    diverged = 0
    results = []
    total_time = 0.0
    top1_count = 0

    for i, scenario in enumerate(SCENARIOS):
        name = scenario["name"]
        hand = make_tiles(scenario["hand"])
        answer = MahjongTile(*scenario["answer"])
        dora_ind = MahjongTile(*scenario["dora_indicator"])

        # 设置手牌和宝牌
        instance.player_hands['east'] = hand
        instance.player_melds['east'] = []
        instance.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
        instance.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
        instance.current_dora_indicators = [dora_ind]
        instance.riichi_players = set()
        
        # 清理缓存避免场景间干扰
        if hasattr(instance, '_shanten_cache'):
            instance._shanten_cache = {}
        if hasattr(instance, '_one_step_cache'):
            instance._one_step_cache = {}
        if hasattr(instance, '_win_tiles_cache'):
            instance._win_tiles_cache = {}
        if hasattr(instance, '_advance_count_cache'):
            instance._advance_count_cache = {}

        # 副露设置
        if "melds" in scenario:
            melds_data = []
            for m in scenario["melds"]:
                melds_data.append({
                    'tiles': [MahjongTile(s, v) for s, v in m["tiles"]],
                    'type': m["type"],
                    'is_ankan': False
                })
            instance.player_melds['east'] = melds_data

        try:
            # 计时开始
            t0 = time.perf_counter()
            
            # 调用核心分析
            instance._smart_discard_analysis_core()
            
            # 处理 root.after 回调（show_result需要主线程执行）
            for _ in range(20):
                instance.root.update()
            
            elapsed = time.perf_counter() - t0
            total_time += elapsed
            
            # 从 analysis_text 获取分析结果
            text = instance.analysis_text.get('1.0', tk.END)
            
            # 从rec_text获取推荐
            rec_text = instance.rec_text.get('1.0', tk.END) if hasattr(instance, 'rec_text') else ""
            
            # 解析推荐牌（支持🥇/🥈格式和★最佳格式）
            best_tile_str = None
            top2_strs = []
            
            # 优先从 analysis_text 解析🥇/🥈格式
            import re
            for line in text.split('\n'):
                line_stripped = line.strip()
                if '🥇' in line_stripped:
                    # 格式: "🥇 出 9万（手中2张）[进张0张] [评分:0.0]"
                    after_medal = line_stripped.split('🥇')[1].strip()
                    # 用正则提取牌名：跳过"出 "后取到"（"或"["前
                    m = re.match(r'出\s*([^\s（(]+)', after_medal)
                    if m:
                        best_tile_str = m.group(1)
                    else:
                        m2 = re.match(r'([^\s（(]+)', after_medal)
                        best_tile_str = m2.group(1) if m2 else None
                elif '🥈' in line_stripped:
                    after_medal = line_stripped.split('🥈')[1].strip()
                    m = re.match(r'出\s*([^\s（(]+)', after_medal)
                    if m:
                        t2 = m.group(1)
                    else:
                        m2 = re.match(r'([^\s（(]+)', after_medal)
                        t2 = m2.group(1) if m2 else None
                    if t2:
                        top2_strs.append(t2)
            
            # 兼容旧格式：从 rec_text 解析★最佳
            if not best_tile_str:
                for line in rec_text.split('\n'):
                    line_stripped = line.strip()
                    if '★ 最佳:' in line_stripped:
                        parts = line_stripped.split('★ 最佳:')[1].strip()
                        best_tile_str = parts.split('(')[0].strip()
                        best_tile_str = best_tile_str.split()[0] if best_tile_str else None
                    elif line_stripped and len(line_stripped) > 2 and line_stripped[0].isdigit() and '.' in line_stripped[:4]:
                        parts = line_stripped.split('(')[0].strip()
                        if '.' in parts:
                            tile_name = parts.split('.', 1)[-1].strip()
                            if tile_name:
                                top2_strs.append(tile_name.split()[0])
            
            # 如果还没找到，从 analysis_text 解析★最佳
            if not best_tile_str:
                for line in text.split('\n'):
                    if '★ 最佳:' in line:
                        parts = line.split('★ 最佳:')[1].strip()
                        best_tile_str = parts.split('(')[0].strip()

            # 判断是否通过
            answer_str = str(answer)
            is_pass = False
            rank = -1

            if best_tile_str and best_tile_str == answer_str:
                is_pass = True
                rank = 1
            elif best_tile_str:
                # 检查是否在top2
                all_recs = [best_tile_str] + top2_strs
                for idx, rec in enumerate(all_recs):
                    if rec == answer_str:
                        is_pass = True
                        rank = idx + 1
                        break

            if rank == 1:
                top1_count += 1

            status = "✅" if is_pass else "❌"
            rank_str = f"#{rank}" if rank > 0 else "未上榜"

            # 已知分歧：引擎结果与「参考正解」不一致，但已定位为参考侧的争议，
            # 不计入失败（详情见该场景的 known_divergence 注释）。
            note = scenario.get("known_divergence")
            if not is_pass and note:
                status = "⚠️"
                rank_str += "  [已知分歧]"

            if is_pass:
                passed += 1
            elif note:
                diverged += 1
            else:
                failed += 1

            result_line = f"{status} {name} | 正解:{answer_str} | 推荐:{best_tile_str} | 排名:{rank_str} | 耗时:{elapsed:.3f}s"
            results.append(result_line)
            print(result_line)
            if not is_pass and note:
                print(f"  [已知分歧] {note}")
            if not is_pass and not note:
                # 调试：打印 analysis_text 前500字符
                print(f"  [DEBUG] analysis_text前500字符:")
                print(repr(text[:500]))

        except Exception as e:
            failed += 1
            result_line = f"❌ {name} | 异常: {e}"
            results.append(result_line)
            print(result_line)
            import traceback
            traceback.print_exc()

    print("\n" + "=" * 60)
    print(f"测试结果: 通过 {passed}/{len(SCENARIOS)} | 已知分歧 {diverged}/{len(SCENARIOS)} | 失败 {failed}/{len(SCENARIOS)}")
    print(f"通过率: {passed/len(SCENARIOS)*100:.1f}%  (排除已知分歧后 {(passed+diverged)/len(SCENARIOS)*100:.1f}%)")
    print(f"Top1占比: {top1_count}/{len(SCENARIOS)} ({top1_count/len(SCENARIOS)*100:.1f}%)")
    print(f"总耗时: {total_time:.3f}s | 平均: {total_time/len(SCENARIOS):.3f}s/场景")
    print("=" * 60)

    # 详细结果
    print("\n详细结果:")
    for r in results:
        print(r)

    instance.root.destroy()


if __name__ == '__main__':
    run_tests()
