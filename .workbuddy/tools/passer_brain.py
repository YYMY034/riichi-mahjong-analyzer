# -*- coding: utf-8 -*-
"""金间路人对手池 —— 模拟《金间打法说明书》里的典型对手：
"防守弱、读牌差、不爱弃和、经常无计划对日、很多人听牌就立、不会留安、
愚形 nomi 也爱硬冲"。

实现 = 纯牌效 + 威胁视而不见：
  · discard：`S.eff_choose(pl, [])` —— 威胁传空 ⇒ 永不降り，听牌就立，
    生中张照打（裸奔），不读任何人的牌河/副露信号；
  · 副露：kind != 'algo' ⇒ simulate_game 走 S.decide_kan/pon/chi 仿真
    启发式（爱碰爱杠，不问役）；
  · 与 EffBrain 的区别只有一条：EffBrain 收到立直威胁会降り（2 向听或
    双立直 1 向听），路人永远不会。
"""
import bb_sim2 as S


class PasserBrain(object):
    kind = 'passer'

    def __init__(self, name, melds=True, riichi_always=True):
        self.name = name
        self.melds = melds
        self.riichi_always = riichi_always
        self.n_decide = 0
        self.n_fallback = 0

    def discard(self, pl, ctx):
        self.n_decide += 1
        return S.eff_choose(pl, [])          # ★威胁空表：永不弃和★

    def meld_decide(self, pl, ctx, tile, source_seat):
        return None, None                    # 副露走 simulate_game 内置启发式
