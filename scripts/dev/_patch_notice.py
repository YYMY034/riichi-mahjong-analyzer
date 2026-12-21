# -*- coding: utf-8 -*-
import io, re, shutil, sys, os
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

P = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\majsoul_interceptor.py"
BAK = P + '.bak_r5785'

with io.open(P, 'r', encoding='utf-8') as f:
    src = f.read()

crlf = '\r\n' in src
if crlf:
    src = src.replace('\r\n', '\n')

n_ok = 0
miss = []

def rep(pattern, repl, tag):
    global src, n_ok
    new, n = re.subn(pattern, repl, src)
    if n == 1:
        n_ok += 1
        src = new
        print('OK  :', tag)
    else:
        miss.append(tag)
        print('MISS(%d):' % n, tag)

# R1: 重试上限 3 -> 8
rep(
    r"NOTICE_MAX_TRIES = 3[^\n]*",
    "NOTICE_MAX_TRIES = 8                  # 最多点几次 ✕（每次点完都重新截图确认；【r57.86】候选扩到右上/左上/底部确认，8 次全覆盖）",
    'R1 NOTICE_MAX_TRIES=8')

# R2: 安全设计文档串更新
rep(
    r'          2\. 只在"识别到的面板右上角"附近点，最多 NOTICE_MAX_TRIES 次\n\s+—— 那几个点即便没点中 ✕，落点也属于弹窗自己，不会点进大厅功能；',
    "          2. 只在\"识别到的面板自身\"（右上角/左上角/底部中央）附近点，最多\n             NOTICE_MAX_TRIES 次 —— 那些点即便没点中 ✕，落点也属于弹窗\n             自己，不会点进大厅功能；全失败再按 ESC 兜底（不点击坐标）；",
    'R2 docstring')

# R3: 候选点扩展
rep(
    r"        if self\._notice_close_point:\n            cands\.append\(tuple\(self\._notice_close_point\)\)\n        cands \+= \[\(x2 - 0\.022, y1 \+ 0\.022\),\s*#[^\n]*\n\s+\(x2 \+ 0\.006, y1 - 0\.006\),\s*#[^\n]*\n\s+\(x2 - 0\.045, y1 \+ 0\.050\)\]\n        cands\.append\(NOTICE_CLOSE_DEFAULT\)",
    "        if self._notice_close_point:\n            cands.append(tuple(self._notice_close_point))\n        cx = (x1 + x2) / 2.0\n        cands += [(x2 - 0.022, y1 + 0.022),        # 面板内右上角（常见 ✕ 位置）\n                  (x2 + 0.006, y1 - 0.006),        # 面板外右上角（✕ 常压边框）\n                  (cx, y2 - 0.060),                # 【r57.86】面板内底部中央（确认/关闭按钮常见位）\n                  (x1 + 0.022, y1 + 0.022),        # 【r57.86】面板内左上角（部分公告 ✕ 在左）\n                  (x2 - 0.045, y1 + 0.050)]\n        cands.append(NOTICE_CLOSE_DEFAULT)\n        cands += [(cx, y2 + 0.035),                # 【r57.86】面板外正下方（确认按钮压边框时）\n                  (x1 - 0.006, y1 - 0.006)]        # 【r57.86】面板外左上角",
    'R3 cands expand')

# R4: 全失败后 等待重检 + ESC 兜底
rep(
    r"        self\.notice_last_state = 'stuck'\n        self\._log\(f\"[^\"]*识别到公告但点了 \{clicked\} 次都没关掉 —— 仍然按流程走\"\n\s+f\"[^\"]*\", \"WARNING\"\)\n        return \{'state': 'stuck', 'clicks': clicked, 'ok': False, 'bbox': bbox\}",
    "        # 【r57.86】候选点全没关掉：先等 1.5s（弹窗动画/延迟加载可能没走完）\n        # 再补一次检测；仍关不掉就按 ESC 兜底（ESC 不点击任何坐标，不会\n        # 误触大厅功能），最后还不行才认输走流程。\n        time.sleep(1.5)\n        st3, _, mt3 = self._detect_notice()\n        self.notice_last_metrics = dict(mt3 or {})\n        if st3 != 'present':\n            self.notice_last_state = 'dismissed'\n            self._log(f\"✅ 公告延迟关闭（点击 {clicked} 次 + 等待后消失）\", \"INFO\")\n            return {'state': 'dismissed', 'clicks': clicked, 'ok': True,\n                    'bbox': bbox}\n        try:\n            self._page.keyboard.press(\"Escape\")\n            time.sleep(0.9)\n            st4, _, mt4 = self._detect_notice()\n            self.notice_last_metrics = dict(mt4 or {})\n            if st4 != 'present':\n                self.notice_last_state = 'dismissed'\n                self._log(\"✅ 公告已关闭（ESC 兜底）\", \"INFO\")\n                return {'state': 'dismissed', 'clicks': clicked, 'ok': True,\n                        'bbox': bbox}\n        except Exception as e:\n            self._log(f\"ESC 兜底失败：{e}\", \"WARNING\")\n        self.notice_last_state = 'stuck'\n        self._log(f\"⚠️ 识别到公告但点了 {clicked} 次都没关掉 —— 仍然按流程走\"\n                  f\"（若卡住请手动关一次再录一遍流程）\", \"WARNING\")\n        return {'state': 'stuck', 'clicks': clicked, 'ok': False, 'bbox': bbox}",
    'R4 wait+ESC fallback')

print('---')
print('ok=%d miss=%d' % (n_ok, len(miss)))
if miss:
    print('ABORT: not all patches matched, file NOT modified')
    sys.exit(2)

if crlf:
    src = src.replace('\n', '\r\n')
shutil.copy2(P, BAK)
with io.open(P, 'w', encoding='utf-8', newline='') as f:
    f.write(src)
print('WROTE:', P)
print('BACKUP:', BAK, os.path.getsize(BAK), 'bytes')
