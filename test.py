#!/usr/bin/env python3
"""Smoke test for wget.exe: build it, serve a file over HTTP, run it."""
import functools
import http.server
import pathlib
import subprocess
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parent

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

def serve(directory):
    handler = functools.partial(QuietHandler, directory=directory)
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd

def run(exe, *args):
    return subprocess.run([str(exe), *map(str, args)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        exe = tmp / 'wget.exe'
        subprocess.run([sys.executable, str(ROOT / 'build.py'), str(exe)], check=True)

        (tmp / 'payload.txt').write_text('hello from wget\n', encoding='utf-8')
        httpd = serve(tmp)
        base = f'http://127.0.0.1:{httpd.server_address[1]}'

        failures = 0
        def check(name, cond, detail=''):
            nonlocal failures
            print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else ': ' + detail))
            failures += 0 if cond else 1

        out = tmp / 'out.txt'
        r = run(exe, base + '/payload.txt', out)
        check('download', r.returncode == 0 and out.read_text() == 'hello from wget\n',
              f'exit={r.returncode} stderr={r.stderr!r}')

        r = run(exe)
        check('usage exit code', r.returncode == 1, f'exit={r.returncode}')

        r = run(exe, base + '/missing', tmp / 'missing.txt')
        check('download error', r.returncode == 2, f'exit={r.returncode}')

        spaced = tmp / 'out with space.txt'
        r = run(exe, base + '/payload.txt', str(spaced))
        check('quoted arguments', r.returncode == 0 and spaced.read_text() == 'hello from wget\n',
              f'exit={r.returncode}')

        httpd.shutdown()
        httpd.server_close()
        return 1 if failures else 0

if __name__ == '__main__':
    sys.exit(main())
