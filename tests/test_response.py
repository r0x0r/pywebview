import os
from threading import Event, Lock

import pytest
from bottle import Bottle

import webview

from .util import run_test


@pytest.fixture
def window():
    app = Bottle()

    @app.route('/')
    def index():
        return 'test'

    window = webview.create_window('Response test', app, width=800, height=600)
    return window


def _qt_without_response_event():
    # QT emits response_received from QWebEngineLoadingInfo.responseHeaders(), added in Qt 6.6
    if os.environ.get('PYWEBVIEW_GUI') != 'qt':
        return False

    from qtpy import QT_VERSION

    return tuple(int(part) for part in QT_VERSION.split('.')[:2]) < (6, 6)


@pytest.mark.skipif(
    _qt_without_response_event(),
    reason='response_received requires Qt 6.6 or newer',
)
def test_response_event(window):
    def on_response(response):
        if 'favicon' in response.url:
            return

        try:
            assert response.status_code == 200
            assert '127.0.0.1' in response.url
            assert 'text/html' in response.headers['Content-Type']
            assert response.headers['Content-Length'] == '4'
            if lock.locked():
                lock.release()
        except AssertionError as e:
            exceptions.append(e)

    lock = Lock()
    exceptions = []
    lock.acquire()
    window.events.response_received += on_response
    run_test(webview, window, response_test, (exceptions, lock))


def response_test(window, exceptions, lock):
    assert lock.acquire(timeout=10)
    if len(exceptions) > 0:
        raise exceptions[0]


@pytest.mark.skipif(
    _qt_without_response_event(),
    reason='response_received requires Qt 6.6 or newer',
)
def test_response_event_late_handler(window):
    run_test(webview, window, late_handler_test)


def late_handler_test(window):
    # Backends can listen to responses only while there is a handler, so add, remove and add it
    # again after the page is loaded
    for _ in range(2):
        received = Event()

        def on_response(response):
            received.set()

        window.events.response_received += on_response
        window.load_url(window.get_current_url())
        assert received.wait(10)
        window.events.response_received -= on_response
