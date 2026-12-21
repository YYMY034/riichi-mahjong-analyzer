#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
雀魂半透明浮窗助手

轻量级半透明浮窗，覆盖在雀魂客户端上方，实时显示：
1. 我的手牌（自动抓取）
2. 其他家出牌/碰杠吃记录
3. 智能推荐出牌（复用增强版完整算法）

使用方法：
1. 启动浏览器打开雀魂网页版：点击「启动网页版」
2. 进入对局后点击「连接抓取」
3. 手牌和推荐自动显示

算法完全复用 日麻记牌器增强版.py 中的 CompleteMahjongRecordEnhancedGUI 类
"""

import tkinter as tk
from tkinter import ttk
import threading
import datetime
from collections import Counter
import os
import sys

# 确保能导入同目录模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 导入核心分析模块
from mahjong_analyzer_complete import MahjongTile, YakuAnalyzer, WinProbabilityCalculator
from wind_analyzer import MahjongTurnManager, WindAnalyzer

# 导入雀魂拦截器
try:
    from majsoul_interceptor import (
        MajsoulInterceptor, MajsoulGameStateExtractor,
        MajsoulClientLauncher, majsoul_tile_to_mahjong, majsoul_tiles_to_str,
        tile_to_readable
    )
    MAJSOUL_AVAILABLE = True
except ImportError:
    MAJSOUL_AVAILABLE = False

# 导入增强版主程序类（复用全部算法）
try:
    import importlib
    import importlib.util
    
    # 中文文件名需要用importlib加载
    _enhanced_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '日麻记牌器增强版.py')
    _spec = importlib.util.spec_from_file_location('enhanced_mahjong', _enhanced_path)
    _enhanced_module = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_enhanced_module)
    CompleteMahjongRecordEnhancedGUI = _enhanced_module.CompleteMahjongRecordEnhancedGUI
    MahjongHandOrganizer = _enhanced_module.MahjongHandOrganizer
    ALGO_AVAILABLE = True
except Exception as e:
    print(f"警告: 无法加载增强版算法模块: {e}")
    ALGO_AVAILABLE = False


class MajsoulOverlay:
    """雀魂半透明浮窗助手"""
    
    def __init__(self):
        # 创建主窗口
        self.root = tk.Tk()
        self.root.title("雀魂助手")
        self.root.geometry("420x600+50+50")
        
        # ===== 半透明窗口设置 =====
        self.root.attributes('-alpha', 0.88)           # 半透明
        self.root.attributes('-topmost', True)           # 置顶
        self.root.overrideredirect(False)               # 保留标题栏（可拖动）
        # 如需无边框全透明背景，取消下面注释：
        # self.root.overrideredirect(True)
        # self.root.attributes('-transparentcolor', '#1a1a2e')
        
        # 背景色
        self.root.configure(bg='#1a1a2e')
        
        # ===== 算法引擎（复用增强版） =====
        self.algo_engine = None
        if ALGO_AVAILABLE:
            # 创建增强版GUI实例但不进入mainloop
            # 它内部会创建自己的root窗口，我们隐藏它只用算法
            self.algo_engine = CompleteMahjongRecordEnhancedGUI()
            self.algo_engine.root.withdraw()  # 隐藏主程序窗口
        
        # ===== 雀魂数据状态 =====
        self.majsoul_interceptor = None
        self.majsoul_game_state = None
        self.majsoul_debug_port = 9222
        self.is_connected = False
        
        # 手牌/出牌数据
        self.my_hand_tiles = []          # MahjongTile 列表
        self.my_melds = []               # 副露列表
        self.all_discards = {0: [], 1: [], 2: [], 3: []}  # 各家舍牌
        self.all_melds = {0: [], 1: [], 2: [], 3: []}      # 各家副露
        self.my_seat = 0
        self.dora_indicators = []
        
        # 场地类型
        self.is_sanma = False  # 是否3人麻将
        self.player_count = 4  # 玩家数量
        
        # 玩家名
        self.seat_names = {0: '下家', 1: '对家', 2: '上家', 3: '自己'}
        
        # ===== 构建UI =====
        self._setup_ui()
        
        # 分析结果缓存
        self._last_analysis = ""
        self._analysis_thread = None
        
    def _setup_ui(self):
        """构建半透明浮窗UI"""
        # 主容器
        main_frame = tk.Frame(self.root, bg='#1a1a2e', padx=8, pady=6)
        main_frame.pack(fill='both', expand=True)
        
        # ===== 标题栏 =====
        title_frame = tk.Frame(main_frame, bg='#16213e', relief='flat', padx=8, pady=4)
        title_frame.pack(fill='x', pady=(0, 4))
        
        tk.Label(title_frame, text="🀄 雀魂助手", font=('Microsoft YaHei', 12, 'bold'),
                 fg='#e94560', bg='#16213e').pack(side='left', padx=4)
        
        # 连接状态
        self.status_var = tk.StringVar(value="⚪ 未连接")
        tk.Label(title_frame, textvariable=self.status_var, font=('Microsoft YaHei', 9),
                 fg='#888', bg='#16213e').pack(side='left', padx=8)
        
        # 控制按钮
        btn_frame = tk.Frame(title_frame, bg='#16213e')
        btn_frame.pack(side='right')
        
        tk.Button(btn_frame, text="连接", font=('Microsoft YaHei', 8),
                  command=self._connect_majsoul, bg='#0f3460', fg='white',
                  relief='flat', padx=6, cursor='hand2').pack(side='left', padx=2)
        
        tk.Button(btn_frame, text="断开", font=('Microsoft YaHei', 8),
                  command=self._disconnect_majsoul, bg='#533483', fg='white',
                  relief='flat', padx=6, cursor='hand2').pack(side='left', padx=2)
        
        tk.Button(btn_frame, text="启动网页版", font=('Microsoft YaHei', 8),
                  command=self._launch_majsoul, bg='#e94560', fg='white',
                  relief='flat', padx=6, cursor='hand2').pack(side='left', padx=2)
        
        # ===== 手牌显示区 =====
        hand_frame = tk.Frame(main_frame, bg='#1a1a2e', relief='flat')
        hand_frame.pack(fill='x', pady=4)
        
        tk.Label(hand_frame, text="🎴 我的手牌", font=('Microsoft YaHei', 10, 'bold'),
                 fg='#e94560', bg='#1a1a2e').pack(anchor='w')
        
        self.hand_display = tk.Text(hand_frame, height=4, width=50, 
                                     font=('Microsoft YaHei', 11),
                                     bg='#0f3460', fg='#e0e0e0',
                                     relief='flat', padx=6, pady=4,
                                     wrap='word')
        self.hand_display.pack(fill='x')
        self.hand_display.insert('1.0', "等待抓取手牌...")
        self.hand_display.config(state='disabled')
        
        # ===== 推荐出牌区 =====
        rec_frame = tk.Frame(main_frame, bg='#1a1a2e', relief='flat')
        rec_frame.pack(fill='x', pady=4)
        
        rec_header = tk.Frame(rec_frame, bg='#1a1a2e')
        rec_header.pack(fill='x')
        
        tk.Label(rec_header, text="🧠 推荐出牌", font=('Microsoft YaHei', 10, 'bold'),
                 fg='#00d2ff', bg='#1a1a2e').pack(side='left')
        
        # 手动分析按钮
        tk.Button(rec_header, text="🔄 分析", font=('Microsoft YaHei', 8),
                  command=self._manual_analyze, bg='#0f3460', fg='#00d2ff',
                  relief='flat', padx=6, cursor='hand2').pack(side='right')
        
        self.recommend_display = tk.Text(rec_frame, height=8, width=50,
                                          font=('Microsoft YaHei', 9),
                                          bg='#0d1b2a', fg='#e0e0e0',
                                          relief='flat', padx=6, pady=4,
                                          wrap='word')
        self.recommend_display.pack(fill='x')
        self.recommend_display.insert('1.0', "手牌加载后自动分析推荐出牌")
        self.recommend_display.config(state='disabled')
        
        # ===== 其他家出牌记录 =====
        log_frame = tk.Frame(main_frame, bg='#1a1a2e', relief='flat')
        log_frame.pack(fill='both', expand=True, pady=4)
        
        tk.Label(log_frame, text="📋 出牌记录", font=('Microsoft YaHei', 10, 'bold'),
                 fg='#00d2ff', bg='#1a1a2e').pack(anchor='w')
        
        # 滚动文本框
        log_scroll = tk.Frame(log_frame, bg='#1a1a2e')
        log_scroll.pack(fill='both', expand=True)
        
        self.log_display = tk.Text(log_scroll, height=12, width=50,
                                   font=('Microsoft YaHei', 9),
                                   bg='#0d1b2a', fg='#a0a0a0',
                                   relief='flat', padx=6, pady=4,
                                   wrap='word')
        log_scrollbar = tk.Scrollbar(log_scroll, command=self.log_display.yview,
                                     bg='#16213e', troughcolor='#0d1b2a')
        self.log_display.configure(yscrollcommand=log_scrollbar.set)
        self.log_display.pack(side='left', fill='both', expand=True)
        log_scrollbar.pack(side='right', fill='y')
        self.log_display.insert('1.0', "等待游戏数据...\n")
        self.log_display.config(state='disabled')
        
        # ===== 场况信息栏 =====
        info_frame = tk.Frame(main_frame, bg='#0f3460', relief='flat', padx=8, pady=4)
        info_frame.pack(fill='x', pady=(4, 0))
        
        self.game_info_var = tk.StringVar(value="场风: - | 自风: - | 庄家: - | 本场: 0 | 供托: 0")
        tk.Label(info_frame, textvariable=self.game_info_var,
                 font=('Microsoft YaHei', 9), fg='#00d2ff', bg='#0f3460').pack(side='left')
        
        # 场地类型标签
        self.mode_var = tk.StringVar(value="[4人麻将]")
        tk.Label(info_frame, textvariable=self.mode_var,
                 font=('Microsoft YaHei', 9, 'bold'), fg='#e94560', bg='#0f3460').pack(side='right')
        
        # ===== 底部状态栏 =====
        bottom_frame = tk.Frame(main_frame, bg='#16213e', padx=8, pady=3)
        bottom_frame.pack(fill='x', pady=(4, 0))
        
        self.info_var = tk.StringVar(value="就绪")
        tk.Label(bottom_frame, textvariable=self.info_var,
                 font=('Microsoft YaHei', 8), fg='#888', bg='#16213e').pack(side='left')
        
        tk.Button(bottom_frame, text="✕", font=('Microsoft YaHei', 8),
                  command=self.root.destroy, bg='#e94560', fg='white',
                  relief='flat', padx=4, cursor='hand2').pack(side='right')
    
    # ==================================================================
    # 雀魂连接管理
    # ==================================================================
    
    def _launch_majsoul(self):
        """启动浏览器并打开雀魂网页版（后台线程执行，避免卡死UI）"""
        if not MAJSOUL_AVAILABLE:
            self._log("雀魂拦截器模块未加载")
            return
        
        self._log("正在启动 Playwright 打开雀魂网页版...")
        self.info_var.set("启动中...请稍候")
        
        import threading
        
        def _do_launch():
            try:
                launched = MajsoulClientLauncher.launch_with_debug(self.majsoul_debug_port)
                self.root.after(0, lambda: self._on_launch_done(launched))
            except Exception as e:
                self.root.after(0, lambda: self._on_launch_done(False, str(e)))
        
        t = threading.Thread(target=_do_launch, daemon=True)
        t.start()
    
    def _on_launch_done(self, launched, error=None):
        """启动完成回调（主线程中执行）"""
        if launched:
            self._log(f"已通过 Playwright 打开雀魂网页版")
            self.info_var.set("浏览器已启动，请登录雀魂后进入对局，再点「连接」")
            # 确保浏览器窗口可见
            try:
                MajsoulClientLauncher.bring_browser_to_front()
            except:
                pass
        else:
            err_msg = f": {error}" if error else ""
            self._log(f"浏览器启动失败{err_msg}，请确认已安装 Playwright")
            self.info_var.set("启动失败")
    
    def _connect_majsoul(self):
        """连接到雀魂客户端"""
        if not MAJSOUL_AVAILABLE:
            self._log("雀魂拦截器模块未加载！")
            return
        
        if self.is_connected:
            self._log("已连接")
            return
        
        # 获取由 MajsoulClientLauncher 管理的拦截器实例
        interceptor = MajsoulClientLauncher.get_interceptor()
        if not interceptor or not interceptor.is_browser_launched():
            self._log("请先点击「启动网页版」按钮打开雀魂网页版！")
            self.status_var.set("⚪ 未连接浏览器")
            return
        
        self.status_var.set("🟡 连接中...")
        
        # 初始化游戏状态提取器
        self.majsoul_game_state = MajsoulGameStateExtractor()
        
        # 替换拦截器的回调函数
        interceptor.on_hand_data = self._on_majsoul_data
        interceptor.on_status_change = self._on_majsoul_status
        interceptor.log_callback = self._on_majsoul_log
        self.majsoul_interceptor = interceptor
        
        self.majsoul_interceptor.start()
    
    def _disconnect_majsoul(self):
        """断开雀魂连接"""
        if self.majsoul_interceptor:
            self.majsoul_interceptor.stop_listening()
            self.majsoul_interceptor = None
        
        self.is_connected = False
        self.status_var.set("⚪ 已断开")
        self._log("已断开连接")
    
    # ==================================================================
    # 雀魂数据回调
    # ==================================================================
    
    def _on_majsoul_data(self, game_data: dict):
        """收到雀魂数据（子线程回调，需通过after更新UI）"""
        self.root.after(0, lambda: self._process_game_data(game_data))
    
    def _on_majsoul_status(self, status: str):
        """连接状态变化"""
        self.root.after(0, lambda: self._update_status(status))
    
    def _on_majsoul_log(self, msg: str):
        """拦截器日志"""
        self.root.after(0, lambda: self._log(msg))
    
    def _update_status(self, status: str):
        """更新连接状态显示"""
        if "已连接" in status:
            self.status_var.set("🟢 已连接")
            self.is_connected = True
        elif "连接中" in status or "重连" in status:
            self.status_var.set("🟡 连接中...")
        elif "失败" in status or "断开" in status:
            self.status_var.set("🔴 已断开")
            self.is_connected = False
        else:
            self.status_var.set(f"🟡 {status}")
    
    def _process_game_data(self, game_data: dict):
        """处理雀魂游戏数据，更新手牌/出牌/推荐"""
        if not game_data:
            return
        
        msg_type = game_data.get('type', '')
        
        # 通过状态提取器处理
        state_update = None
        if self.majsoul_game_state:
            state_update = self.majsoul_game_state.process_message(game_data)
        
        # 根据消息类型更新
        if msg_type == 'deal':
            # 发牌/摸牌
            if 'tiles_str' in game_data:
                self._log(f"📥 发牌: {game_data['tiles_str']}")
            if 'tile' in game_data:
                self._log(f"📥 摸牌: {tile_to_readable(game_data['tile'])}")
            
            # 更新手牌
            if state_update:
                self._update_hand_from_state(state_update)
        
        elif msg_type == 'discard':
            seat = game_data.get('seat', game_data.get('player', -1))
            if 'tile' in game_data:
                tile_name = tile_to_readable(game_data['tile'])
                seat_name = self.seat_names.get(seat, f"玩家{seat}")
                self._log(f"🃏 {seat_name} 打出: {tile_name}")
            
            # 更新状态
            if state_update:
                self._update_hand_from_state(state_update)
        
        elif msg_type == 'meld':
            seat = game_data.get('seat', game_data.get('player', -1))
            if 'tiles_str' in game_data:
                seat_name = self.seat_names.get(seat, f"玩家{seat}")
                self._log(f"🀄 {seat_name} 副露: {game_data['tiles_str']}")
            
            if state_update:
                self._update_hand_from_state(state_update)
        
        elif msg_type == 'sync':
            self._log("🔄 游戏状态同步")
            if state_update:
                self._update_hand_from_state(state_update)
        
        elif msg_type == 'new_round':
            # 新局开始 - 更新场况信息
            round_wind = game_data.get('round_wind', '东')
            honba = game_data.get('ben', 0)
            riichi_sticks = game_data.get('liqibang', 0)
            dealer = game_data.get('dealer', 0)
            # 场地类型
            is_sanma = game_data.get('is_sanma', False)
            player_count = game_data.get('player_count', 4)
            self.set_game_mode(is_sanma, player_count)
            mode_str = "3人麻将" if is_sanma else "4人麻将"
            self._log(f"🎴 对局初始化: {mode_str} 场风={round_wind} 本场={honba} 供托={riichi_sticks}")
            if state_update and state_update.get('my_wind'):
                self.update_game_info(
                    round_wind=round_wind,
                    seat_wind=state_update.get('my_wind'),
                    is_dealer=state_update.get('is_dealer', False),
                    honba=honba,
                    riichi_sticks=riichi_sticks
                )
            if state_update:
                self._update_hand_from_state(state_update)
        
        elif msg_type == 'liqi_success':
            seat = game_data.get('seat', -1)
            seat_name = self.seat_names.get(seat, f"玩家{seat}")
            self._log(f"🎯 {seat_name} 立直!")
        
        elif msg_type == 'babei':
            # 拔北（仅3人麻将）
            seat = game_data.get('seat', -1)
            seat_name = self.seat_names.get(seat, f"玩家{seat}")
            self.is_sanma = True
            self.mode_var.set("[3人麻将]")
            self._log(f"🀄 {seat_name} 拔北")
        
        elif msg_type == 'game_end':
            self._log("🏁 游戏结束")
        
        # 更新出牌记录显示
        self._update_discard_log()
    
    def _update_hand_from_state(self, state_update: dict):
        """从状态更新中提取手牌并更新UI"""
        hand_codes = state_update.get('hand', [])
        if not hand_codes:
            return
        
        # 转换为 MahjongTile 对象
        self.my_hand_tiles = []
        for code in hand_codes:
            suit, value = majsoul_tile_to_mahjong(code)
            self.my_hand_tiles.append(MahjongTile(suit, value))
        
        # 处理副露
        melds_data = state_update.get('melds', [])
        self.my_melds = []
        if melds_data:
            for meld_tiles_codes in melds_data:
                if isinstance(meld_tiles_codes, list):
                    meld_tiles = []
                    for code in meld_tiles_codes:
                        suit, value = majsoul_tile_to_mahjong(code)
                        meld_tiles.append(MahjongTile(suit, value))
                    if len(meld_tiles) >= 3:
                        meld_type = 'kan' if len(meld_tiles) == 4 else ('pon' if meld_tiles[0] == meld_tiles[1] else 'chi')
                        self.my_melds.append({
                            'tiles': meld_tiles,
                            'type': meld_type,
                            'is_ankan': False
                        })
        
        # 更新各家的舍牌和副露
        self.all_discards = state_update.get('discards', self.all_discards)
        self.all_melds = state_update.get('all_melds', self.all_melds)
        
        # 更新手牌显示
        self._update_hand_display()
        
        # 自动触发智能分析
        if self.my_hand_tiles and len(self.my_hand_tiles) >= 13:
            self._auto_analyze()
    
    def _update_hand_display(self):
        """更新手牌显示"""
        self.hand_display.config(state='normal')
        self.hand_display.delete('1.0', tk.END)
        
        if not self.my_hand_tiles:
            self.hand_display.insert('1.0', "手牌为空")
        else:
            # 使用智能整理器格式化手牌
            organized = MahjongHandOrganizer.organize_hand(self.my_hand_tiles)
            display_text = MahjongHandOrganizer.format_organized_display(organized)
            self.hand_display.insert('1.0', display_text)
            
            # 添加副露信息
            if self.my_melds:
                self.hand_display.insert(tk.END, "\n")
                for i, meld in enumerate(self.my_melds, 1):
                    tiles_str = ' '.join(str(t) for t in meld['tiles'])
                    type_name = {'pon': '碰', 'kan': '杠', 'chi': '吃'}.get(meld['type'], '副露')
                    self.hand_display.insert(tk.END, f"  [{type_name}] {tiles_str}\n")
        
        self.hand_display.config(state='disabled')
        
        # 更新信息栏
        hand_count = len(self.my_hand_tiles)
        meld_count = len(self.my_melds)
        total = hand_count + sum(len(m['tiles']) for m in self.my_melds)
        self.info_var.set(f"手牌{hand_count}张 + 副露{meld_count}组 = {total}张")
    
    def _update_discard_log(self):
        """更新出牌记录显示"""
        self.log_display.config(state='normal')
        # 不清空，保留历史记录
        self.log_display.config(state='disabled')
        self.log_display.see(tk.END)
    
    def set_game_mode(self, is_sanma: bool, player_count: int = None):
        """设置场地类型（3人/4人）
        
        Args:
            is_sanma: True=3人麻将, False=4人麻将
            player_count: 玩家数量（3或4）
        """
        self.is_sanma = is_sanma
        if player_count:
            self.player_count = player_count
        mode_str = "[3人麻将]" if is_sanma else "[4人麻将]"
        self.mode_var.set(mode_str)
    
    def update_game_info(self, round_wind: str = None, seat_wind: str = None,
                         is_dealer: bool = None, honba: int = None,
                         riichi_sticks: int = None):
        """更新场况信息显示"""
        if not hasattr(self, '_game_info_cache'):
            self._game_info_cache = {'round_wind': '-', 'seat_wind': '-', 
                                      'is_dealer': False, 'honba': 0, 'riichi_sticks': 0}
        
        if round_wind is not None:
            self._game_info_cache['round_wind'] = round_wind
        if seat_wind is not None:
            self._game_info_cache['seat_wind'] = seat_wind
        if is_dealer is not None:
            self._game_info_cache['is_dealer'] = is_dealer
        if honba is not None:
            self._game_info_cache['honba'] = honba
        if riichi_sticks is not None:
            self._game_info_cache['riichi_sticks'] = riichi_sticks
        
        c = self._game_info_cache
        info_text = f"场风: {c['round_wind']} | 自风: {c['seat_wind']} | 庄家: {'是' if c['is_dealer'] else '否'} | 本场: {c['honba']} | 供托: {c['riichi_sticks']}"
        self.game_info_var.set(info_text)
    
    def update_log(self, msg: str):
        """公开接口：添加日志到出牌记录区"""
        self._log(msg)
    
    def update_hand(self, tiles, melds=None):
        """公开接口：更新手牌显示"""
        self._update_hand_from_state({
            'hand': tiles,
            'melds': melds or []
        })
    
    def set_status(self, status: str):
        """公开接口：设置状态"""
        self._update_status(status)
    
    def is_visible(self) -> bool:
        """公开接口：检查浮窗是否可见"""
        return self.root and self.root.winfo_exists()
    
    def _log(self, msg: str):
        """添加日志到出牌记录区"""
        timestamp = datetime.datetime.now().strftime('%H:%M:%S')
        self.log_display.config(state='normal')
        self.log_display.insert(tk.END, f"[{timestamp}] {msg}\n")
        self.log_display.see(tk.END)
        self.log_display.config(state='disabled')
    
    def _clear_all(self):
        """清空所有数据"""
        self.my_hand_tiles = []
        self.my_melds = []
        self.all_discards = {0: [], 1: [], 2: [], 3: []}
        self.all_melds = {0: [], 1: [], 2: [], 3: []}
        
        self._update_hand_display()
        
        self.recommend_display.config(state='normal')
        self.recommend_display.delete('1.0', tk.END)
        self.recommend_display.insert('1.0', "等待手牌数据...")
        self.recommend_display.config(state='disabled')
    
    # ==================================================================
    # 智能出牌分析（复用增强版完整算法）
    # ==================================================================
    
    def _auto_analyze(self):
        """自动触发智能分析（在后台线程中运行）"""
        if self._analysis_thread and self._analysis_thread.is_alive():
            return  # 上一次分析还在进行中
        
        # 显示分析中
        self.recommend_display.config(state='normal')
        self.recommend_display.delete('1.0', tk.END)
        self.recommend_display.insert('1.0', "🧠 分析中...")
        self.recommend_display.config(state='disabled')
        
        self._analysis_thread = threading.Thread(target=self._do_analysis, daemon=True)
        self._analysis_thread.start()
    
    def _manual_analyze(self):
        """手动触发分析"""
        if not self.my_hand_tiles or len(self.my_hand_tiles) < 1:
            from tkinter import messagebox
            messagebox.showinfo("提示", "手牌为空，无法分析")
            return
        
        self._auto_analyze()
    
    def _do_analysis(self):
        """执行智能分析（后台线程）
        
        注意：_smart_discard_analysis_core 内部会使用 self.root.after 回到主线程
        以及操作 self.analysis_text（Tkinter Text控件）。
        由于 algo_engine.root 是隐藏的Tk窗口但没有运行mainloop，
        after回调不会执行，但 analysis_text 的读写操作在后台线程中可能不安全。
        
        为安全起见，我们采用以下策略：
        1. 直接调用算法计算部分（不经过 _smart_discard_analysis_core）
        2. 或在调用前确保 analysis_text 操作不会引发问题
        
        由于 _smart_discard_analysis_core 在手牌不足时会弹 messagebox，
        我们在调用前检查手牌数量。
        """
        try:
            if not self.algo_engine:
                self.root.after(0, lambda: self._show_analysis_result("算法引擎未初始化"))
                return
            
            # 将当前手牌数据同步到算法引擎
            my_pos = self.algo_engine.turn_manager.get_my_position()
            self.algo_engine.player_hands[my_pos] = self.my_hand_tiles.copy()
            self.algo_engine.player_melds[my_pos] = [m.copy() if isinstance(m, dict) else {'tiles': m, 'type': 'pon', 'is_ankan': False} for m in self.my_melds]
            
            # 同步各家的舍牌和副露到算法引擎
            seat_map = {0: 'east', 1: 'south', 2: 'west', 3: 'north'}
            for seat_id, pos in seat_map.items():
                if seat_id in self.all_discards:
                    discards = []
                    for code in self.all_discards[seat_id]:
                        suit, val = majsoul_tile_to_mahjong(code)
                        discards.append(MahjongTile(suit, val))
                    self.algo_engine.public_discards[pos] = discards
                
                if seat_id in self.all_melds:
                    melds = []
                    for meld_data in self.all_melds[seat_id]:
                        if isinstance(meld_data, dict):
                            melds.append(meld_data)
                        elif isinstance(meld_data, list):
                            meld_tiles = []
                            for code in meld_data:
                                suit, val = majsoul_tile_to_mahjong(code)
                                meld_tiles.append(MahjongTile(suit, val))
                            if len(meld_tiles) >= 3:
                                meld_type = 'kan' if len(meld_tiles) == 4 else 'pon'
                                melds.append({'tiles': meld_tiles, 'type': meld_type, 'is_ankan': False})
                    self.algo_engine.player_melds[pos] = melds
            
            # 检查手牌数量是否足够分析
            hand = self.algo_engine.player_hands[my_pos]
            if not hand or len(hand) < 1:
                self.root.after(0, lambda: self._show_analysis_result("手牌太少，无法分析"))
                return
            
            # 清空分析结果区
            self.algo_engine.analysis_text.delete('1.0', tk.END)
            
            # 调用增强版的智能分析核心算法
            # _smart_discard_analysis_core 会将结果写入 self.analysis_text
            # 它内部的 self.root.after 调用会排队但不执行（隐藏窗口无mainloop）
            # 但 analysis_text 的读写操作会直接生效（Text控件操作是线程安全的在Windows上）
            self.algo_engine._smart_discard_analysis_core()
            
            # 读取分析结果
            result_text = self.algo_engine.analysis_text.get('1.0', tk.END)
            
            # 提取精简版：只保留推荐出牌部分
            simplified = self._simplify_analysis(result_text)
            
            self.root.after(0, lambda: self._show_analysis_result(simplified))
            
        except Exception as e:
            import traceback
            err = f"分析出错: {e}\n{traceback.format_exc()[:300]}"
            self.root.after(0, lambda: self._show_analysis_result(err))
    
    def _simplify_analysis(self, full_text: str) -> str:
        """精简分析结果，只保留核心推荐信息"""
        lines = full_text.strip().split('\n')
        result_lines = []
        
        # 提取关键信息
        in_recommend = False
        for line in lines:
            # 保留向听数信息
            if '向听' in line and '进张' in line:
                result_lines.append(line.strip())
            
            # 保留副露状态
            elif '副露' in line and '非门清' in line:
                result_lines.append(line.strip())
            elif '副露无役' in line or '已有役种' in line:
                result_lines.append(line.strip())
            
            # 推荐出牌部分
            elif '推荐出牌' in line:
                in_recommend = True
                result_lines.append(line.strip())
                continue
            
            if in_recommend:
                # 推荐区域的行
                if line.strip().startswith('🥇') or line.strip().startswith('🥈'):
                    result_lines.append(line.strip())
                elif line.strip().startswith('   '):
                    # 推荐理由（限制数量，只取前2条）
                    reason = line.strip()
                    if reason and not reason.startswith('📊'):
                        result_lines.append(f"  {reason}")
                # 推荐理由后空行后开始役种分析，停止
                elif '役种分析' in line:
                    in_recommend = False
                    result_lines.append(line.strip())
                elif '做牌方向' in line:
                    in_recommend = False
            
            # 役种分析结果
            elif '✅' in line and result_lines and '役种' in result_lines[-1]:
                result_lines.append(line.strip())
            elif '无确定役种' in line:
                result_lines.append(line.strip())
        
        # 如果没有提取到，返回原始前20行
        if not result_lines:
            return '\n'.join(lines[:20])
        
        return '\n'.join(result_lines)
    
    def _show_analysis_result(self, text: str):
        """显示分析结果"""
        self.recommend_display.config(state='normal')
        self.recommend_display.delete('1.0', tk.END)
        self.recommend_display.insert('1.0', text)
        self.recommend_display.config(state='disabled')
    
    # ==================================================================
    # 运行
    # ==================================================================
    
    def run(self):
        """运行浮窗"""
        self.root.mainloop()


def main():
    """主函数"""
    app = MajsoulOverlay()
    app.run()


if __name__ == "__main__":
    main()
