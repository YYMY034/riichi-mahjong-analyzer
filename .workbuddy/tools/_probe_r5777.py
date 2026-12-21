# -*- coding: utf-8 -*-
"""【r57.77 探针 v4】二次定案后的验证（23:52 案反转 + 开手无役折价）：

日志重建定案：23:52「打5条停69」一案程序选对了——三色役长在 678条 顺子
上，打 8条 后 57条 停的 6条 组成 567条 ⇒ 三色被拆、开手无役 = 死听
（护栏同证：5条打出后"8条 向听 0 退到 1"）。故：
  [B1] 断幺开手案：打5s 停 6s(断幺)/9s(无役死枚) vs 打8s 停 6s 坎张
       (断幺)+保宝牌。★双重断言★
       ① 接线断言：5s 候选 ukeire_rate > 4（折价生效≈9；原始口径=0，
         W_OPEN=1.0 变异下此处 FAIL —— M1 的牙齿）；
       ② 决策断言：打8s(保宝) 总分 < 打5s。
  [B2] 23:52 三色案：5s(三色活听) 应保持占优 ⇒ 程序原决策不被误伤
       （打8s 的 6s 变 567s 无役死枚 ⇒ eff≈0.4 ⇒ rate≈19 重罚）。
  [B3] _effective_win_ukeire 单元：w 敏感度（有役枚全值、无役枚折价）。
  [A3] 修A：向听3 的大番潜在手（混一色+一气）+有人立直 ⇒ folding=False
       （★v4 修正：v3 的大番手是听牌，folding=False 由"听牌不弃"旧规则
       给出，与修A无关、无牙齿——向听 1~3 才是修A真正管的段位★）。
  [A4] 普通手（向听5）+有人立直 ⇒ folding=True。
"""
import sys, os, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import bb_sim2
mod = bb_sim2.load_mod(None)
MT = mod.MahjongTile
def T(s, v):
    return MT(s, v)

ok = True
app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
MELD_678P = {'tiles': [T('pin', 6), T('pin', 7), T('pin', 8)],
             'type': 'chi', 'is_ankan': False}
KEYS = ('shanten', 'ukeire_rate', 'ukeire_abs', 'dora_value',
        'good_shape', 'kana')

def run_core(hand11, tag, dora_ind=('sou', 4)):
    """塞手牌 → 跑真实 _smart_discard_analysis_core → {名: {'total','phi'}}。"""
    my_pos = GUI.turn_manager.get_my_position()
    GUI.current_dora_indicators = [T(*dora_ind)]
    GUI.player_hands[my_pos] = list(hand11)
    GUI.player_melds[my_pos] = [dict(MELD_678P)]
    GUI.public_discards = {0: [], 1: [], 2: [], 3: []}
    for pos in range(4):
        GUI.player_melds.setdefault(pos, GUI.player_melds.get(pos) or [])
    GUI.player_hands.setdefault(my_pos, list(hand11))
    GUI._analysis_hand_snapshot = tuple(
        sorted((t.suit, t.value) for t in hand11))
    GUI._last_candidates = []
    GUI._smart_discard_analysis_core()
    by_tile = {}
    for c in (getattr(GUI, '_last_candidates', None) or []):
        t = c.get('tile')
        try:
            by_tile[(t.suit, t.value)] = c
        except Exception:
            pass
    out = {}
    for key, name in ((( 'sou', 5), '5s'), (('sou', 8), '8s')):
        c = by_tile.get(key)
        if not c:
            print('[%s] %s 不在候选表' % (tag, name))
            out[name] = None
            continue
        phi = c.get('phi') or {}
        total = float(c.get('total_score') or 0)
        print('[%s] %s total=%.2f ｜ %s' % (
            tag, name, total,
            ' '.join('%s=%s' % (k, round(float(phi.get(k) or 0), 2))
                     for k in KEYS if k in phi)))
        out[name] = {'total': total, 'phi': phi}
    return out

