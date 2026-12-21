# -*- coding: utf-8 -*-
"""一轮完整的 NN 流水线：训练(Q值监督) → 评估 → 记录。带锁、带断链保护。

★★ v2 重写（2026-10-28）★★
原来的流程是「自博弈采样 → REINFORCE 训练 → 对局评估」，已被证伪：
  · 自博弈没有外部判据：奖励 std 4293、R=0 占 25.7%、单局 60 决策共享信号
  · 模仿自身算法：按局分组 CV 只有 60.0%，与手写 Σφ 持平
新流程改为「Mortal Q 值训练 → 离线 Q 损失评估 → 可选对局验证」：
  · 训练数据来自 buffer/real_v1.npz（真实牌谱 + Mortal Q，由 replay_export.py 生成）
  · 判据是 Q 损失，不是 EV（EV 的噪声水位 4482/局，要 3000 局才有意义）

为什么需要这个脚本（而不是一串 &&）：
原来每轮 5 个步骤靠自动化 agent 手工串 `&&`，踩过两次坑：
  · r4：自测失败截断 `&&` 链，记录写进了 nn/logs/ 而不是 logs/
  · r5：采样 09:03 收尾后训练根本没启动，ckpt 停在 03:27；同时
        logs/nn_train.lock 留在 08:36 没释放，把 05:00~08:00 的调度全挡住了
把流程固化成一个脚本，每个阶段单独 try，任何一步失败都写清原因，
锁在 finally 里释放。

锁语义：
  · 锁文件内容是 ISO 时间戳
  · 超过 --lock-minutes 分钟视为陈旧 ⇒ 自动接管并记一条
  · 正常结束/异常退出都在 finally 里删锁

用法：
  python run_round.py                    # 训练 + 离线评估
  python run_round.py --export           # 先重导牌谱再训练
  python run_round.py --pair-games 60    # 额外跑对局验证
  python run_round.py --check-lock       # 只看锁状态
  python run_round.py --force            # 无视锁强行开跑
"""
import argparse
import json
import os
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))       # 项目根
LOGS = os.path.join(ROOT, 'logs')
LOCK = os.path.join(LOGS, 'nn_train.lock')
STATE = os.path.join(LOGS, 'nn_train_state.json')
PROGRESS = os.path.join(LOGS, 'nn_train_progress.md')
PY = sys.executable


def log(msg):
    print(msg, flush=True)


def lock_age_minutes():
    """锁的年龄（分钟）。锁不存在 ⇒ None。"""
    if not os.path.exists(LOCK):
        return None
    try:
        with open(LOCK, encoding='utf-8') as f:
            txt = f.read().strip()
        # 兼容两种写法：ISO 时间戳 或 老的 ctime 风格 "Wed Oct 28 08:36:49 2026"
        for fmt in ('%Y-%m-%d %H:%M:%S', '%a %b %d %H:%M:%S %Y'):
            try:
                t = time.mktime(time.strptime(txt, fmt))
                return (time.time() - t) / 60.0
            except ValueError:
                continue
        # 解析不了就用文件 mtime 兜底
        return (time.time() - os.path.getmtime(LOCK)) / 60.0
    except Exception:
        return (time.time() - os.path.getmtime(LOCK)) / 60.0


def acquire(lock_minutes, force=False):
    """返回 (ok, note)。"""
    age = lock_age_minutes()
    if age is None:
        return True, 'no-lock'
    if force:
        return True, 'forced (锁已存在 %.1f 分钟)' % age
    if age > lock_minutes:
        return True, 'stale-takeover (锁已 %.1f 分钟 > %d，自动接管)' % (age, lock_minutes)
    return False, 'busy (锁仅 %.1f 分钟，未超 %d)' % (age, lock_minutes)


def release():
    try:
        if os.path.exists(LOCK):
            os.remove(LOCK)
            return True
    except Exception as e:
        log('!! 释放锁失败：%r' % (e,))
    return False


def read_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {'round': 0, 'total_games': 0, 'no_improve': 0,
                'best_policy_id': 0, 'notes': ''}


