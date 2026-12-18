import atexit
import ctypes
import json
import logging
import shutil
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

from webview import _state
from webview import settings as webview_settings
from webview.dom import _dnd_state
from webview.models import Request, Response
from webview.platforms.win32 import start_drag
from webview.util import (
    DEFAULT_HTML,
    has_local_tls_cert,
    is_js_api_allowed,
    is_js_bridge_token_valid,
    is_local_tls_cert,
    js_bridge_call,
    log_blocked_download,
    open_external_url,
    pem_to_der,
)

logger = logging.getLogger('pywebview')

_OpenProcess = ctypes.windll.kernel32.OpenProcess
_OpenProcess.restype = wintypes.HANDLE
_OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]

_WaitForSingleObject = ctypes.windll.kernel32.WaitForSingleObject
_WaitForSingleObject.restype = wintypes.DWORD
_WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]

_CloseHandle = ctypes.windll.kernel32.CloseHandle
_CloseHandle.restype = wintypes.BOOL
_CloseHandle.argtypes = [wintypes.HANDLE]

# Shared, bounded pool for dispatching request_sent handlers off the WebView2
# resource-request callback. A raw thread per intercepted request would let
# an asset-heavy page spawn hundreds of simultaneous OS threads; this caps
# concurrency the same way a browser caps per-host connections.
_request_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix='pywebview-request')
atexit.register(_request_executor.shutdown, wait=False, cancel_futures=True)

# Returned by _compute_request_header_diff when a request_sent handler returns False
CANCEL_REQUEST = object()


