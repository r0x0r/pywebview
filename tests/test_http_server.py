import http.client
import os
import subprocess
import sys

import pytest
from bottle import Bottle

import webview
from webview.http import BottleServer

from .util import assert_js, run_test


class Api:
    def test(self):
        return 'JS Api is working too'


def test_import_does_not_load_bottle():
    code = 'import sys, webview; sys.exit("bottle" in sys.modules)'
    # NOTE: Use a separate progress because this one already has bottle loaded
    subprocess.run([sys.executable, '-c', code], check=True)


def test_start():
    api = Api()
    window = webview.create_window('Relative URL test', 'assets/test.html', js_api=api)
    run_test(webview, window, assert_func, start_args={'http_server': True})


def assert_func(window):
    html_result = window.evaluate_js('document.getElementById("heading").innerText')
    assert html_result == 'Hello there!'

    css_result = window.evaluate_js(
        'window.getComputedStyle(document.body, null).getPropertyValue("background-color")'
    )
    assert css_result == 'rgb(255, 0, 0)'

    js_result = window.evaluate_js('window.testResult')
    assert js_result == 80085

    assert_js(window, 'test', 'JS Api is working too')


def test_ssl():
    # start(ssl=True) generates a self-signed certificate, which needs cryptography
    pytest.importorskip('cryptography')
    api = Api()
    window = webview.create_window('SSL test', 'assets/test.html', js_api=api)
    run_test(webview, window, assert_ssl, start_args={'ssl': True})


def assert_ssl(window):
    # The backend accepted the local server's self-signed certificate
    assert window.evaluate_js('window.location.protocol') == 'https:'
    assert window.get_current_url().startswith('https://')
    assert_func(window)


@pytest.mark.parametrize(
    'host, status',
    [
        ('127.0.0.1:{port}', 200),
        ('localhost:{port}', 200),
        ('LOCALHOST:{port}', 200),
        ('evil.example:{port}', 403),
        ('evil.example', 403),
        ('127.0.0.1', 403),
        ('127.0.0.1:1', 403),
        ('127.0.0.1.evil.example:{port}', 403),
        ('', 403),
    ],
)
def test_host_header(host, status):
    """The server rejects requests for other host names, which DNS rebinding produces."""
    root = os.path.join(os.path.dirname(__file__), 'assets', 'test.html')
    _, _, server = BottleServer.start_server([root], None)
    try:
        conn = http.client.HTTPConnection('127.0.0.1', server.port, timeout=5)
        conn.putrequest('GET', '/test.html', skip_host=True)
        if host:
            conn.putheader('Host', host.format(port=server.port))
        conn.endheaders()
        assert conn.getresponse().status == status
        conn.close()
    finally:
        server.stop()


def test_root_path():
    """A request for the server root gets a 404 instead of a server error."""
    root = os.path.join(os.path.dirname(__file__), 'assets', 'test.html')
    _, _, server = BottleServer.start_server([root], None)
    try:
        conn = http.client.HTTPConnection('127.0.0.1', server.port, timeout=5)
        conn.request('GET', '/')
        assert conn.getresponse().status == 404
        conn.close()
    finally:
        server.stop()


def test_hash_in_path(tmp_path):
    """A # in a file or folder name is part of the path, and one after the file is a fragment."""
    folder = tmp_path / 'C#'
    folder.mkdir()
    (folder / 'index.html').write_text('<title>index</title>')
    (folder / 'a#b.html').write_text('<title>a#b</title>')
    (folder / 'a%23#b.html').write_text('<title>a%23#b</title>')
    window = webview.create_window('Hash in path test', f'{folder / "index.html"}#/route')
    run_test(webview, window, assert_hash_in_path, (folder,))


def assert_hash_in_path(window, folder):
    assert window.evaluate_js('[document.title, location.hash]') == ['index', '#/route']

    window.load_url(str(folder / 'a#b.html'))
    assert window.events.loaded.wait(10)
    assert window.evaluate_js('[document.title, location.hash]') == ['a#b', '']

    window.load_url(str(folder / 'a%23#b.html'))
    assert window.events.loaded.wait(10)
    assert window.evaluate_js('[document.title, location.hash]') == ['a%23#b', '']


@pytest.mark.parametrize('suffix', ['#/../../sibling.html', '?x=/../../sibling.html'])
def test_dots_after_path(tmp_path, suffix):
    """The .. in a query or fragment does not move the served folder up."""
    folder = tmp_path / 'app'
    folder.mkdir()
    (folder / 'index.html').touch()
    (tmp_path / 'sibling.html').touch()
    _, _, server = BottleServer.start_server([f'{folder / "index.html"}{suffix}'], None)
    server.stop()
    assert server.root_path == str(folder)


def test_wsgi_query_and_fragment():
    """A URL with only a query or fragment is relative to the root of a WSGI app."""
    app = Bottle()
    app.route('/', callback=lambda: '<title>root</title>')
    window = webview.create_window('WSGI query test', app)
    run_test(webview, window, assert_wsgi_query_and_fragment)


def assert_wsgi_query_and_fragment(window):
    window.load_url('?page=2')
    assert window.events.loaded.wait(10)
    assert window.evaluate_js('[location.pathname, location.search]') == ['/', '?page=2']

    window.load_url('#/route')
    assert window.real_url == f'{window._server.address}#/route'


@pytest.mark.parametrize('route', ['report%20name', 'report%20name?q=1#top', 'C#/page'])
def test_wsgi_route_matching_a_file(monkeypatch, tmp_path, route):
    """A file or folder with the same name as a WSGI route does not change the route."""
    (tmp_path / 'report%20name').mkdir()
    (tmp_path / 'C#').mkdir()
    (tmp_path / 'C#' / 'page').touch()
    monkeypatch.setattr('webview.util.get_app_root', lambda: str(tmp_path))
    window = webview.create_window('WSGI route test')
    _, _, window._server = BottleServer.start_server([Bottle()], None)
    window._server.stop()
    assert window._resolve_url(route) == f'{window._server.address}{route}'
