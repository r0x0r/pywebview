"""
pywebview is a lightweight cross-platform wrapper around a webview component that allows to display HTML content in its
own dedicated window. Works on Windows, OS X, Linux and Android.

(C) 2014-2019 Roman Sirokov and contributors
Licensed under BSD license

http://github.com/r0x0r/pywebview/
"""

from __future__ import annotations

import asyncio
import datetime
import enum
import logging
import os
import re
import tempfile
import threading
from collections.abc import Callable, Iterable, Mapping
from typing import Any
from uuid import uuid4

import webview.http as http
import webview.instance as instance
from webview.errors import JavascriptException, SecurityException, WebViewException
from webview.event import Event, EventContainer, in_blocking_handler
from webview.guilib import GUIType, initialize
from webview.localization import original_localization
from webview.menu import Menu
from webview.models import Cookie
from webview.screen import Screen
from webview.util import (
    _TOKEN,
    ImmutableDict,
    abspath,
    call_maybe_async,
    is_app,
    is_local_url,
    load_js_files,
    set_event_loop,
    set_local_tls_cert,
    stop_event_loop,
)
from webview.window import Window

__all__ = (
    # Stuff that's here
    'active_window',
    'clear_data',
    'has_running_instance',
    'start',
    'create_window',
    'token',
    'renderer',
    'settings',
    'events',
    'WebsiteData',
    # From event
    'Event',
    # from util    '
    'JavascriptException',
    'SecurityException',
    'WebViewException',
    # from models
    'Cookie',
    # from screen
    'Screen',
    # from window
    'Window',
)


