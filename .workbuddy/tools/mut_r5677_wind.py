#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""r56.77 / P1 变异测试：证明 probe_r5677_wind.py 的断言真能抓到回归。

纪律（项目踩坑八条）：
  · 变异体必须与源码**同目录**（兄弟模块相对解析）
  · 先 py_compile
  · "被杀"判定 = 探针断言 **FAIL**（rc!=0 且 stdout 有 FAIL），**裸崩溃不算**
  · 探针源码路径必须支持 argv[1]（probe_r5677_wind.py 支持）
  · ★探针必须**只加载 target**（不 import 原模块）—— 已在探针里加固

★★ 上一版 6 条变异只杀 4 条（M1/M3 存活），根因不是加载路径，是**断言没区分度**：
  · M1（seat+dealer）：dealer=0 时 ± 等价；dealer=2 时 2 ≡ -2 mod 4 也等价
    ⇒ 旧 B1(dealer=0)/B2(dealer=2)/B3(只验排列) 全落在等价区。
    旧 B4 更糟：拿**探针自己内联的公式**当基准，从头到尾没调用生产代码
    ⇒ 纯套套逻辑（假测量）。
  · M3（落盘被摘）：旧 A5/A6 是**文本/AST 匹配**，把赋值藏进 `if False:` 照样过；
    旧 B/C/D 组全部靠 mk_app() 手工塞 `a._dealer_seat = dealer`
    ⇒ **落盘路径压根没被测过**。
  本版修法（生产代码 + 探针双改）：
  · 生产代码：落盘抽成 `_absorb_dealer_seat` 方法 ⇒ 可被真调用
  · 探针：①B2 改用 dealer=1（区分 ±）②B4 加"庄家恒为东"领域硬规则
        ③B5 基准改从**拦截器生产代码**里成对提取另一份独立实现
        ④新增 E 组：真调 `_absorb_dealer_seat` 断言落盘结果
