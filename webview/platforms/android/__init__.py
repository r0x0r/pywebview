import json
import logging
import os
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from threading import Lock, Semaphore, Thread
from urllib.parse import unquote, urlparse

from android.activity import _activity as activity  # noqa
from android.activity import bind as bind_activity  # noqa
from jnius import autoclass, cast

import webview
from webview import _state, settings
from webview.instance import handle_open_request
from webview.models import Request, Response
from webview.platforms.android.app import App
from webview.platforms.android.base import run_on_ui_thread
from webview.platforms.android.jclass import (
    AlertDialogBuilder,
    Context,
    CookieManager,
    DownloadManagerRequest,
    Environment,
    KeyEvent,
    PyJavascriptInterface,
    PyWebChromeClient,
    PyWebViewClient,
    Uri,
    View,
    WebStorage,
    WebView,
)
from webview.platforms.android.jinterface import (
    DownloadListener,
    EventCallbackWrapper,
    JsApiCallbackWrapper,
    KeyListener,
    RequestInterceptor,
    ValueCallback,
)
from webview.util import create_cookie, fire_quitting, inject_pywebview, js_bridge_call

logger = logging.getLogger('pywebview')

renderer = 'android-webkit'
app = None

Looper = autoclass('android.os.Looper')

# Held for the life of the process rather than fetched per call. pyjnius binds an
# instance method by writing the receiver onto the shared, class-level JavaMethod
# (see _ui_lock in base.py). With a temporary receiver, a concurrent call from
# another thread drops the only reference to it between binding and invoking, and
# the call aborts the process with "use of deleted global reference". With one
# receiver that never goes away, a concurrent rebind is harmless.
_main_looper = Looper.getMainLooper()


def _is_ui_thread() -> bool:
    return _main_looper.isCurrentThread()


# Every Java-facing proxy has to outlive the Python object that made it.
# pyjnius passes Java a bare pointer to the proxy's Python object and ties the
# proxy's JNI global reference to that object's lifetime, so collecting one
# leaves Java holding a dangling reference - and touching it aborts the process
# with "use of deleted global reference". Nothing here is ever dropped, since
# the backend cannot prove Java is done with a proxy: the request interceptor
# and the WebView's own threads outlive destroy(). One small entry per dismissed
# window is traded deliberately against aborting the process.
_retained_proxies: list = []

# evaluate_js() is the highest-frequency proxy site, so its ValueCallbacks are
# pooled rather than created per call - the WebView may still hold one after
# onReceiveValue has returned. The pool grows to the number of concurrent calls.
_value_callbacks: list = []
_value_callbacks_lock = Lock()


