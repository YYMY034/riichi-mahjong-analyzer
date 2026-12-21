# r58.68-DISABLED: 该变异器原地改写产品文件且插入点会破坏语法，
# 已停用。要跑请手工确认后再用（或改写成 mkdtemp 模式）。
# -*- coding: utf-8 -*-
"""r57.86b 第14张断流看门狗：
  · 手牌有任何更新 ⇒ 复位计数（事件流活着）
  · 对手读牌信息更新 ≥5 次而无手牌更新 ⇒ 自己的摸牌事件流已断
    （中途重启/页面重载丢帧）⇒ 🤖面板 + auto_debug 双通道告警
纯计数与告警，不改任何决策。3 锚点断言唯一。
用法：python _mut_r5786b.py check | apply
"""
import sys

SRC = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py"

C_CONST_OLD = "CHIITOI_DISCARD_GUARD = True\n"
C_CONST_NEW = """CHIITOI_DISCARD_GUARD = True

# ---- 【2026-10-31 r57.86b】第14张断流看门狗 ----
# 实盘（2026-10-31 晚）：对局进行中重启程序 ⇒ 拦截器丢失自己摸牌事件流
# ⇒ 手牌停在 13 张、分析不触发、自动出牌静默失效，直到下一局
# ActionNewRound 重新下发手牌才自愈（当晚实锤 12 次空窗，90~215 秒）。
# 看门狗：对手读牌信息每更新一次计 +1（≈每次对手出牌）；自己手牌任何
# 更新清零。计数 ≥5（超过一整轮没有自己的摸牌）⇒ 🤖面板 + 日志双告警
# "第14张断流，打完这局开新局恢复"。纯计数与告警，不改决策。
DRAW_STREAM_WATCHDOG = True
DRAW_STUCK_OPP_N = 5
"""

C_RESET_OLD = """        # 诊断日志：手牌更新
        self._update_work_log(f'🀄 手牌更新: {len(tiles)}张 {hand_str} (回合={getattr(self, "_is_my_turn", False)})')"""
C_RESET_NEW = """        # 诊断日志：手牌更新
        self._update_work_log(f'🀄 手牌更新: {len(tiles)}张 {hand_str} (回合={getattr(self, "_is_my_turn", False)})')
        # 【r57.86b】第14张断流看门狗：手牌有任何更新 ⇒ 事件流活着，复位
        if DRAW_STREAM_WATCHDOG:
            try:
                self._wd_opp_n = 0
                self._wd_alerted = False
            except Exception:
                pass"""

C_INC_OLD = "            self._wait_diag_last_ts = _now\n"
C_INC_NEW = """            self._wait_diag_last_ts = _now
            # 【r57.86b】第14张断流看门狗：对手读牌更新 ≈ 对手出牌在流入
            if DRAW_STREAM_WATCHDOG:
                try:
                    self._wd_opp_n = int(getattr(self, '_wd_opp_n', 0)) + 1
                    if (self._wd_opp_n >= DRAW_STUCK_OPP_N
                            and not getattr(self, '_wd_alerted', False)):
                        self._wd_alerted = True
                        _wm = ('🚨 第14张断流：对手已出牌 %d 次而手牌无任何更新'
                               '—— 自己的摸牌事件流已断，自动出牌本局失效；'
                               '打完这局开新局即恢复（新局会重新同步手牌）'
                               % self._wd_opp_n)
                        auto_diag(_wm, tag='WATCH')
                        try:
                            self._update_work_log(_wm)
                        except Exception:
                            pass
                except Exception:
                    pass
"""


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'check'
    with open(SRC, encoding='utf-8') as f:
        s = f.read()
    pairs = [('常量区', C_CONST_OLD, C_CONST_NEW),
             ('复位钩子', C_RESET_OLD, C_RESET_NEW),
             ('计数钩子', C_INC_OLD, C_INC_NEW)]
    if mode == 'check':
        for name, old, new in pairs:
            print(name, '已应用' if new in s else '命中 %d' % s.count(old))
        return
    for name, old, new in pairs:
        if new in s:
            print('SKIP(已应用)', name)
            continue
        n = s.count(old)
        assert n == 1, '%s 锚点命中 %d（应 1），中止' % (name, n)
        s = s.replace(old, new, 1)
    with open(SRC, 'w', encoding='utf-8') as f:
        f.write(s)
    print('r57.86b 三处修改全部写入 OK')


if __name__ == '__main__':
    main()