class WebView2Core(ABC):
    """
    Framework-agnostic base for WebView2 backends (WinForms and WinUI3).

    Contains shared state and pure-Python logic. All .NET/WinRT calls are
    delegated to abstract methods implemented by each concrete subclass.
    """

    def __init__(self, window):
        self.pywebview_window = window
        # Set while a page's alert is shown; the backend's _show_alert clears it when it closes
        self._alert_open = False
        self._page_entered_fullscreen = False
        self.url = None
        self.ishtml = False
        self.html = DEFAULT_HTML
        self.user_data_folder: str | None = None

    def _sync_page_fullscreen(self, entering: bool):
        # Both hosts clear the flag when native fullscreen ends, even if the page
        # stays fullscreen. A later native entry then belongs to the application.
        if entering:
            if not self.form.is_fullscreen:
                self._page_entered_fullscreen = True
                self._toggle_page_fullscreen()
        elif self._page_entered_fullscreen:
            self._page_entered_fullscreen = False
            if self.form.is_fullscreen:
                self._toggle_page_fullscreen()

    def _toggle_page_fullscreen(self):
        self.form.toggle_fullscreen()

    def get_current_url(self):
        return self.url

    def _build_browser_args(self) -> str:
        """Build AdditionalBrowserArguments string from current webview settings."""
        args = '--disable-features=ElasticOverscroll'
        if webview_settings['ALLOW_FILE_URLS']:
            args += ' --allow-file-access-from-files'
        if webview_settings['REMOTE_DEBUGGING_PORT'] is not None:
            args += f' --remote-debugging-port={webview_settings["REMOTE_DEBUGGING_PORT"]}'
        return args

    def _should_ignore_ssl(self) -> bool:
        return has_local_tls_cert() or webview_settings['IGNORE_SSL_ERRORS']

    def _allow_certificate(self, get_pem, uri: str) -> bool:
        """
        Decide a certificate error. IGNORE_SSL_ERRORS accepts any certificate; ssl=True accepts
        only the local HTTP server's own. get_pem returns the server certificate as PEM text.
        """
        if webview_settings['IGNORE_SSL_ERRORS']:
            return True
        try:
            der = pem_to_der(get_pem())
        except Exception:
            logger.exception('Could not read the server certificate of %s', uri)
            return False
        if is_local_tls_cert(der):
            return True
        logger.error(
            'Rejected the certificate of %s: it is not the local HTTP server certificate%s',
            uri,
            '' if der else ' (no certificate was received)',
        )
        return False

    def _parse_hex_color(self, hex_color: str) -> tuple:
        c = hex_color.lstrip('#')
        if len(c) == 3:
            c = ''.join(channel * 2 for channel in c)
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)

    def _get_initial_load(self) -> tuple:
        """Return ('url'|'html'|'default', content) for the first navigation."""
        if self.pywebview_window.real_url:
            return 'url', self.pywebview_window.real_url
        elif self.pywebview_window.html:
            self.html = self.pywebview_window.html
            return 'html', self.pywebview_window.html
        return 'default', DEFAULT_HTML

    def _route_script_message(
        self, message_json: str, get_additional_objects, source_url: str | None = None
    ) -> None:
        """
        Route an incoming WebMessage to DnD, alert, console, or JS bridge.

        `get_additional_objects` is a callable rather than an already-fetched
        value: some WebView2 runtimes (including old ones, and arbitrary
        fixed ones selected via WEBVIEW2_RUNTIME_PATH) don't support the
        AdditionalObjects property, so it must only be accessed for the
        FilesDropped message that actually needs it, not eagerly for every
        message.
        """
        if message_json == '"FilesDropped"':
            if _dnd_state['num_listeners'] == 0:
                return
            additional_objects = get_additional_objects()
            if additional_objects is None:
                return
            _dnd_state['paths'] += self._extract_dropped_files(additional_objects)
            return

        message = json.loads(message_json)
        func_name, func_param, value_id = message[:3]
        token = message[3] if len(message) > 3 else ''
        func_param = json.loads(func_param)

        if func_name == 'console':
            if not is_js_bridge_token_valid(self.pywebview_window, token):
                return
            if source_url is not None and not is_js_api_allowed(self.pywebview_window, source_url):
                return

        # Alerts and window dragging are available on every page, without the JS API too
        if func_name == '_pywebviewAlert':
            # One alert at a time, so a page cannot stack nested modal dialogs
            if not self._alert_open:
                self._alert_open = True
                self._show_alert(str(func_param))
        elif func_name == 'pywebviewStartDrag':
            # As with pywebviewMoveWindow, only frameless windows are dragged from the page
            if self.pywebview_window.frameless:
                start_drag(self._drag_hwnd)
        elif func_name == 'console':
            print(func_param)
        else:
            js_bridge_call(
                self.pywebview_window, func_name, func_param, value_id, token, source_url
            )

    def _compute_request_header_diff(self, original: dict, uri: str, method: str):
        """
        Fire request_sent event and return (extra, missing) header diffs if changed.
        Returns None if headers are unchanged, or CANCEL_REQUEST if a handler returned False.

        HTTP header names are case-insensitive, so the diff is computed on
        lowercased names: a handler that only changes a header's casing (e.g.
        'User-Agent' -> 'user-agent') must re-set it under the new casing
        without also removing it, since WebView2 treats both spellings as the
        same header and a same-named remove-after-set would delete it.
        """
        request = Request(uri, method, dict(original))
        if self.pywebview_window.events.request_sent.set(request):
            self.pywebview_window._cancel_load(uri)
            return CANCEL_REQUEST
        if request.headers == original:
            return None

        original_by_lower = {k.lower(): (k, v) for k, v in original.items()}
        new_by_lower = {k.lower(): (k, v) for k, v in request.headers.items()}

        extra = {
            k: v for lower, (k, v) in new_by_lower.items() if original_by_lower.get(lower) != (k, v)
        }
        missing = {k for lower, (k, _) in original_by_lower.items() if lower not in new_by_lower}
        return extra, missing

    def _fire_response_event(self, uri: str, status_code: int, headers) -> None:
        """
        Fire response_received from (name, value) header pairs. Values of a repeated
        header, e.g. Set-Cookie, are joined with a comma instead of overwriting each other.
        """
        headers_dict: dict[str, str] = {}
        for key, value in headers:
            headers_dict[key] = f'{headers_dict[key]}, {value}' if key in headers_dict else value

        response = Response(uri, status_code, headers_dict)
        self.pywebview_window.events.response_received.set(response)

    def _should_allow_download(self) -> bool:
        if webview_settings['ALLOW_DOWNLOADS']:
            return True
        log_blocked_download()
        return False

    def _get_download_initial_dir(self) -> str | None:
        """Read the default downloads folder path from the Windows registry."""
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r'Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders',
            ) as key:
                return winreg.QueryValueEx(key, '{374DE290-123F-4565-9164-39C4925E467B}')[0]
        except Exception:
            return None

    def clear_user_data(self, process_id: int) -> None:
        # Mirrors the exact condition winforms.py/winui3.py's init_storage()
        # uses to decide whether user_data_folder is a throwaway directory
        # this backend created (private_mode, no explicit storage_path) or
        # a caller-supplied path (an explicit storage_path is honored even
        # under private_mode, e.g. to reuse a location while still getting
        # WebView2's in-private browsing behavior). Recursively deleting the
        # latter would remove the caller's own directory and anything else
        # in it, not just this session's browsing data.
        if not _state['private_mode'] or _state['storage_path']:
            return

        try:
            handle = None

            if process_id:
                handle = _OpenProcess(0x00100000, False, process_id)
            if handle:
                _WaitForSingleObject(handle, 5000)
                _CloseHandle(handle)

            shutil.rmtree(self.user_data_folder)
            logger.debug(f'Cleared user data folder: {self.user_data_folder}')
        except Exception as e:
            logger.warning(f'Failed to delete user data folder: {e}')

    def _handle_new_window_request(self, uri: str) -> None:
        if webview_settings['OPEN_EXTERNAL_LINKS_IN_BROWSER']:
            open_external_url(uri)
        else:
            self.load_url(uri)

    def _dispatch_request_event(self, fn) -> None:
        """Run `fn` on the shared bounded request-dispatch pool, not a fresh thread."""
        _request_executor.submit(fn)

    # ── Abstract interface ────────────────────────────────────────────────────

    @abstractmethod
    def _show_alert(self, message: str): ...

    @abstractmethod
    def _extract_dropped_files(self, additional_objects) -> list: ...

    @abstractmethod
    def evaluate_js(self, script: str, parse_json: bool): ...

    @abstractmethod
    def load_html(self, content: str, base_uri: str): ...

    @abstractmethod
    def load_url(self, url: str): ...

    @abstractmethod
    def clear_data(self, data, semaphore): ...

    @abstractmethod
    def get_cookies(self, cookies, semaphore): ...
