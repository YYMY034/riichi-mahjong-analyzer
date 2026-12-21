import os
import subprocess
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MORTAL = os.path.abspath(os.path.join(HERE, '..'))
LOG = os.path.join(MORTAL, 'checkpoints', 'auto_pause.log')
TRAINER_PID = 14488
PS_UTF8 = '$OutputEncoding=[Console]::OutputEncoding=[Text.Encoding]::UTF8; '


def log(msg):
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(time.strftime('%H:%M:%S ') + msg + '\n')


def ps(cmd):
    r = subprocess.run(['powershell', '-NoProfile', '-Command', PS_UTF8 + cmd],
                       capture_output=True)
    return r.stdout.decode('utf-8', 'replace')


def main_proc_running():
    out = ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -or $_.Name -eq 'pythonw.exe' } | ForEach-Object { $_.CommandLine }")
    return '日麻记牌器增强版' in out


def kill_chain():
    ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'bash.exe' -and $_.CommandLine -match 'chain_next\\.sh' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")


def kill_trainer():
    subprocess.run(['taskkill', '/PID', str(TRAINER_PID), '/T', '/F'], capture_output=True)
    ps("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -match 'gen_worker' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")


def main():
    log('watcher armed (trainer pid %d)' % TRAINER_PID)
    while True:
        try:
            if main_proc_running():
                log('main program detected -> pause training')
                kill_chain()
                log('chain watcher stopped')
                kill_trainer()
                log('trainer %d tree killed' % TRAINER_PID)
                return
        except Exception as e:
            log('watch err %s' % e)
        time.sleep(15)


if __name__ == '__main__':
    main()
