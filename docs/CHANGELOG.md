# Changelog

## Unreleased

### 💔 BREAKING CHANGES

- `All` Require Python 3.10 or newer. [#1840](https://github.com/r0x0r/pywebview/pull/1840)
- `All` The JS API is only available on pages loaded from Python and on origins listed in the new `webview.settings['ALLOWED_ORIGINS']`. A plain `http://` page on another machine is not trusted even when loaded from Python, because it can be modified in transit; use HTTPS or list its origin. Loopback URLs, including the built-in HTTP server, are not affected. A page the window navigates to on its own, through a link or a redirect, gets `window.pywebview` without your API functions and with an empty `window.pywebview.token`, cannot call your API and does not exchange `window.state` changes. The rest of `window.pywebview` keeps working there: `evaluate_js()`, the DOM API and its event handlers, alert dialogs, drag regions and easy drag, and the `text_select`, `zoomable` and `draggable` window options. Set the setting to `['*']` to restore the previous behaviour. If your application navigates to other sites that need the API, list their origins. The decision is made when a page loads, so changing the setting takes effect from the next page load, and `window.expose()` logs a warning when the open page cannot use the functions it adds. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` `ALLOW_FILE_URLS` is now disabled by default, so scripts on `file://` pages can no longer read other local files. Set `webview.settings['ALLOW_FILE_URLS'] = True` to restore the previous behaviour. On Qt, `file://` pages also need it to load their own scripts, styles and images. Android now honours the setting too. Pages served through the built-in HTTP server are not affected. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` Links opened in the system browser with `OPEN_EXTERNAL_LINKS_IN_BROWSER` are limited to `http`, `https` and `mailto` URLs. Other schemes are logged and ignored. There is no setting to restore other schemes; open such links from Python if you need them. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` Window moves requested by a page, which drag regions send, are only accepted for frameless windows, as are native drag requests on WebView2, and are kept within the extent of the screens. Previously any page could move any window to any position, and very large values raised errors in the backend. Drag regions in windows with a native frame no longer move the window. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` The JS bridge only dispatches calls to functions advertised in `window.pywebview.api`. Other attribute paths on the `js_api` object are rejected and logged. Call your API through `window.pywebview.api`; hand-built bridge messages to other attribute paths no longer work. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` Bridge messages are authorised by a per-document token that is revoked when the page changes, not by `window.pywebview.token`, which remains the session token for protecting your own REST API. Messages from subframes or without a source URL are rejected, and API results are delivered without calling the page's `eval`. Local and opaque documents, such as `file://` pages and `about:blank` loaded from Python, are matched by exact URL; hostnames and IP literals are normalised, and HTML loaded with a base URI gets that URI's origin. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` `window.load_url()`, `window.load_html()`, `window.expose()`, `window.evaluate_js()`, `window.run_js()` and `window.get_cookies()` can no longer be called from Javascript. With a `Window` reachable through `js_api`, a page could call `load_url()` to read any file on disk through a `file://` URL, or to give the JS API to a site of its choice, run script in another window or in the next document with `evaluate_js()` and `run_js()`, or read `HttpOnly` cookies with `get_cookies()`. These methods are left out of `window.pywebview.api`, with a warning naming them, and `expose()` refuses them with the new `webview.SecurityException`, a subclass of `WebViewException`. To keep calling one from Javascript, wrap it in a function of your own API and check its arguments there, e.g. `def load_page(self, page): self._window.load_url(PAGES[page])`.
- `All` Remove the deprecated `webview.OPEN_DIALOG`, `webview.FOLDER_DIALOG` and `webview.SAVE_DIALOG` constants, the `webview.DRAG_REGION_SELECTOR` attribute and `Window.set_window_size()`. Use the `webview.FileDialog` enum, `webview.settings['DRAG_REGION_SELECTOR']` and `Window.resize()` instead.
- `MSHTML` Remove the deprecated MSHTML (Internet Explorer) renderer, together with the `WebBrowserInterop` DLLs and the IE11 JavaScript polyfill. `gui='mshtml'` is no longer accepted; the WinForms backend now requires the Edge WebView2 Runtime and pywebview falls back to WinUI 3 when it is missing. Windows 7/8 without WebView2 are no longer supported. [#1846](https://github.com/r0x0r/pywebview/issues/1846)
- `Winforms` Remove the CEF renderer. `cefpython3` was last released in 2021 (Chromium 66) and ships binaries only up to Python 3.9, so it could not be loaded on any Python version pywebview supports. The `cef` extra is gone, and `gui='cef'` logs a warning and uses the default renderer.

### ⚡ Features

- `All` Cancel a request by returning `False` from a `request_sent` handler. Every request can be cancelled on Windows, QT and Android, but only navigations on GTK and main frame navigations on macOS.
- `All` New application events in `webview.events`, which are not bound to a window. `started` is fired once the GUI loop is running and the first window is shown, and again whenever the running application is asked to open files or URLs, with the files, URLs, command line and working directory of the launch, e.g. a document double-clicked in a file manager or a link of a custom URL scheme. On macOS files and URLs are delivered at launch and while the application is running, where opened files were previously rejected. On Windows and Linux the command line arguments are delivered as they are, for the application to interpret. On Android `started` is fired for `VIEW` intents, with documents copied to the cache directory. `quitting` is fired when the application is about to quit, after the last window passes its `closing` event and close confirmation or on Cmd+Q on macOS, and can cancel quitting. [#569](https://github.com/r0x0r/pywebview/issues/569)
- `All` New `single_instance` parameter of `webview.start` that allows only one running instance of the application. A later launch hands its command line to the running instance, which shows its window and fires `webview.events.started` with the command line, and then exits. `webview.has_running_instance()` reports whether another instance is running.
- `All` `window.minimized` and `window.maximized` are read-only properties that report whether the window is minimized or maximized. They are updated by the `minimized`, `maximized` and `restored` events.
- `All` Support `async` JS API functions, exposed functions, event handlers, the `webview.start` function, state change handlers, menu actions and `evaluate_js` callbacks. Handlers of blocking window events (`before_show`, `before_load`, `closing`, `initialized` and `request_sent`) must be regular functions; subscribing an `async` one raises `TypeError`. Coroutines run on an asyncio event loop passed via the new `event_loop` parameter of `webview.start`, or on one started automatically when the first coroutine needs to run. [#1886](https://github.com/r0x0r/pywebview/pull/1886)
- `All` Include aligned logging levels in console log messages and allow customizing their format through `webview.settings['LOG_FORMAT']`. [#1889](https://github.com/r0x0r/pywebview/pull/1889)
- `All` New `webview.clear_data()` function that removes website data for all windows. Select cookies, the HTTP cache or web storage with the new `webview.WebsiteData` flags, e.g. `webview.clear_data(WebsiteData.CACHE)` to load changed files again. It removes all kinds of data by default. Qt cannot remove web storage, and on Qt open pages must be reloaded after the cache is cleared. [#1752](https://github.com/r0x0r/pywebview/issues/1752)
- `Android` `Cocoa` `EdgeChromium` `QT` `WinUI3` Support HTML element fullscreen on Android, macOS 12.3 or later, WebView2 and QtWebEngine. [#1287](https://github.com/r0x0r/pywebview/issues/1287)
- `QT` Support the `response_received` event for the main document on Qt 6.6 or newer.
- `WinUI3` New WinUI 3 backend hosting WebView2, for platforms where pythonnet is unavailable, such as Windows on ARM64. Install it with `pip install "pywebview[winui3]"` and select it with `gui='winui3'`; it is also used automatically when WinForms cannot be loaded. Built on PyWinRT 4 and the Windows App SDK 2.x. Requires Python 3.11 or newer, the Edge WebView2 Runtime and the Windows App Runtime 2.x, at least the release that the installed `winrt-Microsoft.WindowsAppRuntime.Bootstrap` names (2.6.4 for its version 4!2.6.4). CI reads that release from the bootstrap rather than pinning one. [#1837](https://github.com/r0x0r/pywebview/pull/1837)

### 🚀 Improvements

- `EdgeChromium` Update WebView2 runtime to 1.0.4443.33.
- `All` Improve [uv](https://docs.astral.sh/uv/) support. `uv sync` installs the development tools through a `dev` dependency group, and the development guide describes the uv workflow. The Code Quality and Type Check CI jobs use uv. [#1907](https://github.com/r0x0r/pywebview/pull/1907)
- `All` Add a [guide](/guide/migration.md) for migrating from 6.x to 7.0.
- `All` Log a warning when a remote HTTPS page gets the JS API while `IGNORE_SSL_ERRORS` is enabled. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` The JS API works on a page whose Content Security Policy does not allow `'unsafe-eval'`. Its functions are no longer compiled from strings with `new Function`. `evaluate_js` and the DOM API still need `'unsafe-eval'`. [#1941](https://github.com/r0x0r/pywebview/issues/1941)
- `All` Document the JS API's exposure, `ALLOW_FILE_URLS`, external links and Content Security Policy in the security guide, explain what trusting a remote origin implies, and correct the documented default of `ALLOW_FILE_URLS`. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` Type annotations across the codebase now use PEP 585 / PEP 604 built-in generics and union syntax.
- `All` Drop the unused `importlib_resources` dependency.
- `All` Drop the `proxy_tools` dependency. Deprecated `OPEN_DIALOG`, `FOLDER_DIALOG`, `SAVE_DIALOG` and `DRAG_REGION_SELECTOR` now use a module-level `__getattr__`, as does `webview.screens`. `webview.screens` now returns a plain list of the displays at the time of access, rather than a proxy that re-queries them on every use. `screens` is no longer exported by `from webview import *`, so that importing _pywebview_ never initializes the GUI backend. [#1851](https://github.com/r0x0r/pywebview/issues/1851)
- `All` CI now tests Python 3.10 through 3.13, type-checks the package, compile-checks every example and audits dependencies with `pip-audit`.
- `All` The PyPI project page now shows the README. The built distributions previously carried no long description.
- `All` Require `bottle` 0.13 or newer, the first release that works on Python 3.13.
- `All` Remove the unused `/js_api` endpoint from the built-in HTTP server, along with the `Window.js_api_endpoint` and `BottleServer.js_api_endpoint` attributes. It was left over from the old GTK JS bridge and accepted cross-origin POST requests.
- `All` Log a warning when a download is blocked because `ALLOW_DOWNLOADS` is disabled, and prevent GTK from starting downloads for unsupported MIME types when downloads are disabled. [#1935](https://github.com/r0x0r/pywebview/issues/1935)
- `All` `window.get_cookies()` returns `webview.Cookie` objects. `Cookie` is a `SimpleCookie` subclass with typed read-only attributes: `name`, `value`, `domain`, `path`, `secure`, `httponly`, `samesite`, `expires` and `max_age`. Cookies that cannot be parsed are left out of the list.
- `Cocoa` Emit `response_received` for every HTTP response, including images, scripts, stylesheets and `fetch` requests, instead of only navigations.
- `Cocoa` Report cookie expiry as an HTTP date instead of the `NSDate` description.
- `Winforms` Frameless windows keep the native resize frame instead of using `FormBorderStyle.None`. Only the caption is removed and, on Windows 11, the border is hidden, so Windows itself handles resizing, Aero Snap, maximize, minimize and restore. The top resize border, which Windows would draw as a white strip, is given to the web view, and an invisible window over it resizes the window from the top edge and the top corners. On Windows 10 a thin native border remains visible on the other sides. A maximized frameless window fills the work area and no longer covers the taskbar. Because the native frame is kept, frameless windows have the system shadow even with `shadow=False`. [#1926](https://github.com/r0x0r/pywebview/issues/1926)
- `Winforms` Prefer .NET 6+ with a .NET Framework fallback, preserve an application's initialized runtime, select matching WebView2 assemblies, and support CoreCLR folder dialogs on Windows ARM64. Thanks @smparkes. [#1832](https://github.com/r0x0r/pywebview/pull/1832)
- `Winforms` Move keyboard focus to the menu bar when it is activated, so the menu can be navigated with the keyboard. Thanks @tdeck. [#1835](https://github.com/r0x0r/pywebview/pull/1835)

### 🐞 Bug fixes

- `All` Fix `webview.settings |= {...}` adding new keys despite settings only allowing existing keys to be modified. A rejected `settings.update()` also no longer applies the entries before the new key, and `settings.clear()` raises instead of silently doing nothing.
- `All` Fix `repr()` and `str()` of `window.dom.window`, which raised `TypeError`.
- `All` Fix `window.dom.window.node` and `evaluate_js` returning an empty list for an object with a `length` property, such as the window object. Only array-like objects other than plain objects, such as `NodeList` and `arguments`, are converted to lists.
- `All` Fix `element.attributes` overwriting the `data-pywebview-id` attribute, which pywebview uses to find the element. Assigning it is ignored, as when an element is created with attributes.
- `All` `webview.start()` raises `WebViewException` when pywebview's JavaScript files are missing or cannot be loaded, for example when a packaged application does not include the `webview/js` folder. Previously every window opened without `window.pywebview`, and `evaluate_js` returned `None`, with no error. [#1883](https://github.com/r0x0r/pywebview/issues/1883)
- `All` The built-in HTTP server rejects requests whose `Host` header is not `127.0.0.1` or `localhost` with its port. Previously a website could read the served files, or call a served WSGI app, through DNS rebinding.
- `All` Page alerts are shown one at a time, after the bridge message has been handled, and further alerts are dropped while one is open. A page could previously stack hundreds of nested modal dialogs. On Qt, alerts are shown as plain text, so a page can no longer render clickable links in them. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` A DOM event handler runs once per event, and a handler registered with `stop_immediate_propagation=True` stops the handlers registered after it on the same element. Previously every listener on an element called all of its Python handlers for that event, so with two handlers each ran twice. Handlers added through different `Element` objects for the same node, such as two `get_element()` calls with the same selector, now all run; previously only those added through the first one did.
- `All` Fix `evaluate_js` leaving an unused entry in `window._callbacks` on every call without a callback, including the calls the JS API bridge makes to return results, and on calls with a callback whose script did not return a promise. With a callback and a promise, `evaluate_js` now returns `None` on every backend; Thanks @Nanahuse. [#1874](https://github.com/r0x0r/pywebview/issues/1874)
- `All` State updates from JavaScript are stored as state values only and can no longer overwrite the internal attributes of `window.state`. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `All` Fix Python-to-JavaScript state assignment and deletion for dictionary keys containing spaces, hyphens, quotes or backslashes. Thanks @UmutAlisoglu.
- `All` Handle JavaScript resource and initial injection failures without letting exceptions escape native navigation callbacks or leave load waiters blocked. Template errors now identify the failing script; an unsuccessful injection does not mark the bridge ready. Thanks @FiraSenax.
- `All` Fix a crash when a state key was deleted twice in quick succession. The JS bridge now ignores stale state deletions and logs errors from state updates or deletions instead of raising.
- `All` Fix deleting a state value of `None`, which raised `AttributeError`/`KeyError` as though the key did not exist. Deletion reported a missing key by returning `None`, which is indistinguishable from successfully removing a key whose value was `None`; it now reports the miss with a sentinel.
- `All` Fix deadlocks when a pywebview API, such as `evaluate_js()`, `get_cookies()`, `get_current_url()`, `window.width` or a dialog, is called from a blocking event handler (`closing`, `before_show`, `before_load`). The GUI event loop now keeps running while the call waits for its result, and `before_show`/`before_load` handlers no longer wait 20 seconds for an event that cannot fire until they return. On Android, and on EdgeChromium from `before_load`, `evaluate_js()` and `get_cookies()` raise `RuntimeError` instead. [#1844](https://github.com/r0x0r/pywebview/pull/1844)
- `All` Fix the JS bridge silently missing when pywebview is installed under a path containing glob metacharacters such as `[ ]`, e.g. a portable app in `D:\Apps\MyApp [P]\`. `load_js_files()` passed the path to `glob()` unescaped, so no JavaScript was injected, `window.pywebview.api` was never defined and `evaluate_js()` returned `None`. [#1883](https://github.com/r0x0r/pywebview/issues/1883)
- `All` Fix the built-in HTTP server handling only one request at a time when `ssl=True`, so a long-running request such as a video stream blocked every other request.
- `All` Fix the built-in HTTP server occasionally failing to start because the random port it picked was taken before it could bind. The operating system now assigns a free port, and a port passed explicitly with `http_port` that is already in use raises `OSError` instead of failing silently in a background thread.
- `All` Fix a second application with `private_mode=False` loading the first application's files when both run at once. Both tried to serve on `DEFAULT_HTTP_PORT`, the second server silently failed to start, and its window loaded pages from the other application's server. It now falls back to a random port and logs a warning.
- `All` Fix `window.load_css()` changing the stylesheet before it is applied. Escapes such as `content: "\f101"`, double-quoted strings containing an apostrophe and selectors split over several lines now work.
- `All` Fix `window.load_url()` with a WSGI app showing the previous server's pages instead of the app.
- `All` `window.load_url()` raises `webview.SecurityException` for a local file outside the folder served by the window's HTTP server. It used to request a file of the same name inside that folder, or get a 404. In a window whose server serves no folder, such as one started with `webview.start(http_server=True)` for HTML content only, a local file now gets an HTTP server of its own instead of being passed to the web engine as a file system path.
- `All` Stop the HTTP server dedicated to a window when the window closes. Servers started for windows created after `webview.start()` and by `load_url()` were never stopped, so every such window left a port and a thread behind.
- `All` Start HTTP servers for windows created after `webview.start()`, and for `load_url()`, with the `ssl`, `server` and `server_args` given to `webview.start()`. They used plain HTTP and the default server class. A `server` passed to `create_window()` still takes precedence; its default is now `None`, meaning the class given to `webview.start()`.
- `All` Fix the built-in HTTP server never sending its no-cache headers, so the web engine could show stale copies of local files after they changed. `bottle.static_file()` returns its own response, which replaced the headers set on the global one.
- `All` Fix infinite recursion when a `js_api` object references a `webview.Window`. Function discovery no longer walks into `window.native`, and the new `webview.settings['JS_API_MAX_DEPTH']` (default 10) limits how deep nested `js_api` objects are walked. [#1838](https://github.com/r0x0r/pywebview/pull/1838)
- `All` Fix a custom `server` class passed to `create_window()` being ignored, `load_url()` starting a new HTTP server on every call, and mutable default arguments (`menu`, `server_args`, `localization`) being shared between calls. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `All` Fix `window.state` values containing an apostrophe breaking pywebview initialisation in the page. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `All` Escape selectors, text and attribute values in the DOM API, so values containing quotes no longer break the generated JavaScript. Fix `Element.remove()` and `off()` leaving or removing the wrong event handlers, and registering the same callback for two events. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `All` Fix event handlers returning an unhashable value being logged as failures, and removing an unregistered handler with `-=` raising `ValueError`. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `All` `window.width`, `height`, `x`, `y` and `title` raise `WebViewException` instead of `AttributeError` when the window is not ready, and `load_html()` computes its default `base_uri` per call. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `All` Fall through to the next GUI backend when a backend fails to load with an error other than `ImportError`. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `All` Fix `evaluate_js()` hanging forever when the window closes before the script returns. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `All` Fail immediately with `WebViewException` instead of waiting 20 seconds when a `Window` method is called on the main thread before `webview.start()`.
- `All` Fix a server error from the built-in HTTP server when a page requested its root URL, `/`. It now answers with 404 Not Found. [#1930](https://github.com/r0x0r/pywebview/issues/1930)
- `All` Reject the promise of a JS API call whose Python function returns `NaN` or `Infinity`, which are not valid JSON. The promise previously never settled. Thanks @Yuki638. [#1955](https://github.com/r0x0r/pywebview/pull/1955)
- `All` Fix a `TypeError` in Javascript modules and other strict mode code when a `pywebview.state` property is set to the value it already has, or when a property that does not exist is deleted.
- `All` Fix a 404 error for local files with a `#` or an encoded character such as `%23` in their path, for example an application in a folder named `C#`. The fragment of a local URL is no longer normalized as a file path, so `index.html#/route/` keeps its trailing slash. Thanks @Yuki638. [#1956](https://github.com/r0x0r/pywebview/pull/1956)
- `Android` Fix `response_received` firing an extra time for HTTP error responses. Error responses to requests that pywebview resends itself, which are `https://` and non-loopback `http://` requests, are still reported twice.
- `Android` `window.get_cookies()` returns HttpOnly cookies set by the built-in HTTP server. It read cookies from `document.cookie`, which does not include HttpOnly cookies.
- `Android` `window.maximize()` logs a warning that maximizing is not supported instead of raising `AttributeError`.
- `Android` `window.move()` and `window.create_confirmation_dialog()` log a warning that they are not supported instead of raising `TypeError` and `AttributeError`. `create_confirmation_dialog()` returns `False`.
- `Android` Fix window teardown never destroying the WebView. `destroy()` was missing from the pyjnius declaration of `PyWebViewClient`, so closing a window raised `AttributeError` before reaching `WebView.destroy()`, and every closed window leaked its WebView along with the page it was showing. The error was logged and swallowed, so nothing surfaced.
- `Android` Stop reporting requests the WebView has to serve itself as errors. Schemes that cannot be replayed over HTTP - `data:` in particular, which is what `load_html` uses - logged a Java stack trace on every page load and fired a spurious `response_received` event with a status code of 0. They are now handed back to the WebView silently.
- `Android` Apply the cookie policy when a window is created instead of when the page finishes loading. `CookieManager` is process-wide, so a window started in private mode left cookies switched off for every window created after it, and cookies set by the page being loaded were dropped.
- `Android` Fix `window.destroy()`, which hung instead of closing the window. `destroy_window()` took no `uid` while the rest of the API passes one, and the destroy event was dispatched without the activity argument its handler expects - two `TypeError`s on the same path, both swallowed by a bare `except`. The window is also removed from `webview.windows` as it closes, so a window created after a destroyed one is the one that gets launched, and `events.closed` now fires on a programmatic destroy as it does on every other platform - both synchronously, since the teardown they used to sit in runs on the UI thread after `start()` has already returned.
- `Android` Fix the quit confirmation dialog, which only responded to Cancel and then stopped appearing altogether. Quitting read a non-existent `window.closed` attribute instead of `window.events.closed`, and the cancel callback was reused for `OnCancelListener`, whose `onCancel` takes one argument rather than two.
- `Android` Fix `get_size()` and `get_current_url()` blocking forever when the call on the UI thread raised - most easily after the window was destroyed. The semaphore is now released in a `finally`.
- `Android` Fix a random `JNI DETECTED ERROR IN APPLICATION: use of deleted global reference` abort when windows are created and destroyed repeatedly in one process. Java-facing pyjnius proxies (activity lifecycle callbacks and `evaluate_js`'s value callbacks) are now kept alive for the life of the process instead of being freed per window, calls to `runOnUiThread` are serialised so concurrent calls cannot release each other's receiver, and the idle `Choreographer` frame loop that amplified both races has been removed.
- `Cocoa` Fix a download not replacing an existing file after the user confirms Replace in the save dialog. Download failures are now logged. [#1909](https://github.com/r0x0r/pywebview/issues/1909)
- `Cocoa` Fix a `request_sent` handler loading iframe navigations in the whole window, and `response_received` failing on non-HTTP responses such as `file://` pages.
- `Cocoa` Fix the window title overlapping the traffic-light buttons, and the buttons not responding, when the Web Inspector is docked in debug mode. [#1866](https://github.com/r0x0r/pywebview/issues/1866)
- `Cocoa` `window.destroy()` fires the `closing` event and shows the close confirmation on the main thread, as on other platforms and as when the user closes the window.
- `Cocoa` `window.clear_cookies()` waits until the cookies are removed, so a `get_cookies()` call right after it no longer returns the cleared cookies.
- `Cocoa` `window.maximize()` zooms the window to the visible area of its screen and fires `events.maximized`, and `window.restore()` restores a maximized window and fires `events.restored`. Previously maximizing only resized the window to the screen size without firing an event, and restoring had no effect on a maximized window.
- `Cocoa` `QT` Fix the process hanging on exit after a window was closed by its own JS API call, for example by a custom Close button calling `window.destroy()`. The thread returning the call's result to the page waited forever for a result from the closed window. Pending `evaluate_js()`, `run_js()` and, on Cocoa, `get_cookies()`, `clear_cookies()` and `get_current_url()` calls now return when the window closes.
- `Cocoa` Fix window coordinates on multi-monitor setups. A frameless window dragged on a screen with a non-zero origin jumped off-screen; `move()` and `get_position()` now use absolute coordinates. Thanks @VictorPurMar. [#1828](https://github.com/r0x0r/pywebview/pull/1828)
- `Cocoa` Fix `create_file_dialog(SAVE)` returning a string instead of a tuple, `<input type=file>` dialogs resolving to the wrong window, `get_cookies()` deadlocking for windows created without a URL, and leaks of script message handlers and download delegates. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `Cocoa` `window.clear_cookies()` removes only cookies. It previously removed all website data, including the cache, local storage and IndexedDB. [#1752](https://github.com/r0x0r/pywebview/issues/1752)
- `Cocoa` A transparent window no longer logs `-[WKWebView _setDrawsTransparentBackground:] is deprecated and should not be used`. [#1945](https://github.com/r0x0r/pywebview/issues/1945)
- `Cocoa` `EdgeChromium` `WinUI3` Opening a window in private mode no longer deletes the cookies of the windows that are already open. The private session is cleared when the first window opens, as data can persist from an earlier run. [#1752](https://github.com/r0x0r/pywebview/issues/1752)
- `Cocoa` `window.get_cookies()` returns the cookies that are sent to the page the window shows, matched by domain, path and the `Secure` flag. It matched a substring of the first URL the window loaded, so it could return the cookies of another website, and it returned all cookies for a window that shows inline HTML. [#1752](https://github.com/r0x0r/pywebview/issues/1752)
- `Cocoa` `GTK` Fix `window.native.webview` missing. `window.native` is the native window on these backends, and the WebView was not attached to it. The WebView is now available from the `before_show` event, before the first page loads. [#1949](https://github.com/r0x0r/pywebview/issues/1949)
- `EdgeChromium` `Cocoa` `webview.start(ssl=True)` no longer disables certificate checks for every site. Only the local HTTP server's own certificate is accepted; other sites are validated as usual. `IGNORE_SSL_ERRORS` still accepts any certificate. On Cocoa, authentication challenges other than certificate checks, such as HTTP authentication, now get the system's default handling instead of a certificate credential. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `EdgeChromium` Navigate explicitly when loading the current URL, including `about:blank` after HTML content.
- `EdgeChromium` Fix a crash with a three-digit hex `background_color`, such as `#FFF`. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `EdgeChromium` `GTK` `WinUI3` `window.clear_cookies()` waits until the cookies are removed, so a `get_cookies()` call right after it no longer returns the cleared cookies. [#1752](https://github.com/r0x0r/pywebview/issues/1752)
- `EdgeChromium` Fix buttons and other controls not responding to clicks in frameless windows with `easy_drag`. The window started to move on every mouse press, which took the mouse capture from the page, so it got no `click` event. The window now starts to move only after the mouse moves more than 5 pixels with the left button held.
- `GTK` Fix a download not replacing an existing file. The save dialog, also used by `create_file_dialog(FileDialog.SAVE)`, now asks before it replaces a file. Download failures are now logged. [#1909](https://github.com/r0x0r/pywebview/issues/1909)
- `GTK` Fix request headers modified in a `request_sent` handler sending the page twice, first with the original headers.
- `GTK` `EdgeChromium` Fix repeated headers, such as `Set-Cookie`, keeping only their last value in `response_received`. Values are now joined with a comma, as on macOS.
- `GTK` `QT` `window.get_cookies()` no longer returns an empty cookie for a cookie whose value contains quotes or commas, such as a JSON value.
- `GTK` `window.restore()` restores a maximized window. Previously it only restored minimized windows.
- `GTK` Fix dialogs not being modal, minimized and maximized events being dropped on combined state changes, and dropped file paths not being percent-decoded. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `GTK` `QT` Windows in private mode share cookies and cache, and on Qt also local storage. GTK disables local storage in private mode. Each window previously had its own private session, so logging in to a site in one window did not log in the other windows. On Qt this requires Qt 6. A download is handled only by the window that started it, so it shows one save dialog. On Qt, `window.get_cookies()` returns only the cookies sent to the current page, as on the other backends, instead of all cookies of the profile. [#1752](https://github.com/r0x0r/pywebview/issues/1752)
- `GTK` Windows of an application started with `storage_path` share cookies, cache and storage. Each window created its own web context over the same storage directories, which WebKit does not support, so the windows did not share cookies, and `window.clear_cookies()` did not reach the other windows. [#1752](https://github.com/r0x0r/pywebview/issues/1752)
- `QT` `GTK` `Cocoa` Fix the `minimized`, `maximized` and `restored` events for a maximized window that is minimized. Qt did not fire `minimized`, and GTK and Cocoa fired `restored` instead of `maximized` when the window was restored.
- `QT` `Winforms` `window.restore()` maximizes a minimized window again if it was maximized, as on other platforms.
- `QT` Fix PyQt6 aborting on page permission requests by passing permission-policy enums instead of integers. Keep the existing policy: allow media capture and deny other requests, including clipboard read/write. Thanks @anishpentyala and @derKuba. [#1894](https://github.com/r0x0r/pywebview/pull/1894)
- `QT` Fix `webview.start(ssl=True)` on QtWebEngine, which showed a certificate error instead of the page because QtWebEngine does not use the certificate added to `QSslConfiguration`. Only the local HTTP server's own certificate is accepted; when Qt cannot read certificates, as with Qt 5 built against OpenSSL 1.1 on a system with OpenSSL 3, only the local server's own address is. `start(ssl=True)` also no longer fails on such a Qt 5 with an `IndexError`. [#1878](https://github.com/r0x0r/pywebview/issues/1878)
- `QT` Register the JS bridge with `QWebChannel` once per window instead of on every page load, which printed "Registered new object after initialization, existing clients won't be notified!" after a reload or navigation.
- `QT` Keep a window's web profile until its pages are deleted. Closing a window or the app could free the profile first, which printed "Release of profile requested but WebEnginePage still not deleted. Expect troubles !" and could crash on exit.
- `QT` The `resized` event fires when a window is resized back to the size it was created with.
- `QT` A window created with `fullscreen=True` opens fullscreen. It was opened at its normal size, because positioning and showing the window undid fullscreen.
- `QT` Fix a crash in `window.clear_cookies()`, which used the cookie store from a background thread.
- `QT` The `qt5` extra skips PyQt5 5.15.12, which crashes when the application starts.
- `QT` `Request.method` in the `request_sent` event is a string instead of a `QByteArray`, so the request can be serialized to JSON.
- `QT` Fix confirmation dialogs showing only one button, `request_sent` header values being replaced with their keys, `evaluate_js()` hanging on some PySide versions and a `KeyError` when closing a window. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `QT` `navigator.permissions.query()` reports `granted` for the camera and microphone after a page is given access to them. It always reported `prompt`, because the `--use-fake-ui-for-media-stream` Chromium flag granted access without recording the permission. The flag is removed; access is still granted without asking the user, as before. Thanks @jchu634. [#1915](https://github.com/r0x0r/pywebview/issues/1915)
- `Winforms` Fix transparent windows. The window now enables per-pixel transparency in DWM instead of relying on undocumented compositing behaviour, which worked on some systems only. A transparent window no longer gets the Mica backdrop in dark mode, which made it opaque after a theme change or after locking and unlocking Windows. A transparent frameless window has no native resize frame, so Windows no longer draws a white strip along its top edge, a border, rounded corners or a shadow around it. Windows does not snap such a window, but it is resized from an invisible border along its edges, as other frameless windows are. [#1887](https://github.com/r0x0r/pywebview/issues/1887)
- `Winforms` `webview.screens` reports screen positions and sizes in logical pixels, as documented. On scaled displays they were reported in physical pixels once the GUI had started, so a screen looked larger than a window covering it, and windows created with `screen=` were centered in the wrong place. `screen.scale` and the `physical_*` properties are also correct before `webview.start()`, where the scale was always reported as 1.0.
- `Winforms` Fix frameless windows coming out smaller than requested. Switching `FormBorderStyle` to `None` makes WinForms keep the client area, so a window requested at 1280x820 ended up 1264x781 - a border and caption short. The requested size is applied again after the border is dropped. Thanks @YorickFin. [#1858](https://github.com/r0x0r/pywebview/pull/1858)
- `Winforms` Fix window centering. The window was centered for the default form size before its real size was applied and could end up off-screen.
- `Winforms` Fix `set_on_top()` deadlocking when called from a non-GUI thread, such as a JS API function. Thanks @fjmarson. [#1831](https://github.com/r0x0r/pywebview/pull/1831)
- `Winforms` Fix a crash on import when the .NET Framework registry key is missing, and the file dialog's default directory lacking a drive letter. [#1836](https://github.com/r0x0r/pywebview/pull/1836)
- `Winforms` Fix closed windows never being released. A closed window kept its form, its WebView2 control and its icon in memory, because the handler of the static `SystemEvents.UserPreferenceChanged` event was never removed. The icon is now disposed and the form's event handlers are removed when the window closes. [#1911](https://github.com/r0x0r/pywebview/issues/1911)
- `WinUI3` Fix a top-level menu holding an item of no known type, which showed the entry before it a second time, or failed when it came first. Such an item is skipped, as in submenus and the WinForms backend.

## 6.2.1

_Released 15/04/2026_


### 🐞 Bug fixes

- `Winforms` Fix screen scale reporting in `Screen` object.


## 6.2

_Released 13/04/2026_


### ⚡ Features

- `All` Display scaling support for `Screen` class. Screen objects now report proper DPI-aware dimensions. New properties include `scale`, `dpi`, `physical_x`, `physical_y`, `physical_width` and `physical_height`.
- `All` New `multiprocess` example demonstrating multi-process architecture with a non-blocking architecture.
- `All` Support for state index notation (eg. `window.state["attribute"]`) for easier state access.
- `All` Bump minimum Python version to 3.8.



### 🚀 Improvements

- `All` Support for static methods for JS API exposure. Thanks @ivanovmatveywork. [#1770](https://github.com/r0x0r/pywebview/issues/1770)
- `Cocoa` Improved file picker to use all MIME types from accept attribute in NSOpenPanel. Wildcard types (image/*, video/*) are now properly mapped to their supertype UTIs. Thanks @JMHSV. [#1781](https://github.com/r0x0r/pywebview/issues/1781) [#1780](https://github.com/r0x0r/pywebview/issues/1780)
- `Cocoa` Icon support. Thanks @paco-sevilla. [#1757](https://github.com/r0x0r/pywebview/issues/1757)
- `Winforms` Icon support. Thanks @paco-sevilla. [#1755](https://github.com/r0x0r/pywebview/issues/1755)
- `Winforms` Improved theme detection using AppsUseLightTheme registry key instead of SystemUsesLightTheme. Thanks @Mnaisuka. [#1760](https://github.com/r0x0r/pywebview/issues/1760)
- `Winforms` Fallback to coreclr when netfx runtime is not found. Thanks @HZBHZB1234. [#1791](https://github.com/r0x0r/pywebview/issues/1791)
- `EdgeChromium` Update WebView2 to 1.0.3856.49
- `QT` Support for `REMOTE_DEBUGGING_PORT` via `webview.settings['REMOTE_DEBUGGING_PORT']`. Thanks @cybergrind. [#1740](https://github.com/r0x0r/pywebview/issues/1740)

### 🐞 Bug fixes

- `All` Fix file pattern parsing in file dialogs.
- `All` Fix `window.expose` race condition.
- `All` Fix 'WindowsPath' object has no attribute '_hash'. Thanks @jonathanbluhm. [#1762](https://github.com/r0x0r/pywebview/issues/1762) [#1776](https://github.com/r0x0r/pywebview/issues/1776)
- `Cocoa` Fix use-after-free crash on macOS ARM64 by disabling releasedWhenClosed. NSWindow now properly manages retain count. Thanks @smparkes. [#1799](https://github.com/r0x0r/pywebview/issues/1799)
- `Cocoa` Fix single app delegate - use a single shared AppDelegate instead of one per window. Thanks @smparkes. [#1801](https://github.com/r0x0r/pywebview/issues/1801)
- `Cocoa` Clear delegates before removing from instances dict in windowWillClose_ to prevent callbacks after window closure. Thanks @smparkes. [#1802](https://github.com/r0x0r/pywinsebview/issues/1802)
- `Cocoa` Fix input file accept parameter handling. [#1604](https://github.com/r0x0r/pywebview/issues/1604)
- `Cocoa` Prevent crash in windowDidBecomeKey_ when window is closed.
- `Cocoa` Release retained instances on window close to prevent memory leaks in macOS Tahoe. Thanks @alecharing. [#1743](https://github.com/r0x0r/pywebview/issues/1743)
- `Cocoa` Fix macOS drag handler. Thanks @alecharing. [#1742](https://github.com/r0x0r/pywebview/issues/1742)
- `Winforms` Fix window position scaling for proper multi-monitor support.
- `Winforms` Fix logical pixels calculation for DPI-aware rendering.
- `Winforms` Fix Ctrl+C signal handling.
- `QT` Fix resize problem.
- `QT` Fix mousemove exception and other minor issues.
- `GTK` Fix menu rendering.
- `GTK` Fix response_received events when there's no request_sent event. Thanks @jmuchemb. [#1784](https://github.com/r0x0r/pywebview/issues/1784)
- `GTK` Fix background color not being applied correctly. [#1811](https://github.com/r0x0r/pywebview/issues/1811)
- `EdgeChromium` Better exception handling in clear_user_data.


## 6.1

_Released 21/10/2025_

### ⚡ Features

- `All` New `webview.settings['DRAG_REGION_DIRECT_TARGET_ONLY'] setting to control whether drag region selector matches only direct targets or any element in the event path. Default is False. Thanks @chrissantamaria
- `EdgeChromium` Ability to bundle WebView2 runtime with the application via `webview.settings['WEBVIEW2_RUNTIME_PATH']`. Thanks @leovuk
- `Cocoa` Support for application menu. Thanks @camdarley. #1725

### 🚀 Improvements

- `All` Handle new elements in draggable and drag region client logic. Thanks @chrissantamaria
- `All` Improve detection of cyclic structures during serialization from JS to Python. #1708
- `QT` Properly handle SIGINT to quit program allowing to close the window with Ctrl+C in terminal. Thanks @chrissantamaria.
- `Cocoa` Add support for 'New Folder' button in FOLDER_DIALOG on macOS. Thanks @camdarley. #1710
- `Dev` Automatic linting and formatting on pre-commit hook installation.

### 🐞 Bug fixes

- `All` Fix state change event not being fired on state change from JS side #1698
- `All` Fix state values with special characters not being set properly.
- `All` Fix special characters handling in HTML attributes and styles in `Element` object.
- `Android` Fix `window.event.closed` not being fired
- `Android` Improve cleanup on application exit
- `Cocoa` Support for partial functions in menu actions #1707
- `Cocoa` Add missing pyobjc-framework-UniformTypeIdentifiers dependency. Thanks @Josef-Haupt.
- `Cocoa` module 'objc._objc' has no attribute '__file__' after package #1717
- `GTK` Fix data not being remove on application quit in private mode #1713
- `Winforms` AttributeError: 'Screen' object has no attribute 'X #1704
- `MSHTML` Fix MSTML compatibility #1701


## 6.0

_Released 08/08/2025_

### ⚡ Features

- `All` Shared state management via `window.state` object. State object is automatically updated between Javascript and Python.
- `All` New `request_sent` and `response_received` events. The events are fired when a HTTP request is sent and a response is received. Request headers can be modified before sending.
- `All` New `initialized` event that is fired when GUI library / Web  is chosen and before the window is created. The first argument is a chosen renderer. If event handler returns False, the window creation will be cancelled and GUI loop will not be started.
- `All` Window specific menu that can be created via `webview.create_window(menu=webview.menu.Menu)`.
- `All` Add origin coordinates (x, y) to `webview.screen.Screen` object
- `All` JS API nested classes can now be omitted from serialization by setting `_serializable = False` class attribute.
- `Cocoa` New `webview.settings['SHOW_DEFAULT_MENUS']` parameter to omit default menus. True by default. Thanks @mikeylemmon.
- `Android` New Android Kivyless implementation for improved startup time and smaller package size. Thanks @kengoon.
- `Android` Fullscreen mode support #1598. Thanks @michelle-avery.

### 🚀 Improvements

- `All` BREAKING: `webview.SAVE_DIALOG`, `webview.OPEN_DIALOG` and `webview.FOLDER_DIALOG` constants are deprecated in favor of `webview.FileDialog` enum with values `SAVE`, `LOAD` and `FOLDER`.
- `All` BREAKING: Deprecated functions `window.get_element` and `window.get_elements` are removed. Use  `window.dom.get_element` and `window.dom.get_elements` instead.
- `All` BREAKING: `webview.DRAG_REGION_SELECTOR` is deprecated. Use `webview.settings['DRAG_REGION_SELECTOR']` instead.
- `All` Modify JS API to use callback instead of setInterval #1607. Thanks @qaqFei.
- `All` When exposing a `Window` object to JS API, `dom`, `events` and `state` objects are omitted.
- `All` Logging level set by `PYWEBVIEW_LOG` environment level takes precedence over `debug` parameter.
- `Android` New test suite for Android platform.
- `Cocoa` Add handler for Javascript prompt/input #1567. Thanks @maddyaby.
- `Winforms` Dark mode support with automatic theme changing #1595. Thanks @godcop.

### 🐞 Bug fixes

- `All` Better duplicate object detection in JS API serialization.
- `All` Loading URLs with a hash served by local HTTP server. #1574
- `All` Multiwindow with local-url setups sets wrong server root (BottleServer). Thanks @Sopze92.
- `All` SSL support for HTTP apps. Thanks @Gu-f.
- `All` Fix duplicate logging when webview is imported multiple times.
- `Android` Fix JSON-encoded values returned by `window.evaluate_js`.
- `Android` Fix cookie support.
- `Cocoa` Don't terminate app if windows shouldn't close #1580. Thanks @mikeylemmon.
- `Cocoa` File filter set via `<input type="file">` tag.
- `GTK` Fix Javascript exception handling #1648.
- `QT` Fix user agent string.
- `QT` Fix QWebPage enums. #1639
- `EdgeChromium` Fix easy drag
- `EdgeChromium` Remote Debugging Fails When Both `storage_path` and `REMOTE_DEBUGGING_PORT` are set
- `EdgeChromium` Fix window transparency. Transparent windows can now react to mouse events.
- `Winforms` Fix window placing on a screen


## 5.4

_Released 27/01/2025_

### ⚡ Features

- `All` A new function for executing Javascript as is `window.run_js(code)` without returning a result
- `All` New `before_load` event that is fired right before pywebview code is injected into the page. The event roughly corresponds to `DOMContentLoaded` DOM event.
- `All` `Screen` object now have origin coordinates as `screen.x` and `screen.y`
- `EdgeChromium` Add remote debugging support via `webview.settings['REMOTE_DEBUGGING_PORT']`. Thanks @Lugribossk

### 🚀 Improvements

- `All` Implement a __len__ method for `Event` objects to get a number of event subscribers.
- `All` The order of firing of loading events `loading`, `before_load` and `loaded` is standardized across the platforms.
- `All` `Window` objects can now be exposed via JS API
- `All` Make `webview.settings` key immutable.
- `GTK` `'undefined'`and `'null'` string values are no longer translated to None during JS API serialization.
- `Cocoa` Add support for the download attribute on links. Thanks @maddyaby.
- `Cocoa` Ignore ssl errors for local HTTP server by default
- `Cocoa` Native Color Picker on MacOS is drawn in the wrong place #1568. Thanks @maddyaby
- `Cocoa` Improved support for py2app #1565
- `EdgeChromium` Update webview2 binaries to 1.0.2957.106

### 🐞 Bug fixes

- `HTTP` Fix loading local urls with a hash served by local HTTP server.
- `EdgeChromium` Delete browser data in private mode on program exit
- `Cocoa` Fix typo in `abortModal` call. Thanks @simonrob
- `Cocoa` Fix missing menu
- `Cocoa` Fix window close termination when pressing Cmd+Q. Thanks @mikeylemmon.
- `Cocoa` Fix missing `get_active_window`. Thanks @sardination
- `Windows` Fix window placing in certain monitor layouts when assigning to a specific monitor.
- `Windows` Fix a short blank when closing the window. Thanks @godcop

## 5.3.2

_Released 22/10/2024_

### 🐞 Bug fixes

- Fix Pyinstaller compatibility for non-Windows platforms #1508
- Error occurs when alert() is called with non-string arguments #1506



## 5.3.1

_Released 21/10/2024_

### 🐞 Bug fixes

- Fix Pyinstaller compatibility


## 5.3

_Released 16/10/2024_

### ⚡ Features

- `All` Native window object for each platform is now exposed `window.native`. You can use it for example for applying custom appearance to a window. Additionally WebView is exposed via `window.native.webview`
- `All` New `window.events.before_show` event.
- `All` New DomEventHandler `debounce` parameter. It can be used it for solving performance issues with `dragover` and `mouseover` events.
- `GTK/QT` application icon support for GTK and QT platforms `webview.start(icon=<path>)`

### 🚀 Improvements

- `All` Storage path is now verified for write permissions before application start. An exception is thrown, if path is not writable.
- `All` Refined logic at which point of the startup procedure `shown` event is fired.
- `Cocoa` Better handling of stopping event loop in headless environments.
- `Windows` Fallback to WinForms when QT is forced and not available
- `Windows` Remove white border in a fullscreen window.
- `Windows` Support multiple selection in open folder dialog.

### 🐞 Bug fixes

- `All` Support for Unicode filenames in drag and drop. Thanks @hustshenl
- `Cocoa` Fix open file dialog file type selector and all files filter
- `Cocoa` Fix folder drag and drop. Thanks @pythons
- `GTK` Fix multiple file drag and drop on certain Linux distributions. Thanks @coffeejunk
- `QT` QT6 compatilibity
- `QT` Release of profile requested but WebEnginePage still not deleted with multiple windows
- `Windows` Graceful handling for `shcore.dll` not being present on Windows 7. Thanks @rafael-vasconcellos.
- `Windows` Return result of open folder dialog is fixed to tuple.
- `Edge Chromium` Current url not being updated after a navigation event. Thanks @hustshenl

## 5.2

_Released 17/08/2024_

### 🚀 Improvements

- `All` Replace print with logging in JS API exception handling.
- `All` Replace ssl.wrap_socket() with SSLContext().wrap_socket(). Thanks @lanzz
- `WinForms` Add a modern Vista open folder dialog. Thanks @v_yonghliao
- `Winforms` Fallback to Winforms when QT is forced, but not available.
- `EdgeChromium` Replace `window.alert` with a message box implementation.
- `MSHTML` Convert JS API code to ES5 to be compatible with MSHTML.

### 🐞 Bug fixes

- `All` Add missing return in DOM.body property. Thanks @lanzz.
- `All` Use json.dumps to serialise the html template in create_element. Thanks @lanzz
- `All` Fix ever-growing main menu bug. Thanks @lanzz
- `All` Change on_closing event handlers to be executed synchronously in order to prevent a deadlock when using thread join. #1439
- `All` Fix `TypeError: unhashable type` with certain unhashable object types exposed via JS API. #1442
- `Cocoa` Fix nil pointer dereference during file download. Thanks @realityone.
- `EdgeChromium` Support multiple pywebviews at the same time. Thanks @huan1936.
- `QT` QT6 compatibility.
- `QT` Fix devtools in PySide6. Thanks @TransparentLC
- `QT` Fix user agent.
- `QT` Fix segfault on window close.


## 5.1

_Released 18/04/2024_

### ⚡ Features

- `All` Clear all the cookies (including HttpOnly) with `window.clear_cookies()`. Sponsored by [TBS](https://tbsit360.com/)
- `All` pywebview event handler can now have an optional `window` parameter that holds an instance of the `Window` object that triggered the event.

### 🚀 Improvements

- `Windows` Add window shadow with `webview.create_window(..., shadow=True)`. Thanks @yllhwa

### 🐞 Bug fixes

- `Cocoa` Fix showing window
- `QT` Fix fetching cookies in private mode
- `QT` Fix blank screen in Pop! OS. Thanks @ysfchn.
- `GTK` Fix frameless windows having a hard-coded minimum size. Thanks @coffeejunk


## 5.0.5

_Released 07/03/2024_

### 🐞 Bug fixes

- `All` Prevent infinite recursion in nested JS API #1327
- `CEF` Crash due incorrect settings #1330
- `QT` WebEnginePage not deleted after window is closed #1328
- `QT` Blank screen on certain Linux systems #1325


## 5.0.4

_Released 04/03/2024_

### 🐞 Bug fixes

- `All` Python 3.7 compatibility

## 5.0.3

_Released 03/03/2024_

### 🚀 Improvements

- `QT` window position is returned in coordinates excluding the window frame to be in line with provided coordinates.

### 🐞 Bug fixes

- `EdgeChromium` CoreWebView2Settings exception in debug mode. #1323
- `QT` Crashing when closing additional windows #525
- `QT` DevTools failing to focus on open

## 5.0.1

_Released 02/03/2024_

### ⚡ Features

- Android support. _pywebview_ can now be used on Android devices with help of [buildozer](https://buildozer.readthedocs.io/en/latest/) in producing APK. #377
- DOM manipulation, traversal and events. _pywebview_  provides a set of functions for mutating DOM nodes and traversing DOM, as well as you can subscribe to DOM events directly in Python. #1218
- Application settings `webview.settings`. You can now override default behaviour of _pywebview_ by modifying this dictionary. Currently configurable settings include.

``` python
webview.settings = {
    'ALLOW_DOWNLOADS': False, # Allow file downloads
    'ALLOW_FILE_URLS': True, # Allow access to file:// urls
    'OPEN_EXTERNAL_LINKS_IN_BROWSER': True, # Open target=_blank links in an external browser
    'OPEN_DEVTOOLS_IN_DEBUG': True, # Automatically open devtools when `start(debug=True)`.
}
```

- Support for file downloads. To enable file downloads, set `webview.settings['ALLOW_DOWNLOADS'] = True`. Disabled by default.
- Full path support for file drag n drop. To get a full path of the dragged file, _pywebview_ introduces `event['domTransfer']['files'][0]['pywebviewFullPath']` value in the `drop` event caught on the Python side. To subscribe to the event you use `window.dom.document.events.drop += on_drop`.
- `window.maximize()` - maximize window.

### 🚀 Improvements

- `All` A more powerful JS data serializer capable of handling different data types and detecting circular references #1217
- `All` Nested JS API support. See `examples/js_api.py` for details. Thanks @AlecHaring
- `All` BREAKING: `window.get_elements` returns a list of instances of a new `Element` object.
- `All` BREAKING: `evaluate_js` throws a `webview.errors.JavascriptException` if executed codes raises an error
- `Windows` WebView2 control updated to 1.0.2045.28
- `Windows` Add SSL support for local HTTP server.
- `GTK` Update deprecated code

### 🐞 Bug fixes

- `Cocoa` Suppress secure coding is not enabled for restorable state warning. Thanks @awesomo4000
- `EdgeChromium` Background color not available in webview2. Thanks @Vanthys
- `EdgeChromium` Multiple focus events on window show. Thanks @yllhwa
- `GTK` Fallback for Webkit4.0 if 4.1 not found. Thanks @starnight.
- `QT` Fix user agent string. #1256 Thanks @TransparentLC.
- `QT` Solve the blank main window issue on RHEL9. Thanks @justincui #1266
- `QT` Submenu actions firing incorrectly #1318

## 4.4.1

_Released 31/10/2023_

### 🐞 Bug fixes

- `GTK` Fallback for Webkit4.0 if 4.1 not found.

## 4.4

_Released 26/10/2023_

### 🐞 Bug fixes

- `Cocoa` Window not retaining focus on keystrokes. #1187
- `Cocoa` App crashing when closing fullscreen window. #1236
- `Cocoa` Video keeps playing after closing window. #1235
- `Cocoa` Uploaded file is empty if filename contains a space. #1231
- `Cocoa` Return value of confirmation dialog created by `window.confirm`. #976
- `Windows` Fullscreen application disappearing after disconnecting extended display. #1229

### 🚀 Improvements

- `All` Don't start http server for file:// urls. Thanks @glorpen
- `GTK` Bump WebKit2 to 4.1. Thanks @starnight
- `Windows` Disable swipe navigation #1230
- `Windows` Window is changed to fullscreen on the current monitor in a multi-monitor setup.

## 4.3.3

_Released 08/09/2023_

### 🐞 Bug fixes

- `QT` Fix QT implementation

## 4.3.2

_Released 01/09/2023_

### 🐞 Bug fixes

- `Winforms` Fix `easy_drag` from being always enabled.

## 4.3.1

_Released 30/08/2023_

### 🐞 Bug fixes

- `Cocoa` Add missing maximized implementation

## 4.3

_Released 30/08/2023_

### ⚡ Features

- `All` `webview.create_window(maximized=False)` Create a window in a maximized state. Thanks @vsajip
- `All` `webview.create_window(screen=screen_instance)` Create a window on a specific monitor, where `screen` is a screen returned by `window.screens`. Thanks @louisnw01
- `All` Window title can be obtained / set via `window.title`.

### 🚀 Improvements

- `All` Window closing event fired after closing confirmation #1178. Thanks @p4bl0-
- `All` Improve performance of JS API calls by removing the initial delay of 100ms.
- `GTK` Native JS Bridge. HTTP server based JS bridge is removed.
- `GTK` Remove support for Webkit older than 2.2

### 🐞 Bug fixes

- `All` Easy drag memory leak #1176
- `Winforms` Easy drag support #1125
- `Winforms` Incorrect DPI scaling
- `Winforms` Private mode not working if `webview.screens` is returned before `webview.start` #1193
- `QT` Add no sandbox for arch/manjaro/nixos to avoid white screen problem #890. Thanks @myuanz
- `GTK` Closing event handlers cancellation. Thanks @p4bl0-
- `GTK` SEGFAULT on second `webview.start()` call #1063. Thanks @PercentBoat4164

## 4.2.2

_Released 25/06/2023_

- `All` Fix 'NoneType' object has no attribute 'start_server'. #1159

## 4.2.1

_Released 22/06/2023_

- `All` Fix installation

## 4.2

_Released 22/06/2023_

### ⚡ Features

- `All` `webview.create_window(focus=False)` to create a non-focusable window. Thanks @mi4code #1030.

### 🚀 Improvements

- `All` Modernization of project infrastructure + typing. Thanks @demberto.
- `Winforms` Top level menu item support. Thanks @zhengxiaoyao0716.
- `Winforms` Disable touchpad elastic overscroll. Thanks @firai.

### 🐞 Bug fixes

- `Winforms` Unable to load DLL 'WebView2Loader.dll': The specified module could not be found. Thanks @kawana77b #1078
- `Cocoa` Fix missing pip dependency `pyobjc-framework-security`.

## 4.1

_Released 02/05/2023_

### ⚡ Features

- `Cocoa/QT/GTK` SSL support for built-in http server  `webview.start(ssl=True)`. Thanks @keredson

### 🚀 Improvements

- `All` JS API exceptions are now printed both in Python and Javascript consoles.
- `All` Hide menu bar when there is no menu. Thanks @Joffreybvn

### ⚡ Features

- `All` Fix bug where http_port was not being forwarded to the actual window #1060. Thanks @robb-brown
- `All` Switch from tempfile to os.devnull to fix PyInstaller issue. Thanks @simonrob
- `Cocoa` Fix getting cookies in cocoa. Thanks @eerimoq
- `Cocoa` Fix exception occurring when main menu for application cannot be obtained.
- `Windows` A more robust logic for setting user data directory. Thanks @al-eax
- `Windows` Fix exception when executing a menu function
- `Windows` Fix the title and message of the confirmation dialog. Thanks @zhengxiaoyao0716

## 4.0.2

_Released 21/02/2023_

### 🚀 Improvements
- `All` HTTP server is now multithreaded. This should prevent stalled requests. #1025
- `Windows` `webview.start(storage_path)` can now be set in private mode. This can be useful if you do not have write access to EdgeChromium default data directory and get 0x80070005 (E_ACCESSDENIED) error. #1026

### 🐞 Bug fixes
- `All` Fix `AttributeError: module 'webview.http' has no attribute 'running'` exception occurring when multiple windows are opened. Thanks @YidaozhanYa. #1024
- `Winforms` Fix on_top not having any effect on Windows. #1036
- `Winforms` Fix `create_window(hidden=True)` makes the show() command not work #1050
- `Windows` Fix pyinstaller compatibility on Windows. Thanks @simonrob #1044
- `CEF` Fix window.get_cookies() throwing KeyError exception. #1021
- `Cocoa` Fix non-QWERTY keyboard shortcuts. Thanks @max-uho
- `QT` Fix web inspector preventing to open. #1028
- `GTK` Fix "ImportError: Requiring namespace 'Soup' version '2.4', but '3.0' is already loaded" Thanks @YidaozhanYa #1041


## 4.0.1

_Released 19/01/2023_

### 🚀 Improvements
- `All` Suppress HTTP server logging if not in debug mode.

### 🐞 Bug fixes
- `All` Fix HTTP server starting twice with a single window. Thanks @robb-brown.


## 4.0

_Released 18/01/2023_

### 💔 BREAKING CHANGES
- `All` Window events are moved into `window.events` namespace. `window.loaded`, `window.shown` etc no longer work.
- EdgeHTML support is removed.

### ⚡ Features
- `All` Local homegrown HTTP server is replaced with [bottle.py](https://bottlepy.org). Thanks @robb-brown for WSGI support.
- `All` Native application menu support. See `examples/menu.py` for usage example. Thanks @sardination
- `All` `webview.start(private_mode=True, storage_path=None)` Private mode and persistant storage support in a non-private mode. Private mode is enabled by default.
- `All` `webview.create_window(zoomable=False)` Enable / disable zooming on webpage. Disabled by default.
- `All` `webview.create_window(draggable=False)` Enable / disable dragging of IMG and A elements. Disabled by default.
- `All` `webview.create_confirmation_dialog(title, content)` creates a confirmation (Ok, Cancel) dialog. Thanks @sardination.
- `All` `window.get_cookies()` retrieve all the cookies (including HttpOnly) for the current webpage.
- `macOS` `webview.create_window(vibancy=False)` Window vibrancy suppport. macOS only. Thanks @CahierX.

### 🚀 Improvements
- `All` Local relative URLs (eg. src/index.html) are opened using the built-in http server by default. Support for local URLs is still possible using file:// schema
- `Cocoa` Disable Ctrl+click context menu. Thanks @ecpost.
- `EdgeChromium` Improve `evaluate_js` performance.
- `GTK` Enable media / audio / WebGL / clipboard related WebKit features

### 🐞 Bug fixes
- `Cocoa` Fix passing through keyboard events handled by pywebview. Thanks @ecpost.
- `GTK` Fix JS bridge maximum return object size limitation. GTK's JS bridge is implemented via HTTP server.
- `GTK` Fix hanging problem during window closing when JS evaluation is in progress


## 3.7.1

_Released 14/11/2022_

### 🐞 Bug fixes
- `Edge Chromium` Better platform detection

### 🚀 Improvements
- `Edge Chromium` ARM64 support

## 3.7

_Released 04/11/2022_

### ⚡ Features
- `All` New `window.events.moved` event. Thanks @irtimir

### 🚀 Improvements
- `EdgeChromium` Remove `The system cannot find the file specified - Microsoft Edge WebView2 Runtime Registry path: Computer\HKEY_CURRENT_USER\Microsoft\EdgeUpdate\Clients{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}` error message displayed in debug mode.
- `CEF` error.log is no longer deleted when in debug mode.

### 🐞 Bug fixes
- `All` Fix `evaluate_js_async` crash and program termination prevention. Thanks @detritophage.
- `WinForms` Fix form initialization for pythonnet 3. Thanks @irtimir
- `CEF` Fix errorous script execution in `evaluate_js`, so that further script do not get stuck. Thanks @irtimir
- `CEF` Fix `master uid not found` error on startup.
- `QT` Remove 'Empty key passed' messages. Thanks @TomFryers
- `QT` PySide6 backend not working. Thanks @sbbosco
- `QT` Prevent  'Release of profile requested but WebEnginePage still not deleted. Expect troubles !' message on close. Thanks @sbbosco


## 3.6.3

_Released 05/04/2022_
### 🐞 Bug fixes

- `Winforms` Support for Edge Chromium v100. Thanks @greper.

## 3.6.2

_Released 05/03/2022_
### 🐞 Bug fixes

- `Cocoa` Fix closing window

## 3.6.1

_Released 16/02/2022_
- `Fix` `CEF` Exception on start


## 3.6

_Released 15/02/2022_
- `New` `All` Python 3.6 is the minimum supported version from now on.
- `New` `All` `minimized`, `maximized`, `restored`, `resized` events. Thanks @BillBridge for sponsorship.
- `New` `All` `evaluate_js` async support. `evaluate_js(code, callback)` can evaluate promises via an optional callback parameter.
- `New` `All` Events moved to its own `window.events` namespace (e.g. `window.loaded` → `window.events.loaded`). Old events are supported throughout 3.x and will be removed in 4.0.
- `New` `All` `window.resize(width, height, fix_point)` has now an optional parameter fix_point that controls in respect to which point the window is resized.
- `New` `All` MSHTML and EdgeHTML are deprecated. No further development will be done on these renderers.
- `New` `Winforms` Focus webview on start or window activate events.
- `New` `EdgeChromium` Custom user agent support.
- `New` `EdgeChromium` Window transparency support. Mouse and keyboards events are not supported in transparent. Thanks @odtian.
- `New` `CEF` Ability to pass custom CEF browser settings. Thanks @Rolf-MP.
- `Improvement` `EdgeChromium` Support non-elevated installations of WebView2. Thanks @ultrararetoad.
- `Improvement` `EdgeChromium` Better support for Edge Chromium runtime detectiom. Thanks @r-muthu-saravanan.
- `Improvement` `EdgeChromium` WebView2 runtime updated to
- `Improvement` `QT` Pyside support via PyQT wrapper. Thanks @tshemeng.
- `Fix` `Cocoa` Make Ctrl-C (SIGINT) work on Cocoa when running from the command line
- `Fix` `EdgeChromium` Fix `load_html. Thanks @sbbosco.
- `Fix` `Cocoa` Fix cancelling of closing the window in the closing event Thanks @fizzadar.
- `Fix` `QT` Fix simultaneous calls to JS API.
- `Fix` `GTK` Fix concurrency issues with get_size, get_position and get_current_url.

## 3.5

_Released 02/08/2021_
- `New` `All` Get information about available screens via new `webview.screens` property.
- `New` `All` Per window localization. Thanks @fizzadar.
- `New` `All` Window closing can be cancelled by returning False from a closing event handler. #744.
- `Fix` `All` Debug mode cannot be set under certain conditions. #628
- `Improvement` `All` Selected web renderer printed in Python console in debug mode.
- `Improvement` `All` JS API serialization logic. Thanks @peter23
- `Improvement` `EdgeChromium` Chromium runtime updated to version 1.0.774.44. Thanks @sbbosco.
- `Improvement` `EdgeChromium` Custom user agent support.
- `Fix` `WinForms` Icon handling logic to make pywebview compatible with pystray. #720. Thanks @simonrob
- `Fix` `EdgeChromium` Change webview component to transparent. Thanks @ODtian
- `Fix` `CEF` Fix exception when destroying window
- `Fix` `Cocoa` cmd+w bypasses exit confirmation dialogue. #698. Thanks @fizzadar
- `Fix` `Cocoa` Fix window coordinate calculation logic when moving a window.
- `Fix` `MSHTML` Fix drag_region
- `Fix` `MSHTML` Fix window.alert


## 3.4: Second wave

_Released 04/12/2020_

- `New` `Windows` WebView2 Chromium support. Thanks [sbbosco](https://github.com/sbbosco). [#521](https://github.com/r0x0r/pywebview/issues/521).
- `Fix` `All` Exception with HTML checkboxes and `get_elements`. [#622](https://github.com/r0x0r/pywebview/issues/622).
- `Fix` `All` pystray compatibility. Thanks [AlexCovizzi](https://github.com/AlexCovizzi). [#486](https://github.com/r0x0r/pywebview/issues/486).
- `Fix` `All` expose methods instead of all callables for JS API objects. Thanks [jgentil](https://github.com/jgentil). [#629](https://github.com/r0x0r/pywebview/issues/629).
- `Fix` `EdgeHTML` Make returning results of `evaluate_js` more robust. Thanks [sbbosco](https://github.com/sbbosco).
- `Fix` `QT` KDE_FULL_SESSION not being used. Thanks [Maltzur](https://github.com/Maltzur).
- `Fix` `Cocoa` Unicode filenames for input files.
- `Improvement` `Cocoa` Only install the specific `pyobjc` packages required. Thanks [Fizzadar](https://github.com/fizzadar).
- `Improvement` `Cocoa` Add support for default document navigation and window handling shortcut keys . Thanks [ikhmyz](https://github.com/ikhmyz) and [Fizzadar](https://github.com/fizzadar)

## 3.3.5

_Released 26/09/2020_

- `Fix` `EdgeHTML` Server middleware handling
- `Fix` `EdgeHTML` file:// url handling

## 3.3.4

_Released 18/09/2020_

- `Fix` `EdgeHTML` Fix content not displaying with local URLs or local HTTP server
- `Fix` `Cocoa` Fixes arrow keys not responding in text input fields. Thanks [awesomo4000](https://github.com/awesomo4000)

## 3.3.3

_Released 08/08/2020_

- `Fix` `Cocoa` Save dialog not working [#578](https://github.com/r0x0r/pywebview/issues/578).
- `Fix` `Cocoa` Error sound being played when pressing keys on macOS [#566](https://github.com/r0x0r/pywebview/issues/566).

## 3.3.2

_Released 28/07/2020_

- `Fix` `All` Load html triggers error - resolve_url() missing 1 required positional argument: 'should_serve' [#562](https://github.com/r0x0r/pywebview/issues/562).
- `Fix` `Cocoa/GTK` Access window size on closing [#573](https://github.com/r0x0r/pywebview/issues/573).
- `Fix` `GTK` Save file dialog now returns a string instead of a tuple.

## 3.3.1

_Released 01/07/2020_

- `Fix` `WinForms` TypeError : 'str' value cannot be converted to System.Drawing.Color [#560](https://github.com/r0x0r/pywebview/issues/560).


## 3.3: Detroit Edition

_Released 29/06/2020_

- `New` `All` Brand-new WSGI based internal HTTP server. Thanks `@astronouth7303`(https://github.com/astronouth7303).
- `New` `All` Transparent window. Not available on Windows.
- `New` `All` Allow _pywebview_ window to be on top of other windows.
- `New` `All` Custom window drag region using CSS classes. Thanks `@Fizzadar`(https://github.com/Fizzadar).
- `New` `All` Custom user-agent support. Thanks `@tognee`(https://github.com/tognee).
- `Fix` `All` Python function not triggered using JS [#458](https://github.com/r0x0r/pywebview/issues/458).
- `Fix` `All` window methods do not work in `loaded` event [#528](https://github.com/r0x0r/pywebview/issues/528).
- `Fix` `Cocoa` Caption bar and window control buttons are now hidden in frameless mode.
- `Fix` `CEF` CEF window resize hang [#484](https://github.com/r0x0r/pywebview/issues/484).
- `Fix` `MSHTML` Fix easy drag in frameless mode.
- `Fix` `EdgeHTML` Do not show admin prompt for non-local URLs.
- `Fix` `GTK` Fix threading issues with recentish versions of PyGObject
- `Fix` `QT` Fix opening web inspecting in debug mode

## 3.2: Humate Edition

_Released 24/01/2020_

- `New` `All` Window x, y, width and height properties to retrieve coordinates and dimensions of the window. Thanks `@Fizzadar`(https://github.com/Fizzadar)
- `New` `All` `window.expose(func)` an ability to expose an arbitrary function to the JS realm, also during the runtime.
- `Improvement` `All` JS API methods can now accept an arbitrary number of arguments
- `Improvement` `All` Exceptions thrown in a JS API method is now raised in Javascript via its promise.
- `Improvement` `All` Exceptions thrown in window event handlers are now caught and logged.
- `Improvement` `All` Random port assigned by the built-in HTTP server can be retrieved via `webview.http_server.port`
- `Improvement` `QT` Microphone/webcam are enabled by default. Thanks `@dtcooper`(https://github.com/dtcooper)
- `Improvement` `QT` Default debugger port is changed to 8228. Thanks `@melvinkcx`(https://github.com/melvinkcx)
- `Improvement` `CEF` Ability to pass custom CEF settings via ` webview.platforms.cef.settings`. See [example](/examples/cef.md) for details.
- `Fix` `All` Built-in HTTP server is properly restarted when using `window.load_url`
- `Fix` `Cocoa` New window position is correctly calculated when using `window.move`
- `Fix` `EdgeHTML` `window.alert` fix


## 3.1: Windows Edition

_Released 04/11/2019_

- `New` `All` Window minimize/restore functionality. Ability to show window minimized on startup.
- `New` `All` Window hide/show functionality. Ability to show window hidden on startup.
- `New` `All` Window move functionality. Ability to set window coordinates on startup. Thanks @adbenitez.
- `New` `All` New `window.pywebviewready`DOM event that is thrown when `window.pywebview` is available.
- `New` `All` Links opened via `window.open` are opened in a new browser window.
- `Fix` `All` Fix concurrent invocations of JS API functions.
- `Fix` `All` Fix unescaped single quote in JS API calls.
- `Fix` `All` Built-in HTTP server is now multi-threaded. This fixes stalling HTTP requests in some cases.
- `Improvement` `All` `window.set_window_size` is deprecated in favour to `window.resize`.
- `Improvement` `All` Exceptions are now handled in JS API functions and rerouted to the function promise catch method.
- `Improvement` `All` Suppress built-in HTTP server logging. Logging is active only in the debug mode.
- `Fix` `CEF` Fix deadlock occurring when trying to access `window.pywebview` object right after the window is created.
- `Fix` `CEF` High DPI fix resulting in a small window appearing inside the main window,
- `Fix` `EdgeHTML` Unicode error when loading HTML.
- `Fix` `MSHTML` `get_elements` failing.
- `Fix` `MSHTML` `console.log` not writing to Python console in debug mode.
- `Fix` `MSHTML` Forcing MSHTML via `gui=mshtml` is now possible. ¯\\\_(ツ)\_/¯

<img src='/windows31.png' alt='Windows 3.1'/>


## 3.0.2

_Released 17/08/2019_

- `Fix` `All` Prevent JSON like strings being converted to JSON objects when returning JS API calls. #352
- `Fix` `Windows` HTTP server is now used by default for local URLs and HTML for EdgeHTML. This fixes a PermissionDenied error, when the directory the executable is in is not writable.
- `Fix` `Tests` Tests now fail on an exception occurring in a thread.


## 3.0.1

_Released 25/07/2019_

- `Fix` `All` Don't escape line breaks in result of js_bridge_call. Thanks @kvasserman.
- `Fix` `Windows` Support for Pyinstaller noconsole mode
- `Fix` `Windows` Fix Windows version detection with frozen executables.
- `Fix` `Windows` Open folder dialog now supports `directory` argument.
- `Fix` `QT` Workaround for segmentation fault on closing the main window. Thanks @kvasserman.
- `Fix` `Pytest` Fix for pytest warning about invalid escape sequence


## 3.0

_Released 11/07/2019_

- `New` `All` New API. The API is not compatible with older versions of _pywebview_. See https://pywebview.flowrl.com for usage details. #272
- `New` `All` Built-in HTTP server. #260
- `New` `All` Autogenerated CSRF token exposed as `window.pywebview.token`. #316
- `New` `All` `get_elements` function to retrieve DOM nodes. #292
- `New` `All` New events system that lets you to subscribe to events. `loaded` and `shown` events are implemented. #201
- `New` `Windows` EdgeHTML support. Thanks @heavenvolkoff. #243
- `Fix` `Windows` Fullscreen mode. #338
- `Fix` `GTK` Better Javascript support for recent version of WebKit2
- `Fix` `CEF` Support for PyInstaller in onefile mode


## 2.4

_Released 17/02/2019_

- `New` `All` Support for frameless windows.
- `Fix` `Windows` Fix broken installation of v2.3

## 2.3

_Released 12/02/2019_

- `New` `All` Ability to resize window after creation `webview.set_window_size(width, height)`. Thanks @aprowe #274
- `New` `Windows` Chrome Embedded Framework (CEF) support #15
- `Improvement` `All` _pywebview_ does not interfer with Python's logger configuration #295
- `Fix` `All` Empty DOM issues when window is created without a URL #285
- `Improvement` `macOS` Web renderer upgraded to WKWebView
- `Improvement` `macOS` Add support for Mojave dark mode
- `Fix` `macOS` Problem with handling paths containing spaces #283
- `Fix` `QT` Better support for QTWebKit and QTWebChannel #304
- `Improvement` `QT` Remove support for QT4
- `Fix` `GTK` Thrown exception not Python 2 compatible #277


## 2.2.1

_Released 24/10/2018_

- `Fix` Dependency installation
- `New` Reintroduce `qt` extra require switch

## 2.2

_Released 23/10/2018_

- `New` Brand new documentation at https://pywebview.flowrl.com
- `Improvement` Simplify installation. Now pywebview can be installed by `pip install pywebview`. Dependencies will be resolved and installed automatically
- `Improvement` `GTK` Update to WebKit2

## 2.1

Released 16/09/2018

- `New` `All` Introduce `PYWEBVIEW_GUI` environment variable and `webview.config.gui` property. Acceptable values are are `qt`, `gtk` and `win32`. `USE_QT` and `USE_WIN32` is deprecated.
- `Fix` `Cocoa` Closing main window does not result in program termination
- `Fix` `All` New main window re-creation after closing. #229
- `Fix` `QT` Debug mode #233
- `Fix` `Cocoa/Windows` Preserve JS API on page reload
- `Fix` `Windows` `toggle_fullscreen()` function #232. Thanks @lt94
- `Fix` `Windows` `load_css()` function. Thanks @wormius.

## 2.0.3

Released 16/05/2018

- `Fix` `QT` Fix a deadlock preventing QT implementation from starting
- `Fix` `QT` QT is set to default on QT-based systems


## 2.0.1/2.0.2

Released 08/05/2018

- `Fix` `Winforms` Fix installation of dlls

## 2.0

Released 28/04/2018
- `New` `All` Multi-window support
- `New` `All` Ability to call Python code from Javascript via `window.pywebview.api`
- `New` `All` Debug mode. Web inspector for Cocoa/GTK/QT and basic debug information for WinForms.
- `New` `All` File filter support in `create_file_dialog`
- `New` `All` `target='_blank'` links are now opened in an external browser
- `New` `All` Change window title via a `set_title` function #159
- `New` `All` `load_css` function
- `New` `All` Support for relative local URLs in `create_window` / `load_html`. Linked local resources are resolved as well. #186
- `New` `All` `todos` example app demonstrating js api and relative local URLs.
- `New` `All` Text select in the webview window is disabled by default. Added `text_select` argument to `create_window` function.
- `New` `QT` OpenBSD 6.x support #213. Thanks @hucste.
- `Fix` `All` `base_uri` parameter of `load_html` defaults to the directory of the entry script
- `Fix` `All` Consistent return types with `evaluate_js` across different platforms #175
- `Fix` `All` Various concurrency issues and deadlocks
- `Fix` `Winforms` Hide `Message from webpage` when using `alert` Javascript function #150
- `Fix` `Winforms` Support for high DPI #179
- `Fix` `QT` Support for QT 5.10 #171. Thanks @adbenitez
- `Fix` `QT` Deprecate QT4. Starting from this version new features won't be tested on QT4 and support will be removed in the future.



## 1.8
Released 29/10/2017
- pywebview has the official logo
- @shivaprsdv is now an official maintainer of the project
- `New` `All` Add an ability to run Javascript code using `evaluate_js` function
- `Fix` `Cocoa` Implement missing webview components (file input dialog, alert()/confirm() JS functions)
- `Fix` `Winforms` Fix issue with non-responsive UI when a loading screen background color is used
- `Fix` `Winforms` Add support for Del and Ctrl+A keys in input elements.
- `New` `QT` QT5 is now prefererred over QT4
- `Fix` `QT` Fix return parameters of `create_file_dialog` to have the same format as on other platforms
- `Fix` `GTK` Better threading model. Thanks to @jorants #121


## 1.7
Released 08/06/2017
- `New` `All` Add a basic test suite and continuous integration. #88
- `New` `All` Add a background_color parameter to create_window, which specifies the default color of the webview window. Refer to examples/loading_indicator.py for example use. Thanks to @shivaprsdv. #90
- `New` `Cocoa` Disable backspace navigation. Thanks to @shivaprsdv. #102
- `New` `Cocoa` Implementation of window.print() and window.confirm method. Thanks to @shivaprsdv. #97
- `Fix` `Cocoa` Fix non-existing localization string in save file dialog
- `New` `Winforms` Disable all the shortcut keys of web navigation
- `Fix` `Winforms` Fix load_html failing sometimes due thread violation
- `Fix` `GTK` Implement fall-through to QT, when GTK is present, but not GTK.WebKit.

## 1.6
Released 29/03/2017
- `New` `All` Quit confirmation dialog #31
- `New` `All` webview.config can be used using the dot notation (ie. webview.config.use_win32 = True)
- `New` `Winforms` Disable context menu
- `Fix` `Winforms` Application icon is now visible in the application window when frozen with PyInstaller #91
- `Fix` `Mac` load_html() is invoked as soon as the webview is ready #93
- `Fix` `QT` get_current_url() not working due a typo. Thanks @maroc81. #85
- `Fix` `GTK` Better exception handling when GTK is not found #94
- `Fix` `GTK` destroy_window() #95


## 1.5
Released 09/02/2017
- `New` `All` toggle_fullscreen function #52
- `New` `All` get_current_url function #76
- `New` `Winforms` Javascript errors are now suppressed
- `Fix` `Winforms` Fixed resizable=False not being enforced #73


## 1.4
Released 14/01/2017
- `New` `All` pip installation now supports choosing what dependencies to install. See README for more information. Thanks @josePhoenix
- `New` `All` Localization support. Refer to `examples/localization.py` for an example use
- `New` `Mac` QT5 support
- `Fix` `Windows` File dialogs are now attached to the main window
- `Fix` `Windows` Pyinstaller crash issue with an icon in Windows Forms


## 1.3
Released 31/10/2016
- `New` `Cocoa` Added View -> Fullscreen standard menu item. Thanks to @bastula.
- `New` `Cocoa` Added About menu item #45. Thanks to @bastula.
- `New` `Windows` An application icon for Windows Forms
- `Fix` `Windows` Removed unnecessary pywin32 dependencies from Windows Forms #60
- `Fix` `Linux` Thread violation in load_url in GTK implementation #59


## 1.2.2
Released 10/10/2016

- `Fix` `All` Python 2 compatibility issue in Flask Example (#52). Thanks to @bastula.
- `Fix` `Windows` Python 3 compatibility issue in Windows Forms implementation (#51)
- `Fix` `Linux` Resizing width/height: 100% problem on GTK (#53). Thanks to @klausweiss.


## 1.2.1
Released 29/09/2016

- `Fix` `Linux` GTK window failing to open. Thanks to @lchish. #50


## 1.2
Released 27/09/2016

- `New` `All` Introduced `load_html` function that allows dynamic loading of HTML code, instead of a URL. Implemented for all platforms except Win32 (use Windows Forms). Thanks to @ysobolev #39
- `New` `All`  Added an example of a Flask-based application skeleton. The example can be found in `examples/flask_app`
- `New` `Windows` Windows Forms based implementation of webview window. Requires pythonnet.
- `New` `Windows` Introduced config`"USE_WIN32"` variable that lets you choose between Win32 and Windows Forms. Default to True (Windows Forms will be made as default in the future)
- `Fix` `Windows/Linux` Got rid of installation dependencies on Windows and Linux. The dependencies now have to be installed by hand and the choice of dependencies is left to user
- `Fix` `Linux` Compatibility with Qt 5.5. Thanks to @danidee10. #48


## 1.1
Released 08/06/2016

- `New` `OSX` Add a default application menu #35. Thanks @cuibonobo
- `New` `Linux` GTK is made as default and pypi dependency added. USE_GTK environment variable is also deprecated. To use QT, set `webview.config`"USE_QT"` = True`
- `Fix` `Windows` Open folder of create_file_dialog now returns Unicode, instead of byte encoding.


## 1.0.2
Released 19/05/2016

- `Fix` `Windows` Fix a dead-lock that sometimes occurs on a window creation, when used with a HTTP server running in a separate thread.


## 1.0.1
Released 17/05/2016

- `Fix` `Windows` PyInstaller: Icon not found #29


## 1.0
Released 12/02/2016

- `New` `All` Add an ability to programmatically destroy a webview window
- `Fix` `Windows` Fullscreen mode
- `Fix` `Windows` Change setup.py to use pypiwin32 #22
- `Fix` `Windows` Relative import of win32_gen fixed on Python 3 #20. Thanks to @yoavram for the contribution
- `Fix` `Windows` FileNotFound exception on Windows 2003. Thanks to @jicho for the contribution
- `Fix` `OSX` Non-SSL URLs are allowed by default on El Capitan. Thanks to @cr0hn for the contribution


## 0.9
Released 27/11/2015

- `New` `All` Right click context menu is disabled #12
- `New` `All` Window minimum size constraints #13
- `New` `All` Save file dialog
- `New` `All` Added `directory` and `save_filename` parameters to `create_file_dialog`
- `New` `All` An option to set a default directory in a file dialog
- `New` `GTK` Introduced USE_GTK environment variable. When set, GTK is preferred over QT.
- `Fix` `Windows` Webview scrollbar sizing with a non-resizable window
- `Fix` `Windows` Add support for application icon #9
- `Fix` `Windows` Disable logging spam for comtypes


## 0.8.4

- `Fix` `Windows` Invisible scrollbars
- `Fix` `Windows` Fullscreen mode

## 0.8.3

- `Fixed` #10 Underlying browser does not resize with window under windows

## 0.8.2

Released on 08/10/2015

- `Fixed` Pressing close window button terminates the whole program on OSX

## 0.8

Released on 06/10/2015

- `New` Support for native open file / open folder dialogs
- `Fixed` #6 FEATURE_BROWSER_EMULATION not in winreg.HKEY_CURRENT_USER. Thanks to @frip for the fix.


## 0.7

Released on 08/04/2015

- `Fixed` Python 3 compatibility in Win32 module (thanks @Firnagzen) #3
- `Fixed` Floating values for window dimensions causing issues on Windows XP (thanks @Firnagzen) #4
- `Fixed` Correct IE version registry key on Windows XP (thanks @Firnagzen) #5

## 0.6

Released on 11/02/2015

- `Fixed` A problem preventing from creating a window on Windows

## 0.5

Released on 30/11/2014

- `New` Windows support
- `New` GTK3 support
- `New` pip installation
- `New` Fullscreen mode

## 0.1

Released on 20/11/2014

- First release
- Linux and OSX support