try:
    # ---------- [B1] 断幺开手案 ----------
    # 手：5s7s8s + 234m + 456m + 33m(11) + 副露678p；宝牌指示 4s ⇒ 宝 5s。
    # 打5s ⇒ 听 6s(678s 断幺✓)/9s(789s 带幺九、开手 ⇒ 无役死枚)
    # 打8s ⇒ 听 6s 坎张(567s 断幺✓) 且宝牌 5s 留在手组顺
    hand_b1 = [T('sou', 5), T('sou', 7), T('sou', 8),
               T('man', 2), T('man', 3), T('man', 4),
               T('man', 4), T('man', 5), T('man', 6),
               T('man', 3), T('man', 3)]
    r1 = run_core(hand_b1, 'B1')
    s5, s8 = (r1.get('5s') or {}).get('total'), (r1.get('8s') or {}).get('total')
    if s5 is None or s8 is None:
        print('[B1] *** FAIL: 候选缺失 ***'); ok = False
    else:
        # ① 接线断言：5s 的 ukeire_rate 应体现无役折价（W=0.1 ⇒ 9.0；
        #    原始口径 raw 8/8 ⇒ 0）。M1 变异（W→1.0）在此被抓。
        _rate5 = float((r1['5s'].get('phi') or {}).get('ukeire_rate') or 0)
        print('[B1] 5s ukeire_rate=%.2f（折价生效应 >4，原始口径=0）' % _rate5)
        if not (_rate5 > 4.0):
            print('[B1] *** FAIL: 无役折价未接线（ukeire_rate=%s）***' % _rate5)
            ok = False
        # ② 决策断言：保宝牌的打8s 应占优
        print('[B1] 打5s %.2f ｜ 打8s %.2f ｜ 差 %+.2f（正=5s占优）'
              % (s5, s8, s5 - s8))
        if not (s8 < s5):
            print('[B1] *** FAIL: 打8s(保宝牌) 应占优 ***')
            ok = False

    # ---------- [B2] 23:52 三色案：程序原决策（打5s）必须保持 ----------
    # 手：5s7s8s + 678m + 北刻 + 南对(11) + 副露678p。
    # 打5s ⇒ 听 6s(三色✓)/9s(无役) ／ 打8s ⇒ 听 6s(567s 三色被拆 ⇒ 死听)
    hand_b2 = [T('sou', 5), T('sou', 7), T('sou', 8),
               T('man', 6), T('man', 7), T('man', 8),
               T('honor', 4), T('honor', 4), T('honor', 4),
               T('honor', 2), T('honor', 2)]
    r2 = run_core(hand_b2, 'B2')
    t5, t8 = (r2.get('5s') or {}).get('total'), (r2.get('8s') or {}).get('total')
    if t5 is None or t8 is None:
        print('[B2] *** FAIL: 候选缺失 ***'); ok = False
    else:
        print('[B2] 打5s %.2f ｜ 打8s %.2f ｜ 差 %+.2f（正=5s占优）'
              % (t5, t8, t5 - t8))
        if not (t5 < t8):
            print('[B2] *** FAIL: 三色活听案打5s 应保持占优（勿误伤 23:52 原决策）***')
            ok = False

    # ---------- [B3] _effective_win_ukeire 单元：w 敏感度 ----------
    meld_tiles = [T('pin', 6), T('pin', 7), T('pin', 8)]
    locked = [[T('pin', 6), T('pin', 7), T('pin', 8)]]
    # 打8s 后听牌态（B1 手）：57s 坎 6s，断幺有役 ⇒ 折价与否都该是全值 4
    t8s = [T('sou', 5), T('sou', 7),
           T('man', 2), T('man', 3), T('man', 4),
           T('man', 4), T('man', 5), T('man', 6),
           T('man', 3), T('man', 3)]
    # 打5s 后听牌态（B1 手）：78s 停 69，6s 有役 / 9s 无役
    t5s = [T('sou', 7), T('sou', 8),
           T('man', 2), T('man', 3), T('man', 4),
           T('man', 4), T('man', 5), T('man', 6),
           T('man', 3), T('man', 3)]
    e8_01 = GUI._effective_win_ukeire(
        t8s, meld_tiles, known_used=mod.Counter(),
        locked_groups=locked, w_noyaku=0.1)
    e8_10 = GUI._effective_win_ukeire(
        t8s, meld_tiles, known_used=mod.Counter(),
        locked_groups=locked, w_noyaku=1.0)
    e5_01 = GUI._effective_win_ukeire(
        t5s, meld_tiles, known_used=mod.Counter(),
        locked_groups=locked, w_noyaku=0.1)
    e5_10 = GUI._effective_win_ukeire(
        t5s, meld_tiles, known_used=mod.Counter(),
        locked_groups=locked, w_noyaku=1.0)
    print('[B3] 坎6s: w0.1=%s w1.0=%s（期望都≈4，有役不折）' % (e8_01, e8_10))
    print('[B3] 两面69: w0.1=%s w1.0=%s（期望 4.4 vs 8.0，无役枚被折）'
          % (e5_01, e5_10))
    for name, v, lo, hi in (('e8_01', e8_01, 3.5, 4.01),
                            ('e8_10', e8_10, 3.5, 4.01),
                            ('e5_01', e5_01, 4.0, 4.8),
                            ('e5_10', e5_10, 7.5, 8.01)):
        if v is None or not (lo <= float(v) <= hi):
            print('[B3] *** FAIL: %s=%s 出圈 [%s, %s] ***' % (name, v, lo, hi))
            ok = False

    # ---------- [A] 修A：大番豁免 ----------
    GUI.current_dora_indicators = [T('pin', 3)]   # 宝牌 4p
    # 大番潜在手（向听 2）：123p + 56p + 44p + 89p + 白白 + 2z 3z
    # 混一色+一气通顺路线；向听 >= 2 ⇒ 无豁免时 folding=True（M2 的牙齿）
    big_hand = [T('pin', 1), T('pin', 2), T('pin', 3),
                T('pin', 5), T('pin', 6),
                T('pin', 4), T('pin', 4),
                T('pin', 8), T('pin', 9),
                T('honor', 5), T('honor', 5),
                T('honor', 2), T('honor', 3)]
    sh_big = GUI._calculate_precise_shanten(list(big_hand))
    pot_route, parts_route = GUI._evaluate_big_yaku_strength(
        list(big_hand), False, known_used=mod.Counter())
    pot_han, parts_han = GUI._estimate_han_potential(
        list(big_hand), False,
        dora_tiles=[T('pin', 4), T('pin', 4)], known_used=mod.Counter())
    pot_big = max(pot_route, pot_han)
    print('[A1] 大番手 向听=%s 路线分=%.2f(%s) 番面=%.2f(%s) ⇒ max=%.2f'
          % (sh_big, pot_route, parts_route[:2], pot_han, parts_han[:3],
             pot_big))
    norm_hand = [T('man', 2), T('man', 4), T('man', 6),
                 T('pin', 3), T('pin', 5), T('pin', 7),
                 T('sou', 2), T('sou', 4), T('sou', 6),
                 T('honor', 1), T('honor', 2), T('honor', 3), T('honor', 4)]
    sh_norm = GUI._calculate_precise_shanten(list(norm_hand))
    pot_norm, _ = GUI._estimate_han_potential(
        list(norm_hand), False, dora_tiles=[], known_used=mod.Counter())
    print('[A2] 普通手 向听=%s 潜力=%.2f' % (sh_norm, pot_norm))

    # 有人立直（seat 1）+ 客风环境
    GUI.riichi_players = {1}
    my_pos2 = GUI.turn_manager.get_my_position()
    GUI.player_melds[my_pos2] = []
    GUI.player_hands[my_pos2] = []

    def fold_of(hand, sh):
        GUI.player_hands[my_pos2] = list(hand)
        return GUI._assess_defense_state(list(hand), sh)

    if 2 <= sh_big <= 3 and pot_big >= 6.5:
        _, f1, _ = fold_of(big_hand, sh_big)
        print('[A3] 大番手(向听%s)+立直 ⇒ folding = %s （期望 False）'
              % (sh_big, f1))
        if f1:
            print('[A3] *** FAIL ***'); ok = False
    else:
        print('[A3] skip（向听 %s / 潜力 %.2f）—— 构造不达标，须修探针'
              % (sh_big, pot_big))
        ok = False
    if sh_norm >= 2 and pot_norm < 6.5:
        _, f2, _ = fold_of(norm_hand, sh_norm)
        print('[A4] 普通手+立直 ⇒ folding =', f2, '（期望 True）')
        if not f2:
            print('[A4] *** FAIL: 普通手不该被豁免 ***'); ok = False
    else:
        print('[A4] skip（向听 %s / 潜力 %.2f）' % (sh_norm, pot_norm))
finally:
    try:
        app.close()
    except Exception:
        pass

print('PROBE_RESULT:', 'ALL_OK' if ok else 'HAS_FAIL')
sys.exit(0 if ok else 1)