class BrowserView:
    def __init__(self, window):
        self.pywebview_window = window
        self.webview = None
        self.dialog = None
        self.pywebview_window.native = self
        self.is_fullscreen = False
        self._dismissed = False
        self._dismiss_lock = Lock()
        self.create_webview()

    @run_on_ui_thread
    def create_webview(self):
        def js_api_handler(func, params, id, token):
            source_url = None
            ready = Semaphore(0)

            @run_on_ui_thread
            def capture_source():
                nonlocal source_url
                try:
                    if self.webview is not None:
                        source_url = str(self.webview.getUrl() or '')
                finally:
                    ready.release()

            capture_source()
            ready.acquire()
            args = (self.pywebview_window, func, json.loads(params), id, token, source_url)
            if func == 'pywebviewAsyncCallback':
                Thread(target=js_bridge_call, args=args).start()
            else:
                js_bridge_call(*args)

        def chrome_callback(event, data):
            logger.debug('WebChromeClient event %s: %s', event, data)

        def webview_callback(event, data):
            if event == 'onPageStarted':
                self.pywebview_window._invalidate_js_api()
            elif event == 'onPageFinished':

                @run_on_ui_thread
                def _handle_page_finished():
                    try:
                        inject_pywebview(renderer, self.pywebview_window, str(data or ''))
                        # Get fresh CookieManager reference to avoid stale Java object references
                        cookie_manager = CookieManager.getInstance()
                        if not _state['private_mode']:
                            cookie_manager.setAcceptCookie(True)
                            cookie_manager.flush()
                        else:
                            cookie_manager.setAcceptCookie(False)
                    except Exception as e:
                        logger.error(f'Error handling page finished: {e}')

                _handle_page_finished()

            elif event == 'onCookiesReceived':
                try:
                    cookie_data = json.loads(data) if data else {}
                    # url = cookie_data.get('url', '')
                    cookies = cookie_data.get('cookies', [])
                    for cookie_string in cookies:
                        cookie = SimpleCookie()
                        cookie.load(cookie_string)
                        self._cookies.append(cookie)

                except Exception as e:
                    logger.error(f'Error parsing cookies: {e}')

        self._cookies = []
        self.webview = WebView(activity)
        webview_settings = self.webview.getSettings()
        webview_settings.setAllowFileAccessFromFileURLs(settings['ALLOW_FILE_URLS'])
        webview_settings.setJavaScriptEnabled(True)
        webview_settings.setUseWideViewPort(False)
        webview_settings.setLoadWithOverviewMode(True)
        webview_settings.setSupportZoom(self.pywebview_window.zoomable)
        webview_settings.setBuiltInZoomControls(False)
        webview_settings.setDomStorageEnabled(not _state['private_mode'])

        if _state['user_agent']:
            webview_settings.setUserAgentString(_state['user_agent'])

        self._webview_callback_wrapper = EventCallbackWrapper(webview_callback)
        self._webview_client = webview_client = PyWebViewClient()
        webview_client.setCallback(
            self._webview_callback_wrapper, _state['ssl'] or settings['IGNORE_SSL_ERRORS']
        )
        self._request_interceptor = RequestInterceptor(self._on_request, self._on_response)
        webview_client.setRequestInterceptor(self._request_interceptor)

        self.webview.setWebViewClient(webview_client)

        self._chrome_callback_wrapper = EventCallbackWrapper(chrome_callback)
        self._chrome_client = chrome_client = PyWebChromeClient()
        chrome_client.setCallback(self._chrome_callback_wrapper)
        self.webview.setWebChromeClient(chrome_client)

        self._js_api_callback_wrapper = JsApiCallbackWrapper(js_api_handler)
        self._js_interface = js_interface = PyJavascriptInterface()
        js_interface.setCallback(self._js_api_callback_wrapper)
        self.webview.addJavascriptInterface(js_interface, 'external')

        if settings['ALLOW_DOWNLOADS']:

            def _on_download_start(url, *_):
                context = activity.getApplicationContext()
                visibility = DownloadManagerRequest.VISIBILITY_VISIBLE_NOTIFY_COMPLETED
                dir_type = Environment.DIRECTORY_DOWNLOADS
                uri = Uri.parse(url)
                filepath = uri.getLastPathSegment()
                request = DownloadManagerRequest(uri)
                request.setNotificationVisibility(visibility)
                request.setDestinationInExternalFilesDir(context, dir_type, filepath)
                dm = cast(
                    'android.app.DownloadManager',
                    activity.getSystemService(Context.DOWNLOAD_SERVICE),
                )
                dm.enqueue(request)

            self._download_listener = DownloadListener(_on_download_start)
            self.webview.setDownloadListener(self._download_listener)

        self._key_listener = KeyListener(self._back_pressed)
        self.webview.setOnKeyListener(self._key_listener)
        self.pywebview_window.events.before_show.set()

        # CookieManager is a process-wide singleton, so a private-mode window
        # leaves cookies switched off for every window that follows it. Set
        # before the first request, not on page finished, which is too late.
        CookieManager.getInstance().setAcceptCookie(not _state['private_mode'])

        if self.pywebview_window.real_url:
            self.webview.loadUrl(self.pywebview_window.real_url)
        elif self.pywebview_window.html:
            self.webview.loadDataWithBaseURL(
                None, self.pywebview_window.html, 'text/html', 'UTF-8', None
            )

        if self.pywebview_window.fullscreen:
            toggle_fullscreen(self.pywebview_window)

        self.pywebview_window.events.shown.set()
        activity.setContentView(self.webview)

    def _on_request(self, url: str, method: str, headers_json: str):
        headers = json.loads(headers_json) if headers_json else {}
        original_headers = headers.copy()

        request = Request(url, method, headers)
        if self.pywebview_window.events.request_sent.set(request):
            self.pywebview_window._cancel_load(url)
            # Matches PyWebViewClient.CANCEL_REQUEST
            return 'pywebview:cancel'

        if request.headers != original_headers:
            logger.debug(
                'Request headers mutated. Original: %s, Mutated: %s',
                original_headers,
                request.headers,
            )

            return json.dumps(request.headers)

        return None

    def _on_response(self, url: str, status_code: int, headers_json: str):
        headers = json.loads(headers_json) if headers_json else {}

        response = Response(url, status_code, headers)
        self.pywebview_window.events.response_received.set(response)

    def dismiss(self):
        # destroy() and the activity's onActivityDestroyed can both land here,
        # on different threads. Unguarded, both can read False before either
        # writes True and queue a teardown each, the second running against a
        # view the first has already destroyed.
        with self._dismiss_lock:
            if self._dismissed:
                return

            self._dismissed = True

        # Both of these have to happen before _dismiss() is queued. It runs on
        # the UI thread, while stop() goes straight on to close the event loop,
        # so start() can return to the caller before the queued work has run.
        #
        # Otherwise a destroyed window stays in the list and start() relaunches
        # it instead of the window created next. Looked up through the module,
        # since the test suite reloads webview between tests without reloading
        # the backend.
        if self.pywebview_window in webview.windows:
            webview.windows.remove(self.pywebview_window)

        # destroy() reaches here without passing through the back button or the
        # quit dialog, which set this themselves. set() re-runs its handlers, so
        # it needs the guard rather than being called unconditionally.
        if not self.pywebview_window.events.closed.is_set():
            self.pywebview_window.events.closed.set()

        # _dismiss() runs after app.run() has returned and create_window() has
        # cleared the module global, so bind the app instance now.
        current_app = app

        @run_on_ui_thread
        def _dismiss():
            # Before any Java call that could raise. These are retained rather
            # than dropped - the request interceptor in particular is called
            # from a WebView background thread that destroy() does not
            # synchronise with - and a teardown below throwing would otherwise
            # skip the retention and drop them along with the view, handing Java
            # a dangling pointer. See _retained_proxies.
            _retained_proxies.extend(
                getattr(self, name, None)
                for name in (
                    '_js_interface',
                    '_webview_client',
                    '_webview_callback_wrapper',
                    '_chrome_callback_wrapper',
                    '_chrome_client',
                    '_js_api_callback_wrapper',
                    '_request_interceptor',
                    '_download_listener',
                    '_key_listener',
                )
            )

            try:
                if _state['private_mode']:
                    self.webview.clearHistory()
                    self.webview.clearCache(True)
                    self.webview.clearFormData()

                if hasattr(self, '_js_interface') and self._js_interface:
                    self.webview.removeJavascriptInterface('external')

                if hasattr(self, '_webview_client') and self._webview_client:
                    self._webview_client.destroy()

                self.webview.destroy()
                self.webview = None
            except Exception as e:
                logger.error(f'Error during dismiss: {e}')
            finally:
                if current_app is not None:
                    current_app.stop()

        _dismiss()

    def _quit_confirmation(self):
        # Arity has to match the Java functional interface pyjnius wraps these
        # into: onClick(dialog, which), onCancel(dialog).
        def on_cancel_button(dialog, which):
            self.dialog = None

        def on_cancel_dialog(dialog):
            self.dialog = None

        def on_quit(dialog, which):
            self.dialog = None
            if fire_quitting(self.pywebview_window):
                return
            self.pywebview_window.events.closed.set()
            app.stop()

        if self.dialog:
            return

        String = autoclass('java.lang.String')
        message = String(self.pywebview_window.localization['global.quitConfirmation'])
        quit_msg = String(self.pywebview_window.localization['global.quit'])
        cancel_msg = String(self.pywebview_window.localization['global.cancel'])

        self.dialog = (
            AlertDialogBuilder(activity)
            .setMessage(message)
            .setPositiveButton(quit_msg, on_quit)
            .setNegativeButton(cancel_msg, on_cancel_button)
            .setOnCancelListener(on_cancel_dialog)
            .show()
        )

    @run_on_ui_thread
    def close(self):
        """Close the window as the user would, with closing and the close confirmation."""
        # The app may have been replaced since the call was queued
        if app is None or app.view is not self:
            return

        if self.pywebview_window.events.closing.set():
            return

        if self.pywebview_window.confirm_close:
            self._quit_confirmation()
        elif not fire_quitting(self.pywebview_window):
            app.stop()

    def _back_pressed(self, v, key_code, event):
        if not (event.getAction() == KeyEvent.ACTION_DOWN and key_code == KeyEvent.KEYCODE_BACK):
            return False
        elif self.webview.canGoBack():
            self.webview.goBack()
        elif self.pywebview_window.events.closing.set():
            pass
        elif self.pywebview_window.confirm_close:
            self._quit_confirmation()
        else:
            # Moves the app to the background, which does not quit it, so quitting is not fired
            app.pause()
            self.pywebview_window.events.closed.set()
        return True

    def get_size(self):
        lock = Semaphore(0)
        size = None, None

        @run_on_ui_thread
        def _get_size():
            nonlocal size
            try:
                size = self.webview.getWidth(), self.webview.getHeight()
            except Exception as e:
                logger.error(f'Error getting size: {e}')
            finally:
                # Without the finally, self.webview being None once the view is
                # dismissed leaves the caller blocked forever.
                lock.release()

        _get_size()
        lock.acquire()

        return size

    def get_url(self):
        lock = Semaphore(0)
        url = None

        @run_on_ui_thread
        def _get_url():
            nonlocal url
            try:
                url = self.webview.getUrl()
            except Exception as e:
                logger.error(f'Error getting url: {e}')
            finally:
                lock.release()

        _get_url()
        lock.acquire()

        return url

    @run_on_ui_thread
    def load_url(self, url):
        self.webview.loadUrl(url)

    @run_on_ui_thread
    def load_data_with_base_url(self, base_uri, html_content):
        self.webview.loadDataWithBaseURL(base_uri, html_content, 'text/html', 'UTF-8', None)


