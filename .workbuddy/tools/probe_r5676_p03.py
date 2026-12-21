# -*- coding: utf-8 -*-
"""r56.76 行为探针（P0-3）：立直宣言牌名次守门 + 立直落地判据顺序。

背景（2026-10-22 12:11 局35 实锤）：
  12:11:05  对家要: 5万7%·3条6%·8万8%   ← 8万 排 Top3
  12:11:26  对家要: 5万8%·3条6%·4万6%   ← 8万 已滑出清单
  12:11:28  排程检查：推荐=8万 op=1,7
  12:11:29  自动立直：打 8万 并宣告立直已注入（seq=65419）
  12:11:30  🃏 玩家1出牌: 8万  ／  📌 我已立直！
  12:11:32  🎉 玩家3荣和（和牌 8m）      ← 1.8 秒被点炮

根因两层：
  ① 守门只查**绝对危险度**（>=7），而 MC 概率化后立直者分数被"窄带
     摊平"（34 张挤在 8~9 分），真实和牌牌常只有 4~7 分 ⇒ 守门放行。
     ⇒ 本轮补**名次**通道（Top1 不受摊平影响）。
  ② `_verify_auto_play` 里"舍牌区 +1 ⇒ 落地"的 return 排在
     `_my_riichi_flag()` 之前 ⇒ 立直未成立永远轮不到判据。

探针铁律（r56.72 血泪）：
  · 源码路径必须走 argv[1]（否则变异体写了却仍 import 原文件 ⇒ 0/6 假象）
  · 导入后**立刻**把模块级 auto_diag 换成捕获器（g.auto_diag 拦不住）
  · 被测函数不能在赋值左边（= 没测到）
  · 变异体必须与源码同目录（兄弟模块相对解析）
"""
import importlib.util
import os
import sys
import time

SRC = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py'
P = F = 0
DIAG = []


def ck(name, cond, extra=''):
    global P, F
    if cond:
        P += 1
        print('  PASS', name)
    else:
        F += 1
        print('  FAIL', name, ('| ' + str(extra)[:200]) if extra else '')


