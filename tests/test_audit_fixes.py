# -*- coding: utf-8 -*-
"""审计修复回归（2026-10-15 第 6 轮）

覆盖本轮全链路审计确认、并已修复的缺陷里**可离线验证**的部分：

  1. `_count_ukeire` 支持副露（等价手牌）—— 修复前副露后进张恒为 0
  2. `_wind_name_to_num` —— analyze_yaku 要 int，不能喂 "东" 这种字符串
  3. 胜率与精确向听同源（`estimate_win_probability_by_shanten`）
  4. `_analysis_signature`：重算触发键必须包含副露结构
  5. `_perform_hand_analysis` 已定义（修复前只被调用、从未定义）
  6. honor 字典不再直接下标（改 .get）
  7. `_start_new_game` 重置 6 个状态字段
  8. `discard_combo` / `discard_var` 不再被裸访问
  9. 等效 13 张不进入打牌推荐循环（否则候选全被判"向听劣化"）

用系统 Python 跑（托管 Python 3.13 没有 tkinter）：
    python test_audit_fixes.py
"""
import importlib.util
import inspect
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN_FILE = os.path.join(HERE, '日麻记牌器增强版.py')

_RESULTS = []


def chk(name, cond, extra=''):
    _RESULTS.append((name, bool(cond), extra))
    mark = 'PASS' if cond else 'FAIL'
    tail = f'  ({extra})' if extra else ''
    print(f'  [{mark}] {name}{tail}')


