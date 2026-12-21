import os
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'releases')
VERSION = 'v3.10.0'
STAMP = '20261221'
ROOT_FILES = [
    '日麻记牌器增强版.py', '启动器.bat', 'majsoul_interceptor.py',
    'majsoul_local_unlock.js', 'majsoul_overlay.py', 'majsoul_replay_logger.py',
    'mahjong_analyzer_complete.py', 'wind_analyzer.py', 'liqi.proto', 'liqi_pb2.py',
    'match_flow.json', 'match_flow_bronze.json', 'match_flow_gold.json',
    'match_flow_silver.json', 'match_frames.json', 'auto_config.json',
    'README.md', 'CREDITS.md', 'LICENSE', 'requirements.txt',
]
SKIP_DIRS = {'.git', 'legacy', 'tests', 'scripts', 'releases', '__pycache__'}
BIN_EXT = ('.exe', '.dll', '.pyd')


def collect(full):
    out = []
    for n in ROOT_FILES:
        p = os.path.join(ROOT, n)
        if os.path.isfile(p):
            out.append(n)
    for base in ('docs',):
        for r, ds, fs in os.walk(os.path.join(ROOT, base)):
            ds[:] = [d for d in ds if d not in SKIP_DIRS]
            for f in fs:
                out.append(os.path.relpath(os.path.join(r, f), ROOT))
    for r, ds, fs in os.walk(os.path.join(ROOT, '.workbuddy')):
        ds[:] = [d for d in ds if d not in ('__pycache__', 'tmp')]
        for f in fs:
            if not f.endswith(('.py', '.md', '.json')):
                continue
            if full is False and f.endswith(BIN_EXT):
                continue
            p = os.path.join(r, f)
            out.append(os.path.relpath(p, ROOT))
    if full:
        for r, ds, fs in os.walk(os.path.join(ROOT, '.workbuddy')):
            ds[:] = [d for d in ds if d not in ('__pycache__', 'tmp')]
            for f in fs:
                if f.endswith(BIN_EXT) or os.sep + 'params' + os.sep in r:
                    p = os.path.join(r, f)
                    out.append(os.path.relpath(p, ROOT))
    return sorted(set(out))


def write_zip(name, files):
    os.makedirs(OUT, exist_ok=True)
    dst = os.path.join(OUT, name)
    with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel in files:
            z.write(os.path.join(ROOT, rel), rel)
    mb = os.path.getsize(dst) / 1e6
    print('%s  files=%d  %.1f MB' % (name, len(files), mb))
    return dst


def main():
    lite_name = '日麻记牌器增强版_%s_轻量源码包_%s.zip' % (VERSION, STAMP)
    full_name = '日麻记牌器增强版_%s_完整包_%s.zip' % (VERSION, STAMP)
    write_zip(lite_name, collect(False))
    write_zip(full_name, collect(True))


if __name__ == '__main__':
    main()
