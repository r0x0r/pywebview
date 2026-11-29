import os
import socket
import subprocess
import sys
import time

import pytest

import webview
from webview import instance

from .util import run_test

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The application is identified by its path. Each test uses its own path, which the scripts run
# with python -c take over as the path of the application.
APP = """
import os
import sys

sys.argv[0] = os.environ['PYWEBVIEW_APP']
"""

LAUNCH = (
    APP
    + """
import webview

webview.create_window('Second instance', html='<html><body>Second</body></html>')
webview.start(single_instance=True)
"""
)

CHECK = (
    APP
    + """
import webview

print(webview.has_running_instance())
"""
)

CLAIM = (
    APP
    + """
from webview import instance

assert instance.claim()
assert instance._listener is not None
"""
)


@pytest.mark.skipif(sys.platform == 'win32', reason='Named pipes leave no files behind')
def test_stale_socket(monkeypatch, tmp_path):
    app = str(tmp_path / 'stale.py')
    monkeypatch.setattr('sys.argv', [app])
    address = os.path.join(instance._socket_dir(), f'{instance._key()}.sock')

    # A socket left behind by an instance that crashed
    stale = socket.socket(socket.AF_UNIX)
    stale.bind(address)
    stale.close()

    run(app, tmp_path, CLAIM)

    # The instance removes its socket and lock file when it quits
    assert not os.path.exists(address)
    assert not os.path.exists(instance._lock_path(instance._key()))


def test_second_launch(monkeypatch, tmp_path):
    # The running instance's own command line opens nothing
    app = str(tmp_path / 'app.py')
    monkeypatch.setattr('sys.argv', [app])

    assert not webview.has_running_instance()

    window = webview.create_window('Single instance test', html='<html><body>TEST</body></html>')
    received = []
    webview.events.started += lambda launch: received.append((launch['argv'], launch['cwd']))

    run_test(
        webview,
        window,
        second_launch,
        (app, tmp_path, received),
        start_args={'single_instance': True},
    )


def second_launch(window, app, cwd, received):
    # Another process sees the running instance, the running instance does not see itself
    assert not webview.has_running_instance()
    assert run(app, cwd, CHECK).stdout.strip() == 'True'

    # Every later launch fires started with its command line, after the start of this instance
    launch(app, cwd)
    launch(app, cwd, 'document.txt', '--option')

    for _ in range(50):
        if len(received) == 3:
            break
        time.sleep(0.1)

    # Launches are handled in the order they arrive
    cwd = os.path.realpath(cwd)
    expected = [([], os.getcwd()), ([], cwd), (['document.txt', '--option'], cwd)]
    assert received == expected, received


def launch(app, cwd, *args):
    # A launch that fails to hand over opens a window of its own and runs into the timeout
    run(app, cwd, LAUNCH, *args)


def run(app, cwd, script, *args):
    env = {**os.environ, 'PYTHONPATH': ROOT, 'PYWEBVIEW_APP': app}
    result = subprocess.run(
        [sys.executable, '-c', script, *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return result
