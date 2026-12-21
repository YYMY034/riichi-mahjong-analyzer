# -*- coding: utf-8 -*-
"""r57.85 金间档补充：①nomi 先制立直优先 ②一向听对日危险闸 6→8。

用户 2026-10-31《金间打法说明书》落地（在 r57.78 KINGDOM_MODE 之上扩展）。
每处替换断言唯一命中；任何一处没打上就整体失败，不留半改状态。
用法：python _mut_r5785.py apply | check
"""
import sys

SRC = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py"

# ══════════════════════════════════════════════════════════════
# r58.68-process-guard — 防"进程被杀 ⇒ 产品文件留成 0 字节"
#
# 原写法只靠 `finally` 恢复，SIGKILL / 超时强杀时 finally 不执行，
# 而 `open(SRC,'w')` 已把文件截断 ⇒ 0 字节（今天发生过 3 次）。
# 这里读一次 SRC 做快照 + atexit + 信号，三重保护。
# ══════════════════════════════════════════════════════════════
def _r5868_install_guard(_src_path):
    try:
        import atexit
        import signal
        # ★★关键：快照必须是「完好的」那一份★★
        #
        # 第一版直接 `read()` 当前 SRC —— 如果进程启动时文件已经真的
        # 是空的（上一次被杀），快照就是空的 ⇒ 恢复也是空的
        # （实测踩到：备份 0 字节 ⇒ 恢复失败）。
        # ⇒ 先看「当前文件是否完好」：完好才写备份；
        #   不完好则**从已有备份恢复**（不覆盖那份好的）。
        _bak_path = _src_path + '.r5868bak'
        _cur_bytes = 0
        try:
            _cur_bytes = os.path.getsize(_src_path)
        except Exception:
            _cur_bytes = 0
        if _cur_bytes >= 100000:
            _snap = open(_src_path, encoding='utf-8').read()
            try:
                open(_bak_path, 'w', encoding='utf-8').write(_snap)
            except Exception:
                pass
        else:
            # 当前文件已损坏 ⇒ 优先用备份
            _snap = ''
            try:
                if os.path.getsize(_bak_path) >= 100000:
                    _snap = open(_bak_path, encoding='utf-8').read()
                    open(_src_path, 'w',
                         encoding='utf-8').write(_snap)
                    sys.stderr.write(
                        '[r58.68] 启动时发现产品文件只有 %d 字节，'
                        '已从备份恢复（%d 字节）' + chr(10)
                        % (_cur_bytes, len(_snap)))
            except Exception:
                _snap = ''
        if not _snap:
            return False

        def _restore(*_a):
            try:
                _cur = (open(_src_path, encoding='utf-8').read()
                        if os.path.exists(_src_path) else '')
                if len(_cur) < 100000:
                    open(_src_path, 'w',
                         encoding='utf-8').write(_snap)
                    sys.stderr.write(
                        '[r58.68] 已恢复产品文件（%d 字节）\n' % len(_snap))
            except Exception:
                pass

        atexit.register(_restore)
        for _sig in ('SIGINT', 'SIGTERM', 'SIGBREAK'):
            try:
                signal.signal(getattr(signal, _sig),
                              lambda *a: (_restore(), sys.exit(1)))
            except Exception:
                pass
        return True
    except Exception:
        return False


_r5868_install_guard(SRC)
# ══════════════ r58.68-process-guard end ══════════════