def write_state(st):
    st['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
    os.makedirs(LOGS, exist_ok=True)
    with open(STATE, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def append_progress(line):
    os.makedirs(LOGS, exist_ok=True)
    if not os.path.exists(PROGRESS):
        with open(PROGRESS, 'w', encoding='utf-8') as f:
            f.write('# NN 策略训练进度\n\n')
    with open(PROGRESS, 'a', encoding='utf-8') as f:
        f.write(line.rstrip() + '\n')


def run(cmd, timeout=3600):
    """跑子进程，返回 (rc, out)。不抛异常，把错误留在 out 里。"""
    log('  $ ' + ' '.join(cmd[-6:]))
    try:
        p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True,
                           timeout=timeout, encoding='utf-8', errors='replace')
        out = (p.stdout or '') + (p.stderr or '')
        return p.returncode, out
    except subprocess.TimeoutExpired:
        return 124, '超时 %ds' % timeout
    except Exception as e:
        return 1, '启动失败 %r' % (e,)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--export', action='store_true',
                    help='先重导牌谱（replay_export.py）再训练')
    ap.add_argument('--thresh', type=float, default=0.75)
    ap.add_argument('--val-guard', type=float, default=5.0)
    ap.add_argument('--pair-games', type=int, default=0,
                    help='>0 时额外跑对局配对验证（每局约 25 秒）')
    ap.add_argument('--pair-seed0', type=int, default=7000)
    ap.add_argument('--lock-minutes', type=int, default=60)
    ap.add_argument('--check-lock', action='store_true')
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()

    if args.check_lock:
        age = lock_age_minutes()
        if age is None:
            log('锁不存在 ⇒ 空闲')
        else:
            log('锁存在 %.1f 分钟（阈值 %d）⇒ %s'
                % (age, args.lock_minutes,
                   '陈旧，可接管' if age > args.lock_minutes else '有效，应跳过'))
        return 0

    ok, note = acquire(args.lock_minutes, args.force)
    if not ok:
        log('本轮跳过：%s' % note)
        append_progress('第?轮｜跳过｜%s｜状态=skip' % note)
        return 0
    log('拿锁：%s' % note)

    st = read_state()
    rnd = int(st.get('round', 0)) + 1
    tag = 'r%d' % rnd
    result = {'round': rnd, 'status': 'unknown'}
    t_all = time.time()
    try:
        os.makedirs(LOGS, exist_ok=True)
        with open(LOCK, 'w', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S'))

        # ── 0. 可选：重导牌谱 ────────────────────────────────────
        if args.export:
            log('[0/3] 重导牌谱 → buffer/real_v1.npz')
            rc, out = run([PY, 'replay_export.py', '--out', 'buffer/real_v1.npz'],
                          timeout=3600)
            for line in out.splitlines():
                if '导出完成' in line or '跳过' in line:
                    log('  ' + line.strip())
            if rc != 0:
                log('!! 牌谱导出失败 rc=%d' % rc)
                result.update(status='export-failed', reason='rc=%d' % rc)
                append_progress('%s｜牌谱导出失败｜状态=失败' % tag)
                return 0

        # ── 1. 训练（Mortal Q 值监督）────────────────────────────
        log('[1/3] 训练：86维差分线性判别，thresh=%.2f' % args.thresh)
        rc2, out2 = run([PY, 'train_q.py', '--thresh', str(args.thresh),
                         '--save'], timeout=1800)
        for line in out2.splitlines():
            if any(k in line for k in ('真实牌谱', 'Σφ 手写权重', '真实玩家',
                                       '前两名对', 'OOF', 'th=', '最佳阈值',
                                       '显著改善', '没有显著改善', '→')):
                log('  ' + line.strip())
        result['trainer_rc'] = rc2

        # 关键数字：从 stdout 里抓 OOF 的改善与 t
        oof_imp = None
        oof_t = None
        oof_auc = None
        for line in out2.splitlines():
            s = line.strip()
            if s.startswith('OOF：AUC') and oof_auc is None:
                try:
                    oof_auc = float(s.split('AUC ')[1].split()[0])
                except Exception:
                    pass
            if '改善' in s and 't=' in s and 'th=' not in s:
                try:
                    oof_imp = float(s.split('改善 ')[1].split()[0])
                    oof_t = float(s.split('t=')[1].split()[0])
                except Exception:
                    pass
        result.update(oof_auc=oof_auc, oof_improve=oof_imp, oof_t=oof_t)

        if rc2 != 0:
            why = '训练不显著（%s）' % (
                'rc=%d' % rc2 if not oof_imp else '改善 %s t=%s' % (oof_imp, oof_t))
            log('!! %s' % why)
            result.update(status='trainer-not-significant', reason=why)
            append_progress('%s｜训练不显著 %s｜状态=不收'
                            % (tag, '' if oof_imp is None
                               else '改善%+.4f t=%+.2f' % (oof_imp, oof_t)))
            return 0

        # ── 2. 离线复验（运行时 rescore 逐决策跑一遍）─────────────
        log('[2/3] 离线复验：运行时 rescore 逐决策')
        rc_chk, out_chk = run([PY, '_verify_runtime.py', '--val-guard',
                               str(args.val_guard)], timeout=600)
        for line in out_chk.splitlines():
            if any(k in line for k in ('翻转', 'Q损失', '一致', '异常')):
                log('  ' + line.strip())
        result['verify_rc'] = rc_chk
        if rc_chk != 0:
            result.update(status='verify-failed', reason='rc=%d' % rc_chk)
            append_progress('%s｜运行时复验失败 rc=%d｜状态=不收' % (tag, rc_chk))
            return 0

        # ── 3. 可选：真实对局配对验证 ────────────────────────────
        if args.pair_games > 0:
            log('[3/3] 对局配对验证 %d 局（每局约 25s，约 %.0f 分钟）'
                % (args.pair_games, args.pair_games * 25 * 2 / 60))
            rc3, out3 = run([PY, 'eval_pair.py', '--games', str(args.pair_games),
                             '--seed0', str(args.pair_seed0), '--procs', '3'],
                            timeout=args.pair_games * 25 * 2 * 2)
            for line in out3.splitlines():
                if any(k in line for k in ('[base]', '[cand]', '配对检验',
                                           '结果不同', '和了率', '判据')):
                    log('  ' + line.strip())
            result['pair_rc'] = rc3
            try:
                with open(os.path.join(LOGS, 'nn_eval_pair.json'),
                          encoding='utf-8') as f:
                    ev = json.load(f)
                result.update(pair_ev=ev.get('ev_diff'), pair_t=ev.get('t'),
                              pair_diff_games=ev.get('diff_games'))
            except Exception:
                pass
        else:
            log('[3/3] 跳过对局验证（--pair-games 0）')

        st['round'] = rnd
        st['status'] = 'READY'
        result['status'] = 'trained'
        append_progress('%s｜Q损失改善 %+.4f (t=%+.2f) AUC %.3f｜翻转%s｜状态=收'
                        % (tag, oof_imp, oof_t, oof_auc,
                           '' if 'pair_ev' not in result
                           else '｜对局EV %+.0f t=%+.2f'
                           % (result['pair_ev'], result['pair_t'])))
        st['notes'] = '%s Q改善%+.4f t=%+.2f' % (tag, oof_imp, oof_t)
        return 0
    except Exception:
        tb = traceback.format_exc()
        log('!! 异常：\n' + tb)
        result['status'] = 'exception'
        result['reason'] = tb.strip().splitlines()[-1] if tb else ''
        append_progress('%s｜异常：%s｜状态=失败' % (tag, result.get('reason', '')))
        return 1
    finally:
        write_state(st)
        released = release()
        log('释放锁：%s' % ('ok' if released else '无锁可放'))
        result['elapsed_min'] = round((time.time() - t_all) / 60, 1)
        log('本轮小结：%s' % json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    sys.exit(main())
