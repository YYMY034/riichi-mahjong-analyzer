#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日麻记牌器完整版
在完整版基础上添加完整的上下游家系统和智能轮换机制

核心功能：
1. 输入自风场风后自动识别其他家风位
2. 实时显示当前为谁记牌  
3. 自动轮换机制（按场风逻辑）
4. 深度学习碰牌逻辑，建立各家操作按钮
5. 智能出牌分析和轮换
"""

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import random
from collections import Counter
import datetime
import json

# 导入分析模块
from mahjong_analyzer_complete import MahjongTile, YakuAnalyzer, WinProbabilityCalculator
from wind_analyzer import MahjongTurnManager, WindAnalyzer


class EventLogger:
    """事件日志系统 - 记录完整的游戏事件历史"""
    
    def __init__(self):
        self.events = []
        
    def log_event(self, event_type, actor, tile=None, source_position=None, details=None):
        """记录一个事件"""
        event = {
            'timestamp': datetime.datetime.now().isoformat(),
            'type': event_type,  # 'draw', 'discard', 'chi', 'pon', 'kan', 'ron'
            'actor': actor,      # 操作方
            'tile': str(tile) if tile else None,
            'source_position': source_position,  # 牌来源方位
            'details': details or {}
        }
        self.events.append(event)
        return event


class CompleteMahjongRecordGUI:
    """完整的日麻记牌器GUI"""
    
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("日麻记牌器 (完整版)")
        self.root.geometry("1400x900")
        
        # ===== 核心数据系统 =====
        
        # 四家完整手牌系统（不仅仅是我的）
        self.player_hands = {
            'east': [],   # 东家手牌
            'south': [],  # 南家手牌  
            'west': [],   # 西家手牌
            'north': []   # 北家手牌
        }
        
        # 四家公开舍牌池（必须诚实记录）
        self.public_discards = {
            'east': [],   # 东家舍牌池
            'south': [],  # 南家舍牌池
            'west': [],   # 西家舍牌池
            'north': []   # 北家舍牌池
        }
        
        # 各家的碰杠明牌组
        self.player_melds = {
            'east': [],   # 明牌组列表
            'south': [],
            'west': [],
            'north': []
        }
        
        # 基于自风和场风的位置管理
        self.wind_analyzer = WindAnalyzer()
        self.turn_manager = MahjongTurnManager()
        
        # 事件日志系统
        self.event_logger = EventLogger()
        
        # 碰杠吃建议缓存
        self.meld_advice = {
            'pon': [],
            'kan': [],
            'chi': []
        }
        
        # 待处理的碰杠吃事件
        self.pending_meld = None
        
        # 环境设置
        self.player_wind_var = tk.StringVar(value="东")  # 我的门风
        self.round_wind_var = tk.StringVar(value="东")   # 场风
        self.is_dealer_var = tk.BooleanVar(value=False)  # 是否是庄家
        
        # 当前记录状态
        self.current_record_position = 'east'  # 当前在记录谁家
        self.record_mode = 'discard'  # discard摸牌/meld碰杠吃操作
        
        # 即时轮换显示变量
        self.current_position_display = tk.StringVar(value="等待开始")
        
        # 创建界面
        self._setup_ui()
        
        # 锁定按钮状态管理
        self._update_button_states()
        
    def _setup_ui(self):
        """创建用户界面"""
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # 顶部标题区域 - 显示当前轮到谁
        title_frame = ttk.LabelFrame(main_frame, text="🎯 当前状态", padding="10")
        title_frame.grid(row=0, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(0, 10))
        
        # 大字体显示当前轮到谁  
        self.turn_display_label = tk.Label(
            title_frame, 
            textvariable=self.current_position_display,
            font=('微软雅黑', 16, 'bold'),
            fg='blue'
        )
        self.turn_display_label.pack(pady=5)
        
        # 环境设置区域
        env_frame = ttk.LabelFrame(main_frame, text="🌍 环境设置", padding="10")
        env_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=5)
        
        ttk.Label(env_frame, text="我的门风:").grid(row=0, column=0, padx=5)
        player_wind_combo = ttk.Combobox(
            env_frame, 
            textvariable=self.player_wind_var,
            values=["东", "南", "西", "北"], 
            width=5,
            state="readonly"
        )
        player_wind_combo.grid(row=0, column=1, padx=5)
        player_wind_combo.bind('<<ComboboxSelected>>', self._on_wind_changed)
        
        ttk.Label(env_frame, text="场风:").grid(row=0, column=2, padx=5)
        round_wind_combo = ttk.Combobox(
            env_frame,
            textvariable=self.round_wind_var, 
            values=["东", "南", "西", "北"],
            width=5,
            state="readonly"
        )
        round_wind_combo.grid(row=0, column=3, padx=5)
        
        ttk.Checkbutton(env_frame, text="我是庄家", variable=self.is_dealer_var).grid(row=0, column=4, padx=5)
        
        ttk.Button(env_frame, text="重新开始游戏", command=self._start_new_game).grid(row=0, column=5, padx=10)
        
        # 风位关系显示区域
        wind_frame = ttk.LabelFrame(main_frame, text="🧭 风位关系", padding="10")
        wind_frame.grid(row=1, column=1, sticky=(tk.W, tk.E, tk.N, tk.S), padx=(10, 0))
        
        self.wind_relations_text = tk.Text(wind_frame, height=6, width=30, font=('Courier', 10))
        self.wind_relations_text.grid(row=0, column=0)
        self._update_wind_relations_display()
        
        # 主要操作区域
        main_control_frame = ttk.Frame(main_frame)
        main_control_frame.grid(row=2, column=0, columnspan=2, sticky=(tk.W, tk.E, tk.N, tk.S), pady=10)
        
        # 手牌输入区域
        hand_frame = ttk.LabelFrame(main_control_frame, text="🎴 手牌管理", padding="10")
        hand_frame.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=5)
        
        # 当前手牌显示（大字体）
        self.current_hand_display = tk.Text(hand_frame, height=3, width=100, font=('Courier', 12))
        self.current_hand_display.grid(row=0, column=0, columnspan=20, pady=(0, 10), sticky="ew")
        
        # 创建牌按钮
        self._create_tile_buttons(hand_frame)
        
        # 控制按钮
        ttk.Button(hand_frame, text="清空手牌", command=self._clear_current_hand).grid(row=6, column=0, padx=3)
        ttk.Button(hand_frame, text="随机13张", command=self._generate_random_hand).grid(row=6, column=1, padx=3)
        ttk.Button(hand_frame, text="删除牌", command=self._delete_tile).grid(row=6, column=2, padx=3)
        
        # 出牌操作区域
        discard_frame = ttk.LabelFrame(main_control_frame, text="🃏 出牌操作", padding="10")
        discard_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=5)
        
        # 出牌按钮区域
        discard_btn_frame = ttk.Frame(discard_frame)
        discard_btn_frame.grid(row=0, column=0, pady=5)
        
        ttk.Label(discard_btn_frame, text="出牌:").pack(side="left", padx=5)
        self.discard_var = tk.StringVar()
        self.discard_combo = ttk.Combobox(
            discard_btn_frame, 
            textvariable=self.discard_var,
            width=15,
            state="readonly"
        )
        self.discard_combo.pack(side="left", padx=5)
        ttk.Button(discard_btn_frame, text="出牌", command=self._discard_tile).pack(side="left", padx=5)
        
        # 碰杠吃操作区域
        meld_frame = ttk.LabelFrame(main_control_frame, text="🔄 碰杠吃操作", padding="10")
        meld_frame.grid(row=2, column=0, sticky=(tk.W, tk.E), pady=5)
        
        meld_btn_frame = ttk.Frame(meld_frame)
        meld_btn_frame.grid(row=0, column=0, pady=5)
        
        ttk.Button(meld_btn_frame, text="碰", command=self._pon_action).pack(side="left", padx=3)
        ttk.Button(meld_btn_frame, text="杠", command=self._kan_action).pack(side="left", padx=3)
        ttk.Button(meld_btn_frame, text="吃", command=self._chi_action).pack(side="left", padx=3)
        
        # 分析区域
        analysis_frame = ttk.LabelFrame(main_control_frame, text="📊 分析结果", padding="10")
        analysis_frame.grid(row=3, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        
        analysis_button_frame = ttk.Frame(analysis_frame)
        analysis_button_frame.grid(row=0, column=0, pady=5)
        
        ttk.Button(analysis_button_frame, text="🔍 分析手牌", command=self._analyze_hand).pack(side="left", padx=5)
        ttk.Button(analysis_button_frame, text="🔄 碰杠吃分析", command=self._analyze_melds).pack(side="left", padx=5)
        ttk.Button(analysis_button_frame, text="🎉 宣布和牌!", command=self._declare_win).pack(side="left", padx=5)
        
        # 分析结果显示
        self.analysis_text = tk.Text(analysis_frame, height=15, width=80, font=('Courier', 10))
        analysis_scrollbar = ttk.Scrollbar(analysis_frame, orient=tk.VERTICAL, command=self.analysis_text.yview)
        self.analysis_text.configure(yscrollcommand=analysis_scrollbar.set)
        
        self.analysis_text.grid(row=1, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        analysis_scrollbar.grid(row=1, column=1, sticky=(tk.N, tk.S))
        
        # 自动轮换控制区域
        auto_frame = ttk.LabelFrame(main_control_frame, text="🤖 自动轮换", padding="10")
        auto_frame.grid(row=0, column=1, rowspan=4, sticky=(tk.W, tk.E, tk.N, tk.S), padx=(10, 0))
        
        # 轮换模式选择
        mode_frame = ttk.Frame(auto_frame)
        mode_frame.grid(row=0, column=0, pady=5)
        
        ttk.Radiobutton(mode_frame, text="手动模式", variable=tk.StringVar(value="manual"), value="manual").pack(side="left")
        ttk.Radiobutton(mode_frame, text="自动模式", variable=tk.StringVar(value="auto"), value="auto", command=self._enable_auto_mode).pack(side="left")
        
        # 自动轮换状态显示
        status_frame = ttk.LabelFrame(auto_frame, text="轮换状态", padding="5")
        status_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=5)
        
        self.auto_status_text = tk.Text(status_frame, height=10, width=40, font=('Courier', 9))
        auto_status_scrollbar = ttk.Scrollbar(status_frame, orient=tk.VERTICAL, command=self.auto_status_text.yview)
        self.auto_status_text.configure(yscrollcommand=auto_status_scrollbar.set)
        
        self.auto_status_text.grid(row=0, column=0, sticky=(tk.W, tk.E))
        auto_status_scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        
        status_frame.columnconfigure(0, weight=1)
        
        # 快速操作按钮
        quick_frame = ttk.LabelFrame(auto_frame, text="快速操作", padding="5")
        quick_frame.grid(row=2, column=0, sticky=(tk.W, tk.E), pady=5)
        
        ttk.Button(quick_frame, text="⏭️  下一家", command=self._next_player).pack(fill="x", pady=2)
        ttk.Button(quick_frame, text="🔄 重新轮换", command=self._reset_rotation).pack(fill="x", pady=2)
        ttk.Button(quick_frame, text="📋 显示事件", command=self._show_event_log).pack(fill="x", pady=2)
        
        # 配置网格权重
        main_control_frame.columnconfigure(0, weight=3)
        main_control_frame.columnconfigure(1, weight=1)
        main_control_frame.rowconfigure(3, weight=1)
        
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(2, weight=1)
        
        # 初始化界面状态
        self._update_current_position_display()
        
    def _create_tile_buttons(self, parent):
        """创建牌按钮（与普通分析器相同的布局）"""
        row = 1
        col = 0
        for idx, (suit, suit_name) in enumerate([('man', '万'), ('pin', '筒'), ('sou', '条')]):
            ttk.Label(parent, text=f"{suit_name}:").grid(row=row, column=col, sticky="w")
            col += 1
            for num in range(1, 10):
                btn = ttk.Button(
                    parent, 
                    text=str(num), 
                    width=2,
                    command=lambda s=suit, n=num: self._add_tile_to_current_hand(s, n)
                )
                btn.grid(row=row, column=col, padx=1)
                col += 1
            row += 1
            col = 0
        
        # 字牌按钮
        honor_names = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
        ttk.Label(parent, text="字:").grid(row=1, column=10, sticky="w")
        col = 11
        for num, name in honor_names.items():
            btn = ttk.Button(
                parent,
                text=name,
                width=2,
                command=lambda n=num: self._add_tile_to_current_hand('honor', n)
            )
            btn.grid(row=1, column=col, padx=1)
            col += 1
            
    def _on_wind_changed(self, event=None):
        """当门风或场风改变时"""
        player_wind = self.player_wind_var.get()
        round_wind = self.round_wind_var.get()
        
        # 更新TurnManager
        self.turn_manager.set_player_wind(player_wind)
        
        # 重新计算庄家（庄家永远是东家）
        positions = self.turn_manager.get_relative_positions()
        my_position = positions['self']
        
        # 检查我是否应该是庄家
        if my_position == 'east':
            self.is_dealer_var.set(True)
        else:
            self.is_dealer_var.set(False)
        
        # 更新风位关系显示
        self._update_wind_relations_display()
        
        # 更新当前手牌引用
        self._update_current_hand_reference()
        
        # 更新位置显示
        self._update_current_position_display()
    
    def _update_wind_relations_display(self):
        """更新风位关系显示"""
        player_wind = self.player_wind_var.get()
        relations = self.wind_analyzer.format_relationship_table(player_wind)
        
        self.wind_relations_text.config(state='normal')
        self.wind_relations_text.delete(1.0, tk.END)
        self.wind_relations_text.insert(tk.END, relations)
        self.wind_relations_text.config(state='disabled')
    
    def _start_new_game(self):
        """开始新游戏"""
        # 询问是否确认
        if not messagebox.askyesno("确认", "是否开始新游戏？所有数据将被清空。"):
            return
            
        # 清空所有数据
        for pos in self.player_hands:
            self.player_hands[pos] = []
            self.public_discards[pos] = []
            self.player_melds[pos] = []
        
        # 重置事件日志
        self.event_logger = EventLogger()
        
        # 重新设置位置
        self._on_wind_changed()
        
        # 设置起始轮次 - 庄家先开始
        self.turn_manager.current_turn = 'east'
        self.current_record_position = 'east'
        
        # 更新显示
        self._update_current_position_display()
        self._update_button_states()
        self._clear_analysis_display()
        
        # 显示提示
        if self.turn_manager.get_my_position() == 'east':
            messagebox.showinfo("游戏开始", "您是庄家，请先输入14张手牌，然后出牌。")
        else:
            messagebox.showinfo("游戏开始", f"游戏开始！轮到{self.turn_manager.wind_names['east']}家出牌")
    
    def _update_current_hand_reference(self):
        """更新当前手牌引用以匹配当前玩家"""
        my_pos = self.turn_manager.get_my_position()
        self.current_hand = self.player_hands[my_pos]
        self._update_hand_display()
    
    def _update_current_position_display(self):
        """更新当前轮到谁显示的main方法"""
        if not hasattr(self, 'turn_manager'):
            return
            
        current_turn = self.turn_manager.current_turn
        positions = self.turn_manager.get_relative_positions()
        wind_names = self.turn_manager.wind_names
        
        # 获取位置关系文本
        if current_turn == positions['self']:
            display_text = f"轮到我({wind_names[current_turn]})出牌"
        elif current_turn == positions['next']:
            display_text = f"轮到下家({wind_names[current_turn]})出牌"
        elif current_turn == positions['opposite']:
            display_text = f"轮到对家({wind_names[current_turn]})出牌"
        elif current_turn == positions['prev']:
            display_text = f"轮到上家({wind_names[current_turn]})出牌"
        else:
            display_text = f"轮到{wind_names[current_turn]}家出牌"
        
        self.current_position_display.set(f"🎯 {display_text}")
    
    def _add_tile_to_current_hand(self, suit, value):
        """向当前玩家手牌添加牌"""
        tile = MahjongTile(suit, value)
        
        # 确定当前手牌
        my_pos = self.turn_manager.get_my_position()
        current_hand = self.player_hands[my_pos]
        
        # 添加牌
        current_hand.append(tile)
        
        # 记录事件
        self.event_logger.log_event('draw', my_pos, tile, details={'action': 'manual_input'})
        
        # 更新显示
        self._update_hand_display()
        self._update_discard_combo()
    
    def _update_hand_display(self):
        """更新手牌显示"""
        my_pos = self.turn_manager.get_my_position()
        hand = self.player_hands[my_pos]
        
        self.current_hand_display.config(state='normal')
        self.current_hand_display.delete(1.0, tk.END)
        
        if hand:
            tiles_str = ' '.join(str(tile) for tile in sorted(hand))
            self.current_hand_display.insert(tk.END, tiles_str)
        else:
            self.current_hand_display.insert(tk.END, "手牌为空")
            
        self.current_hand_display.config(state='disabled')
    
    def _update_discard_combo(self):
        """更新出牌下拉框"""
        my_pos = self.turn_manager.get_my_position()
        hand = self.player_hands[my_pos]
        
        tile_strs = [str(tile) for tile in sorted(hand)]
        self.discard_combo['values'] = tile_strs
        
    def _clear_current_hand(self):
        """清空当前手牌"""
        my_pos = self.turn_manager.get_my_position()
        self.player_hands[my_pos] = []
        
        # 记录事件
        self.event_logger.log_event('clear_hand', my_pos, details={'action': 'manual_clear'})
        
        self._update_hand_display()
        self._update_discard_combo()
    
    def _generate_random_hand(self):
        """生成13张随机手牌"""
        my_pos = self.turn_manager.get_my_position()
        
        # 清空当前手牌
        self.player_hands[my_pos] = []
        
        # 生成13张随机牌
        suits = ['man', 'pin', 'sou', 'honor']
        tiles = []
        
        # 主体为数牌
        for _ in range(10):
            suit = random.choice(['man', 'pin', 'sou'])
            value = random.randint(1, 9)
            tiles.append(MahjongTile(suit, value))
        
        # 添加一些字牌
        for _ in range(3):
            tiles.append(MahjongTile('honor', random.randint(1, 7)))
        
        # 随机选择13张
        selected_tiles = random.sample(tiles, 13)
        self.player_hands[my_pos] = selected_tiles
        
        # 记录事件
        self.event_logger.log_event('draw_initial', my_pos, details={
            'action': 'random_generation',
            'tile_count': len(selected_tiles)
        })
        
        self._update_hand_display()
        self._update_discard_combo()
        
        messagebox.showinfo("提示", "已生成13张随机手牌！")
    
    def _delete_tile(self):
        """删除最后一张牌"""
        my_pos = self.turn_manager.get_my_position()
        hand = self.player_hands[my_pos]
        
        if hand:
            removed_tile = hand.pop()
            self.event_logger.log_event('remove', my_pos, removed_tile, details={'action': 'manual_delete'})
            self._update_hand_display()
            self._update_discard_combo()
    
    def _discard_tile(self):
        """出牌操作"""
        selected_tile_str = self.discard_var.get()
        if not selected_tile_str:
            messagebox.showerror("错误", "请选择要出的牌")
            return
            
        my_pos = self.turn_manager.get_my_position()
        hand = self.player_hands[my_pos]
        
        # 找到对应的牌
        tile_to_discard = None
        for tile in hand:
            if str(tile) == selected_tile_str:
                tile_to_discard = tile
                break
        
        if not tile_to_discard:
            messagebox.showerror("错误", "找不到选中的牌")
            return
        
        # 从手牌移除
        hand.remove(tile_to_discard)
        
        # 添加到公开舍牌池
        self.public_discards[my_pos].append(tile_to_discard)
        
        # 记录事件
        self.event_logger.log_event('discard', my_pos, tile_to_discard, details={'action': 'manual_discard'})
        
        # 分析碰杠吃机会
        self._analyze_meld_opportunities(tile_to_discard, my_pos)
        
        # 正常轮换到下一个玩家
        next_player = self.turn_manager.next_turn_normal()
        
        # 更新显示
        self._update_hand_display()
        self._update_discard_combo()
        self._update_current_position_display()
        self._update_button_states()
        
        # 如果下一个是我，提示输入功能（后续可以添加）
        if next_player == my_pos:
            self._handle_my_turn()
    
    def _analyze_meld_opportunities(self, discarded_tile, source_position):
        """分析碰杠吃机会"""
        # 这里可以添加碰杠吃分析逻辑
        # 简化处理，只显示基本提示
        
        meld_text = f"\n🔄 碰杠吃分析:\n"
        meld_text += f"{self.turn_manager.wind_names[source_position]}家打出了 {discarded_tile}\n"
        meld_text += f"其他家请检查是否有碰牌或杠牌机会\n"
        
        self.analysis_text.insert(tk.END, meld_text)
        self.analysis_text.see(tk.END)
    
    def _handle_my_turn(self):
        """处理我的回合"""
        # 这里可以实现自动摸牌和牌型分析
        analysis_text = f"\n🎯 轮到我了:\n"
        analysis_text += f"请摸牌并分析牌型，选择要出的牌\n"
        
        self.analysis_text.insert(tk.END, analysis_text)
        self.analysis_text.see(tk.END)
    
    def _pon_action(self):
        """碰牌操作"""
        messagebox.showinfo("碰牌", "碰牌功能开发中...")
    
    def _kan_action(self):
        """杠牌操作"""
        messagebox.showinfo("杠牌", "杠牌功能开发中...")
    
    def _chi_action(self):
        """吃牌操作"""
        messagebox.showinfo("吃牌", "吃牌功能开发中...")
    
    def _analyze_hand(self):
        """分析手牌"""
        my_pos = self.turn_manager.get_my_position()
        hand = self.player_hands[my_pos]
        
        if not hand:
            messagebox.showerror("错误", "手牌为空，无法分析")
            return
        
        # 调用分析功能
        analysis_result = self._perform_hand_analysis(hand)
        
        self.analysis_text.insert(tk.END, analysis_result)
        self.analysis_text.see(tk.END)
    
    def _analyze_melds(self):
        """分析碰杠吃机会"""
        messagebox.showinfo("碰杠吃分析", "碰杠吃分析功能开发中...")
    
    def _declare_win(self):
        """宣布和牌"""
        messagebox.showinfo("和牌", "🎉 恭喜和牌！")
    
    def _perform_hand_analysis(self, hand):
        """执行手牌分析"""
        analysis_text = f"\n📊 手牌分析:\n{'='*40}\n"
        
        # 显示手牌
        tiles_str = ' '.join(str(tile) for tile in sorted(hand))
        analysis_text += f"当前手牌: {tiles_str}\n\n"
        
        # 计算向听数
        shanten = WinProbabilityCalculator.calculate_shanten(hand)
        analysis_text += f"向听数: {shanten}\n"
        
        if shanten == 0:
            analysis_text += "🎉 已听牌！\n"
        elif shanten == 1:
            analysis_text += "🎯 一向听\n"
        else:
            analysis_text += f"还需{shanten}张有效牌听牌\n"
            
        # 分析和牌概率
        win_prob = WinProbabilityCalculator.estimate_win_probability(hand)
        analysis_text += f"和牌概率: {win_prob:.2%}\n\n"
        
        # 分析役种潜力
        yaku_analysis = YakuAnalyzer.analyze_yaku(hand)
        if yaku_analysis:
            analysis_text += f"役种潜力: {', '.join(yaku_analysis)}\n\n"
        else:
            analysis_text += "役种潜力: 暂无确定役种\n\n"
        
        analysis_text += f"='*40\n\n"
        
        return analysis_text
    
    def _clear_analysis_display(self):
        """清空分析显示"""
        self.analysis_text.config(state='normal')
        self.analysis_text.delete(1.0, tk.END)
        self.analysis_text.config(state='disabled')
    
    def _enable_auto_mode(self):
        """启用自动模式"""
        messagebox.showinfo("自动模式", "自动轮换模式已启用")
    
    def _next_player(self):
        """手动切换到下一个玩家"""
        next_player = self.turn_manager.next_turn_normal()
        self._update_current_position_display()
        self._update_button_states()
    
    def _reset_rotation(self):
        """重置轮换"""
        self.turn_manager.current_turn = 'east'
        self._update_current_position_display()
        self._update_button_states()
    
    def _show_event_log(self):
        """显示事件日志"""
        log_window = tk.Toplevel(self.root)
        log_window.title("事件日志")
        log_window.geometry("600x400")
        
        text_widget = tk.Text(log_window, font=('Courier', 10))
        scrollbar = ttk.Scrollbar(log_window, orient=tk.VERTICAL, command=text_widget.yview)
        text_widget.configure(yscrollcommand=scrollbar.set)
        
        text_widget.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        
        log_window.columnconfigure(0, weight=1)
        log_window.rowconfigure(0, weight=1)
        
        # 显示事件
        for event in self.event_logger.events[-20:]:  # 显示最近20个事件
            display_text = f"[{event['timestamp'][:19]}] {event['type']} - {event['actor']}"
            if event['tile']:
                display_text += f" - {event['tile']}"
            display_text += "\n"
            text_widget.insert(tk.END, display_text)
    
    def _update_button_states(self):
        """更新按钮状态"""
        # 根据当前状态启用/禁用按钮
        current_turn = self.turn_manager.current_turn
        my_pos = self.turn_manager.get_my_position()
        
        # 如果当前轮到的不是自己，某些操作应该禁用
        is_my_turn = (current_turn == my_pos)
        
        # 这里可以添加更复杂的状态管理
        pass


def main():
    """主函数"""
    app = CompleteMahjongRecordGUI()
    app.root.mainloop()

if __name__ == "__main__":
    main()