class AndroidApp(App):
    def __init__(self, window):
        self.window = window
        self.first_show = True
        super().__init__()

        self.register_event_type('on_create')
        self.register_event_type('on_destroy')
        self.register_event_type('on_pause')
        self.register_event_type('on_resume')
        self.register_event_type('on_start')
        self.register_event_type('on_stop')

    def build_view(self):
        self.view = BrowserView(self.window)
        return self.view

    def on_pause(self, _):
        self.view.webview.pauseTimers()
        self.view.webview.onPause()

        logger.debug('pausing initiated')

    def on_resume(self, _):
        self.view.webview.onResume()
        self.view.webview.resumeTimers()

    def on_create(self, activity, saved_instance_state):
        """Event handler for the `on_create` event which is fired after
        initialization (after build() has been called) but before the
        application has started running.
        """

    def on_destroy(self, _):
        self.view.dismiss()

    def on_start(self, activity):
        """Event handler for the `on_start` event which is fired when the
        application is becoming visible to the user.
        """

    def on_stop(self, activity):
        """Event handler for the `on_stop` event which is fired when the
        application is no longer visible to the user.
        """


def create_file_dialog(*_):
    logger.warning('Creating file dialogs is not supported on Android')


def create_confirmation_dialog(title, message, _):
    logger.warning('Creating confirmation dialogs is not supported on Android')
    return False