"""
import os
import subprocess
import sys

ROOT = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将"
SRC = os.path.join(ROOT, "日麻记牌器增强版.py")
PROBE = os.path.join(ROOT, ".workbuddy", "tools", "probe_r5677_wind.py")
PY = r"C:\Users\YYMY\AppData\Local\Programs\Python\Python314\python.exe"
MUT = os.path.join(ROOT, "_mut_r5677_tmp.py")

# (名字, [(旧串, 新串), ...], 期望被杀的断言关键字)
MUTS = [
    ("M1 轮转公式反了（seat+dealer 代替 seat-dealer）",
     [("            return ('东', '南', '西', '北')[(seat - dealer) % 4]",
       "            return ('东', '南', '西', '北')[(seat + dealer) % 4]")],
     ["B2", "B4", "B5", "D1", "E6"]),

    ("M2 恢复旧硬编码固定表",
     [("            if (getattr(self, 'player_count', 4) == 3\n"
       "                    or getattr(self, 'is_sanma', False)):\n"
       "                return ('东', '南', '西')[(seat - dealer) % 3]\n"
       "            return ('东', '南', '西', '北')[(seat - dealer) % 4]",
       "            if (getattr(self, 'player_count', 4) == 3\n"
       "                    or getattr(self, 'is_sanma', False)):\n"
       "                return {0: '东', 1: '南', 2: '西'}.get(seat, 'P%s' % seat)\n"
       "            return {0: '东', 1: '南', 2: '西', 3: '北'}.get(seat, 'P%s' % seat)")],
     ["A2"]),

    ("M3 dealer 落盘被摘掉（永远拿不到庄家）",
     [("        if (isinstance(_nr_dealer, int) and not isinstance(_nr_dealer, bool)\n"
       "                and 0 <= _nr_dealer <= 3):\n"
       "            self._dealer_seat = _nr_dealer",
       "        if False:\n"
       "            self._dealer_seat = _nr_dealer")],
     ["E1", "E4", "E6"]),

    ("M4 相对方位兜底退回依赖 turn_manager（自相矛盾）",
     [("        try:\n"
       "            seat = int(seat)\n"
       "            my_seat = int(self._get_my_abs_seat_num())\n"
       "        except Exception:\n"
       "            return 'P%s' % (seat,)\n"
       "        n = 3 if (getattr(self, 'player_count', 4) == 3\n"
       "                  or getattr(self, 'is_sanma', False)) else 4\n"
       "        off = (seat - my_seat) % n\n"
       "        return {0: '我', 1: '下家', 2: '对家', 3: '上家'}.get(off, 'P%s' % (seat,))",
       "        try:\n"
       "            amap = self._build_abs_to_relative_seat_map() or {}\n"
       "            pos = amap.get(int(seat))\n"
       "            if pos:\n"
       "                rel = self.turn_manager.get_relative_positions() or {}\n"
       "                for key, name in (('self', '我'), ('prev', '上家'),\n"
       "                                  ('next', '下家'), ('opposite', '对家')):\n"
       "                    if rel.get(key) == pos:\n"
       "                        return name\n"
       "        except Exception:\n"
       "            pass\n"
       "        return 'P%s' % (seat,)")],
     ["C2"]),

    ("M5 全部调用点退回固定表（守门被摘）",
     [("                # 【r56.77 / P1】风位按庄家轮转取真值（旧固定表 45 局错 36 局）\n"
       "                pname = self._seat_wind_cn(seat)",
       "                pos_names = {0: '东', 1: '南', 2: '西', 3: '北'}\n"
       "                pname = pos_names.get(seat, f'P{seat}')")],
     ["A2", "A3"]),

    ("M6 非法 seat 不再兜底（抛异常）",
     [("        try:\n"
       "            seat = int(seat)\n"
       "        except Exception:\n"
       "            return 'P%s' % (seat,)\n"
       "        if not (0 <= seat <= 3):\n"
       "            return 'P%s' % (seat,)",
       "        seat = int(seat)\n"
       "        if not (0 <= seat <= 3):\n"
       "            return 'P%s' % (seat,)")],
     ["C3"]),

    # ---- 新增：M7 三人场用错 mod（4 人公式套到 3 人场 ⇒ 会算出"北"这种不存在的家）
    ("M7 三人场用错 mod（3 人场套 4 人公式）",
     [("            if (getattr(self, 'player_count', 4) == 3\n"
       "                    or getattr(self, 'is_sanma', False)):\n"
       "                return ('东', '南', '西')[(seat - dealer) % 3]\n"
       "            return ('东', '南', '西', '北')[(seat - dealer) % 4]",
       "            return ('东', '南', '西', '北')[(seat - dealer) % 4]")],
     ["B6", "B6c"]),

    # ---- 新增：M8 落盘不排除 bool（dealer=True 会被当成座位 1 ⇒ 静默错风位）
    ("M8 落盘不排除 bool（dealer=True 当成座位 1）",
     [("        if (isinstance(_nr_dealer, int) and not isinstance(_nr_dealer, bool)\n"
       "                and 0 <= _nr_dealer <= 3):",
       "        if (isinstance(_nr_dealer, int)\n"
       "                and 0 <= _nr_dealer <= 3):")],
     ["A8", "E5"]),

    # ---- 新增：M9 落盘不清理旧值（沿用上一局庄家 ⇒ 风位整体错位）
    ("M9 落盘拿不到时不清理旧值（沿用上一局庄家）",
     [("        else:\n"
       "            self._dealer_seat = None\n"
       "        return self._dealer_seat",
       "        else:\n"
       "            pass\n"
       "        return self._dealer_seat")],
     ["E3", "E4"]),
]


def kill(name, edits, expect):
    src = open(SRC, 'r', encoding='utf-8').read()
    for old, new in edits:
        if old not in src:
            print("SKIP  %s —— 变异锚点未命中（源码已变？）" % name)
            return None
        src = src.replace(old, new, 1)
    with open(MUT, 'w', encoding='utf-8', newline='') as f:
        f.write(src)
    # 变异体必须与源码同目录 ✔（MUT 就在 ROOT 下）
    c = subprocess.run([PY, "-m", "py_compile", MUT],
                       cwd=ROOT, capture_output=True, text=True)
    if c.returncode != 0:
        print("SKIP  %s —— 变异体编译失败" % name)
        print(c.stderr[:400])
        return None
    r = subprocess.run([PY, "-X", "utf8", PROBE, MUT],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    out = (r.stdout or "") + (r.stderr or "")
    has_fail = "FAIL" in out
    killed = (r.returncode != 0) and has_fail
    hit = [k for k in expect if ("FAIL %s" % k) in out]
    if killed:
        print("KILL  %s   (命中断言: %s)" % (name, ",".join(hit) or "?"))
    else:
        print("SURVIVE★ %s  —— 没被杀掉！rc=%s has_fail=%s"
              % (name, r.returncode, has_fail))
        print(out[-1200:])
    return killed


results = []
try:
    for name, edits, expect in MUTS:
        results.append((name, kill(name, edits, expect)))
finally:
    if os.path.exists(MUT):
        try:
            os.remove(MUT)
        except Exception:
            pass

n_ok = sum(1 for _n, k in results if k is True)
n_skip = sum(1 for _n, k in results if k is None)
n_surv = sum(1 for _n, k in results if k is False)
print("=" * 60)
print("变异 %d 条：击杀 %d / 存活 %d / 跳过 %d" % (len(MUTS), n_ok, n_surv, n_skip))
sys.exit(0 if (n_surv == 0 and n_skip == 0 and n_ok == len(MUTS)) else 1)