C_CONST = """KINGDOM_BAD_SHAPE_MIN_WAITS = 2
# ---- 【2026-10-31 r57.85】金间档补充（用户《金间打法说明书》）----
#
# ① 先制 nomi 立直优先：无役听牌时，若 craft 窗口只是"断幺九一步之遥 /
#    役牌对差 1"这类一步绕路（不含大番路线 'big'），且牌山还有 ≥18 张
#    （非终盘）⇒ 跳过绕路直接 nomi 先制立直。
#    依据（说明书原话）："好形两面、坎张多枚听牌，哪怕只有立直一番（nomi），
#    早巡、中巡都可以立；先制 nomi 在金间是正收益，对手经常乱打生牌放铳你"；
#    误区③"疯狂凹役满，忽略速度，经常慢一步被别人先制胡走"。
#    craft 含 'big'（大番路线）时仍先做 —— 那是真打点，不是绕路。
#    本项只动"无役听牌"分支；2026-10-24"无役不一定要立直"的拍板在玉间
#    口径（KINGDOM_MODE=False）下原样保留。设 False 恢复 r57.84 行为。
KINGDOM_NOMI_FIRST = True
# nomi 先制成立的牌山下限：剩 < 此值视作终盘，craft 照旧（晚巡该做还是做）。
KINGDOM_NOMI_FIRST_WALL_MIN = 18

# ② 一向听宽松对日：有立直者且我**一向听**时，危险度硬闸从 6 放宽到 8
#    （只压"几乎必点"）—— 说明书："一向听：宽松对日。打点 2 番+、待牌不错、
#    手里有 1 张安牌兜底，完全可以押"；"追立门槛比玉间松"。
#    二向听及更远保持 6（"裸奔无安的二向听，依然建议弃"），残局交枪、
#    大番豁免等 r57.77/82/83 逻辑全部不动。已听牌的 8 不动。
#    设 False 恢复玉间口径。
KINGDOM_PUSH_1SHANTEN = True
"""

C_GUARD_OLD = """        if riichi_now:
            try:
                threshold = 8 if int(base_shanten) <= 0 else 6
            except Exception:
                threshold = 6
        else:
            threshold = 8
"""
C_GUARD_NEW = """        if riichi_now:
            try:
                if int(base_shanten) <= 0:
                    threshold = 8
                # 【r57.85 金间档】一向听宽松对日（用户 2026-10-31 说明书：
                # "一向听：宽松对日……完全可以押"；"追立门槛比玉间松"）——
                # 一向听对立直者的硬闸 6→8，只压"几乎必点"；二向听及更远
                # 保持 6（"裸奔无安的二向听，依然建议弃"）。KINGDOM_PUSH_
                # 1SHANTEN=False 恢复玉间口径。
                elif (KINGDOM_MODE and KINGDOM_PUSH_1SHANTEN
                        and int(base_shanten) == 1):
                    threshold = 8
                else:
                    threshold = 6
            except Exception:
                threshold = 6
        else:
            threshold = 8
"""

C_CRAFT_OLD = """            self._craft_target = _craft
            if _craft:
                out['state'] = 'craft'
"""
C_CRAFT_NEW = """            # 【r57.85 金间档】nomi 先制优先：craft 窗口只是"断幺九一步
            # 之遥/役牌对差 1"（不含大番路线 'big'）且非终盘 ⇒ 跳过绕路，
            # 直接落到下面的 ✅ nomi 先制立直（说明书："先制 nomi 在金间是
            # 正收益"；误区③"慢一步被别人先制"）。终盘/大番照旧 craft。
            if (_craft and KINGDOM_MODE and KINGDOM_NOMI_FIRST
                    and 'big' not in (_craft.get('kinds') or [])):
                try:
                    _tl_now = int(field.get('tiles_left') or 0)
                except Exception:
                    _tl_now = 0
                if (not _tl_now
                        or _tl_now >= KINGDOM_NOMI_FIRST_WALL_MIN):
                    _craft = None
            self._craft_target = _craft
            if _craft:
                out['state'] = 'craft'
"""


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else 'check'
    with open(SRC, encoding='utf-8') as f:
        s = f.read()
    _anchor = 'KINGDOM_BAD_SHAPE_MIN_WAITS = 2' + chr(10)
    _block = C_CONST[len(_anchor):]
    pairs = [('常量区', _anchor, _anchor + _block),
             ('危险闸门', C_GUARD_OLD, C_GUARD_NEW),
             ('craft 覆写', C_CRAFT_OLD, C_CRAFT_NEW)]
    if mode == 'check':
        for name, old, _ in pairs:
            print(name, '命中', s.count(old))
        return
    for name, old, new in pairs:
        n = s.count(old)
        assert n == 1, '%s 锚点命中 %d 次（应为 1），中止' % (name, n)
        s = s.replace(old, new, 1)
    with open(SRC, 'w', encoding='utf-8') as f:
        f.write(s)
    print('r57.85 三处修改全部写入 OK')


if __name__ == '__main__':
    main()
