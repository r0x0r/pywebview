import time
from unittest.mock import Mock, call

import pytest
from bottle import Bottle

import webview

from .util import run_test

HTML = '<html><body>window test</body></html>'

app = Bottle()


@app.route('/')
def index():
    return HTML


def test_window_size():
    window = webview.create_window('Window test', html=HTML)
    run_test(webview, window, size_test)


# Unlike tests/test_get_current_url.py, no network and no URL-less window: on
# Android a window is always loaded with either a URL or html=.
def test_current_url():
    window = webview.create_window('Window test', app)
    run_test(webview, window, current_url_test)


def test_element_fullscreen():
    html = """<button style="position:fixed;inset:0;width:100%;height:100%"
                      onclick="this.requestFullscreen()">Fullscreen</button>"""
    window = webview.create_window('Element fullscreen', html=html)
    run_test(webview, window, element_fullscreen_test)


@pytest.mark.parametrize('chrome_client', ['missing', 'ready', 'raises'])
def test_dismiss_webview(monkeypatch, chrome_client):
    from webview.platforms import android

    monkeypatch.setattr(android, 'run_on_ui_thread', lambda func: func)
    monkeypatch.setitem(android._state, 'private_mode', False)
    monkeypatch.setattr(android, '_retained_proxies', [])
    monkeypatch.setattr(android, 'app', Mock())
    monkeypatch.setattr(android.BrowserView, 'create_webview', lambda self: None)

    view = android.BrowserView(webview.create_window('Dismiss', html=HTML))
    native = Mock()
    view.webview = native.webview
    expected = []
    if chrome_client != 'missing':
        view._chrome_client = native.chrome
        expected.append(call.chrome.onHideCustomView())
        if chrome_client == 'raises':
            native.chrome.onHideCustomView.side_effect = RuntimeError('Cannot hide custom view')

    view.dismiss()
    view.dismiss()

    assert native.mock_calls == [*expected, call.webview.destroy()]
    assert view.webview is None
    android.app.stop.assert_called_once_with()


def element_fullscreen_test(window):
    from jnius import autoclass

    from webview.platforms.android.base import run_on_ui_thread

    motion = autoclass('android.view.MotionEvent')
    clock = autoclass('android.os.SystemClock')

    # WebView requires a user gesture. A JavaScript click does not qualify.
    @run_on_ui_thread
    def tap():
        now = clock.uptimeMillis()
        for action in (motion.ACTION_DOWN, motion.ACTION_UP):
            event = motion.obtain(now, now, action, 50.0, 50.0, 0)
            event.setSource(autoclass('android.view.InputDevice').SOURCE_TOUCHSCREEN)
            window.native.webview.onTouchEvent(event)
            event.recycle()

    def wait_for_fullscreen(expected):
        for _ in range(50):
            if window.evaluate_js('!!document.fullscreenElement') == expected:
                return
            time.sleep(0.1)
        raise AssertionError(f'Expected element fullscreen to be {expected}')

    assert window.evaluate_js('document.fullscreenEnabled')
    tap()
    wait_for_fullscreen(True)
    window.run_js('document.exitFullscreen()')
    wait_for_fullscreen(False)
    tap()
    wait_for_fullscreen(True)
    autoclass('android.app.Instrumentation')().sendKeyDownUpSync(
        autoclass('android.view.KeyEvent').KEYCODE_BACK
    )
    wait_for_fullscreen(False)


def size_test(window):
    # Android windows are whatever size the activity is, so only that the
    # WebView has been laid out can be asserted.
    assert window.width > 0, f'width was {window.width}'
    assert window.height > 0, f'height was {window.height}'


def current_url_test(window):
    # Served over HTTP rather than html=: loadDataWithBaseURL with a null base
    # URL leaves the WebView reporting about:blank.
    url = window.get_current_url()
    assert url is not None and '127.0.0.1' in url, url
