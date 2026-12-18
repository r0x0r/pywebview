import json
import os
import time
from concurrent.futures import Future

import pytest

import webview

from .util import run_test


def test_toggle_fullscreen():
    window = webview.create_window('Toggle fullscreen test', 'https://www.example.org')
    run_test(webview, window, toggle_fullscreen)


def toggle_fullscreen(window):
    window.toggle_fullscreen()


def wait_for_fullscreen(window, is_fullscreen, expected):
    for _ in range(50):
        page = window.evaluate_js('!!document.fullscreenElement')
        native = is_fullscreen()
        if page == native == expected:
            return
        time.sleep(0.1)
    raise AssertionError(f'Expected fullscreen={expected}, got {page=}, {native=}')


@pytest.mark.skipif(os.environ.get('PYWEBVIEW_GUI') != 'winui3', reason='WinUI3 only')
def test_winui3_element_fullscreen():
    from winrt.microsoft.ui.xaml import FocusState

    from webview.platforms.winui3 import BrowserView

    @BrowserView.BrowserForm.invoke_on_ui_thread
    def enter(form):
        # WebView2 requires native control focus in addition to user activation.
        control = form.browser.webview
        assert control.focus(FocusState.PROGRAMMATIC), 'Could not focus WebView2'
        result = Future()

        def completed(op, status):
            try:
                result.set_result(json.loads(op.get_results()))
            except Exception as error:
                result.set_exception(error)

        op = control.core_webview2.call_dev_tools_protocol_method_async(
            'Runtime.evaluate',
            json.dumps(
                {
                    'expression': 'document.body.requestFullscreen()',
                    'userGesture': True,
                    'awaitPromise': True,
                }
            ),
        )
        op.completed = completed
        return result

    @BrowserView.BrowserForm.invoke_on_ui_thread
    def is_fullscreen(form):
        return form.is_fullscreen

    def check(window):
        form = BrowserView.instances[window.uid]
        response = enter(form).result(timeout=5)
        assert 'exceptionDetails' not in response, response
        wait_for_fullscreen(window, lambda: is_fullscreen(form), True)
        window.run_js('document.exitFullscreen()')
        wait_for_fullscreen(window, lambda: is_fullscreen(form), False)

    window = webview.create_window('Element fullscreen', html='<body>Fullscreen</body>')
    run_test(webview, window, check)


@pytest.mark.skipif(os.environ.get('PYWEBVIEW_GUI') != 'qt', reason='Qt only')
def test_qt_toggle_during_element_fullscreen():
    pytest.importorskip('qtpy.QtWebEngineWidgets')
    from qtpy.QtCore import QObject, Qt, Signal, Slot
    from qtpy.QtTest import QTest

    class Driver(QObject):
        click = Signal()
        read_state = Signal()

        @Slot()
        def click_page(self):
            QTest.mouseClick(window.native.webview.focusProxy(), Qt.MouseButton.LeftButton)

        @Slot()
        def read_fullscreen(self):
            self.fullscreen = window.native.isFullScreen()

        def is_fullscreen(self):
            self.read_state.emit()
            return self.fullscreen

    driver = Driver()
    driver.click.connect(driver.click_page, Qt.ConnectionType.BlockingQueuedConnection)
    driver.read_state.connect(driver.read_fullscreen, Qt.ConnectionType.BlockingQueuedConnection)

    def check(window):
        driver.click.emit()
        wait_for_fullscreen(window, driver.is_fullscreen, True)
        window.toggle_fullscreen()
        # The state read queues behind the toggle on the GUI thread.
        assert not driver.is_fullscreen()

    html = '<body onclick="document.body.requestFullscreen()">Fullscreen</body>'
    window = webview.create_window('Element fullscreen', html=html)
    run_test(webview, window, check)