_ACTION_VIEW = 'android.intent.action.VIEW'
_DISPLAY_NAME = '_display_name'  # OpenableColumns.DISPLAY_NAME
# One worker handles the intents, so that they are delivered in the order they arrive
_intent_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='pywebview-intent')
# Held while an intent is delivered and while the app is cleared, so that an intent of an app
# that has stopped is not delivered to the app that replaces it
_app_lock = Lock()
_new_intent_bound = False
_launch_intent_handled = False


def _copy_content_uri(uri):
    """Copy a content:// document into the cache directory and return its path."""
    resolver = activity.getContentResolver()
    name = None
    cursor = resolver.query(uri, None, None, None, None)

    if cursor is not None:
        try:
            index = cursor.getColumnIndex(_DISPLAY_NAME)
            if index >= 0 and cursor.moveToFirst():
                name = cursor.getString(index)
        finally:
            cursor.close()

    name = os.path.basename(name or uri.getLastPathSegment() or '') or 'document'

    with os.fdopen(resolver.openFileDescriptor(uri, 'r').detachFd(), 'rb') as source:
        # A directory per document, so that documents with the same name do not overwrite each other
        directory = tempfile.mkdtemp(dir=activity.getCacheDir().getAbsolutePath())
        path = os.path.join(directory, name)

        with open(path, 'wb') as target:
            shutil.copyfileobj(source, target)

    return path


