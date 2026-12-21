# -*- coding: utf-8 -*-
"""【r56.92 变异测试】验证 probe_r5692_wait_same_source.py 的杀伤力

变异体（每个都必须让探针 FAIL —— rc!=0 且 stdout 有 FAIL）：
 M1  top_hits 退回自己算（回到分裂根因）⇒ A1/A2/B1/B2/D3/D4 必 FAIL
 M2  ranking_text 退回自己算（另一半分裂）⇒ A1/D2 必 FAIL
 M3  保位重排从共享核心删掉 ⇒ B2/B3 必 FAIL
 M4  危险度保底删掉 ⇒ C1/C3 必 FAIL
 M5  危险度保底改成"对所有牌抬 7"（无差别 = 死守门）⇒ C4 必 FAIL
 M6  保底只抬 danger 不认 wait_hit（两条通道又分裂）⇒ C2 必 FAIL
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools',
                     'probe_r5692_wait_same_source.py')
PY = 'C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe'
SRC_TXT = io.open(SRC, encoding='utf-8').read()

MUTANTS = [
    ('M1 top_hits 退回自己算',
     """            out = {}
            top_map = self._opponent_wait_top_list(max_tile=3)
            for pos, rows in (top_map or {}).items():
                for _rank, (_t, _d, _p) in enumerate(rows):
                    _prev = out.get(_t)
                    if _prev is None or _rank < _prev[0]:
                        out[_t] = (_rank, pos, _d, _p)
            return out""",
     """            out = {}
            my_pos = self.turn_manager.get_my_position()
            known_ct = self._get_known_used_counter(my_pos)
            for pos in self.public_discards:
                if pos == my_pos:
                    continue
                prof = self._read_opponent_profile(pos)
                if (not prof.get('is_riichi')
                        and prof.get('n_discard', 0) < 4
                        and prof.get('meld_count', 0) == 0):
                    continue
                _thr = self._mc_wait_show_threshold(pos)
                ranked = []
                for t in self._all_tile_kinds():
                    try:
                        d = self._danger_against(t, prof, known_ct)
                    except Exception:
                        continue
                    if d >= _thr:
                        ranked.append((d, t))
                ranked.sort(key=lambda x: -x[0])
                for _rank, (_d, t) in enumerate(ranked[:3]):
                    _prev = out.get(t)
                    if _prev is None or _rank < _prev[0]:
                        out[t] = (_rank, pos, _d)
            return out"""),
    ('M2 ranking_text 退回自己算',
     """        top_map = self._opponent_wait_top_list(max_tile=max_tile)""",
     """        top_map = {}"""),
    ('M3 共享核心删保位重排',
     """                try:
                    _hk = set((self._mc_hold.get(pos) or {}))
                    _pk = set((self._mc_promoted.get(pos) or {}))
                    if _hk or _pk:
                        ranked = sorted(
                            ranked,
                            key=lambda dt: (
                                0 if (dt[1].suit, dt[1].value) in _pk else
                                (1 if (dt[1].suit, dt[1].value) in _hk else 2),
                                -dt[0]))
                except Exception:
                    pass""",
     """                try:
                    pass
                except Exception:
                    pass"""),
    ('M4 危险度保底删掉',
     """                _wl = _wait_hits.get(tile) if _wait_hits else None
                if _wl:
                    _wl_d = 7
                    try:
                        _wl_p = _wl[3] if len(_wl) > 3 else None
                        if _wl_p is not None and float(_wl_p) * 100.0 >= 12.0:
                            _wl_d = 8
                    except Exception:
                        _wl_d = 7
                    if danger_score < _wl_d:
                        danger_score = _wl_d
                        if danger_by is None:
                            danger_by = _wl[1]""",
     """                pass"""),
    ('M5 保底无差别抬档（死守门）',
     """                _wl = _wait_hits.get(tile) if _wait_hits else None
                if _wl:
                    _wl_d = 7
                    try:
                        _wl_p = _wl[3] if len(_wl) > 3 else None
                        if _wl_p is not None and float(_wl_p) * 100.0 >= 12.0:
                            _wl_d = 8
                    except Exception:
                        _wl_d = 7
                    if danger_score < _wl_d:
                        danger_score = _wl_d
                        if danger_by is None:
                            danger_by = _wl[1]""",
     """                _wl = _wait_hits.get(tile) if _wait_hits else None
                if _wl:
                    if danger_score < 7:
                        danger_score = 7
                        if danger_by is None:
                            danger_by = _wl[1]"""),
    ('M6 保底只抬 danger 不认 wait_hit',
     """            _wh = _wait_hits.get(tile)
            if _wh:
                wait_hit = 8.0 if _wh[0] == 0 else 5.0""",
     """            _wh = None
            if _wh:
                wait_hit = 8.0 if _wh[0] == 0 else 5.0"""),
]


def run_probe(main_py):
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    return subprocess.run([PY, PROBE, main_py], capture_output=True,
                          text=True, encoding='utf-8', errors='replace',
                          env=env, timeout=480)


def main():
    probe_txt = io.open(PROBE, encoding='utf-8').read()
    if 'sys.argv[1]' not in probe_txt:
        print('!! 探针不支持 argv[1]，先改探针')
        return 2
    killed = 0
    for name, old, new in MUTANTS:
        cnt = SRC_TXT.count(old)
        if cnt != 1:
            print('!! [%s] 锚点匹配 %d 次（必须恰好 1 次）' % (name, cnt))
            continue
        tmp = tempfile.mkdtemp(prefix='mut_r5692_')
        dst = os.path.join(tmp, '日麻记牌器增强版.py')
        shutil.copy(SRC, dst)
        txt = io.open(dst, encoding='utf-8').read().replace(old, new, 1)
        io.open(dst, 'w', encoding='utf-8').write(txt)
        import ast
        try:
            ast.parse(txt)
        except SyntaxError as e:
            print('!! [%s] 变异体语法错误 %s' % (name, e))
            shutil.rmtree(tmp, ignore_errors=True)
            continue
        p = run_probe(dst)
        out = p.stdout or ''
        if ('FAIL' in out) and (p.returncode != 0):
            killed += 1
            fails = [l.strip() for l in out.splitlines() if 'FAIL' in l]
            print('  KILLED %-30s %s' % (name, '; '.join(fails[:2])))
        else:
            print('  SURVIVED %-30s rc=%d' % (name, p.returncode))
            print('    stdout尾: ' + (out[-200:].replace('\n', '\n    ')))
            print('    stderr尾: ' + ((p.stderr or '')[-500:].replace(
                '\n', '\n    ')))
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n===== 变异结果：%d/%d 被杀 =====' % (killed, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == '__main__':
    sys.exit(main())