def _setup_logger() -> logging.Logger:
    """Setup logger with console handler and appropriate log level."""

    class _LogFormatter(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:
            return logging.Formatter(settings['LOG_FORMAT']).format(record)

    logger = logging.getLogger('pywebview')

    # Avoid duplicate setup
    if logger.handlers:
        return logger

    # Create and configure handler
    handler = logging.StreamHandler()
    formatter = _LogFormatter()
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    # Set log level from environment variable with validation
    log_level_name = os.environ.get('PYWEBVIEW_LOG', 'INFO').upper()
    try:
        log_level = getattr(logging, log_level_name)
        logger.setLevel(log_level)
    except AttributeError:
        # Fallback to INFO if invalid level specified
        logger.setLevel(logging.INFO)
        logger.warning(f"Invalid log level '{log_level_name}', using INFO instead")

    return logger


class FileDialog(enum.IntEnum):
    OPEN = 10
    FOLDER = 20
    SAVE = 30


class WebsiteData(enum.Flag):
    """
    Kinds of website data that `clear_data()` removes. Combine them with `|`.
    """

    COOKIES = enum.auto()
    """Cookies, including HttpOnly cookies."""
    CACHE = enum.auto()
    """The HTTP cache in memory and on disk."""
    STORAGE = enum.auto()
    """Local storage, session storage, IndexedDB, Cache Storage and service workers."""
    ALL = COOKIES | CACHE | STORAGE


settings = ImmutableDict(
    {
        'ALLOW_DOWNLOADS': False,
        'ALLOW_FILE_URLS': False,
        'ALLOWED_ORIGINS': [],
        'DRAG_REGION_SELECTOR': '.pywebview-drag-region',
        'DRAG_REGION_DIRECT_TARGET_ONLY': False,
        'DEFAULT_HTTP_PORT': 42001,
        'OPEN_EXTERNAL_LINKS_IN_BROWSER': True,
        'OPEN_DEVTOOLS_IN_DEBUG': True,
        'REMOTE_DEBUGGING_PORT': None,
        'IGNORE_SSL_ERRORS': False,
        'JS_API_MAX_DEPTH': 10,
        'LOG_FORMAT': '[%(name)s] %(levelname)-8s %(message)s',
        'SHOW_DEFAULT_MENUS': True,
        'WEBVIEW2_RUNTIME_PATH': None,
    }
)


logger = _setup_logger()


_state = ImmutableDict(
    {
        'debug': False,
        'storage_path': None,
        'private_mode': True,
        'user_agent': None,
        'http_server': False,
        'ssl': False,
        'icon': None,
        'menu': None,
        'server': http.BottleServer,
        'server_args': {},
    }
)


def __getattr__(name: str) -> Any:
    if name == 'screens':
        # Queried on every access, so displays are not enumerated on import
        return _get_screens()

    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def __dir__() -> list[str]:
    return sorted([*globals(), 'screens'])


guilib = None

# Application events, which are not bound to a window. Handlers receive no window argument.
events = EventContainer()
events.started = Event(None)
events.quitting = Event(None, True, 'quitting')

# Served by __getattr__
screens: list[Screen]

token = _TOKEN
windows: list[Window] = []
renderer: str | None = None


def start(
    func: Callable[..., Any] | None = None,
    args: Iterable[Any] | None = None,
    localization: dict[str, str] | None = None,
    gui: GUIType | None = None,
    debug: bool = False,
    http_server: bool = False,
    http_port: int | None = None,
    user_agent: str | None = None,
    private_mode: bool = True,
    storage_path: str | None = None,
    menu: list[Menu] | None = None,
    server: type[http.BottleServer] = http.BottleServer,
    server_args: dict[Any, Any] | None = None,
    ssl: bool = False,
    icon: str | None = None,
    event_loop: asyncio.AbstractEventLoop | None = None,
    single_instance: bool = False,
):
    """
    Start a GUI loop and display previously created windows. This function must
    be called from a main thread.

    :param func: Function to invoke upon starting the GUI loop.
    :param args: Function arguments. Can be either a single value or a tuple of
        values.
    :param localization: A dictionary with localized strings. Default strings
        and their keys are defined in localization.py.
    :param gui: Force a specific GUI. Allowed values are ``qt``,
        ``gtk``, ``edgechromium`` or ``winui3`` depending on a platform.
    :param debug: Enable debug mode. Default is False.
    :param http_server: Enable built-in HTTP server. If enabled, local files
        will be served using a local HTTP server on a random port. For each
        window, a separate HTTP server is spawned. This option is ignored for
        non-local URLs.
    :param user_agent: Change user agent string.
    :param private_mode: Enable private mode. In private mode, cookies and local storage are not preserved.
           Default is True.
    :param storage_path: Custom location for cookies and other website data
    :param menu: List of menus to be included in the app menu
    :param server: Server class. Defaults to BottleServer
    :param server_args: Dictionary of arguments to pass through to the server instantiation
    :param ssl: Enable SSL for local HTTP server. Default is False.
    :param icon: Path to the icon file. Supported on GTK, QT, macOS and Windows.
    :param event_loop: asyncio event loop to run async JS API functions and event handlers on.
        A loop that is not running is run in a background thread. It must not be the loop that
        calls start(). If None, a loop is started automatically when the first coroutine needs
        to run and closed when the GUI loop exits.
    :param single_instance: Allow only one running instance of the application. A later launch
        hands its command line to the running instance and start() returns without starting the
        GUI. The running instance restores and shows its window and fires webview.events.started
        with the command line. The application is identified by the path of its executable
        or main script. Default is False.
    """
    global guilib, renderer

    if event_loop is not None and event_loop.is_running():
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        if running_loop is event_loop:
            raise WebViewException(
                'event_loop must not be the loop running webview.start(), as start() blocks it. '
                'Run the loop in another thread or omit event_loop.'
            )

    localization = localization if localization is not None else {}
    menu = menu if menu is not None else []
    server_args = server_args if server_args is not None else {}
    generated_ssl_cert = False

    def _create_children(other_windows):
        if not windows[0].events.shown.wait(10):
            raise WebViewException('Main window failed to load')

        for window in other_windows:
            guilib.create_window(window)

    _state['debug'] = debug
    _state['user_agent'] = user_agent
    _state['http_server'] = http_server
    _state['private_mode'] = private_mode

    if icon:
        _state['icon'] = abspath(icon)

    if storage_path:
        __set_storage_path(storage_path)

    if debug and not os.environ.get('PYWEBVIEW_LOG'):
        logger.setLevel(logging.DEBUG)

    if (
        _state['storage_path']
        and _state['private_mode']
        and not os.path.exists(_state['storage_path'])
    ):
        os.makedirs(_state['storage_path'])

    original_localization.update(localization)

    if threading.current_thread().name != 'MainThread':
        raise WebViewException('pywebview must be run on a main thread.')

    if len(windows) == 0:
        raise WebViewException('You must create a window first before calling this function.')

    # Queued before claiming, so that this start() fires started before the launches handed
    # over to it
    instance.fire_started(windows[0])

    if single_instance:
        if not instance.claim():
            logger.info('Another instance of the application is running, handing over to it')
            instance.end_started()
            return

    try:
        if menu:
            _state['menu'] = menu

        set_event_loop(event_loop)
        guilib = initialize(gui)
        renderer = guilib.renderer

        try:
            # A missing or broken JS file breaks the JS API on every page, so report it before
            # any window opens rather than on each page load
            load_js_files(windows[0], renderer)
        except WebViewException:
            raise
        except Exception as e:
            raise WebViewException(f'Failed to load pywebview JavaScript files: {e}') from e

        if ssl:
            if not server_args or 'keyfile' not in server_args or 'certfile' not in server_args:
                # generate SSL certs and tell the windows to use them
                keyfile, certfile = __generate_ssl_cert()
                generated_ssl_cert = True
                server_args['keyfile'] = keyfile
                server_args['certfile'] = certfile
            else:
                keyfile = server_args['keyfile']
                certfile = server_args['certfile']
                if not os.path.exists(keyfile):
                    raise WebViewException(f'The {keyfile} does not exist.')
                if not os.path.exists(certfile):
                    raise WebViewException(f'The {certfile} does not exist.')

            _state['ssl'] = True
        else:
            keyfile, certfile = None, None
            server_args.pop('keyfile', None)
            server_args.pop('certfile', None)

        urls: list[str | Callable[..., Any]] = [
            w.original_url for w in windows if isinstance(w.original_url, str)
        ]
        has_local_urls = any(is_local_url(w.original_url) for w in windows)
        # start the global server if it's not running and we need it
        if (http.global_server is None) and (http_server or has_local_urls):
            if not _state['private_mode'] and not http_port:
                try:
                    http.start_global_server(
                        http_port=settings['DEFAULT_HTTP_PORT'],
                        urls=urls,
                        server=server,
                        **server_args,
                    )
                except OSError:
                    logger.warning(
                        f'Port {settings["DEFAULT_HTTP_PORT"]} is in use, using a random port. '
                        'Web storage will not persist between sessions.'
                    )

            if http.global_server is None:
                http.start_global_server(
                    http_port=http_port, urls=urls, server=server, **server_args
                )

        _state['server'] = server
        _state['server_args'] = server_args

        for window in windows:
            if not window._initialize(guilib):
                return

        set_local_tls_cert(None)
        if ssl:
            for window in windows:
                window.gui.add_tls_cert(certfile)

        if len(windows) > 1:
            threading.Thread(target=_create_children, args=(windows[1:],)).start()

        if func:
            if args is None:
                args = ()
            elif not hasattr(args, '__iter__'):
                args = (args,)
            threading.Thread(target=call_maybe_async, args=(func, *args)).start()

        guilib.create_window(windows[0])
    finally:
        stop_event_loop()
        instance.end_started()
        # Later launches start their own instance, rather than handing over to one without windows
        instance.release()

        if generated_ssl_cert:
            for path in (keyfile, certfile):
                if path and os.path.exists(path):
                    os.unlink(path)


def create_window(
    title: str,
    url: str | Callable[..., Any] | None = None,
    html: str | None = None,
    js_api: Any = None,
    width: int = 800,
    height: int = 600,
    x: int | None = None,
    y: int | None = None,
    screen: Screen | None = None,
    resizable: bool = True,
    fullscreen: bool = False,
    min_size: tuple[int, int] = (200, 100),
    hidden: bool = False,
    frameless: bool = False,
    easy_drag: bool = True,
    shadow: bool = True,
    focus: bool = True,
    minimized: bool = False,
    maximized: bool = False,
    on_top: bool = False,
    confirm_close: bool = False,
    background_color: str = '#FFFFFF',
    transparent: bool = False,
    text_select: bool = False,
    zoomable: bool = False,
    draggable: bool = False,
    vibrancy: bool = False,
    menu: list[Menu] | None = None,
    localization: Mapping[str, str] | None = None,
    server: type[http.BottleServer] | None = None,
    http_port: int | None = None,
    server_args: http.ServerArgs | None = None,
) -> Window | None:
    """
    Create a web view window using a native GUI. The execution blocks after this function is invoked, so other
    program logic must be executed in a separate thread.
    :param title: Window title
    :param url: URL or WSGI app to load
    :param html: HTML content to load
    :param width: window width. Default is 800px
    :param height: window height. Default is 600px
    :param screen: Screen to display the window on.
    :param resizable: True if window can be resized, False otherwise. Default is True
    :param fullscreen: True if start in fullscreen mode. Default is False
    :param min_size: a (width, height) tuple that specifies a minimum window size. Default is 200x100
    :param hidden: Whether the window should be hidden.
    :param frameless: Whether the window should have a frame.
    :param easy_drag: Easy window drag mode when window is frameless.
    :param shadow: Whether the window should have a frame border (shadows and Windows rounded edges).
    :param focus: Whether to activate the window when user opens it. Window can be controlled with mouse but keyboard input will go to another (active) window and not this one.
    :param minimized: Display window minimized
    :param maximized: Display window maximized
    :param on_top: Keep window above other windows (required OS: Windows)
    :param confirm_close: Display a window close confirmation dialog. Default is False
    :param background_color: Background color as a hex string that is displayed before the content of webview is loaded. Default is white.
    :param text_select: Allow text selection on page. Default is False.
    :param transparent: Don't draw window background.
    :param menu: List of menus to be included in the window menu
    :param server: Server class. Defaults to the server class passed to start(), which
                   defaults to BottleServer
    :param server_args: Dictionary of arguments to pass through to the server instantiation
    :return: window object or None if window initialization is cancelled in the window.events.initialized event
    """

    valid_color = r'^#(?:[0-9a-fA-F]{3}){1,2}$'
    if not re.match(valid_color, background_color):
        raise ValueError(f'{background_color} is not a valid hex triplet color')

    server_args = server_args if server_args is not None else {}

    uid = 'master' if len(windows) == 0 else 'child_' + uuid4().hex[:8]

    window = Window(
        uid,
        title,
        url,
        html or '',
        width,
        height,
        x,
        y,
        resizable,
        fullscreen,
        min_size,
        hidden,
        frameless,
        easy_drag,
        shadow,
        focus,
        minimized,
        maximized,
        on_top,
        confirm_close,
        background_color,
        js_api,
        text_select,
        transparent,
        zoomable,
        draggable,
        vibrancy,
        menu,
        localization,
        server=server,
        http_port=http_port,
        server_args=server_args,
        screen=screen,
    )

    windows.append(window)

    # This immediately creates the window only if `start` has already been called
    if threading.current_thread().name != 'MainThread' and guilib:
        server_instance: http.BottleServer | None
        if is_app(url) or is_local_url(url):
            # Start a dedicated server for this URL. The global server serves
            # from its original root_path, so reusing it would 404 for a local
            # file that lives outside that root.
            try:
                server_instance = window._create_server(url)
            except Exception:
                windows.remove(window)
                raise
        else:
            server_instance = None

        if not window._initialize(gui=guilib, server=server_instance):
            # A cancelled window must not count as open, e.g. when quitting
            windows.remove(window)
            return None
        guilib.create_window(window)

    return window


def __generate_ssl_cert() -> tuple[str, str]:
    try:
        # https://cryptography.io/en/latest/x509/tutorial/#creating-a-self-signed-certificate
        from cryptography import x509
        from cryptography.hazmat.backends import default_backend
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
    except ImportError:
        raise WebViewException(
            'SSL support requires cryptography package. Please install it with "pip install cryptography" or "pip install pywebview[ssl]"'
        )

    with tempfile.NamedTemporaryFile(prefix='keyfile_', suffix='.pem', delete=False) as f:
        keyfile = f.name
        key = rsa.generate_private_key(
            public_exponent=65537, key_size=2048, backend=default_backend()
        )
        key_pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),  # BestAvailableEncryption(b"passphrase"),
        )
        f.write(key_pem)

    with tempfile.NamedTemporaryFile(prefix='certfile_', suffix='.pem', delete=False) as f:
        certfile = f.name
        subject = issuer = x509.Name(
            [
                x509.NameAttribute(NameOID.COUNTRY_NAME, 'US'),
                x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, 'California'),
                x509.NameAttribute(NameOID.LOCALITY_NAME, 'San Francisco'),
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'pywebview'),
                x509.NameAttribute(NameOID.COMMON_NAME, '127.0.0.1'),
            ]
        )
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime.utcnow())
            .not_valid_after(datetime.datetime.utcnow() + datetime.timedelta(days=365))
            .add_extension(
                x509.SubjectAlternativeName([x509.DNSName('localhost')]),
                critical=False,
            )
            .sign(key, hashes.SHA256(), backend=default_backend())
        )
        cert_pem = cert.public_bytes(serialization.Encoding.PEM)
        f.write(cert_pem)

    return keyfile, certfile