def _open_intent(intent, owner):
    """
    Fire events.started with the document or URL an ACTION_VIEW intent opens, if the app that
    received the intent is still running.
    """
    if intent is None or intent.getAction() != _ACTION_VIEW or not intent.getDataString():
        return

    if app is not owner:
        return

    url = intent.getDataString()
    scheme = urlparse(url).scheme
    files, urls = [], []

    try:
        if scheme == 'file':
            files.append(unquote(urlparse(url).path))
        elif scheme == 'content':
            files.append(_copy_content_uri(intent.getData()))
        else:
            urls.append(url)
    except Exception:
        logger.exception(f'Failed to open {url}')
        return

    with _app_lock:
        if app is owner:
            handle_open_request(files, urls)
            return

    # The app stopped while the document was copied
    if scheme == 'content':
        shutil.rmtree(os.path.dirname(files[0]), ignore_errors=True)


def _on_new_intent(intent):
    if app:
        _intent_executor.submit(_open_intent, intent, app)


def create_window(window):
    global app, _new_intent_bound, _launch_intent_handled

    if app:
        logger.error('Multiple windows are not supported on Android')
        return

    app = AndroidApp(window)

    # Documents opened from other apps arrive as ACTION_VIEW intents: the launch intent at
    # startup, and onNewIntent while the app is running (singleTask launch mode).
    if not _new_intent_bound:
        _new_intent_bound = True
        bind_activity(on_new_intent=_on_new_intent)

    if not _launch_intent_handled:
        _launch_intent_handled = True
        _intent_executor.submit(_open_intent, activity.getIntent(), app)

    try:
        app.run()
    finally:
        # run() blocks until the event loop closes. Without clearing the global
        # the guard above latches forever.
        with _app_lock:
            app = None


def setup_app():
    pass


def load_url(url, _):
    app.view._cookies = []
    app.view.load_url(url)


def load_html(html_content, base_uri, _):
    app.view._cookies = []
    app.view.load_data_with_base_url(base_uri, html_content)


def _noop(_):
    pass


def _acquire_value_callback(on_receive_value):
    """Take a ValueCallback proxy from the pool, or make one if it is empty."""
    with _value_callbacks_lock:
        callback = _value_callbacks.pop() if _value_callbacks else ValueCallback(_noop)

    callback.on_receive_value = on_receive_value
    return callback


def _release_value_callback(callback):
    callback.on_receive_value = _noop

    with _value_callbacks_lock:
        _value_callbacks.append(callback)


def evaluate_js(js_code, _, parse_json=True):
    def callback(result):
        nonlocal js_result
        try:
            # The result is double-encoded in Android, once by the WebView and once pywebview's stringify
            js_result = json.loads(result) if result else result
            js_result = json.loads(js_result) if parse_json and js_result else js_result
        except Exception as e:
            logger.exception(f'Error parsing result: {js_result}. Type: {type(js_result)}\n{e}')
        finally:
            # Not returned to the pool here: this function is the upcall
            # through that proxy. The caller does it once the call has unwound.
            lock.release()

    @run_on_ui_thread
    def _evaluate_js():
        nonlocal value_callback
        try:
            value_callback = _acquire_value_callback(callback)
            app.view.webview.evaluateJavascript(js_code, value_callback)
        except Exception as e:
            logger.error(f'Error evaluating JavaScript: {e}')
            if value_callback is not None:
                # The WebView may have taken it before throwing, so it cannot
                # go back into the pool where a later call would rebind it.
                _retained_proxies.append(value_callback)
                value_callback = None
            lock.release()

    lock = Semaphore(0)
    js_result = None
    value_callback = None

    if _is_ui_thread():
        # The result is delivered later on this same thread, and Android offers no way to run the
        # Looper while waiting for it. run_js() does not need the result, so it can start the
        # script directly, without a callback.
        if parse_json:
            raise RuntimeError(
                'evaluate_js() cannot be called from the UI thread on Android. '
                'Call it from another thread or use run_js().'
            )
        app.view.webview.evaluateJavascript(js_code, None)
        return None

    _evaluate_js()
    lock.acquire()

    if value_callback is not None:
        _release_value_callback(value_callback)

    return js_result