def _load(path):
    d = os.path.dirname(os.path.abspath(path))
    if d not in sys.path:
        sys.path.insert(0, d)
    spec = importlib.util.spec_from_file_location(
        'probe_r5676_%d' % time.time_ns(), path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class FakeTM:
    def __init__(self, pos=0):
        self.pos = pos

    def get_my_position(self):
        return self.pos


class T:
    """极简牌型替身：只需要 suit/value 相等语义。"""

    def __init__(self, suit, value):
        self.suit = suit
        self.value = value

    def __eq__(self, o):
        return (isinstance(o, T) and self.suit == o.suit
                and self.value == o.value)

    def __hash__(self):
        return hash((self.suit, self.value))

    def __repr__(self):
        return '%s%d' % (self.suit, self.value)


def _mk_app(CUR):
    """造一个只带 P0-3 相关方法的轻量壳（不碰 Tk）。"""
    app = CUR.DangerApp.__new__(CUR.DangerApp) if hasattr(
        CUR, 'DangerApp') else None
    if app is None:
        # 类名可能不同 —— 找带 _evaluate_riichi 的类
        for nm in dir(CUR):
            obj = getattr(CUR, nm)
            if isinstance(obj, type) and hasattr(obj, '_evaluate_riichi'):
                app = obj.__new__(obj)
                break
    return app


def run(path):
    global P, F
    CUR = _load(path)
    # ---- 隔离：模块级 auto_diag 换成捕获器（源码是裸名调用）----
    CUR.auto_diag = lambda msg, tag='AUTO': DIAG.append((tag, str(msg)))
    try:
        CUR._update_work_log = lambda *a, **k: None
    except Exception:
        pass

    src = open(path, encoding='utf-8', errors='replace').read()

    # ================= A. 名次守门 =================
    print('\n[A] 立直宣言牌名次守门')

    # A1 方法存在
    ck('A1 _riichi_declare_wait_rank 存在',
       hasattr(CUR.DangerApp, '_riichi_declare_wait_rank')
       if hasattr(CUR, 'DangerApp') else '_riichi_declare_wait_rank' in src)

    # A2 方法实现里必须真的返回 (rank, pos, name, is_riichi, danger)
    i0 = src.find('def _riichi_declare_wait_rank')
    seg = src[i0:i0 + 3600] if i0 >= 0 else ''
    ck('A2 返回五元组（含名次与立直标记）',
       '_rel_pos_cn(pos)' in seg and "prof.get('is_riichi')" in seg)
    # A3 必须**包含**立直者（不能像 _opponent_wait_top_hits 那样 continue 掉）
    ck('A3 不跳过立直者（这是与 top_hits 的关键区别）',
       "if prof.get('is_riichi')" not in seg
       and "not prof.get('is_riichi')" in seg)
    # A4 守门块接入了名次信号
    ck('A4 守门块调用了 _riichi_declare_wait_rank',
       'self._riichi_declare_wait_rank(dtile)' in src)
    # A5 触发条件是 rank == 0（Top1），不是 Top3
    j0 = src.find('self._riichi_declare_wait_rank(dtile)')
    gseg = src[j0:j0 + 1200] if j0 >= 0 else ''
    ck('A5 触发条件是名次第 1（_wrk == 0）', '_wrk == 0' in gseg)
    # A6 命中后【不再】置 dangerous_discard —— r56.87 已把名次守门
    # 从"拦自动链"降级为"只告知"。新旧可分辨：旧口径 gseg 里含
    # 'dangerous_discard' 且 return；新口径只置 danger_flag、不 return。
    ck('A6 命中后不再置 dangerous_discard（已降级为告知）',
       'dangerous_discard' not in gseg)
    ck('A6b 命中后置 danger_flag（告知不拦截）',
       "out['danger_flag'] = True" in gseg)

    # A7 行为：构造一个"该牌是某对手 Top1"的局面 ⇒ 守门必须拦住
    app = _mk_app(CUR)
    if app is None:
        ck('A7 行为测试（名次第一 ⇒ 拦）', False, '找不到承载类')
    else:
        tile = T('man', 8)

        def _danger(t, prof, known):
            # 8万 排第一，其他牌都给 0
            return 4 if (t.suit == 'man' and t.value == 8) else 0

        app.turn_manager = FakeTM(0)
        app.public_discards = {0: [], 1: [T('man', 3)]}
        app.player_melds = {0: [], 1: []}
        app.riichi_players = []
        app.current_dora_indicators = []
        app.is_sanma = False
        app._get_known_used_counter = lambda p: {}
        app._read_opponent_profile = lambda p: {
            'pos': p, 'n_discard': 6, 'meld_count': 0, 'is_riichi': False,
            'discards': [T('man', 3)]}
        app._danger_against = _danger
        app._bayes_wait_dist = lambda prof: ({}, {})
        app._rel_pos_cn = lambda p: {0: u'上家', 1: u'对家', 2: u'下家'}.get(p, u'?')
        app._all_tile_kinds = lambda: [T('man', v) for v in range(1, 10)]
        try:
            rk, pos, name, ri, dg = app._riichi_declare_wait_rank(tile)
            ck('A7a 名次通道返回 Top1（rank=0）', rk == 0, (rk, pos, name, ri, dg))
            ck('A7b 返回了相对方位名', name in (u'上家', u'对家', u'下家'), name)
        except Exception as e:
            ck('A7a 名次通道返回 Top1（rank=0）', False, repr(e))
            ck('A7b 返回了相对方位名', False, repr(e))

        # A8 不在清单里的牌 ⇒ rank 99
        app2 = _mk_app(CUR)
        app2.turn_manager = FakeTM(0)
        app2.public_discards = {0: [], 1: [T('man', 3)]}
        app2.player_melds = {0: [], 1: []}
        app2.riichi_players = []
        app2.current_dora_indicators = []
        app2.is_sanma = False
        app2._get_known_used_counter = lambda p: {}
        app2._read_opponent_profile = lambda p: {
            'pos': p, 'n_discard': 6, 'meld_count': 0, 'is_riichi': False,
            'discards': [T('man', 3)]}
        app2._danger_against = lambda t, prof, known: (
            4 if (t.suit == 'man' and t.value == 8) else 0)
        app2._bayes_wait_dist = lambda prof: ({}, {})
        app2._rel_pos_cn = lambda p: u'对家'
        app2._all_tile_kinds = lambda: [T('man', v) for v in range(1, 10)]
        try:
            rk2 = app2._riichi_declare_wait_rank(T('sou', 5))[0]
            ck('A8 无关牌返回 rank 99（不误拦）', rk2 == 99, rk2)
        except Exception as e:
            ck('A8 无关牌返回 rank 99（不误拦）', False, repr(e))

    # ================= B. 立直落地判据顺序 =================
    print('\n[B] 立直落地判据顺序')
    k0 = src.find('def _verify_auto_play')
    kseg = src[k0:k0 + 3200] if k0 >= 0 else ''
    # 只看代码（剔除 docstring 里的字面提及）
    _code = kseg.split('"""')
    _code = ''.join(_code[::2]) if len(_code) >= 3 else kseg
    i_discard = _code.find('_my_discard_count() > n_discards')
    ck('B1 找到"舍牌区 +1"判据', i_discard > 0)
    # 立直 flag 必须在"舍牌区 +1 ⇒ 直接 return"这**条路径上**被咨询。
    # 语义判据：舍牌区判据之后紧跟的守卫里含 _my_riichi_flag()，
    # 且该守卫包住那个 return（顺序错了就会让立直未成立也 return 成功）。
    _tail = _code[i_discard:i_discard + 900] if i_discard > 0 else ''
    _guard = _tail.find('if not (reach and not self._my_riichi_flag()):')
    _ret = _tail.find('return    # 舍牌区 +1')
    ck('B2 舍牌区判据之后有立直 flag 守卫', _guard > 0, _tail[:200])
    ck('B3 立直 flag 守卫包住"落地"return（顺序正确）',
       0 < _guard < _ret, (_guard, _ret))
    ck('B4 立直未成立时不算落地（reach 且无 flag ⇒ 不 return）',
       'reach and not self._my_riichi_flag()' in _code)
    ck('B5 留了"牌已打出但立直未成立"的诊断',
       '立直未成立' in _code)
    # B6 旧顺序必须真的被拆掉：不能让"舍牌区 +1"无条件 return
    ck('B6 "舍牌区 +1"不再是无条件 return（立直未成立时不放行）',
       'if not (reach and not self._my_riichi_flag()):' in _code)

    # ================= C. 源码结构断言 =================
    print('\n[C] 源码结构')
    # C1 方法必须是类体直接子节点（防"方法误插进函数体中间"）
    try:
        import ast
        tree = ast.parse(src)
        cls = None
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and any(
                    isinstance(s, ast.FunctionDef)
                    and s.name == '_riichi_declare_wait_rank'
                    for s in node.body):
                cls = node
                break
        ck('C1 _riichi_declare_wait_rank 是类体直接子节点', cls is not None)
        if cls is not None:
            # 宿主函数体内仍应含守门调用
            host = None
            # 【r58.7x 锚点修正】宣言牌名次守门后来搬进 _evaluate_riichi_core
            # （38101~38775），宿主不再（只）是 _evaluate_riichi。两个名字都认。
            for _hn in ('_evaluate_riichi_core', '_evaluate_riichi'):
                for s in cls.body:
                    if isinstance(s, ast.FunctionDef) and s.name == _hn:
                        host = s
                        break
                if host is not None:
                    break
            ck('C2 立直评估宿主函数存在', host is not None)
            if host is not None:
                names = set()
                for n in ast.walk(host):
                    if isinstance(n, ast.Attribute):
                        names.add(n.attr)
                    elif isinstance(n, ast.Name):
                        names.add(n.id)
                ck('C3 宿主函数体内真的调用了名次通道（不是死代码）',
                   '_riichi_declare_wait_rank' in names)
                # C4 原为永真断言（`or True`）—— 纪律禁止的空断言。
                # 【r56.87】改为真断言：宿主函数体内必须出现 danger_flag
                # 告知（降级后的落点）。删掉 ⑥.5b 的 danger_flag 赋值
                # 就会 FAIL，可被变异测试杀死。
                ck('C4 宿主函数体内降级为 danger_flag 告知',
                   'danger_flag' in ast.dump(host))
    except Exception as e:
        ck('C1 AST 检查', False, repr(e))

    # C5 不得出现"空断言"（独立调用的 ck(name, True) 形式）
    import re as _re
    _empty_ck = _re.findall(r'(?m)^\s*ck\([^)]*,\s*True\s*\)', src)
    ck('C5 源码里没有 ck(name, True) 形式的空断言', not _empty_ck,
       _empty_ck[:3])

    return P, F


if __name__ == '__main__':
    _p = sys.argv[1] if len(sys.argv) > 1 else SRC
    _pp, _ff = run(_p)
    print('\n结果: PASS=%d FAIL=%d' % (_pp, _ff))
    sys.exit(0 if _ff == 0 else 1)
