"""Restart only this checkout's Linux Uvicorn process, including Hermes launches."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def find_process(project_dir):
    matches = []
    for entry in Path('/proc').iterdir():
        try:
            if not entry.name.isdigit() or entry.stat().st_uid != os.getuid():
                continue
            if (entry / 'cwd').resolve(strict=True) != project_dir:
                continue
            argv = (entry / 'cmdline').read_bytes().decode().strip('\0').split('\0')
            if 'app.main:app' not in argv:
                continue
            if not any(Path(arg).name == 'uvicorn' for arg in argv[:3]):
                continue
            if '--reload' in argv:
                raise RuntimeError('检测到热重载开发进程，请先停止 start.sh 后按 README 部署单进程服务')
            if '--workers' in argv and argv[argv.index('--workers') + 1] != '1':
                raise RuntimeError('检测到多 worker 配置，请先调整为单 worker')
            # Linux starttime prevents an exited PID being confused with a reused PID.
            starttime = (entry / 'stat').read_text().rsplit(')', 1)[1].split()[19]
            matches.append((int(entry.name), argv, starttime))
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    if len(matches) != 1:
        raise RuntimeError(f'当前项目目录匹配到 {len(matches)} 个 Uvicorn 进程，无法安全确定重启目标')
    return matches[0]


def alive(pid, starttime):
    try:
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        return fields[0] != 'Z' and fields[19] == starttime
    except FileNotFoundError:
        return False


def restart(project_dir, process):
    pid, argv, starttime = process
    executable = Path(argv[0])
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise RuntimeError('原进程 Python 路径不可执行，已保留现有服务')
    # Preserve runtime environment in memory only; never persist or print credentials.
    env = {}
    for item in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0'):
        if b'=' in item:
            key, value = item.split(b'=', 1)
            env[os.fsdecode(key)] = os.fsdecode(value)
    if not alive(pid, starttime):
        raise RuntimeError('目标进程已变化，请重新检查')
    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 40
    while alive(pid, starttime) and time.monotonic() < deadline:
        time.sleep(0.2)
    if alive(pid, starttime):
        raise RuntimeError('原进程未能在 40 秒内优雅停止，请检查后重试；未强制杀进程')
    child = subprocess.Popen(
        argv, cwd=project_dir, env=env, start_new_session=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    print(f'[INFO] 股票服务已启动，PID={child.pid}，应用日志位于 logs/ai-stock.log', flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--project-dir', required=True)
    parser.add_argument('--inspect', action='store_true')
    parser.add_argument('--port', action='store_true')
    args = parser.parse_args()
    if not Path('/proc/self').exists():
        raise RuntimeError('普通进程重启模式仅支持 Linux 服务器')
    project_dir = Path(args.project_dir).resolve(strict=True)
    process = find_process(project_dir)
    pid, argv, _ = process
    port = argv[argv.index('--port') + 1] if '--port' in argv else '8000'
    if not port.isdigit() or not 0 < int(port) < 65536:
        raise RuntimeError('原进程端口配置无效')
    if args.port:
        print(port)
    elif args.inspect:
        print(json.dumps({'pid': pid, 'project_dir': str(project_dir), 'port': int(port),
                          'python': argv[0], 'mode': 'process'}, ensure_ascii=False))
    else:
        restart(project_dir, process)


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        print(f'[ERROR] {exc}', file=sys.stderr)
        sys.exit(1)