def _remove_all_cookies():
    def callback(_removed):
        lock.release()

    @run_on_ui_thread
    def _clear_cookies():
        try:
            # Deliberately not taken from the pool: on the timeout path below,
            # clear_cookies() has already returned and could not take it back,
            # so Java would be left holding a proxy nothing references. Retain
            # it before the call that hands it over, not after.
            value_callback = ValueCallback(callback)
            _retained_proxies.append(value_callback)
            CookieManager.getInstance().removeAllCookies(value_callback)
        except Exception as e:
            logger.error(f'Error clearing cookies: {e}')
            lock.release()

    lock = Semaphore(0)

    app.view._cookies = []
    _clear_cookies()

    # removeAllCookies() only queues the deletion, so waiting for the callback
    # is what makes a following get_cookies() see the cleared store.
    if not lock.acquire(timeout=5):
        logger.error('Timed out waiting for cookies to be cleared')


def clear_data(data):
    if _is_ui_thread():
        # The removal completes on the UI thread, which waiting here would block
        raise RuntimeError(
            'clear_data() cannot be called from the UI thread on Android. '
            'Call it from another thread.'
        )

    WebsiteData = webview.WebsiteData
    if data & WebsiteData.COOKIES:
        _remove_all_cookies()

    if not data & (WebsiteData.CACHE | WebsiteData.STORAGE):
        return

    @run_on_ui_thread
    def _clear_data():
        try:
            if data & WebsiteData.CACHE and app.view.webview:
                # The cache is shared by all WebViews of the application
                app.view.webview.clearCache(True)
            if data & WebsiteData.STORAGE:
                WebStorage.getInstance().deleteAllData()
        except Exception:
            logger.exception('Error clearing website data')
        finally:
            lock.release()

    lock = Semaphore(0)
    _clear_data()

    if not lock.acquire(timeout=5):
        logger.error('Timed out waiting for website data to be cleared')


def clear_cookies(_):
    if _is_ui_thread():
        raise RuntimeError(
            'clear_cookies() cannot be called from the UI thread on Android. '
            'Call it from another thread.'
        )

    url = app.view.get_url()
    app.view._cookies = []
    if not url:
        return

    # The cookies that get_cookies() returns
    names = [pair.split('=', 1)[0].strip() for pair in _get_cookie_string(url).split(';')]
    names = [name for name in names if name]
    if not names:
        return

    parsed_url = urlparse(url)
    host = parsed_url.hostname
    # Cookies named __Secure- or __Host- can only be overwritten by a Secure cookie
    secure = '; Secure' if parsed_url.scheme == 'https' else ''
    # Without a Path attribute, a cookie gets the directory of the page as its path
    attributes = ['', f'; Domain={host}']
    for path in sorted({'/', parsed_url.path or '/'}):
        attributes += [f'; Path={path}', f'; Path={path}; Domain={host}']

    @run_on_ui_thread
    def _expire_cookies():
        # CookieManager cannot delete the cookies of one website, so overwrite them with expired
        # cookies. This misses cookies set for a parent domain or for a path other than /, the
        # directory of the page and the page's own path.
        try:
            cookie_manager = CookieManager.getInstance()
            for name in names:
                for attribute in attributes:
                    cookie_manager.setCookie(url, f'{name}=; Max-Age=0{attribute}{secure}')
            cookie_manager.flush()
        except Exception:
            logger.exception('Error clearing cookies')
        finally:
            lock.release()

    lock = Semaphore(0)
    _expire_cookies()

    if not lock.acquire(timeout=5):
        logger.error('Timed out waiting for cookies to be cleared')


