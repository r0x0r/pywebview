import json
import logging
import os
import platform
import signal
import socket
import sys
from copy import copy, deepcopy
from functools import partial
from threading import Event, Semaphore, Thread, current_thread, main_thread
from uuid import uuid1

from qtpy import PYQT6, PYSIDE6, QtCore
from qtpy.compat import isalive
from qtpy.QtCore import QByteArray, QJsonValue
from qtpy.QtGui import QColor, QIcon, QScreen
from qtpy.QtWidgets import QAction, QApplication, QFileDialog, QMainWindow, QMenuBar, QMessageBox

import webview
from webview import FileDialog, _state, settings, windows
from webview.dom import _dnd_state
from webview.instance import handle_open_request
from webview.menu import Menu, MenuAction, MenuSeparator
from webview.models import Request, Response
from webview.screen import Screen
from webview.util import (
    DEFAULT_HTML,
    cookie_matches_url,
    create_cookie,
    environ_append,
    fire_quitting,
    has_local_tls_cert,
    inject_pywebview,
    is_local_server_url,
    is_local_tls_cert,
    js_bridge_call,
    log_blocked_download,
    open_external_url,
    set_local_tls_cert,
)
from webview.window import FixPoint, Window

try:
    from qtpy.QtNetwork import QSslCertificate, QSslConfiguration
    from qtpy.QtWebChannel import QWebChannel
    from qtpy.QtWebEngineCore import QWebEngineUrlRequestInterceptor
    from qtpy.QtWebEngineWidgets import QWebEnginePage as QWebPage
    from qtpy.QtWebEngineWidgets import QWebEngineProfile, QWebEngineSettings
    from qtpy.QtWebEngineWidgets import QWebEngineView as QWebView

    renderer = 'qtwebengine'
    is_webengine = True
except ImportError:
    from PyQt5.QtNetwork import QSslCertificate, QSslConfiguration
    from PyQt5.QtWebKitWidgets import QWebPage, QWebView

    is_webengine = False
    renderer = 'qtwebkit'

logger = logging.getLogger('pywebview')
logger.debug(f'Using Qt {QtCore.__version__}')


def _wait(semaphore):
    """Acquire `semaphore`, processing Qt events meanwhile if called from the GUI thread."""
    if current_thread() is not main_thread():
        semaphore.acquire()
        return

    # A blocking handler (closing, before_load, ...) runs on the GUI thread, so the result can
    # only be delivered if the event loop keeps running while we wait for it.
    while not semaphore.acquire(blocking=False):
        QApplication.processEvents(QtCore.QEventLoop.WaitForMoreEvents)


if is_webengine and QtCore.QSysInfo.productType() in ['arch', 'manjaro', 'nixos', 'rhel', 'pop']:
    # I don't know why, but it's a common solution for #890 (White screen displayed)
    # such as:
    # - https://github.com/LCA-ActivityBrowser/activity-browser/pull/954/files
    # - https://bugs.archlinux.org/task/73957
    # - https://www.google.com/search?q=arch+rstudio+no+sandbox
    # And sometimes it needs two "--no-sandbox" flags

    environ_append('QTWEBENGINE_CHROMIUM_FLAGS', '--no-sandbox', '--no-sandbox')
    logger.debug('Enable --no-sandbox flag for arch/manjaro/nixos')

_app_menu = None
# Set while the windows close for a quit that has already fired closing, confirmation and quitting
_quit_confirmed = False
_main_window_created = Event()
_main_window_created.clear()
# QtWebEngine requires a profile to outlive the pages that use it. Profiles are kept here with the
# last page that uses them until that page is deleted, because Python would otherwise free them
# with their window.
_profiles_in_use = {}
# Private mode windows share one off-the-record profile, so that they share cookies and cache.
# The profile delivers cookie changes to every window, so the windows share the cookie list too.
_private_profile = None
_private_cookies = {}

# suppress invalid style override error message on some Linux distros
os.environ['QT_STYLE_OVERRIDE'] = ''
_qt6 = True if PYQT6 or PYSIDE6 else False
_profile_storage_path = _state['storage_path'] or os.path.join(
    os.path.expanduser('~'), '.pywebview'
)


def _sigint_handler(signum, frame):
    """
    Handler for SIGINT signal (Ctrl+C).

    Qt applications don't handle SIGINT by default because Python signal handlers
    can only be called when the Python interpreter is running. Since the Qt event
    loop runs in C++, signals are noted but handlers aren't called until Python
    code executes. The timer in create_window() ensures the Python interpreter
    runs periodically to process pending signals.

    See: https://stackoverflow.com/a/4939113
    """
    global _app
    if _app:
        _app.quit()


# PyQt5 does not expose QEvent.Quit, so use its value in Qt
_QUIT_EVENT = getattr(QtCore.QEvent, 'Quit', QtCore.QEvent.Type(20))


class Application(QApplication):
    """
    Forward files and URLs opened through the OS (macOS Apple Events) to events.started, and handle
    quitting the application (Cmd+Q on macOS). Qt sends these events to the application object, so
    they are handled here rather than in an application-wide event filter. PySide crashes when it
    passes an event filter a QtWebEngine object, because QtWebEngine is built without RTTI.
    """

    def event(self, event):
        if event.type() == _QUIT_EVENT and event.spontaneous() and len(BrowserView.instances) > 1:
            return self._quit(event)

        if event.type() == QtCore.QEvent.FileOpen:
            url = event.url()
            if url.isLocalFile():
                handle_open_request([url.toLocalFile()], [])
            else:
                handle_open_request([], [url.toString()])
            return True

        return super().event(event)

    def _quit(self, event):
        """
        Qt closes the windows one after another and fires quitting only for the last one, after
        the others have closed. Check all windows first and fire quitting once, as on Cocoa.
        """
        global _quit_confirmed

        views = list(BrowserView.instances.values())
        if not all(view._should_close() for view in views) or webview.events.quitting.set():
            event.ignore()
            return True

        _quit_confirmed = True
        try:
            super().event(event)
        finally:
            _quit_confirmed = False

        return True


