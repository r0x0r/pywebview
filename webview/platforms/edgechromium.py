import json
import logging
import os
from threading import Lock, Semaphore
from uuid import uuid1

import webview
from webview import Window, _state
from webview import settings as webview_settings
from webview._pythonnet import clr
from webview.platforms.webview2core import CANCEL_REQUEST, WebView2Core
from webview.util import (
    create_cookie,
    get_app_root,
    inject_pywebview,
    interop_dll_path,
)

clr.AddReference('System.Windows.Forms')
clr.AddReference('System.Collections')
clr.AddReference('System.Threading')

import System.Windows.Forms as WinForms  # noqa: E402
from System import Action, Func, Object, String, Type, Uri  # noqa: E402
from System.Collections.Generic import List  # noqa: E402
from System.Drawing import Color  # noqa: E402
from System.Globalization import CultureInfo  # noqa: E402
from System.Threading.Tasks import Task, TaskScheduler  # noqa: E402

clr.AddReference(interop_dll_path('Microsoft.Web.WebView2.Core.dll'))
clr.AddReference(interop_dll_path('Microsoft.Web.WebView2.WinForms.dll'))

from Microsoft.Web.WebView2.Core import (  # noqa: E402
    CoreWebView2BrowsingDataKinds,
    CoreWebView2Cookie,
    CoreWebView2ServerCertificateErrorAction,
    CoreWebView2WebResourceContext,
)
from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2  # noqa: E402

for platform in ('win-arm64', 'win-x64', 'win-x86'):
    os.environ['Path'] += ';' + interop_dll_path(platform)


logger = logging.getLogger('pywebview')
renderer = 'edgechromium'

# WebView2 controls of this process that use the private session. Its cookies can persist from an
# earlier run, so they are deleted when the first control starts, but not when another starts while
# one is open, which would log its windows out.
_private_webviews = []


def wait(semaphore, control):
    """Acquire `semaphore`, pumping messages meanwhile if called from `control`'s UI thread."""
    if not control.IsHandleCreated or control.InvokeRequired:
        semaphore.acquire()
        return

    # A blocking handler (closing, before_show, ...) runs on the UI thread, so the result can
    # only be delivered if messages keep being processed while we wait for it.
    while not semaphore.acquire(timeout=0.01):
        WinForms.Application.DoEvents()


