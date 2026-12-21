# -*- coding: utf-8 -*-
"""【r56.90 变异测试】验证 probe_r5690_wind_replay.py 的杀伤力

变异体（每个都必须让探针 FAIL——rc!=0 且 stdout 有 FAIL）：
 M1 风位对齐只写 var 不写 turn_manager（复刻实盘分裂）⇒ A1/A2 必 FAIL
 M2 风位对齐整段失效（return None）⇒ A1/A2/A4 必 FAIL
 M3 回放 epoch 初值退回 -1（冷启动失效）⇒ B1 必 FAIL
 M4 出牌链删 op_ts 陈旧判据 ⇒ B2/B5(play) 必 FAIL
 M5 副露链删 op_ts 陈旧判据 ⇒ B2/B5(meld) 必 FAIL
 M6 杠链删 op_ts 陈旧判据 ⇒ B2/B5(gang) 必 FAIL
"""
import io, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
PROBE = os.path.join(ROOT, '.workbuddy', 'tools', 'probe_r5690_wind_replay.py')
PY = 'C:/Users/YYMY/AppData/Local/Programs/Python/Python314/python.exe'
SRC_TXT = io.open(SRC, encoding='utf-8').read()

# ---- 变异体定义：(名字, old, new) 必须逐字存在于源码 ----
MUTANTS = [
    ('M1 风位对齐只写 var 不写 turn_manager',
     """            try:
                if self.turn_manager.player_wind != seat_wind:
                    self.turn_manager.set_player_wind(seat_wind)
                    changed = True
            except Exception:
                pass""",
     """            try:
                pass
            except Exception:
                pass"""),
    ('M2 风位对齐整段失效',
     """        try:
            ms, dl = my_seat, dealer""",
     """        try:
            return None
            ms, dl = my_seat, dealer"""),
    ('M3 回放 epoch 初值退回 -1',
     """        self._auto_replay_epoch = 0""",
     """        self._auto_replay_epoch = -1"""),
    ('M4 出牌链删 op_ts 陈旧判据',
     """        if (float(getattr(self, '_server_operations_ts', 0.0) or 0.0) <= 0
                and not (getattr(self, '_server_operations', None)
                         or {}).get('types')):
            self._auto_diag_throttle(
                'play_stale_op', '权限快照无时间戳且无权限内容(op_ts=0)'
                '=陈旧/回放数据 ⇒ 不排程（推荐=%s）' % best_tile,
                seconds=5.0, tag='PLAY')
            return""",
     """        if False:
            return"""),
    ('M5 副露链删 op_ts 陈旧判据',
     """        if (float(getattr(self, '_server_operations_ts', 0.0) or 0.0) <= 0
                and not (getattr(self, '_server_operations', None)
                         or {}).get('types')):
            self._auto_diag_throttle(
                'meld_stale_op', '副露不排程：权限快照无时间戳且无权限内容'
                '(op_ts=0) =陈旧/回放数据', seconds=5.0, tag='NOSCHED')
            return""",
     """        if False:
            return"""),
    ('M6 杠链删 op_ts 陈旧判据',
     """        if (float(getattr(self, '_server_operations_ts', 0.0) or 0.0) <= 0
                and not (getattr(self, '_server_operations', None)
                         or {}).get('types')):
            self._auto_diag_throttle(
                'gang_stale_op', '自动杠未排程：权限快照无时间戳且无权限内容'
                '(op_ts=0) =陈旧/回放数据', seconds=5.0, tag='AUTO')
            return""",
     """        if False:
            return"""),
]


def run_probe(main_py):
    """在变异体目录里跑探针（探针 argv[1] 可指定主模块路径）"""
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    p = subprocess.run([PY, PROBE, main_py], capture_output=True,
                       text=True, encoding='utf-8', errors='replace',
                       env=env, timeout=300)
    return p


def main():
    # 探针支持 argv[1] 指定主模块：先确认
    probe_txt = io.open(PROBE, encoding='utf-8').read()
    if 'sys.argv[1]' not in probe_txt:
        print('!! 探针不支持 argv[1]，先改探针')
        return 2
    killed = 0
    for name, old, new in MUTANTS:
        if SRC_TXT.count(old) != 1:
            print('!! [%s] 锚点匹配 %d 次（必须恰好 1 次）——跳过'
                  % (name, SRC_TXT.count(old)))
            continue
        tmp = tempfile.mkdtemp(prefix='mut_r5690_')
        dst = os.path.join(tmp, '日麻记牌器增强版.py')
        shutil.copy(SRC, dst)
        txt = io.open(dst, encoding='utf-8').read()
        txt = txt.replace(old, new, 1)
        io.open(dst, 'w', encoding='utf-8').write(txt)
        import ast
        try:
            ast.parse(txt)
        except SyntaxError as e:
            print('!! [%s] 变异体语法错误 %s —— 跳过' % (name, e))
            shutil.rmtree(tmp, ignore_errors=True)
            continue
        p = run_probe(dst)
        out = p.stdout or ''
        is_fail = ('FAIL' in out) and (p.returncode != 0)
        if is_fail:
            killed += 1
            fails = [l.strip() for l in out.splitlines() if 'FAIL' in l]
            print('  KILLED %-42s %s' % (name, '; '.join(fails[:3])))
        else:
            print('  SURVIVED %-42s rc=%d' % (name, p.returncode))
            print('    ' + (out[-300:].replace('\n', '\n    ')))
        shutil.rmtree(tmp, ignore_errors=True)
    print('\n===== 变异结果：%d/%d 被杀 =====' % (killed, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == '__main__':
    sys.exit(main())
