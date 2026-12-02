import os

import pytest
from bottle import Bottle, response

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


def test_get_cookies_of_current_website(window):
    run_test(webview, window, get_cookies_of_current_website_test)


def get_cookies_of_current_website_test(window):
    # localhost and 127.0.0.1 are different cookie hosts, and windows can share cookies
    other_url = window.get_current_url().replace('127.0.0.1', 'localhost', 1)
    other_window = webview.create_window('Other website', other_url)
    other_window.events.loaded.wait(10)

    try:
        cookies = window.get_cookies()
        assert len(cookies) == 1
        assert 'Domain=127.0.0.1' in cookies[0].output()

        other_cookies = other_window.get_cookies()
        assert len(other_cookies) == 1
        assert 'Domain=localhost' in other_cookies[0].output()
    finally:
        other_window.destroy()


def test_clear_data(window):
    run_test(webview, window, clear_data_test)


def clear_data_test(window):
    WebsiteData = webview.WebsiteData
    assert len(window.get_cookies()) == 1
    # GTK disables local storage in private mode. Older WebKitGTK versions set it to null.
    has_local_storage = window.evaluate_js('!!window.localStorage')
    if has_local_storage:
        window.evaluate_js("localStorage.setItem('pywebview', 'kept')")

    webview.clear_data(WebsiteData.COOKIES)
    assert len(window.get_cookies()) == 0
    assert window.evaluate_js('document.cookie') == ''
    if has_local_storage:
        assert window.evaluate_js("localStorage.getItem('pywebview')") == 'kept'

    webview.clear_data(WebsiteData.CACHE)

    # Qt cannot remove web storage
    if has_local_storage and webview.renderer != 'qtwebengine':
        webview.clear_data(WebsiteData.STORAGE)
        # Reload, so that the page does not keep storage it had loaded before
        window.load_url(window.get_current_url())
        window.events.loaded.wait(10)
        assert window.evaluate_js("localStorage.getItem('pywebview')") is None


def test_clear_cookies_of_current_website(window):
    run_test(webview, window, clear_cookies_of_current_website_test)


def clear_cookies_of_current_website_test(window):
    url = window.get_current_url()
    # localhost and 127.0.0.1 are different cookie hosts
    other_url = url.replace('127.0.0.1', 'localhost', 1)
    assert other_url != url

    window.load_url(other_url)
    window.events.loaded.wait(10)
    window.evaluate_js("document.cookie = 'other=1; path=/'")
    window.load_url(url)
    window.events.loaded.wait(10)

    window.clear_cookies()
    assert len(window.get_cookies()) == 0
    assert window.evaluate_js('document.cookie') == ''

    window.load_url(other_url)
    window.events.loaded.wait(10)
    assert 'other=1' in window.evaluate_js('document.cookie')


@pytest.mark.skipif(
    os.environ.get('PYWEBVIEW_GUI') == 'gtk',
    reason='WebKitGTK does not cache in private mode, and a process that opened a private window '
    'does not cache in later windows either',
)
def test_clear_data_cache():
    app = Bottle()
    state = {'version': 1}

    @app.route('/')
    def index():
        return '<html><body>Cache test</body></html>'

    @app.route('/resource')
    def resource():
        response.set_header('Cache-Control', 'max-age=3600')
        return str(state['version'])

    window = webview.create_window('Cache test', app)
    run_test(webview, window, clear_data_cache_test, (state,))


def clear_data_cache_test(window, state):
    read_resource = """
        (function() {
            var request = new XMLHttpRequest()
            request.open('GET', '/resource', false)
            request.send()
            return request.responseText
        })()
    """
    assert window.evaluate_js(read_resource) == '1'

    # The resource is cached, so a change on the server is not seen
    state['version'] = 2
    assert window.evaluate_js(read_resource) == '1'

    webview.clear_data(webview.WebsiteData.CACHE)

    # Qt interrupts the network requests of open pages when it clears the cache
    window.load_url(window.get_current_url())
    window.events.loaded.wait(10)
    assert window.evaluate_js(read_resource) == '2'