class WinFormsEdgeChrome(WebView2Core):
    def __init__(self, form: WinForms.Form, window: Window, cache_dir: str):
        super().__init__(window)

        self.webview = WebView2()
        props = CoreWebView2CreationProperties()

        runtime_path = webview_settings['WEBVIEW2_RUNTIME_PATH']
        if runtime_path:
            if not os.path.isabs(runtime_path):
                runtime_path = os.path.join(get_app_root(), runtime_path)
            if os.path.exists(runtime_path):
                props.BrowserExecutableFolder = runtime_path
                logger.debug(f'Using custom WebView2 runtime: {runtime_path}')
            else:
                logger.warning(
                    f'Custom WebView2 runtime path does not exist: {runtime_path}. Using system WebView2.'
                )

        props.UserDataFolder = cache_dir
        self.user_data_folder = props.UserDataFolder
        props.set_IsInPrivateModeEnabled(_state['private_mode'])
        props.AdditionalBrowserArguments = self._build_browser_args()

        self.webview.CreationProperties = props

        self.form = form
        self._drag_hwnd = form.Handle.ToInt32()
        form.Controls.Add(self.webview)

        self.js_results = {}
        self._in_navigation_completed = False
        self._response_handler_attached = False
        self.webview.Dock = WinForms.DockStyle.Fill
        self.webview.BringToFront()
        self.webview.CoreWebView2InitializationCompleted += self.on_webview_ready
        self.webview.NavigationStarting += self.on_navigation_start
        self.webview.NavigationCompleted += self.on_navigation_completed
        self.webview.WebMessageReceived += self.on_script_notify
        self.syncContextTaskScheduler = TaskScheduler.FromCurrentSynchronizationContext()

        r, g, b = self._parse_hex_color(window.background_color)
        self.webview.DefaultBackgroundColor = Color.FromArgb(255, r, g, b)

        if window.transparent:
            self.webview.DefaultBackgroundColor = Color.Transparent

        self.webview.EnsureCoreWebView2Async(None)

    def evaluate_js(self, script: str, parse_json: bool):
        if self.on_ui_thread():
            if not parse_json:
                # run_js() needs no result, and before_show runs before WebView2 is initialized
                self.webview.ExecuteScriptAsync(script)
                return None
            self.raise_if_in_navigation_completed('evaluate_js')

        def _callback(res):
            nonlocal result
            if parse_json and res is not None:
                try:
                    result = json.loads(res)
                except Exception:
                    result = res
            else:
                result = res
            semaphore.release()

        result = None
        semaphore = Semaphore(0)
        unique_id = uuid1().hex
        self.js_results[unique_id] = {'semaphore': semaphore}

        try:
            self.webview.Invoke(
                Func[Object](
                    lambda: self.webview.ExecuteScriptAsync(script).ContinueWith(
                        Action[Task[String]](lambda task: _callback(json.loads(task.Result))),
                        self.syncContextTaskScheduler,
                    )
                )
            )
            wait(semaphore, self.webview)
        except Exception:
            logger.exception('Error occurred in script')
            semaphore.release()
        finally:
            del self.js_results[unique_id]

        return result

    def clear_data(self, data, semaphore):
        WebsiteData = webview.WebsiteData
        kinds = []
        if data & WebsiteData.COOKIES:
            kinds.append(CoreWebView2BrowsingDataKinds.Cookies)
        if data & WebsiteData.CACHE:
            kinds.append(CoreWebView2BrowsingDataKinds.DiskCache)
        if data & WebsiteData.STORAGE:
            kinds.append(CoreWebView2BrowsingDataKinds.AllDomStorage)

        pending = len(kinds)
        lock = Lock()

        def on_cleared(task=None):
            nonlocal pending
            if task is not None and task.IsFaulted:
                logger.error('Failed to clear website data: %s', task.Exception)

            with lock:
                pending -= 1
                done = pending == 0
            if done:
                semaphore.release()

        # Each kind is cleared separately, so that no .NET flags need to be combined
        for kind in kinds:
            try:
                task = self.webview.CoreWebView2.Profile.ClearBrowsingDataAsync(kind)
                task.ContinueWith(Action[Task](on_cleared))
            except Exception:
                logger.exception('Failed to clear website data')
                on_cleared()

    def get_cookies(self, cookies, semaphore):
        def _callback(task):
            for c in task.Result:
                _cookies.append(c)
            self.webview.Invoke(Func[Type](_parse_cookies))

        def _parse_cookies():
            # cookies must be accessed in the main thread, otherwise an exception is thrown
            # https://github.com/MicrosoftEdge/WebView2Feedback/issues/1976
            for c in _cookies:
                # SameSite=None is a real, always-explicit policy (modern
                # Chromium/WebView2 defaults an absent SameSite to Lax, so
                # this enum is never ambiguous with "unspecified") - str()
                # on the .NET enum already gives its member name ('None',
                # 'Lax', 'Strict'), so lowercasing it directly reports
                # 'none' rather than stripping the attribute via Python
                # None, which create_cookie() would otherwise treat as
                # "no SameSite attribute at all".
                same_site = str(c.SameSite).lower()
                try:
                    data = {
                        'name': c.Name,
                        'value': c.Value,
                        'path': c.Path,
                        'domain': c.Domain,
                        # A session cookie has a placeholder Expires value
                        'expires': None
                        if c.IsSession
                        else c.Expires.ToString('r', CultureInfo.GetCultureInfo('en-US')),
                        'secure': c.IsSecure,
                        'httponly': c.IsHttpOnly,
                        'samesite': same_site,
                    }
                    cookie = create_cookie(data)
                    cookies.append(cookie)
                except Exception as e:
                    logger.exception(e)
            semaphore.release()

        _cookies = []
        self.webview.CoreWebView2.CookieManager.GetCookiesAsync(self.url).ContinueWith(
            Action[Task[List[CoreWebView2Cookie]]](_callback), self.syncContextTaskScheduler
        )

    def load_html(self, content, _):
        self.html = content
        self.ishtml = True

        if self.webview.CoreWebView2:
            self.webview.CoreWebView2.NavigateToString(self.html)
        else:
            self.webview.EnsureCoreWebView2Async(None)

    def load_url(self, url: str):
        self.ishtml = False
        if self.webview.CoreWebView2:
            # Assigning an unchanged Source skips navigation, including HTML to about:blank.
            self.webview.CoreWebView2.Navigate(url)
        else:
            self.webview.Source = Uri(url)

    def _show_alert(self, message: str):
        # Show it after the WebView2 event handler returns rather than in a nested loop inside it
        def show():
            try:
                WinForms.MessageBox.Show(message)
            finally:
                self._alert_open = False

        self.webview.BeginInvoke(Action(show))

    def _extract_dropped_files(self, additional_objects) -> list:
        return [
            (os.path.basename(file.Path), file.Path)
            for file in list(additional_objects)
            if 'CoreWebView2File' in str(type(file))
        ]

    def _apply_settings(self, settings):
        settings.AreBrowserAcceleratorKeysEnabled = _state['debug']
        settings.AreDefaultContextMenusEnabled = _state['debug']
        settings.AreDefaultScriptDialogsEnabled = True
        settings.AreDevToolsEnabled = _state['debug']
        settings.IsBuiltInErrorPageEnabled = True
        settings.IsScriptEnabled = True
        settings.IsWebMessageEnabled = True
        settings.IsStatusBarEnabled = _state['debug']
        settings.IsSwipeNavigationEnabled = False
        settings.IsZoomControlEnabled = True
        if _state['user_agent']:
            settings.UserAgent = _state['user_agent']

    def on_certificate_error(self, _, args):
        if self._allow_certificate(
            lambda: args.ServerCertificate.ToPemEncoding(), str(args.RequestUri)
        ):
            args.set_Action(CoreWebView2ServerCertificateErrorAction.AlwaysAllow)

    def on_script_notify(self, _, args):
        try:
            self._route_script_message(
                args.get_WebMessageAsJson(), args.get_AdditionalObjects, str(args.Source)
            )
        except Exception:
            logger.exception('Exception occurred during on_script_notify')

    def on_new_window_request(self, sender, args):
        args.set_Handled(True)
        self._handle_new_window_request(str(args.get_Uri()))

    def on_source_changed(self, sender, args):
        self.url = sender.Source
        self.ishtml = False

    def on_webview_ready(self, sender, args):
        if not args.IsSuccess:
            logger.error(
                'WebView2 initialization failed with exception:\n '
                + str(args.InitializationException)
            )
            return

        self.webview.CoreWebView2.SourceChanged += self.on_source_changed
        sender.CoreWebView2.NewWindowRequested += self.on_new_window_request
        sender.CoreWebView2.AddWebResourceRequestedFilter('*', CoreWebView2WebResourceContext.All)
        sender.CoreWebView2.WebResourceRequested += self.on_web_resource_request
        self.pywebview_window.events.response_received._on_handlers_changed = (
            self.on_response_handlers_changed
        )
        self.update_response_handler()

        if self._should_ignore_ssl():
            sender.CoreWebView2.ServerCertificateErrorDetected += self.on_certificate_error

        sender.CoreWebView2.DownloadStarting += self.on_download_starting

        self._apply_settings(sender.CoreWebView2.Settings)

        if _state['private_mode']:
            # Windows remove their control by disposing it
            _private_webviews[:] = [w for w in _private_webviews if not w.IsDisposed]
            if not _private_webviews:
                sender.CoreWebView2.CookieManager.DeleteAllCookies()
            _private_webviews.append(self.webview)

        kind, content = self._get_initial_load()
        if kind == 'url':
            self.load_url(content)
        else:
            self.load_html(content, '')

        if _state['debug'] and webview_settings['OPEN_DEVTOOLS_IN_DEBUG']:
            sender.CoreWebView2.OpenDevToolsWindow()

    def on_download_starting(self, sender, args):
        if not self._should_allow_download():
            args.Cancel = True
            return

        dialog = WinForms.SaveFileDialog()
        initial_dir = self._get_download_initial_dir()
        if initial_dir:
            dialog.InitialDirectory = initial_dir
        dialog.Filter = (
            self.pywebview_window.localization['windows.fileFilter.allFiles'] + ' (*.*)|*.*'
        )
        dialog.RestoreDirectory = True
        dialog.FileName = os.path.basename(args.ResultFilePath)

        result = dialog.ShowDialog(self.form)
        if result == WinForms.DialogResult.OK:
            args.ResultFilePath = dialog.FileName
        else:
            args.Cancel = True

    def on_navigation_start(self, sender, args):
        self.pywebview_window._invalidate_js_api()
        if self.pywebview_window.transparent:
            self.form.Show()
            self.form.Activate()

    def on_response_handlers_changed(self):
        if self.on_ui_thread():
            self.update_response_handler()
            return
        try:
            self.webview.BeginInvoke(Action(self.update_response_handler))
        except Exception:
            logger.exception('Error updating the web resource response handler')

    def update_response_handler(self):
        # WebView2 keeps every response body in memory until the next navigation while
        # WebResourceResponseReceived has a handler, so attach it only when it is needed
        needed = len(self.pywebview_window.events.response_received) > 0
        if self.webview.IsDisposed or needed == self._response_handler_attached:
            return

        if needed:
            self.webview.CoreWebView2.WebResourceResponseReceived += self.on_web_resource_response
        else:
            self.webview.CoreWebView2.WebResourceResponseReceived -= self.on_web_resource_response
        self._response_handler_attached = needed

    def on_web_resource_response(self, sender, args):
        if not len(self.pywebview_window.events.response_received):
            return

        headers = [(header.Key, header.Value) for header in args.Response.Headers.GetEnumerator()]
        self._fire_response_event(str(args.Request.Uri), args.Response.StatusCode, headers)

    def on_web_resource_request(self, sender, args):
        if not len(self.pywebview_window.events.request_sent):
            return

        original_headers = {
            header.Key: header.Value for header in args.Request.Headers.GetEnumerator()
        }
        uri = str(args.Request.Uri)
        method = args.Request.Method
        deferral = args.GetDeferral()

        def dispatch_event():
            try:
                diff = self._compute_request_header_diff(original_headers, uri, method)
            except Exception:
                logger.exception('Error handling web resource request')
                diff = None

            def apply_header_diff():
                try:
                    if diff is CANCEL_REQUEST:
                        # An empty 204 response: a cancelled navigation stays on the current page
                        args.Response = sender.Environment.CreateWebResourceResponse(
                            None, 204, 'No Content', ''
                        )
                    elif diff is not None:
                        extra, missing = diff
                        for key, value in extra.items():
                            args.Request.Headers.SetHeader(key, value)
                        for key in missing:
                            args.Request.Headers.RemoveHeader(key)
                finally:
                    deferral.Complete()

            try:
                self.webview.BeginInvoke(Func[Type](apply_header_diff))
            except Exception:
                logger.exception('Error applying web resource request headers')
                deferral.Complete()

        self._dispatch_request_event(dispatch_event)

    def on_navigation_completed(self, sender, _):
        url = str(sender.Source)
        self.url = None if self.ishtml else url
        self._in_navigation_completed = True
        try:
            inject_pywebview(renderer, self.pywebview_window, url)
        finally:
            self._in_navigation_completed = False

    def on_ui_thread(self):
        return self.webview.IsHandleCreated and not self.webview.InvokeRequired

    def in_navigation_completed(self):
        # before_load runs inside NavigationCompleted, and WebView2 does not deliver async results
        # to a message loop nested in one of its own event handlers
        return self._in_navigation_completed and self.on_ui_thread()

    def raise_if_in_navigation_completed(self, api_name):
        if self.in_navigation_completed():
            raise RuntimeError(
                f'{api_name}() cannot be called from a before_load handler on EdgeChromium. '
                'Call it from another thread.'
            )


# Backward-compatible alias used by winforms.py
EdgeChrome = WinFormsEdgeChrome
