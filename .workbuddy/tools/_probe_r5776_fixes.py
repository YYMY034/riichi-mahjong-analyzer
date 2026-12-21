# -*- coding: utf-8 -*-
"""【r57.76 探针 v2】三处改动的验证：
① 常量存在；
② _near_yakuhai_live 逻辑复算（三档 live，喂真实 _open_hand_yaku_routes 产物）；
③ 弃和闸门真值表（含 FW=None 旧口径分支）；
④ ★端到端★ 直接调产品 _meld_yaku_tips + _meld_verdict：
   - live==1（外部已见1张发）⇒ tips 含 ⚠️ thin 行、无 ✅内定役行、裁决=⚠️谨慎；
   - live==2（无已见）⇒ tips 含 ✅内定役行、裁决=✅推荐。
"""
import sys, os, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import bb_sim2
mod = bb_sim2.load_mod(None)

ok = True

# ① 常量
assert hasattr(mod, 'FOLD_NO_RIICHI_WALL_MAX')
print('[1] FOLD_NO_RIICHI_WALL_MAX =', mod.FOLD_NO_RIICHI_WALL_MAX, 'OK')

MT = mod.MahjongTile
def T(s, v):
    return MT(s, v)

app = bb_sim2.BlackBox(mod, mod.CompleteMahjongRecordEnhancedGUI)
GUI = app.app
try:
    # ② live 复算（用真实 _open_hand_yaku_routes 产物做字符串匹配验证）
    hidden = [T('honor', 6), T('honor', 6),
              T('man', 3), T('man', 4), T('man', 5),
              T('pin', 4), T('pin', 5), T('pin', 6),
              T('sou', 2), T('sou', 2), T('honor', 1)]
    melds = [{'tiles': [T('man', 1), T('man', 2), T('man', 3)],
              'type': 'chi', 'is_ankan': False}]
    _honor_cn2 = {1: '东', 2: '南', 3: '西', 4: '北', 5: '白', 6: '发', 7: '中'}
    from collections import Counter as _C
    cnt = _C(hidden)

    def calc_live(kc):
        live = None
        after = GUI._open_hand_yaku_routes(hidden, melds, known_used=kc)
        for pt in set(hidden):
            if pt.suit != 'honor' or cnt[pt] < 2:
                continue
            cn = _honor_cn2.get(pt.value, '?')
            if not any('差1张成刻' in d and cn in d
                       for n, d in (after.get('potential') or [])):
                continue
            l = 4 - cnt[pt] - kc.get(pt, 0)
            live = max(live if live is not None else 0, l)
        return live

    kc1 = mod.Counter(); kc1[T('honor', 6)] = 1
    live = calc_live(kc1)
    print('[2] 已见1张 ⇒ live =', live, '（期望 1）')
    if live != 1:
        print('[2] *** FAIL ***'); ok = False
    live2 = calc_live(mod.Counter())
    print('[2b] 无已见 ⇒ live =', live2, '（期望 2）')
    if live2 != 2:
        print('[2b] *** FAIL ***'); ok = False
    kc3 = mod.Counter(); kc3[T('honor', 6)] = 2
    after3 = GUI._open_hand_yaku_routes(hidden, melds, known_used=kc3)
    has_pot3 = any('差1张成刻' in d and '发' in d
                   for n, d in (after3.get('potential') or []))
    print('[2c] 已见2张 ⇒ 发对子 potential 被绝尽门挡?', (not has_pot3),
          '（期望 True）')
    if has_pot3:
        print('[2c] *** FAIL ***'); ok = False

    # ③ 弃和闸门真值表（镜像产品分支，含 None）
    # 【r57.82】FW 30→15：tl=25 在 15 张门槛下不再全弃（真值翻转，期望更新）
    FW = mod.FOLD_NO_RIICHI_WALL_MAX
    def no_riichi_fold(sh, tl, fw):
        if fw is None:
            return True
        return sh >= 3 or (0 < tl <= fw)
    cases = [
        (2, 40, FW, False), (2, 25, FW, False), (3, 60, FW, True),
        (2, 40, 30, False),
        (2, 0,  FW, False), (2, 40, None, True), (2, 25, None, True),
        # r57.82 新边界：15 门槛
        (2, 25, 15, False), (2, 15, 15, True), (2, 12, 15, True),
        (2, 30, 15, False),
    ]
    for sh, tl, fw, exp in cases:
        got = (90.0 >= 85.0 and sh >= 2 and no_riichi_fold(sh, tl, fw))
        tag = 'OK' if got == exp else '*** FAIL ***'
        if got != exp:
            ok = False
        print(f'[3] shanten={sh} tl={tl} FW={fw} → folding={got} 期望={exp} {tag}')

    # [5] r57.82：有立直侧向听 1 不再自动全弃（"防有点高"放开）
    # 静态形态断言：旧的 `shanten >= 1 and not has_value` 分支必须已删除
    _src5776 = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 '..', '..', '日麻记牌器增强版.py'),
                    encoding='utf-8').read()
    if 'shanten >= 1 and not has_value' in _src5776:
        print('[5] *** FAIL *** 有立直向听1无役全弃分支仍存在（r57.82 未生效）')
        ok = False
    else:
        print('[5] 有立直向听1无役全弃分支已删除 OK')
    if 'if not _def_big_han and shanten >= 2:\n                folding = True' \
            not in _src5776:
        print('[5b] *** FAIL *** 有立直全弃分支形态不符（应只剩 shanten >= 2）')
        ok = False
    else:
        print('[5b] 有立直全弃分支 = 向听>=2（向听1 交加权评分） OK')

    # ④ 端到端：真实 _meld_yaku_tips + _meld_verdict
    # 吃 2万（1万3万）后暗手 11 张：发发 456p 789p 22s 34s 9s + 副露 123m
    # ⇒ 吃后听牌（浮牌 9s 打掉即听 2s/5s），potential=役牌·发对子
    hand = [T('man', 1), T('man', 3),
            T('honor', 6), T('honor', 6),
            T('pin', 4), T('pin', 5), T('pin', 6),
            T('pin', 7), T('pin', 8), T('pin', 9),
            T('sou', 2), T('sou', 2),
            T('sou', 3), T('sou', 9)]
    tile = T('man', 2)
    chi_tiles = [T('man', 1), T('man', 3)]
    melds0 = []

    def verdict_case(tag, want_warn):
        nonlocal_ok = ok
        tips = GUI._meld_yaku_tips(list(hand), list(melds0), tile,
                                   'chi', chi_tiles=list(chi_tiles))
        v = GUI.__class__._meld_verdict(tips, 'chi')
        has_thin = any('等成役太依赖别人' in t for t in tips)
        has_nei = any('内定役' in t for t in tips)
        print(f'[4{tag}] verdict={v!r} thin⚠️={has_thin} 内定役✅={has_nei}')
        for t in tips:
            if t.startswith(('✅', '⚠️', '❌')):
                print('      ', t[:70])
        bad = False
        if want_warn:
            if not (has_thin and not has_nei and v == '⚠️谨慎 '):
                bad = True
        else:
            if not (has_nei and not has_thin and v == '✅推荐 '):
                bad = True
        if bad:
            print(f'[4{tag}] *** FAIL ***')
        return bad

    # 场景 A：无已见发 ⇒ live=2 ⇒ ✅推荐（旧口径保留）
    if verdict_case('a', want_warn=False):
        ok = False
    # 场景 B：外部已见 1 张发 ⇒ live=1 ⇒ ⚠️谨慎（新闸门）
    GUI.public_discards.setdefault(1, []).append(T('honor', 6))
    if verdict_case('b', want_warn=True):
        ok = False
    # 恢复
    GUI.public_discards[1].remove(T('honor', 6))
finally:
    try:
        app.close()
    except Exception:
        pass

print('PROBE_RESULT:', 'ALL_OK' if ok else 'HAS_FAIL')
sys.exit(0 if ok else 1)
