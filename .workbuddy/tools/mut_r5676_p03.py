# -*- coding: utf-8 -*-
"""r56.76 变异测试（P0-3）：确认 probe_r5676_p03.py 真能杀死守护逻辑。

纪律（r56.72 血泪）：
  · 变异体必须与**源码同目录**（兄弟模块相对解析）
  · 变异体必须**复刻真凶的确切缩进**
  · "被杀"必须是断言 FAIL（rc != 0 且 stdout 有 FAIL），**裸崩溃不算**
  · 每条变异体都要先 py_compile

变异清单：
  M1 删掉名次守门的触发条件（_wrk == 0 → 永假）⇒ A5/A6 必须 FAIL
  M2 把名次守门整段摘掉（调用改成 return 99）⇒ A4/A5 必须 FAIL
  M3 恢复"舍牌区 +1 无条件 return"（顺序 bug 复活）⇒ B3/B6 必须 FAIL
  M4 把立直落地判据的 reach 条件去掉（普通出牌也查 flag）⇒ B4 必须 FAIL
  M5 让名次通道跳过立直者（抄 _opponent_wait_top_hits 的 continue）⇒ A3 FAIL
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

SRC = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\日麻记牌器增强版.py'
PROBE = r'C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\.workbuddy\tools\probe_r5676_p03.py'
PY = sys.executable


def _mutate(text, old, new, label):
    if old not in text:
        print('  SKIP  %-46s | 锚点未命中' % label)
        return None
    return text.replace(old, new, 1)


MUTS = []


def mut(label, old, new):
    MUTS.append((label, old, new))


# ---- M1：名次守门触发条件永假 ----
mut('M1 名次守门永假(_wrk==0 → False)',
    "        if _wrk == 0:\n",
    "        if False:\n")

# ---- M2：名次通道调用被摘掉 ----
mut('M2 名次通道调用被摘掉',
    "            _wrk, _wpos, _wname, _wri, _wdg = \\\n"
    "                self._riichi_declare_wait_rank(dtile)\n",
    "            _wrk, _wpos, _wname, _wri, _wdg = (99, '', '', False, 0)\n")

# ---- M3：恢复"舍牌区 +1 无条件 return"（顺序 bug 复活）----
mut('M3 舍牌区+1 无条件 return（顺序 bug 复活）',
    "            if not (reach and not self._my_riichi_flag()):\n"
    "                auto_diag('落地确认：%s 已生效（舍牌区 %s→%s）' % (\n"
    "                    tile_cn, n_discards, self._my_discard_count()), tag='PLAY')\n"
    "                return    # 舍牌区 +1：落地了（座位未确认时代数不推进的兜底判据）\n"
    "            auto_diag('落地确认：%s 牌已打出但立直未成立（舍牌区 %s→%s）' % (\n"
    "                tile_cn, n_discards, self._my_discard_count()), tag='PLAY')\n",
    "            auto_diag('落地确认：%s 已生效（舍牌区 %s→%s）' % (\n"
    "                tile_cn, n_discards, self._my_discard_count()), tag='PLAY')\n"
    "            return\n")

# ---- M4：去掉 reach 条件 ----
mut('M4 立直落地判据去掉 reach 条件',
    "            if not (reach and not self._my_riichi_flag()):\n",
    "            if not (self._my_riichi_flag()):\n")

# ---- M5：名次通道跳过立直者 ----
mut('M5 名次通道跳过立直者(抄 top_hits 的 continue)',
    "                if (prof.get('n_discard', 0) < 4\n"
    "                        and not prof.get('is_riichi')\n"
    "                        and prof.get('meld_count', 0) == 0):\n"
    "                    continue      # 信息太少（与排行榜同一降噪口径）\n",
    "                if prof.get('is_riichi'):\n"
    "                    continue\n"
    "                if (prof.get('n_discard', 0) < 4\n"
    "                        and not prof.get('is_riichi')\n"
    "                        and prof.get('meld_count', 0) == 0):\n"
    "                    continue\n")


def main():
    text = open(SRC, encoding='utf-8', errors='replace').read()
    tmpdir = tempfile.mkdtemp(prefix='mut_r5676_')
    killed = 0
    total = 0
    for label, old, new in MUTS:
        mtext = _mutate(text, old, new, label)
        if mtext is None:
            continue
        total += 1
        # 变异体必须与源码同目录（兄弟模块相对解析）
        mpath = os.path.join(os.path.dirname(SRC), '_mut_r5676_tmp.py')
        with open(mpath, 'w', encoding='utf-8') as f:
            f.write(mtext)
        try:
            cp = subprocess.run([PY, '-m', 'py_compile', mpath],
                                capture_output=True, text=True)
            if cp.returncode != 0:
                print('  FAIL  %-46s | 变异体编译失败（不算击杀）' % label)
                continue
            pr = subprocess.run([PY, PROBE, mpath], capture_output=True,
                                text=True, timeout=300)
            out = pr.stdout or ''
            has_fail = ('FAIL' in out) and (pr.returncode != 0)
            if has_fail:
                killed += 1
                fails = [l.strip() for l in out.splitlines() if 'FAIL' in l]
                print('  KILL  %-46s | %s' % (label, fails[0][:90]))
            else:
                print('  SURV  %-46s | rc=%s 没抓到断言失败'
                      % (label, pr.returncode))
        finally:
            try:
                os.remove(mpath)
            except Exception:
                pass
    shutil.rmtree(tmpdir, ignore_errors=True)
    print('\n变异: %d/%d 被杀' % (killed, total))
    return 0 if (total > 0 and killed == total) else 1


if __name__ == '__main__':
    sys.exit(main())