def _get_cookie_string(url):
    lock = Semaphore(0)
    cookie_string = ''

    # CookieManager is used from the UI thread only, as in the rest of this module
    @run_on_ui_thread
    def _get_cookie():
        nonlocal cookie_string
        try:
            cookie_string = CookieManager.getInstance().getCookie(url) or ''
        except Exception as e:
            logger.error(f'Error getting cookies: {e}')
        finally:
            lock.release()

    _get_cookie()
    lock.acquire()
    return cookie_string


def get_cookies(_):
    if _is_ui_thread():
        raise RuntimeError(
            'get_cookies() cannot be called from the UI thread on Android. '
            'Call it from another thread.'
        )

    cookies = app.view._cookies

    try:
        current_url = app.view.get_url()
        # Unlike document.cookie, CookieManager also returns HttpOnly cookies.
        cookie_string = _get_cookie_string(current_url)

        # Parse URL once outside the loop to avoid repeated parsing
        parsed_url = urlparse(current_url)
        domain = parsed_url.netloc
        is_secure = current_url.startswith('https')

        # Parse the cookie string into individual cookies
        for cookie_pair in cookie_string.split(';'):
            cookie_pair = cookie_pair.strip()
            if '=' in cookie_pair:
                name, value = cookie_pair.split('=', 1)
                name = name.strip()

                existing_cookie = next((c for c in cookies if name in c), None)

                if existing_cookie and existing_cookie[name].value == value.strip():
                    # If the cookie already exists, skip it
                    continue

                cookie_dict = {
                    'name': name,
                    'expires': None,  # Android does not provide expiration in getCookie
                    'value': value.strip(),
                    'domain': domain,
                    'path': '/',
                    'secure': is_secure,
                    'httponly': False,
                }

                cookies.append(create_cookie(cookie_dict))
    except Exception as e:
        logger.exception(f'Error getting cookies: {e}')

    return cookies


def get_current_url(_):
    lock = Semaphore(0)
    url = None

    @run_on_ui_thread
    def _get_current_url():
        nonlocal url
        try:
            url = app.view.get_url()
        except Exception as e:
            logger.error(f'Error getting current URL: {e}')
        finally:
            lock.release()

    _get_current_url()
    lock.acquire()
    return url


def get_screens():
    logger.warning('Screen information is not supported on Android')
    return []


def get_size(_):
    return app.view.get_size()


def get_position(_):
    return (0, 0)


def show(_):
    logger.warning('Showing window is not supported on Android')


def hide(_):
    app.pause()


def maximize(_):
    logger.warning('Maximizing window is not supported on Android')


def minimize(_):
    app.pause()


def move(x, y, _):
    logger.warning('Moving window is not supported on Android')


def restore(_):
    logger.warning('Restoring window is not supported on Android')


def resize(width, height, _, fix_point):
    logger.warning('Resizing window is not supported on Android')


def destroy_window(uid):
    # A Window can outlive the app it belonged to: Android runs one window at a
    # time and a new one replaces a closed one. Without the uid check, destroy()
    # on a stale window would stop whichever app is current, and destroy() after
    # the last one closed would raise on None.
    if app is None or app.window.uid != uid:
        return

    app.view.close()


def set_title(title, _):
    logger.warning('Changing app title is not supported on Android')


def set_on_top(_, on_top):
    logger.warning('Always on top mode is not supported on Android')


@run_on_ui_thread
def toggle_fullscreen(_):
    is_fullscreen = app.view.is_fullscreen

    try:
        if not is_fullscreen:
            option = (
                View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
            )
            app.view.webview.setSystemUiVisibility(option)
            app.view.is_fullscreen = True
        else:
            option = View.SYSTEM_UI_FLAG_VISIBLE
            app.view.webview.setSystemUiVisibility(option)
            app.view.is_fullscreen = False
    except Exception as e:
        logger.error(f'Error toggling fullscreen: {e}')


def add_tls_cert(certfile):
    pass