def _get_app():
    return QApplication.instance() or Application(sys.argv)


class BrowserView(QMainWindow):
    instances = {}
    inspector_port = None  # The localhost port at which the Remote debugger listens

    global_menubar_other_objects = []
    global_menubar_top_menus = []

    create_window_trigger = QtCore.Signal(object)
    set_title_trigger = QtCore.Signal(str)
    load_url_trigger = QtCore.Signal(str)
    html_trigger = QtCore.Signal(str, str)
    confirmation_dialog_trigger = QtCore.Signal(str, str, str)
    file_dialog_trigger = QtCore.Signal(int, str, bool, str, str)
    destroy_trigger = QtCore.Signal()
    hide_trigger = QtCore.Signal()
    show_trigger = QtCore.Signal()
    fullscreen_trigger = QtCore.Signal()
    window_size_trigger = QtCore.Signal(int, int, FixPoint)
    window_move_trigger = QtCore.Signal(int, int)
    window_maximize_trigger = QtCore.Signal()
    window_minimize_trigger = QtCore.Signal()
    window_restore_trigger = QtCore.Signal()
    current_url_trigger = QtCore.Signal()
    clear_cookies_trigger = QtCore.Signal()
    clear_data_trigger = QtCore.Signal(object, object)
    evaluate_js_trigger = QtCore.Signal(str, str)
    on_top_trigger = QtCore.Signal(bool)

    class JSBridge(QtCore.QObject):
        qtype = QtCore.QJsonValue if is_webengine else str

        def __init__(self, parent):
            super().__init__()
            self._parent = parent
            self.window = parent.pywebview_window

        @QtCore.Slot(str, qtype, str, str, result=str)
        def call(self, func_name, param, value_id, token):
            func_name = BrowserView._convert_string(func_name)
            param = BrowserView._convert_string(param)

            source_url = self._parent.webview.url().toString()

            # Alerts are available on every page, without the JS API too
            if func_name == '_pywebviewAlert':
                self._parent.show_alert(str(param))
            else:
                return js_bridge_call(
                    self.window, func_name, json.loads(param), value_id, token, source_url
                )

    class WebView(QWebView):
        def __init__(self, parent=None):
            super().__init__(parent)

            if parent.frameless and parent.easy_drag:
                QApplication.instance().installEventFilter(self)
                self.setMouseTracking(True)

            self.transparent = parent.transparent
            if parent.transparent:
                self.setAttribute(QtCore.Qt.WA_TranslucentBackground)
                self.setAttribute(QtCore.Qt.WA_OpaquePaintEvent, False)
                self.setStyleSheet('background: transparent;')

        def contextMenuEvent(self, event):
            if _qt6:
                menu = self.createStandardContextMenu()
            else:
                menu = self.page().createStandardContextMenu()

            # If 'Inspect Element' is present in the default context menu, it
            # means the inspector is already up and running.
            for i in menu.actions():
                if i.text() == 'Inspect Element':
                    break
            else:
                # Inspector is not up yet, so create a pseudo 'Inspect Element'
                # menu that will fire it up.
                inspect_element = QAction('Inspect Element', menu)
                inspect_element.triggered.connect(self.show_inspector)
                menu.addAction(inspect_element)

            menu.exec_(event.globalPos())

        def dragEnterEvent(self, e):
            if e.mimeData().hasUrls and _dnd_state['num_listeners'] > 0:
                e.acceptProposedAction()

            return super().dragEnterEvent(e)

        def dragMoveEvent(self, e):
            if e.mimeData().hasUrls and _dnd_state['num_listeners'] > 0:
                e.acceptProposedAction()

            return super().dragMoveEvent(e)

        def dropEvent(self, e):
            if e.mimeData().hasUrls and _dnd_state['num_listeners'] > 0:
                files = [
                    (os.path.basename(value.toString()), value.toString().replace('file://', ''))
                    for value in e.mimeData().urls()
                    if value.toString().startswith('file://')
                ]
                _dnd_state['paths'] += files

            return super().dropEvent(e)

        # Create a new webview window pointing at the Remote debugger server
        def show_inspector(self):
            uid = self.parent().uid + '-inspector'
            try:
                # If inspector already exists, bring it to the front
                BrowserView.instances[uid].raise_()
                BrowserView.instances[uid].activateWindow()
            except KeyError:
                title = f'Web Inspector - {self.parent().title}'
                url = f'http://localhost:{BrowserView.inspector_port}'
                window = Window('web_inspector', title, url, '', 700, 500)
                window.localization = self.parent().localization

                inspector = BrowserView(window)
                inspector.show()

        def mousePressEvent(self, event):
            if event.button() == QtCore.Qt.LeftButton:
                self.drag_pos = event.globalPos() - self.parent().frameGeometry().topLeft()

            event.accept()

        def mouseMoveEvent(self, event):
            parent = self.parent()
            if (
                parent.frameless and parent.easy_drag and event.buttons() & QtCore.Qt.LeftButton
            ):  # left button is pressed
                parent.move(event.globalPos() - self.drag_pos)

        def eventFilter(self, object, event):
            if object.parent() == self:
                if event.type() == QtCore.QEvent.MouseMove:
                    self.mouseMoveEvent(event)
                elif event.type() == QtCore.QEvent.MouseButtonPress:
                    self.mousePressEvent(event)

            return False

    class RequestInterceptor(QWebEngineUrlRequestInterceptor):
        def __init__(self, window):
            super().__init__()
            self.window = window

        def interceptRequest(self, info):
            if len(self.window.events.request_sent) == 0:
                return

            url = info.requestUrl().toString()
            method = info.requestMethod().data().decode('utf-8')

            if 'httpHeaders' in dir(info):
                headers = {
                    k.data().decode('utf-8'): v.data().decode('utf-8')
                    for k, v in info.httpHeaders().items()
                }
            else:
                headers = {}

            request = Request(url, method, headers)
            if self.window.events.request_sent.set(request):
                info.block(True)
                return

            if request.headers != headers:
                for key, value in request.headers.items():
                    info.setHttpHeader(
                        QByteArray(key.encode('utf-8')), QByteArray(value.encode('utf-8'))
                    )

    # New-window-requests handler for Qt 5.5+ only
    class NavigationHandler(QWebPage):
        def __init__(self, page):
            # A child of the page, so it is deleted together with it
            super().__init__(page.profile(), page)
            self._parent = page.parent

        def acceptNavigationRequest(self, url, type, is_main_frame):
            if settings['OPEN_EXTERNAL_LINKS_IN_BROWSER']:
                open_external_url(url.toString(), 2, True)
                return False
            else:
                self._parent.load_url(url.toString())
                return True

    class WebPage(QWebPage):
        def __init__(self, parent=None, profile=None):
            if is_webengine and profile:
                super().__init__(profile, parent.webview)
            else:
                super().__init__(parent.webview)

            if is_webengine:
                self.featurePermissionRequested.connect(self.onFeaturePermissionRequested)
                if _qt6:
                    self.certificateError.connect(self.onCertificateError)
                self.nav_handler = BrowserView.NavigationHandler(self)
            else:
                self.nav_handler = None

            if parent.transparent:
                self.setBackgroundColor(QtCore.Qt.transparent)

        if is_webengine:

            def onFeaturePermissionRequested(self, url, feature):
                if feature in (
                    QWebPage.Feature.MediaAudioCapture,
                    QWebPage.Feature.MediaVideoCapture,
                    QWebPage.Feature.MediaAudioVideoCapture,
                ):
                    self.setFeaturePermission(
                        url, feature, QWebPage.PermissionPolicy.PermissionGrantedByUser
                    )
                else:
                    self.setFeaturePermission(
                        url, feature, QWebPage.PermissionPolicy.PermissionDeniedByUser
                    )

            def _allow_certificate(self, error):
                """
                IGNORE_SSL_ERRORS accepts any certificate; ssl=True accepts only the local HTTP
                server's own. QtWebEngine does not use QSslConfiguration, see add_tls_cert.
                """
                if settings['IGNORE_SSL_ERRORS']:
                    return True
                if not has_local_tls_cert():
                    return False
                try:
                    chain = error.certificateChain()
                    leaf = bytes(chain[0].toDer()) if chain else None
                except Exception:
                    logger.exception('Could not read the server certificate')
                    return False
                if leaf:
                    return is_local_tls_cert(leaf)
                # Qt cannot read certificates without its SSL backend, e.g. Qt 5 built against
                # OpenSSL 1.1 on a system with OpenSSL 3. Accept only the local server's address.
                return is_local_server_url(error.url().toString())

            if _qt6:

                def onCertificateError(self, error):
                    if self._allow_certificate(error):
                        error.acceptCertificate()
                    else:
                        error.rejectCertificate()
            else:

                def certificateError(self, error):
                    return self._allow_certificate(error)
        else:

            def acceptNavigationRequest(self, frame, request, type):
                if frame is None:
                    open_external_url(request.url().toString(), 2, True)
                    return False
                return True

        def userAgentForUrl(self, url):
            user_agent = _state['user_agent']
            if user_agent:
                return user_agent
            else:
                return super().userAgentForUrl(url)

        def createWindow(self, type):
            return self.nav_handler

    def __init__(self, window):
        super().__init__()
        BrowserView.instances[window.uid] = self
        self._alert_open = False
        self.uid = window.uid
        self.pywebview_window = window
        self.pywebview_window.native = self

        self.js_bridge = BrowserView.JSBridge(self)

        self._file_name_semaphore = Semaphore(0)
        self._current_url_semaphore = Semaphore(0)

        self.localization = window.localization

        if window.screen:
            if _qt6:
                self.screen = QScreen.geometry(window.screen.frame)
            else:
                self.screen = window.screen.frame.geometry()
        else:
            if _qt6:
                self.screen = QScreen.geometry(QApplication.primaryScreen())
            else:
                self.screen = QApplication.primaryScreen().geometry()

        self._js_results = {}
        self._is_closed = False
        self._pending_clears = set()
        self._current_url = None
        self._file_name = None
        self._confirmation_dialog_results = {}

        self.resize(window.initial_width, window.initial_height)
        self.title = window.title
        self.setWindowTitle(window.title)

        # Set window background color
        self.background_color = QColor()
        self.background_color.setNamedColor(window.background_color)
        palette = self.palette()
        palette.setColor(self.backgroundRole(), self.background_color)
        self.setPalette(palette)

        if not window.resizable:
            self.setFixedSize(window.initial_width, window.initial_height)

        self.setMinimumSize(window.min_size[0], window.min_size[1])

        self.frameless = window.frameless
        self.easy_drag = window.easy_drag
        flags = self.windowFlags()
        if self.frameless:
            flags = flags | QtCore.Qt.FramelessWindowHint

        if window.on_top:
            flags = flags | QtCore.Qt.WindowStaysOnTopHint

        if not window.focus:
            self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating)
            flags = flags | QtCore.Qt.WindowDoesNotAcceptFocus

        self.setWindowFlags(flags)
        self.setAcceptDrops(True)

        self.transparent = window.transparent
        if self.transparent:
            # Override the background color
            self.background_color = QColor('transparent')
            palette = self.palette()
            palette.setColor(self.backgroundRole(), self.background_color)
            self.setPalette(palette)
            # Enable the transparency hint
            self.setAttribute(QtCore.Qt.WA_TranslucentBackground)

        self.webview = BrowserView.WebView(self)

        if is_webengine:
            environ_append('QTWEBENGINE_CHROMIUM_FLAGS', '--enable-features=AutoplayIgnoreWebAudio')

        if _state['debug'] and is_webengine:
            # Initialise Remote debugging (need to be done only once)
            if not BrowserView.inspector_port:
                BrowserView.inspector_port = BrowserView._get_debug_port()
                os.environ['QTWEBENGINE_REMOTE_DEBUGGING'] = BrowserView.inspector_port
        else:
            self.webview.setContextMenuPolicy(
                QtCore.Qt.NoContextMenu
            )  # disable right click context menu

        self.cookies = {}

        if is_webengine:
            self.request_interceptor = BrowserView.RequestInterceptor(self.pywebview_window)

            # Before Qt 6, a request interceptor can only be set on the profile. A shared profile
            # would then send the requests of all windows to the last window's interceptor.
            page_interceptors = hasattr(QWebPage, 'setUrlRequestInterceptor')

            if _state['private_mode'] and page_interceptors:
                global _private_profile
                if _private_profile is None:
                    _private_profile = QWebEngineProfile()
                self.profile = _private_profile
                self.cookies = _private_cookies
            elif _state['private_mode']:
                self.profile = QWebEngineProfile()
            else:
                self.profile = QWebEngineProfile('pywebview')
                self.profile.setPersistentStoragePath(_profile_storage_path)

            user_agent = _state['user_agent']
            if user_agent:
                self.profile.setHttpUserAgent(user_agent)

            cookie_store = self.profile.cookieStore()
            cookie_store.cookieAdded.connect(self.on_cookie_added)
            cookie_store.cookieRemoved.connect(self.on_cookie_removed)

            page = BrowserView.WebPage(self, profile=self.profile)
            if page_interceptors:
                page.setUrlRequestInterceptor(self.request_interceptor)
            else:
                self.profile.setUrlRequestInterceptor(self.request_interceptor)
            self.webview.setPage(page)
            page.settings().setAttribute(
                QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True
            )
            page.fullScreenRequested.connect(self.on_page_fullscreen)
            self._before_page_fullscreen = None
            self._exit_fullscreen = page.action(QWebPage.WebAction.ExitFullScreen)
            self._exit_fullscreen.setShortcut('Esc')
            self._exit_fullscreen.setEnabled(False)
            self.addAction(self._exit_fullscreen)

            # The navigation handler is the last page using the profile to be deleted. A Python
            # slot on its destroyed signal can crash PyQt5, so deleted pages are looked up instead.
            _release_unused_profiles()
            _profiles_in_use[self.profile] = page.nav_handler
        elif not is_webengine and not _state['private_mode']:
            logger.warning('qtwebkit does not support private_mode')

        user_agent = _state['user_agent']
        # if user_agent and is_webengine:
        #     self.profile.setHttpUserAgent(user_agent)

        if is_webengine:
            self.profile.settings().setAttribute(
                QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,
                settings['ALLOW_FILE_URLS'],
            )

        self.webview.page().loadFinished.connect(self.on_load_finished)
        self.webview.page().loadStarted.connect(window._invalidate_js_api)

        if is_webengine and hasattr(self.webview.page(), 'loadingChanged'):
            self.webview.page().loadingChanged.connect(self.on_loading_changed)

        if is_webengine:
            self.webview.page().profile().downloadRequested.connect(self.on_download_requested)

        self.setCentralWidget(self.webview)

        self.create_window_trigger.connect(BrowserView.on_create_window)
        self.load_url_trigger.connect(self.on_load_url)
        self.html_trigger.connect(self.on_load_html)
        self.confirmation_dialog_trigger.connect(self.on_confirmation_dialog)
        self.file_dialog_trigger.connect(self.on_file_dialog)
        self.destroy_trigger.connect(self.on_destroy_window)
        self.show_trigger.connect(self.on_show_window)
        self.hide_trigger.connect(self.on_hide_window)
        self.fullscreen_trigger.connect(self.on_fullscreen)
        self.window_size_trigger.connect(self.on_window_size)
        self.window_move_trigger.connect(self.on_window_move)
        self.window_maximize_trigger.connect(self.on_window_maximize)
        self.window_minimize_trigger.connect(self.on_window_minimize)
        self.window_restore_trigger.connect(self.on_window_restore)
        self.current_url_trigger.connect(self.on_current_url)
        self.clear_cookies_trigger.connect(self.on_clear_cookies)
        self.clear_data_trigger.connect(self.on_clear_data)
        self.evaluate_js_trigger.connect(self.on_evaluate_js)
        self.set_title_trigger.connect(self.on_set_title)
        self.on_top_trigger.connect(self.on_set_on_top)

        if is_webengine and platform.system() != 'OpenBSD':
            self.channel = QWebChannel(self.webview.page())
            self.webview.page().setWebChannel(self.channel)
            # Register once. Registering again after a page has connected makes Qt warn
            self.channel.registerObject('external', self.js_bridge)

        if window.real_url is not None:
            self.webview.setUrl(QtCore.QUrl(window.real_url))
        elif window.uid == 'web_inspector':
            self.webview.setUrl(QtCore.QUrl(window.original_url))
        elif window.html:
            self.on_load_html(window.html, '')
        else:
            self.on_load_html(DEFAULT_HTML, '')

        if window.initial_x is not None and window.initial_y is not None:
            self.move(self.screen.x() + window.initial_x, self.screen.y() + window.initial_y)
        else:
            offset = -16 if _qt6 else 0
            center = self.screen.center() - self.rect().center()
            self.move(center.x(), center.y() + offset)

        if not window.minimized:
            self.activateWindow()
            self.raise_()

        if _state['icon']:
            icon = QIcon(_state['icon'])
            self.setWindowIcon(icon)

        self.pywebview_window.events.before_show.set()

    def on_set_title(self, title):
        self.setWindowTitle(title)

    def on_confirmation_dialog(self, title, message, uuid):
        uuid_ = BrowserView._convert_string(uuid)
        reply = QMessageBox.question(
            self, title, message, QMessageBox.Ok | QMessageBox.Cancel, QMessageBox.Cancel
        )

        confirmation_dialog_result = self._confirmation_dialog_results[uuid_]

        result = False
        if reply == QMessageBox.Ok:
            result = True
        confirmation_dialog_result['result'] = result
        confirmation_dialog_result['semaphore'].release()

    def on_file_dialog(self, dialog_type, directory, allow_multiple, save_filename, file_filter):
        if dialog_type == FileDialog.FOLDER:
            self._file_name = QFileDialog.getExistingDirectory(
                self,
                self.localization['linux.openFolder'],
                directory,
                options=QFileDialog.ShowDirsOnly,
            )
        elif dialog_type == FileDialog.OPEN:
            if allow_multiple:
                self._file_name = QFileDialog.getOpenFileNames(
                    self, self.localization['linux.openFiles'], directory, file_filter
                )
            else:
                self._file_name = QFileDialog.getOpenFileName(
                    self, self.localization['linux.openFile'], directory, file_filter
                )
        elif dialog_type == FileDialog.SAVE:
            if directory:
                save_filename = os.path.join(str(directory), str(save_filename))

            self._file_name = QFileDialog.getSaveFileName(
                self, self.localization['global.saveFile'], save_filename
            )

        self._file_name_semaphore.release()

    def on_cookie_added(self, cookie):
        raw = str(cookie.toRawForm(), 'utf-8')
        cookie = create_cookie(raw)

        if raw not in self.cookies:
            self.cookies[raw] = cookie

    def on_cookie_removed(self, cookie):
        raw = str(cookie.toRawForm(), 'utf-8')

        if raw in self.cookies:
            del self.cookies[raw]

    def on_current_url(self):
        url = BrowserView._convert_string(self.webview.url().toString())
        self._current_url = (
            None if url in ('', 'about:blank') or url.startswith('data:text/html') else url
        )
        self._current_url_semaphore.release()

    def on_load_url(self, url):
        self.webview.setUrl(QtCore.QUrl(url))

    def on_load_html(self, content, base_uri):
        self.webview.setHtml(content, QtCore.QUrl(base_uri or 'about:blank'))

    def on_set_on_top(self, top):
        flags = self.windowFlags()
        if top:
            self.setWindowFlags(flags | QtCore.Qt.WindowStaysOnTopHint)
        else:
            self.setWindowFlags(flags & ~QtCore.Qt.WindowStaysOnTopHint)

        self.show()

    def showEvent(self, event):
        self.pywebview_window.events.shown.set()

    def _should_close(self):
        """Fire closing and ask for confirmation. Return False if closing is cancelled."""
        if self.pywebview_window.events.closing.set():
            return False

        if self.pywebview_window.confirm_close:
            reply = QMessageBox.question(
                self,
                self.title,
                self.localization['global.quitConfirmation'],
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )

            if reply == QMessageBox.No:
                return False

        return True

    def closeEvent(self, event):
        if not _quit_confirmed and (
            not self._should_close() or fire_quitting(self.pywebview_window)
        ):
            event.ignore()
            return

        event.accept()

        # stop waiting for any pending JS results
        self._is_closed = True
        for res in list(self._js_results.values()):
            res['semaphore'].release()
        for semaphore in list(self._pending_clears):
            semaphore.release()
        # The event loop can stop before on_current_url() runs
        self._current_url_semaphore.release()

        del BrowserView.instances[self.uid]

        if self.pywebview_window in windows:
            windows.remove(self.pywebview_window)

        self.pywebview_window.events.closed.set()

        if is_webengine:
            try:
                self.profile.downloadRequested.disconnect(self.on_download_requested)
            except (TypeError, RuntimeError):
                pass

        if self.webview.page():
            self.webview.page().deleteLater()

        if len(BrowserView.instances) == 0:
            self.hide()
            _app.exit()

    def changeEvent(self, e):
        if e.type() != QtCore.QEvent.WindowStateChange:
            return

        # A maximized window that is minimized has both states
        state = self.windowState()
        if e.oldState() & QtCore.Qt.WindowFullScreen and not self.isFullScreen():
            # The window manager can leave fullscreen while the page is still fullscreen.
            self._before_page_fullscreen = None

        if state & QtCore.Qt.WindowMinimized:
            self.pywebview_window.events.minimized.set()
        elif state & QtCore.Qt.WindowMaximized:
            self.pywebview_window.events.maximized.set()
        elif e.oldState() & (QtCore.Qt.WindowMinimized | QtCore.Qt.WindowMaximized):
            self.pywebview_window.events.restored.set()

    def resizeEvent(self, e):
        # The first resize when the window is shown has no valid old size
        if e.oldSize().isValid() and e.oldSize() != e.size():
            self.pywebview_window.events.resized.set(self.width(), self.height())

    def eventFilter(self, object, event):
        if event.type() == QtCore.QEvent.Move:
            self.pywebview_window.events.moved.set(self.x(), self.y())

        return super().eventFilter(object, event)

    def on_show_window(self):
        # A minimized window that was maximized has both states. Keep it maximized.
        self.setWindowState(self.windowState() & ~QtCore.Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def on_hide_window(self):
        self.hide()

    def on_destroy_window(self):
        self.close()

    def on_page_fullscreen(self, request):
        entering = request.toggleOn()
        request.accept()
        self._exit_fullscreen.setEnabled(entering)
        if entering:
            if self._before_page_fullscreen is None and not self.isFullScreen():
                self._before_page_fullscreen = self.windowState()
                self.showFullScreen()
        elif self._before_page_fullscreen is not None:
            previous = self._before_page_fullscreen
            self._before_page_fullscreen = None
            self.setWindowState(previous)

    def on_fullscreen(self):
        self._before_page_fullscreen = None
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def on_window_size(self, width, height, fix_point):
        geo = self.geometry()

        if fix_point & FixPoint.EAST:
            # Keep the right of the window in the same place
            geo.setX(geo.x() + geo.width() - width)

        if fix_point & FixPoint.SOUTH:
            # Keep the top of the window in the same place
            geo.setY(geo.y() + geo.height() - height)

        geo.setWidth(width)
        geo.setHeight(height)
        self.setGeometry(geo)

        if not self.pywebview_window.resizable:
            self.setFixedSize(width, height)

    def on_window_move(self, x, y):
        self.move(x, y)

    def on_window_maximize(self):
        self.setWindowState(QtCore.Qt.WindowMaximized)

    def on_window_minimize(self):
        # Keep the maximized state, so that restore() maximizes the window again
        self.setWindowState(self.windowState() | QtCore.Qt.WindowMinimized)

    def on_window_restore(self):
        state = self.windowState()
        if state & QtCore.Qt.WindowMinimized:
            # A minimized window that was maximized is maximized again, as on other platforms
            self.setWindowState(state & ~QtCore.Qt.WindowMinimized)
        else:
            self.setWindowState(QtCore.Qt.WindowNoState)
        self.raise_()
        self.activateWindow()

    def on_evaluate_js(self, script, uuid):
        def return_result(result_):
            result = BrowserView._convert_string(result_)
            uuid_ = BrowserView._convert_string(uuid)

            js_result = self._js_results.get(uuid_)
            if js_result is None:  # the window was closed and the caller has stopped waiting
                return

            if js_result['parse_json'] and result:
                try:
                    js_result['result'] = json.loads(result)
                except Exception:
                    logger.exception('Failed to parse JSON: %s', result)
                    js_result['result'] = result
            else:
                js_result['result'] = result

            js_result['semaphore'].release()

        try:  # < Qt5.6
            if _qt6:
                self.webview.page().runJavaScript(script, 0, return_result)
            else:
                self.webview.page().runJavaScript(script, return_result)
        except TypeError:
            # Some PySide2 & PySide6 versions raise TypeError when a Python
            # callable is passed as the result callback. Fire the script
            # without one, and unblock the waiting caller with no result
            # instead of leaving it blocked on the semaphore forever.
            self.webview.page().runJavaScript(script)
            return_result(None)
        except AttributeError:
            result = self.webview.page().mainFrame().evaluateJavaScript(script)
            return_result(result)
        except Exception as e:
            logger.exception(e)

    def on_loading_changed(self, info):
        if (
            len(self.pywebview_window.events.response_received) == 0
            or info.status() == info.LoadStatus.LoadStartedStatus
            or info.errorDomain() != info.ErrorDomain.HttpStatusCodeDomain
            or not info.url().scheme().startswith('http')
            or not hasattr(info, 'responseHeaders')
        ):
            return

        headers = {}
        for key, value in info.responseHeaders().items():
            values = value if isinstance(value, list) else [value]
            headers[key.data().decode('utf-8')] = ', '.join(
                v.data().decode('utf-8') for v in values
            )

        response = Response(info.url().toString(), info.errorCode(), headers)
        self.pywebview_window.events.response_received.set(response)

    def on_load_finished(self):
        if self.uid == 'web_inspector':
            return

        self._set_js_api()

        if _state['debug'] and settings['OPEN_DEVTOOLS_IN_DEBUG']:
            self.webview.show_inspector()

    def on_download_requested(self, download):
        # The profile can be shared between windows, so handle only downloads of this window
        if hasattr(download, 'page') and download.page() != self.webview.page():
            return

        if not settings['ALLOW_DOWNLOADS']:
            log_blocked_download()
            return

        old_path = download.url().path()
        suffix = QtCore.QFileInfo(old_path).suffix()
        path, _ = QFileDialog.getSaveFileName(
            self, self.localization['global.saveFile'], old_path, '*.' + suffix
        )
        if path:
            download.setPath(path)
            download.accept()

    def set_title(self, title):
        self.set_title_trigger.emit(title)

    def get_cookies(self):
        # The cookie list holds the cookies of all websites, and of all windows when they share
        # a profile, so return only the cookies sent to the current page
        url = self.get_current_url()
        return [
            cookie
            for cookie in list(self.cookies.values())
            if any(
                cookie_matches_url(morsel['domain'], morsel['path'], url, bool(morsel['secure']))
                for morsel in cookie.values()
            )
        ]

    def clear_cookies(self):
        self.cookies.clear()
        # The cookie store must only be used from the GUI thread
        self.clear_cookies_trigger.emit()

    def on_clear_cookies(self):
        self.profile.cookieStore().deleteAllCookies()

    def on_clear_data(self, data, semaphore):
        WebsiteData = webview.WebsiteData
        pending = 1  # Released below once every profile has started clearing

        def on_done():
            nonlocal pending
            pending -= 1
            if pending == 0:
                semaphore.release()

        def wait_for_cache(profile):
            def on_cache_cleared():
                profile.clearHttpCacheCompleted.disconnect(on_cache_cleared)
                on_done()

            profile.clearHttpCacheCompleted.connect(on_cache_cleared)

        try:
            # Windows have their own profile, except in private mode on Qt 6, where they share one
            profiles = []
            for i in BrowserView.instances.values():
                if i.profile not in profiles:
                    profiles.append(i.profile)

            for profile in profiles:
                # deleteAllCookies() reports no completion
                if data & WebsiteData.COOKIES:
                    profile.cookieStore().deleteAllCookies()
                if data & WebsiteData.CACHE:
                    # Qt 6.7 and newer report when the cache is cleared. QtWebEngine then resets
                    # the network context of the profile, so open pages cannot load anything until
                    # they are reloaded (ProfileIODataQt::clearHttpCache in Qt 5.15 and 6).
                    if hasattr(profile, 'clearHttpCacheCompleted'):
                        pending += 1
                        wait_for_cache(profile)
                    else:
                        # Older versions report no completion. A page load started before the
                        # reset can hang, so give the clearing a moment to finish.
                        pending += 1
                        QtCore.QTimer.singleShot(1000, on_done)
                    profile.clearHttpCache()

            if data & WebsiteData.COOKIES:
                for i in BrowserView.instances.values():
                    i.cookies.clear()
        except Exception:
            logger.exception('Failed to clear website data')
        finally:
            on_done()

    def get_current_url(self):
        if self._is_closed:
            return None

        self.current_url_trigger.emit()
        _wait(self._current_url_semaphore)

        return self._current_url

    def load_url(self, url):
        self.load_url_trigger.emit(url)

    def load_html(self, content, base_uri):
        self.html_trigger.emit(content, base_uri)

    def show_alert(self, message):
        """
        Show a page's alert as plain text, one at a time and outside the bridge call, so a page
        cannot render links or stack nested modal dialogs.
        """
        if self._alert_open:
            return
        self._alert_open = True

        def show():
            try:
                box = QMessageBox(QMessageBox.Information, 'Message', message, QMessageBox.Ok, self)
                box.setTextFormat(QtCore.Qt.PlainText)
                box.exec_()
            finally:
                self._alert_open = False

        QtCore.QTimer.singleShot(0, show)

    def create_confirmation_dialog(self, title, message):
        result_semaphore = Semaphore(0)
        unique_id = uuid1().hex
        self._confirmation_dialog_results[unique_id] = {
            'semaphore': result_semaphore,
            'result': None,
        }

        self.confirmation_dialog_trigger.emit(title, message, unique_id)
        _wait(result_semaphore)

        result = self._confirmation_dialog_results[unique_id]['result']
        del self._confirmation_dialog_results[unique_id]

        return result

    def create_file_dialog(
        self, dialog_type, directory, allow_multiple, save_filename, file_filter
    ):
        self.file_dialog_trigger.emit(
            dialog_type, directory, allow_multiple, save_filename, file_filter
        )
        _wait(self._file_name_semaphore)

        if dialog_type == FileDialog.FOLDER:
            file_names = (self._file_name,)
        elif dialog_type == FileDialog.SAVE or not allow_multiple:
            file_names = (self._file_name[0],)
        else:
            file_names = tuple(self._file_name[0])

        # Check if we got an empty tuple, or a tuple with empty string
        if len(file_names) == 0 or len(file_names[0]) == 0:
            return None
        else:
            return file_names

    def hide_(self):
        self.hide_trigger.emit()

    def show_(self):
        self.show_trigger.emit()

    def destroy_(self):
        self.destroy_trigger.emit()

    def toggle_fullscreen(self):
        self.fullscreen_trigger.emit()

    def resize_(self, width, height, fix_point):
        self.window_size_trigger.emit(width, height, fix_point)

    def move_window(self, x, y):
        self.window_move_trigger.emit(x, y)

    def maximize(self):
        self.window_maximize_trigger.emit()

    def minimize(self):
        self.window_minimize_trigger.emit()

    def restore(self):
        self.window_restore_trigger.emit()

    def set_on_top(self, top):
        self.on_top_trigger.emit(top)

    def evaluate_js(self, script, parse_json):
        result_semaphore = Semaphore(0)
        unique_id = uuid1().hex
        self._js_results[unique_id] = {
            'semaphore': result_semaphore,
            'result': '',
            'parse_json': parse_json,
        }

        self.evaluate_js_trigger.emit(script, unique_id)
        # a result registered after the window closed was not released by closeEvent
        if not self._is_closed:
            _wait(result_semaphore)

        result = deepcopy(self._js_results[unique_id]['result'])
        del self._js_results[unique_id]

        return result

    def _set_js_api(self):
        def _register_window_object():
            frame.addToJavaScriptWindowObject('external', self.js_bridge)

        if is_webengine:
            qwebchannel_js = QtCore.QFile('://qtwebchannel/qwebchannel.js')
            if qwebchannel_js.open(QtCore.QFile.ReadOnly):
                source = bytes(qwebchannel_js.readAll()).decode('utf-8')
                self.webview.page().runJavaScript(source)
                qwebchannel_js.close()
        else:
            frame = self.webview.page().mainFrame()
            _register_window_object()

        inject_pywebview(renderer, self.js_bridge.window, self.webview.url().toString())

    @staticmethod
    def _convert_string(result):
        if isinstance(result, QJsonValue):
            return None if result.isNull() else result.toString()
        else:
            return result

    @staticmethod
    def _get_debug_port():
        """
        Check if default debug port 8228 is available,
        increment it by 1 until a port is available.
        :return: port: str
        """
        port_available = False
        port = 8228

        while not port_available:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.bind(('localhost', port))
                port_available = True
            except Exception as e:
                port_available = False
                logger.warning(f'Port {port} is in use: {e}')
                port += 1
            finally:
                sock.close()

        return str(port)

    @staticmethod
    # Receive func from subthread and execute it on the main thread
    def on_create_window(func):
        func()


def setup_app():
    global _app
    if settings['IGNORE_SSL_ERRORS']:
        environ_append('QTWEBENGINE_CHROMIUM_FLAGS', '--ignore-certificate-errors')
    if settings['REMOTE_DEBUGGING_PORT']:
        environ_append(
            'QTWEBENGINE_CHROMIUM_FLAGS',
            f'--remote-debugging-port={settings["REMOTE_DEBUGGING_PORT"]}',
        )
    _app = _get_app()


def _release_unused_profiles():
    for profile, page in list(_profiles_in_use.items()):
        if not isalive(page):
            del _profiles_in_use[profile]


def create_window(window):
    def _create():
        browser = BrowserView(window)
        browser.installEventFilter(browser)

        if window.menu or _app_menu:
            menu = window.menu or _state['menu']
            window_menubar = browser.menuBar()
            create_menu(menu, window_menubar)

        _main_window_created.set()

        if window.fullscreen:
            # Going fullscreen in the constructor is undone by positioning and showing the window
            browser.on_fullscreen()
        elif window.maximized:
            browser.showMaximized()
        elif window.minimized:
            # showMinimized does not work on start without showNormal first
            # looks like a bug in QT
            browser.showNormal()
            browser.showMinimized()
        elif not window.hidden:
            browser.show()
        elif window.hidden:
            browser.pywebview_window.events.shown.set()

    if window.uid == 'master':
        global _app, _app_menu
        if _state['menu']:
            _app_menu = QMenuBar()
            _app_menu.setNativeMenuBar(False)
            create_menu(_state['menu'], _app_menu)
        else:
            _app_menu = None

        _app = _get_app()

        signal.signal(signal.SIGINT, _sigint_handler)

        # Create a timer to periodically allow the Python interpreter to run
        # This enables the signal handler to be called even when the Qt event loop is running
        # The timer just calls a no-op function to trigger Python execution
        timer = QtCore.QTimer()
        timer.start(500)
        timer.timeout.connect(lambda: None)

        _create()
        _app.exec_()
        # Delete pages scheduled with deleteLater() before their profiles are released
        _app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        _release_unused_profiles()
    else:
        _main_window_created.wait()
        i = list(BrowserView.instances.values())[0]  # arbitrary instance
        i.create_window_trigger.emit(_create)


def set_title(title, uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.set_title(title)


def clear_cookies(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.clear_cookies()


def clear_data(data):
    if not is_webengine:
        logger.warning('clear_data() is not supported with QtWebKit')
        return

    if data & webview.WebsiteData.STORAGE:
        logger.warning('Qt cannot remove web storage. WebsiteData.STORAGE is ignored.')

    i = next(iter(BrowserView.instances.values()), None)
    if i is None:
        return

    semaphore = Semaphore(0)
    # Registered before the closed check, so that a window closing in between releases it. The
    # window releases it when it closes, which can stop the event loop before the clearing ends.
    i._pending_clears.add(semaphore)
    try:
        if not i._is_closed:
            i.clear_data_trigger.emit(data, semaphore)
            _wait(semaphore)
    finally:
        i._pending_clears.discard(semaphore)


def get_cookies(uid):
    i = BrowserView.instances.get(uid)
    if i:
        return i.get_cookies()


def get_current_url(uid):
    i = BrowserView.instances.get(uid)
    if i:
        return i.get_current_url()


def load_url(url, uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.load_url(url)


def load_html(content, base_uri, uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.load_html(content, base_uri)


def create_menu(app_menu_list, menubar):
    """
    Create the menu bar for the application for the provided QMenuBar object. Menu can be either a global
    application menu or a window-specific menu.

    Args:
        app_menu_list ([webview.menu.Menu])
        menubar (QMenuBar)
    """

    def run_action(func):
        Thread(target=func).start()

    def create_submenu(title, line_items, supermenu):
        m = supermenu.addMenu(title)
        BrowserView.global_menubar_other_objects.append(m)
        for menu_line_item in line_items:
            if isinstance(menu_line_item, MenuSeparator):
                m.addSeparator()
            elif isinstance(menu_line_item, MenuAction):
                new_action = QAction(menu_line_item.title)
                func = copy(menu_line_item.function)
                new_action.triggered.connect(partial(run_action, func))
                m.addAction(new_action)
                BrowserView.global_menubar_other_objects.append(new_action)
            elif isinstance(menu_line_item, Menu):
                create_submenu(menu_line_item.title, menu_line_item.items, m)

        return m

    for app_menu in app_menu_list:
        # Ignore '__app__' menus (macOS-only feature)
        if app_menu.title == '__app__':
            continue
        menu = create_submenu(app_menu.title, app_menu.items, menubar)
        menubar.addMenu(menu)


def get_active_window():
    active_window = None
    try:
        active_window = _app.activeWindow()
    except Exception as e:
        logger.warning(f'Failed to get active window: {e}')
        return None

    if active_window:
        return active_window.pywebview_window

    return None


def destroy_window(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.destroy_()


def hide(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.hide_()


def show(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.show_()


def maximize(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.maximize()


def minimize(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.minimize()


def restore(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.restore()


def toggle_fullscreen(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.toggle_fullscreen()


def set_on_top(uid, top):
    i = BrowserView.instances.get(uid)
    if i:
        i.set_on_top(top)


def resize(width, height, uid, fix_point):
    i = BrowserView.instances.get(uid)
    if i:
        i.resize_(width, height, fix_point)


def move(x, y, uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.move_window(x, y)


def create_confirmation_dialog(title, message, uid):
    i = BrowserView.instances.get(uid)
    if i:
        return i.create_confirmation_dialog(title, message)


def create_file_dialog(dialog_type, directory, allow_multiple, save_filename, file_types, uid):
    # Create a file filter by parsing allowed file types
    file_types = [s.replace(';', ' ') for s in file_types]
    file_filter = ';;'.join(file_types)

    i = BrowserView.instances.get(uid)
    if i:
        return i.create_file_dialog(
            dialog_type, directory, allow_multiple, save_filename, file_filter
        )


def evaluate_js(script, uid, parse_json=True):
    i = BrowserView.instances.get(uid)
    if i:
        return i.evaluate_js(script, parse_json)


def get_position(uid):
    i = BrowserView.instances.get(uid)
    if i:
        position = i.geometry()
        return position.x(), position.y()
    else:
        return None, None


def get_size(uid):
    i = BrowserView.instances.get(uid)
    if i:
        return i.width(), i.height()
    else:
        return None, None


def get_screens():
    global _app
    _app = _get_app()
    screens = [
        Screen(
            s.geometry().x(),
            s.geometry().y(),
            s.geometry().width(),
            s.geometry().height(),
            s,
            s.devicePixelRatio(),
        )
        for s in _app.screens()
    ]

    return screens


def add_tls_cert(certfile):
    # QtWebEngine checks it in WebPage._allow_certificate; QtWebKit uses QSslConfiguration
    set_local_tls_cert(certfile)
    # Empty when Qt's own SSL backend is unavailable, e.g. Qt 5 built against OpenSSL 1.1 on a
    # system with OpenSSL 3; QtWebEngine does not need it
    loaded = QSslCertificate.fromPath(certfile)
    if not loaded:
        return
    config = QSslConfiguration.defaultConfiguration()
    certs = config.caCertificates()
    certs.append(loaded[0])
    config.setCaCertificates(certs)
    QSslConfiguration.setDefaultConfiguration(config)