def __set_storage_path(storage_path: str) -> None:
    e = WebViewException(f'Storage path {storage_path} is not writable')

    if not os.path.exists(storage_path):
        try:
            os.makedirs(storage_path)
        except OSError:
            raise e
    if not os.access(storage_path, os.W_OK):
        raise e

    _state['storage_path'] = storage_path


def active_window() -> Window | None:
    """
    Get the active window

    :return: window object or None
    """
    if guilib:
        return guilib.get_active_window()
    return None


def clear_data(data: WebsiteData = WebsiteData.ALL) -> None:
    """
    Remove website data from the web engine. Windows share their website data, so the data is
    removed for all windows. Call it after `webview.start()` while a window is open. It returns
    once the data is removed. Qt cannot remove web storage, so `WebsiteData.STORAGE` is ignored
    there with a warning.

    :param data: the kinds of data to remove, as `WebsiteData` flags. Removes all kinds by default.
    """
    if not isinstance(data, WebsiteData):
        raise TypeError(f'data must be a WebsiteData value, not {type(data).__name__}')

    if guilib is None or not windows:
        raise WebViewException('clear_data() requires a running GUI with an open window')

    # The backends reach the data through a window's web view, which is ready once the window has
    # loaded its first page. A later navigation does not need to finish.
    webview_loaded = windows[0]._webview_loaded
    if not webview_loaded.is_set() and in_blocking_handler():
        raise WebViewException('clear_data() cannot be called before the first page has loaded')
    if not webview_loaded.wait(20):
        raise WebViewException('Main window failed to start')

    if data:
        guilib.clear_data(data)


def has_running_instance() -> bool:
    """
    Check whether another instance of the application is running in single instance mode. The
    result is advisory, as an instance may start or exit right after the check.

    :return: True if another process is the running instance, otherwise False, including in the
        running instance itself.
    """
    return instance.is_running()


def _get_screens() -> list[Screen]:
    global renderer, guilib

    if not guilib:
        guilib = initialize()
        renderer = guilib.renderer

    return guilib.get_screens()
