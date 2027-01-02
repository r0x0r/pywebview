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


def wait_for_fullscreen(window, read_state, expected_page, expected_native):
    for _ in range(50):
        page = window.evaluate_js('!!document.fullscreenElement')
        native = read_state()
        if page == expected_page and native == expected_native:
            return
        time.sleep(0.1)
    raise AssertionError(f'{expected_page=}, {expected_native=}, got {page=}, {native=}')


@pytest.mark.skipif(os.environ.get('PYWEBVIEW_GUI') != 'winui3', reason='WinUI3 only')
def test_winui3_element_fullscreen():
    from winrt.microsoft.ui.xaml import FocusState

    from webview.platforms.winui3 import BrowserView

    @BrowserView.BrowserForm.invoke_on_ui_thread
    def focus(form):
        form.window.activate()
        assert form.browser.webview.focus(FocusState.PROGRAMMATIC), 'Could not focus WebView2'

    @BrowserView.BrowserForm.invoke_on_ui_thread
    def enter(form):
        control = form.browser.webview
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
        # Focus can reach the renderer after the XAML focus call returns.
        focus(form)
        for _ in range(50):
            if window.evaluate_js('document.hasFocus()'):
                break
            time.sleep(0.1)
        else:
            raise AssertionError('The WebView2 document did not receive focus')

        response = enter(form).result(timeout=5)
        assert 'exceptionDetails' not in response, response
        wait_for_fullscreen(window, lambda: is_fullscreen(form), True, True)
        window.run_js('document.exitFullscreen()')
        wait_for_fullscreen(window, lambda: is_fullscreen(form), False, False)

    window = webview.create_window('Element fullscreen', html='<body>Fullscreen</body>')
    run_test(webview, window, check)


@pytest.mark.skipif(
    os.environ.get('PYWEBVIEW_GUI') not in ('winui3', 'edgechromium'), reason='WebView2 only'
)
def test_webview2_page_fullscreen_restoration():
    def check(window):
        form = window.gui.BrowserView.instances[window.uid]

        if os.environ['PYWEBVIEW_GUI'] == 'winui3':
            invoke = type(form).invoke_on_ui_thread(lambda self, fn: fn())

            def on_ui(fn):
                return invoke(form, fn)
        else:
            from System import Func, Object

            def on_ui(fn):
                return form.Invoke(Func[Object](fn))

        # Drive the same entry/exit notifications on both native hosts.
        def page(entering):
            on_ui(lambda: form.browser._sync_page_fullscreen(entering))

        def fullscreen():
            return on_ui(lambda: form.is_fullscreen)

        page(True)
        assert fullscreen()
        page(False)
        assert not fullscreen()

        if os.environ['PYWEBVIEW_GUI'] == 'edgechromium':
            from System.Windows.Forms import FormWindowState

            def state():
                return on_ui(lambda: form.WindowState)

            window.maximize()
            assert state() == FormWindowState.Maximized
            page(True)
            assert fullscreen()
            page(False)
            assert not fullscreen()
            assert state() == FormWindowState.Maximized

            # An explicit exit takes precedence over the page's saved state.
            page(True)
            window.toggle_fullscreen()
            assert state() == FormWindowState.Normal
            page(False)
            assert state() == FormWindowState.Normal

            window.maximize()
            assert state() == FormWindowState.Maximized
            window.toggle_fullscreen()
            assert fullscreen()
            window.events.maximized.clear()
            window.toggle_fullscreen()
            assert not fullscreen()
            assert state() == FormWindowState.Normal
            assert not window.events.maximized.is_set()

        page(True)
        window.toggle_fullscreen()
        assert not fullscreen()
        window.toggle_fullscreen()
        assert fullscreen()
        page(False)
        assert fullscreen()

        page(True)
        page(False)
        assert fullscreen()

    window = webview.create_window('WebView2 fullscreen restoration', html='<body>Test</body>')
    run_test(webview, window, check)


@pytest.mark.skipif(os.environ.get('PYWEBVIEW_GUI') != 'qt', reason='Qt only')
@pytest.mark.parametrize(
    'initial, actions, expected',
    [
        ('maximized', (), 'maximized'),
        ('maximized', ('toggle',), 'normal'),
        ('normal', ('toggle', 'toggle'), 'fullscreen'),
        ('normal', ('maximize',), 'maximized'),
        ('fullscreen', (), 'fullscreen'),
    ],
)
def test_qt_toggle_during_element_fullscreen(initial, actions, expected):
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
            native = window.native
            if native.isFullScreen():
                self.state = 'fullscreen'
            elif native.isMaximized():
                self.state = 'maximized'
            else:
                self.state = 'normal'

        def window_state(self):
            self.read_state.emit()
            return self.state

    driver = Driver()
    driver.click.connect(driver.click_page, Qt.ConnectionType.BlockingQueuedConnection)
    driver.read_state.connect(driver.read_fullscreen, Qt.ConnectionType.BlockingQueuedConnection)

    def check(window):
        if initial == 'maximized':
            window.maximize()
        elif initial == 'fullscreen':
            window.toggle_fullscreen()
        assert driver.window_state() == initial

        driver.click.emit()
        wait_for_fullscreen(window, driver.window_state, True, 'fullscreen')
        for index, action in enumerate(actions):
            if action == 'toggle':
                window.toggle_fullscreen()
                assert driver.window_state() == ('normal' if index == 0 else 'fullscreen')
            else:
                window.maximize()
                assert driver.window_state() == 'maximized'

        assert window.evaluate_js('!!document.fullscreenElement')
        window.run_js('document.exitFullscreen()')
        wait_for_fullscreen(window, driver.window_state, False, expected)

    html = '<body onclick="document.body.requestFullscreen()">Fullscreen</body>'
    window = webview.create_window('Element fullscreen', html=html)
    run_test(webview, window, check)
