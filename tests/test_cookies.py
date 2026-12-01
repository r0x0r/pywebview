import pytest

import webview

from .util import run_test


@pytest.fixture
def window():
    return webview.create_window('Cookie test', 'assets/test.html')


def test_get_cookies(window):
    run_test(webview, window, get_cookies_test)


def test_clear_cookies(window):
    run_test(webview, window, clear_cookies_test)


def get_cookies_test(window):
    cookies = window.get_cookies()
    assert len(cookies) == 1
    assert cookies[0].output().startswith('Set-Cookie: pywebview=true; Domain=127.0.0.1;')


def clear_cookies_test(window):
    assert len(window.get_cookies()) == 1
    # GTK disables local storage in private mode. Older WebKitGTK versions set it to null.
    has_local_storage = window.evaluate_js('!!window.localStorage')
    if has_local_storage:
        window.evaluate_js("localStorage.setItem('pywebview', 'kept')")

    window.clear_cookies()

    assert len(window.get_cookies()) == 0
    assert window.evaluate_js('document.cookie') == ''
    if has_local_storage:
        # clear_cookies() removes only cookies
        assert window.evaluate_js("localStorage.getItem('pywebview')") == 'kept'
