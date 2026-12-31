"""相談スクリプト3本の共通部品。単体では実行しない。標準ライブラリのみ。"""
import contextlib
import os
import signal
import subprocess
import sys


def run_cli(command, timeout, cwd, prompt=None):
    """CLI を1回動かし、出力を UTF-8 として読む。時間切れなら子孫ごと止めて TimeoutExpired を投げる。

    npm で入れた CLI は cmd → node → 本体の3段で動く。subprocess.run の timeout は先頭しか止めず、
    残りが標準出力を握ったままなので、指定した秒数を過ぎても戻らない。
    """
    session = {} if sys.platform == 'win32' else {'start_new_session': True}
    process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL if prompt is None else subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, **session)
    try:
        out, err = process.communicate(None if prompt is None else prompt.encode('utf-8'), timeout=timeout)
    except BaseException:  # 時間切れのほか、Ctrl+C でも残さない
        if sys.platform == 'win32':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)], capture_output=True)
        else:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise
    return subprocess.CompletedProcess(command, process.returncode,
                                       out.decode('utf-8', 'replace'), err.decode('utf-8', 'replace'))


def match_console_encoding():
    """標準出力・標準エラーの符号化を、受け取る側のコンソール出力コードページに合わせる。

    PowerShell は外部コマンドの出力をパイプで受け、[Console]::OutputEncoding（コンソール出力
    コードページ）で読む。Python は既定でロケール（日本語環境は cp932）で書くので、UTF-8 に固定すると
    cp932 のコンソールで化け、既定のままだと chcp 65001 のコンソールで化ける。
    PYTHONIOENCODING が指定されていれば呼び出し側の意図とみなして触らない。
    """
    if sys.platform != 'win32' or os.environ.get('PYTHONIOENCODING'):
        return
    import codecs
    import ctypes
    cp = ctypes.windll.kernel32.GetConsoleOutputCP()  # コンソールが無ければ 0
    try:
        encoding = codecs.lookup(f'cp{cp}').name if cp else None
    except LookupError:
        encoding = None
    for stream in (sys.stdout, sys.stderr):
        # コンソール直結は Python が UTF-16 で書くので化けない
        if hasattr(stream, 'reconfigure') and not stream.isatty():
            stream.reconfigure(encoding=encoding or stream.encoding, errors='backslashreplace')