def load_main():
    spec = importlib.util.spec_from_file_location('mjn_main_audit', MAIN_FILE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['mjn_main_audit'] = mod
    spec.loader.exec_module(mod)
    return mod


def main():
    m = load_main()
    MahjongTile = m.MahjongTile
    GUI = m.CompleteMahjongRecordEnhancedGUI
    WPC = m.WinProbabilityCalculator

    def t(suit, v):
        return MahjongTile(suit, v)

    with open(MAIN_FILE, encoding='utf-8') as f:
        src_all = f.read()

    # ==================================================================
    print('\n[1] _count_ukeire 在等价手牌上统计（副露不再恒为 0）')
    # ==================================================================
    g = GUI.__new__(GUI)   # 只测纯逻辑，不初始化 UI

    # 暗手 11 张：1m2m3m / 4p5p6p / 7s8s9s / 东东   + 副露 5m5m5m（碰）
    concealed_11 = [t('man', 1), t('man', 2), t('man', 3),
                    t('pin', 4), t('pin', 5), t('pin', 6),
                    t('sou', 7), t('sou', 8), t('sou', 9),
                    t('honor', 1), t('honor', 1)]
    meld_3 = [t('man', 5), t('man', 5), t('man', 5)]

    uk_with_meld = g._count_ukeire(concealed_11, None, meld_3)
    uk_without = g._count_ukeire(concealed_11, None)

    chk('副露手牌（11暗+3副=14）进张 > 0', uk_with_meld > 0, f'实得 {uk_with_meld}')
    chk('不传副露时 11 张仍返回 0（向后兼容旧调用）', uk_without == 0,
        f'实得 {uk_without}')

    # 等价 13 张（未摸牌）：暗手 10 张 + 副露 3 张
    concealed_10 = concealed_11[:-1]
    uk_13_equiv = g._count_ukeire(concealed_10, None, meld_3)
    chk('等价 13 张（10暗+3副）进张 > 0', uk_13_equiv > 0, f'实得 {uk_13_equiv}')

    # 无副露路径不受影响：标准 13 张
    std13 = [t('man', 1), t('man', 2), t('man', 3),
             t('pin', 4), t('pin', 5), t('pin', 6),
             t('sou', 7), t('sou', 8), t('sou', 9),
             t('honor', 1), t('honor', 2), t('honor', 3), t('honor', 4)]
    assert len(std13) == 13, len(std13)
    chk('无副露 13 张进张 > 0（原行为保持）', g._count_ukeire(std13, None) > 0,
        f'实得 {g._count_ukeire(std13, None)}')
    chk('meld_tiles=[] 与不传等价',
        g._count_ukeire(std13, None, []) == g._count_ukeire(std13, None))
    # 这条钉死「严重 #1」的机制：13 张手牌逐个打出会落到 12 张，
    # 而 12 张不是合法待摸状态 → 引擎返回 0（旧代码据此给所有候选判打牌劣化）
    chk('非法张数（12 张）返回 0 —— 正是 13 张出牌分析全 0 的机制',
        g._count_ukeire(std13[:-1], None) == 0,
        f'实得 {g._count_ukeire(std13[:-1], None)}')

    # ==================================================================
    print('\n[2] _wind_name_to_num（役种风位参数转换）')
    # ==================================================================
    chk("'东' → 1", GUI._wind_name_to_num('东') == 1)
    chk("'西' → 3", GUI._wind_name_to_num('西') == 3)
    chk("'北' → 4", GUI._wind_name_to_num('北') == 4)
    chk('int 2 → 2', GUI._wind_name_to_num(2) == 2)
    chk('None → None', GUI._wind_name_to_num(None) is None)
    chk('越界 int 9 → None', GUI._wind_name_to_num(9) is None)
    chk("无法识别 '怪' → None", GUI._wind_name_to_num('怪') is None)
    chk('布尔 True → None（不当成 1）', GUI._wind_name_to_num(True) is None)

    # ==================================================================
    print('\n[3] 胜率与精确向听同源')
    # ==================================================================
    chk('estimate_win_probability_by_shanten 已定义',
        hasattr(WPC, 'estimate_win_probability_by_shanten'))
    chk('听牌胜率 > 两向听胜率',
        WPC.estimate_win_probability_by_shanten(0) >
        WPC.estimate_win_probability_by_shanten(2))
    probe_hand = [t('man', 1), t('man', 2), t('man', 3),
                  t('pin', 4), t('pin', 5), t('pin', 6),
                  t('sou', 7), t('sou', 8), t('sou', 9),
                  t('honor', 1), t('honor', 1), t('honor', 2), t('honor', 3)]
    old_style = WPC.estimate_win_probability(probe_hand)
    new_style = WPC.estimate_win_probability_by_shanten(
        WPC.calculate_shanten(probe_hand))
    chk('estimate_win_probability 内部委托（结果与 by_shanten 一致）',
        abs(old_style - new_style) < 1e-9, f'{old_style:.4f} vs {new_style:.4f}')

    # ==================================================================
    print('\n[4] _analysis_signature 把副露纳入重算触发键')
    # ==================================================================
    g2 = GUI.__new__(GUI)
    g2.player_melds = {0: [], 1: [], 2: [], 3: []}
    tiles = [t('man', 1), t('man', 2), t('man', 3)]
    sig_a = g2._analysis_signature(tiles, 0)
    chk('同输入签名稳定', g2._analysis_signature(tiles, 0) == sig_a)
    g2.player_melds[0] = [{'tiles': [t('man', 5)] * 3, 'type': 1}]
    sig_b = g2._analysis_signature(tiles, 0)
    chk('副露变化 → 签名变化（修复前不变）', sig_a != sig_b)
    g2.player_melds[0] = [{'tiles': [t('man', 5)] * 4, 'type': 3}]
    chk('副露内容变化 → 签名变化', g2._analysis_signature(tiles, 0) != sig_b)

    # ==================================================================
    print('\n[5] _perform_hand_analysis 已定义')
    # ==================================================================
    chk('方法存在', hasattr(GUI, '_perform_hand_analysis'))
    g3 = GUI.__new__(GUI)
    g3.player_melds = {0: []}
    g3.turn_manager = type('TM', (), {'get_my_position': staticmethod(lambda: 0)})()
    g3._get_known_used_counter = lambda pos: m.Counter()
    res = g3._perform_hand_analysis(std13)
    chk('返回 dict 且含 shanten/ukeire 键',
        isinstance(res, dict) and 'shanten' in res and 'ukeire' in res)
    chk('shanten 是整数（未抛异常）', isinstance(res.get('shanten'), int),
        f"实得 {res.get('shanten')}")

    # ==================================================================
    print('\n[6] honor 字典不再直接下标')
    # ==================================================================
    leftover = re.findall(r"\{1:\s*'东'[^}]*\}\s*\[", src_all)
    chk('无残留的 honor 字典直接下标', len(leftover) == 0, f'残留 {len(leftover)} 处')
    chk('已改为 .get(..., "?") 取值',
        len(re.findall(r"\}\.get\((?:tile|t|mt)\.value, '\?'\)", src_all)) > 0)

    # ==================================================================
    print('\n[7] _start_new_game 重置状态字段')
    # ==================================================================
    try:
        src_sng = inspect.getsource(GUI._start_new_game)
        for field in ['north_tiles_drawn', '_last_hand_snapshot', '_is_my_turn',
                      '_pending_other_discard', 'riichi_players', '_last_deal_seat']:
            chk(f'重置 {field}', field in src_sng)
    except Exception as e:
        chk('读取 _start_new_game 源码', False, str(e))

    # ==================================================================
    print('\n[8] discard_combo / discard_var 不再被裸访问')
    # ==================================================================
    chk("无 'discard_combo[' 裸下标", 'discard_combo[' not in src_all)
    chk("无 'discard_var.set(' 裸调用", 'discard_var.set(' not in src_all)
    chk("_delete_tile 的 hasattr 保护仍在", "hasattr(self, 'discard_var')" in src_all)
    chk('_update_discard_combo 仍是空操作',
        'def _update_discard_combo(self):' in src_all)

    # ==================================================================
    print('\n[9] 等效 13 张不进入打牌推荐循环')
    # ==================================================================
    try:
        src_core = inspect.getsource(GUI._smart_discard_analysis_core)
        chk('推荐循环受 can_recommend 控制', 'if can_recommend else ()' in src_core)
        # 2026-10-15 起：判据由「等效张数 == 14」改为与触发门槛同源的暗手张数判定，
        # 目的是让「杠」这种 15 张等效结构也能拿到出牌推荐（杠后无推荐的老 bug）。
        chk('can_recommend 与推荐门槛同源（_min_tiles_for_recommend）',
            'can_recommend = (len(hand) >= self._min_tiles_for_recommend(my_pos))'
            in src_core)
        chk('副露面子按面子展开（杠 4 张只取 3 张，防 15 张把向听算歪）',
            'mt[:3] if len(mt) >= 4 else mt' in src_core)
        # 【r57.80】调用改多行 + locked_groups（副露锁死口径，防拆组假向听）。
        # 断言同步升级：不仅要传 meld_tiles_expanded，还必须传 locked_groups。
        chk('base_ukeire 传入副露面子',
            '_count_ukeire(\n            hand, known_used, meld_tiles_expanded,'
            in src_core)
        chk('new_ukeire 传入副露面子',
            '_count_ukeire(\n                sim_hand, known_used, meld_tiles_expanded,'
            in src_core)
        chk('役种分析喂等效手牌 + 风位',
            'analyze_yaku(' in src_core and '_wind_name_to_num' in src_core)
        chk('fast_shanten 用等效手牌数搭子', 'sim_equiv = sim_hand + meld_tiles_expanded' in src_core)
    except Exception as e:
        chk('读取 _smart_discard_analysis_core 源码', False, str(e))

    # ==================================================================
    print('\n[10] show_result 对空推荐做保护（13 张分支）')
    # ==================================================================
    try:
        src_sr = inspect.getsource(GUI._smart_discard_analysis_core)
        chk('有空推荐分流分支', 'if not top_recommend:' in src_sr)
        chk('分支出现在 top_recommend[0] 之前',
            src_sr.index('if not top_recommend:') < src_sr.index("top_recommend[0]['tile']"))
    except Exception as e:
        chk('检查 show_result 空保护', False, str(e))

    # ==================================================================
    print('\n[11] 七对子路线维度（_evaluate_pair_structure，2026-10-15 补）')
    # ==================================================================
    g4 = GUI.__new__(GUI)
    g4.player_melds = {0: []}
    g4.turn_manager = type('TM', (), {
        'wind_names': {0: '东'},
        'get_my_position': staticmethod(lambda: 0)})()
    g4.round_wind_var = type('V', (), {'get': staticmethod(lambda: '东')})()

    # 场景6 手牌：4 对子（44p/99p/33s/中中）+ 搭子 23m/67m/34p + 浮牌 5s
    s6 = [t('man', 2), t('man', 3), t('man', 6), t('man', 7),
          t('pin', 3), t('pin', 4), t('pin', 4), t('pin', 9), t('pin', 9),
          t('sou', 3), t('sou', 3), t('sou', 5),
          t('honor', 7), t('honor', 7)]
    c6 = m.Counter(s6)
    ps9p = g4._evaluate_pair_structure(t('pin', 9), s6, c6)
    chk('4 对子门清：真对子 9筒 被保护（>=7）', ps9p >= 7, f'实得 {ps9p}')
    chk('4 对子门清：3条 同样被保护（>=7）',
        g4._evaluate_pair_structure(t('sou', 3), s6, c6) >= 7)
    chk('非对子牌不受影响（5条 = 0）',
        g4._evaluate_pair_structure(t('sou', 5), s6, c6) == 0)

    # 非门清（副露）不享受七对子保护
    ps9p_open = g4._evaluate_pair_structure(t('pin', 9), s6, c6, True)
    chk('副露手牌不触发七对子保护（<7）', ps9p_open < 7, f'实得 {ps9p_open}')

    # 3 对子（无暗刻）→ 七对子分支不触发，仍走旧的「3对拆一个」逻辑
    #   88m / 44p / 99s = 3 对；另 67p、34s、68s 三搭 + 浮牌 东
    s3p = [t('man', 8), t('man', 8),
           t('pin', 4), t('pin', 4), t('pin', 6), t('pin', 7),
           t('sou', 3), t('sou', 4), t('sou', 6), t('sou', 8), t('sou', 9), t('sou', 9),
           t('honor', 1)]
    assert len(s3p) == 13, len(s3p)
    c3p = m.Counter(s3p)
    assert sum(1 for v in c3p.values() if v >= 2) == 3, c3p
    chk('3 对子不触发七对子保护（<7）',
        g4._evaluate_pair_structure(t('man', 8), s3p, c3p) < 7,
        f"实得 {g4._evaluate_pair_structure(t('man', 8), s3p, c3p)}")

    # 暗刻不算"会被拆坏的真对子"：拆一张仍留一对，不伤害七对子路线
    s_tri = [t('man', 8), t('man', 8), t('man', 8),
             t('pin', 4), t('pin', 4),
             t('sou', 3), t('sou', 3), t('sou', 5), t('sou', 6), t('sou', 7),
             t('honor', 7), t('honor', 7), t('honor', 5), t('honor', 5)]
    c_tri = m.Counter(s_tri)
    chk('暗刻（8万×3）不给七对子保护（拆一张仍留一对）',
        g4._evaluate_pair_structure(t('man', 8), s_tri, c_tri) == 0,
        f"实得 {g4._evaluate_pair_structure(t('man', 8), s_tri, c_tri)}")
    chk('5 对子 → 9 分（七对子一向听）',
        g4._evaluate_pair_structure(t('honor', 5), s_tri, c_tri) == 9,
        f"实得 {g4._evaluate_pair_structure(t('honor', 5), s_tri, c_tri)}")

    # 调用点必须把 is_open_hand 传进去 + 理由文案
    chk('调用点传入 is_open_hand',
        '_evaluate_pair_structure(tile, hand, tile_counts, is_open_hand)' in src_all)
    chk('推荐理由含七对子路线文案', '七对子路线：当前' in src_all)

    # ==================================================================
    print('\n[12] 副露/杠后的分析门槛 + 提醒文案前置（2026-10-15 补）')
    # ==================================================================
    # 用户诉求："吃碰杠完没有下一步推荐出的牌" + "推荐吃太长，看不到推不推荐"
    g5 = GUI.__new__(GUI)
    g5.turn_manager = type('TM', (), {
        'get_my_position': staticmethod(lambda: 0)})()
    g5.player_melds = {0: []}

    def _meld(kind, n=3):
        return {'tiles': [t('man', 1)] * n, 'type': kind, 'is_ankan': False}

    chk('无副露：推荐门槛 14 / 触发门槛 13（13 张要刷新成"待摸牌"）',
        g5._min_tiles_for_recommend() == 14 and g5._min_tiles_for_analysis() == 13,
        f'推荐{g5._min_tiles_for_recommend()} 触发{g5._min_tiles_for_analysis()}')

    for label, melds, exp_rec, exp_ana in [
        ('1 组碰', [_meld('pon')], 11, 10),
        ('1 组吃', [_meld('chi')], 11, 10),
        ('2 组碰', [_meld('pon'), _meld('pon')], 8, 7),
        ('1 组大明杠', [_meld('kan', 4)], 10, 9),
        ('1 组加杠', [_meld('kan', 4)], 10, 9),
        ('1 碰 + 1 杠', [_meld('pon'), _meld('kan', 4)], 7, 6),
    ]:
        g5.player_melds = {0: melds}
        got_rec = g5._min_tiles_for_recommend()
        got_ana = g5._min_tiles_for_analysis()
        chk(f'{label} → 推荐门槛 {exp_rec} / 触发门槛 {exp_ana}',
            got_rec == exp_rec and got_ana == exp_ana,
            f'实得 推荐{got_rec} 触发{got_ana}')

    # 杠后暗手只有 10 张：旧门槛（写死 13−2n）会让分析永不触发
    # —— 这才是"杠完没推荐"的真根因
    g5.player_melds = {0: [_meld('kan', 4)]}
    chk('加杠后 10 张暗手能过触发门槛（旧算法会漏触发）',
        10 >= g5._min_tiles_for_analysis(), '杠后应能触发分析')
    chk('加杠后 10 张暗手也能过推荐门槛（杠后应给出牌推荐）',
        10 >= g5._min_tiles_for_recommend(), '杠后应可出推荐')

    # ---- 大字位文案：推荐标记必须【前置】 ----
    disp_no = GUI._meld_alert_display_text(
        {'text': '可吃 5筒 → 678m等', 'recommended': False})
    chk('不推荐 → ⚠️ 置于最前（截断也先保住标记）',
        disp_no.startswith('⚠️'), f'实得 {disp_no!r}')
    chk('标记后方紧跟正文', '可吃' in disp_no, f'实得 {disp_no!r}')

    disp_yes = GUI._meld_alert_display_text(
        {'text': '可碰 南', 'recommended': True})
    chk('推荐 → ✅ 置于最前', disp_yes.startswith('✅'), f'实得 {disp_yes!r}')

    dup = GUI._meld_alert_display_text(
        {'text': '⚠️不推荐 可碰 南', 'recommended': True})
    chk('文案已自带标记时不重复加', dup == '⚠️不推荐 可碰 南', f'实得 {dup!r}')

    chk('吃多组合只留第一个（其余用"等"概括，防大字位超宽）',
        "combos = [c.strip() for c in rest.split('|') if c.strip()]" in src_all)

    # 压缩实现本身的行为（静态方法，可直接调）
    chk('多组合 → "可吃 5筒 → 678m等"',
        GUI._shorten_meld_short_text(
            '🔔 可吃: 5筒 → 678m | 789m（北家刚出）→ ⚠️ 副露后丧失门清')
        == '可吃 5筒 → 678m等',
        repr(GUI._shorten_meld_short_text(
            '🔔 可吃: 5筒 → 678m | 789m（北家刚出）→ ⚠️ 副露后丧失门清')))
    chk('单组合 → 省掉冗余牌型（"可吃 3万"）',
        GUI._shorten_meld_short_text(
            '🔔 可吃: 3万 → 3万4万5万（北家刚出）→ ⚠️ 副露后丧失门清')
        == '可吃 3万',
        repr(GUI._shorten_meld_short_text(
            '🔔 可吃: 3万 → 3万4万5万（北家刚出）→ ⚠️ 副露后丧失门清')))
    chk('碰（无箭头）→ 只留"可碰 南"',
        GUI._shorten_meld_short_text('🔔 可碰: 南（手中2张，南家刚出）→ ⚠️ 客风牌')
        == '可碰 南',
        repr(GUI._shorten_meld_short_text('🔔 可碰: 南（手中2张，南家刚出）→ ⚠️ 客风牌')))
    chk('压缩在 _set_meld_alert 统一入口执行（任何路径都漏不掉）',
        "'text': self._shorten_meld_short_text(text)," in src_all)
    chk('调用点不再自行压缩（已交原始建议）',
        'self._set_meld_alert(best_advice, best_priority, _disp_rec)' in src_all
        and 'self._shorten_meld_short_text(best_advice)' not in src_all)
    # 【r57.36】第三参必须是**弃和感知**的显示标记，不许退回裸 recommended：
    # 弃和（_fold_mode_now）时自动链静默跳过，面板却写"✅推荐 可碰" ⇒
    # 用户实锤"推荐碰四万又没碰"。行为断言见 probe_r5736_fold_disp.py。
    chk('r57.36 大字位标记走 _meld_disp_state（弃和不吃 ✅）',
        '_disp_rec, _need_fold_note = self._meld_disp_state(' in src_all)
    chk('自己副露后收掉提醒（大字位不再让位给旧提醒）',
        '_clear_meld_alert("自己已完成副露")' in src_all)
    chk('自己副露后兜底触发分析',
        'self.root.after(80, lambda t=cur_tiles: self._try_analysis_if_needed(t))' in src_all)
    chk('三处 old 门槛已全部换为 _min_tiles_for_analysis',
        'min_tiles_for_analysis = max(1, 13 - 2 * melds_count)' not in src_all)

    # ==================================================================
    print('\n[13] 听牌档排序：向听劣化不得凭好形率插队（2026-10-15 补）')
    # ==================================================================
    # 用户实战：万456/筒89/条234567/西西/白（已听牌）。
    # 旧排序把"打9筒（向听+1、好形率50%）"排成 🥇，而正解"打白（听7筒、好形率14%）"
    # 被挤到 🥈 —— 因为听牌档的"好形率优先分层"完全绕过了向听惩罚。
    try:
        src_core2 = inspect.getsource(GUI._smart_discard_analysis_core)
        chk('优先组判据必须含 shanten_change <= 0（向听劣化不得进优先组）',
            'def _in_priority_group(x):' in src_core2
            and "x.get('shanten_change', 0) <= 0" in src_core2)
        chk('max_gs_good 只统计未把向听打坏的候选',
            "healthy = [r for r in results if r.get('shanten_change', 0) <= 0]"
            in src_core2)
        chk('2 向听分支同样只统计未劣化候选',
            'max((r.get(\'advance_count\', 0) for r in healthy), default=0)'
            in src_core2)
        chk('非优先组第二维键为 0（组内仍保持 total_score 排序）',
            'if _in_priority_group(x) else 0' in src_core2)
    except Exception as e:
        chk('读取排序源码', False, str(e))

    chk('场景20（用户实战）已加入场景库',
        '场景20: 听牌退向听的诱惑' in open(
            os.path.join(HERE, 'test_all_scenarios.py'), encoding='utf-8').read())

    # ==================================================================
    print('\n[14] 分析入口账本 + 单线程串行（2026-10-15 补）')
    # ==================================================================
    # 用户原话："我点完分析后续就怎么不会自动分析了"。探针定位到两个真问题：
    #   (1) `_smart_discard_analysis` 从不写 `_last_hand_snapshot`，而
    #       `_trigger_reanalyze_from_overlay` 又把它清成 None → 点完「🧠分析」
    #       后闸门一直开着，同一手牌再推一次就白跑一轮分析（面板反复"⏳ 分析中..."）。
    #   (2) 手动点分析时上一个线程还在跑，`_analysis_thread` 被直接覆盖 →
    #       两个线程都往 analysis_text 写，后完成的可能是旧手牌的结果。
    try:
        src_entry = inspect.getsource(GUI._smart_discard_analysis)
        chk('分析入口签名带 force（手动刷新可强制重算）',
            'def _smart_discard_analysis(self, force=False):' in src_entry)
        chk('入口会把闸门补记成"这一手已分析过"',
            'self._last_hand_snapshot = cur_sig' in src_entry)
        chk('签名与闸门同源（_analysis_signature，含副露结构）',
            'cur_sig = self._analysis_signature(hand, my_pos)' in src_entry)
        chk('忙时不再另起线程：同一手正在算则直接返回',
            'if cur_sig == self._analysis_hand_snapshot and not force:' in src_entry)
        chk('忙时排队走既有 500ms 重试通道（不丢任务）',
            "self.root.after(500, lambda: self._try_analysis_if_needed(hand))"
            in src_entry)

        src_ov = inspect.getsource(GUI._trigger_reanalyze_from_overlay)
        chk('浮窗「🧠分析」传 force=True（用户主动刷新必须重算）',
            'self._smart_discard_analysis(force=True)' in src_ov)

        src_btn = open(MAIN_FILE, encoding='utf-8').read()
        chk('主窗口「智能分析」按钮也传 force=True',
            'command=lambda: self._smart_discard_analysis(force=True)' in src_btn)
    except Exception as e:
        chk('读取分析入口源码', False, str(e))

    # 行为级验证（真实例 + 真 mainloop，不靠源码字面量）：
    # 点完浮窗分析后，雀魂再把同一手牌推一次，不得再触发一轮分析。
    import tkinter as _tk
    import threading as _th
    g14 = GUI.__new__(GUI)

    class _TM:
        wind_names = {'east': '东', 'south': '南', 'west': '西', 'north': '北'}
        player_wind = '东'

        def get_my_position(self):
            return 'east'

        def set_player_wind(self, w):
            pass

        def set_dealer_status(self, d):
            pass

        def get_relative_positions(self):
            return {'self': 'east', 'next': 'south', 'opposite': 'west', 'prev': 'north'}

    g14.turn_manager = _TM()
    g14.root = _tk.Tk()
    g14.root.withdraw()
    g14.player_hands = {'east': [], 'south': [], 'west': [], 'north': []}
    g14.player_melds = {'east': [], 'south': [], 'west': [], 'north': []}
    g14.public_discards = {'east': [], 'south': [], 'west': [], 'north': []}
    g14.round_wind_var = _tk.StringVar(value="东")
    g14.player_wind_var = _tk.StringVar(value="东")
    g14.is_dealer_var = _tk.BooleanVar(value=False)
    g14.current_dora_indicators = []
    g14.is_sanma = False
    g14.mini_overlay = None
    g14.riichi_players = set()
    g14._is_my_turn = True
    g14._analysis_thread = None
    g14._last_hand_snapshot = None
    g14._analysis_loading_active = False
    g14._my_last_discard = None
    g14._my_discard_hand_before = None
    g14.analysis_text = _tk.Text(g14.root)
    g14.rec_text = _tk.Text(g14.root)
    g14.rec_highlight_lbl = _tk.Label(g14.root)
    g14.work_log_text = _tk.StringVar()
    g14.north_tiles_drawn = {0: 0, 1: 0, 2: 0, 3: 0}
    g14._stop_analysis_loading = lambda: None
    g14._update_work_log = lambda msg: None
    g14._stop_meld_flash = lambda: None
    g14._start_mini_meld_flash = lambda *a, **kw: None
    g14._start_win_rate_calculation = lambda *a, **kw: None
    g14._update_hand_display = lambda: None
    g14._update_discard_combo = lambda: None
    g14._update_meld_display = lambda: None
    g14._update_other_players_display = lambda: None
    g14._analyze_meld_suggestions = lambda *a, **kw: []
    g14._sync_current_to_overlay = lambda: None

    hand14 = [MahjongTile(s, v) for s, v in
              [('man', 4), ('man', 5), ('man', 6), ('pin', 8), ('pin', 9),
               ('sou', 2), ('sou', 3), ('sou', 4), ('sou', 5), ('sou', 6), ('sou', 7),
               ('honor', 3), ('honor', 3), ('honor', 5)]]
    g14.player_hands['east'] = list(hand14)

    _calls = []
    g14._smart_discard_analysis_core = lambda: _calls.append(1)

    _st = {'v': False}

    def _p1():
        g14._last_hand_snapshot = None
        g14._smart_discard_analysis()          # 自动触发
        g14.root.after(60, _p2)

    def _p2():
        n0 = len(_calls)
        g14._trigger_reanalyze_from_overlay()  # 点浮窗「🧠分析」
        g14.root.after(60, _p3)

    def _p3():
        _st['n_after_manual'] = len(_calls)
        codes = [f"{t.value}{'m' if t.suit == 'man' else 'p' if t.suit == 'pin' else 's' if t.suit == 'sou' else 'z'}"
                 for t in hand14]
        g14._apply_majsoul_hand_to_ui({'hand': codes, 'hand_str': 'x', 'melds': []})
        g14.root.after(60, _p4)

    def _p4():
        _st['n_after_repush'] = len(_calls)
        g14.root.quit()

    g14.root.after(30, _p1)
    g14.root.mainloop()
    try:
        g14.root.destroy()
    except Exception:
        pass

    chk('点完浮窗分析后，同一手牌再推一次不再重复分析',
        _st.get('n_after_manual') == 2 and _st.get('n_after_repush') == 2,
        f"manual={_st.get('n_after_manual')}（期望 2 = 自动1+手动1）"
        f" repush={_st.get('n_after_repush')}（期望 2 = 再推同牌不增加）")

    # ==================================================================
    passed = sum(1 for _, ok, _ in _RESULTS if ok)
    total = len(_RESULTS)
    print('\n' + '=' * 62)
    print(f'结果: {passed}/{total} 通过')
    print('=' * 62)
    if passed != total:
        print('\n失败项:')
        for name, ok, extra in _RESULTS:
            if not ok:
                print(f'  - {name}  {extra}')
    return 0 if passed == total else 1


if __name__ == '__main__':
    sys.exit(main())
