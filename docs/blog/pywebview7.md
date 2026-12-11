<img src='/logo-no-text.png' alt='pywebview' style='max-width: 150px; margin: 50px auto 20px auto; display: block'/>


# 7.0 is out

_pywebview 7_ is here, and it is the biggest release to date. It makes the JS API safe by default, adds a WinUI 3 backend, async support and application events, and drops a few renderers that no longer work. It also fixes a large number of bugs and makes behaviour more consistent across platforms. This is a major release with breaking changes, so please read the [migration guide](/guide/migration.html) before you upgrade. For the complete list of changes, see the [changelog](/CHANGELOG.html).

If you are new to _pywebview_, it is a Python library for building desktop applications with HTML, CSS and Javascript. It does not bundle a browser. It uses the web view that your operating system already has, so your apps stay small. It runs on Windows, macOS, Linux and Android. Install it with

``` bash
pip install pywebview
```

## Secure by default

This is the biggest change in 7.0. Until now, every page shown in a window could call your Python API. That is fine when you only show your own files, but it is a problem as soon as a window follows a link to a site you do not control. A page like that could call your API, and with access to a `Window` object it could even load `file://` URLs or run script in other windows.

In 7.0 only pages you trust get the JS API. These are pages you loaded from Python, pages served by the built-in HTTP server, and pages from origins you list in the new `ALLOWED_ORIGINS` setting.

``` python
webview.settings['ALLOWED_ORIGINS'] = ['https://example.com']
```

Most applications that only load their own local files need no changes. If you load remote sites or `file://` pages, see [breaking changes](#breaking-changes) below and the [security guide](/guide/security.html).

## Application events

New events in `webview.events` are not tied to a window. `started` fires when the GUI loop is running and the first window is shown. It also fires when the running application is asked to open files or URLs, for example when a user double-clicks a document or follows a link with your custom URL scheme. `quitting` fires when the application is about to quit and it can cancel quitting.

``` python
def on_started(info):
    print(info)

webview.events.started += on_started
```

## Single instance applications

If you want only one copy of your application running, pass `single_instance=True` to `webview.start()`. A second launch hands its command line over to the first instance, which comes to the front and receives it in `started`. `webview.has_running_instance()` tells you whether another instance is running.

## Async support

JS API functions, event handlers, state handlers, menu actions and `evaluate_js` callbacks can now be `async` functions. Coroutines run on an asyncio loop that you pass with the `event_loop` parameter of `webview.start()`, or on one that pywebview starts for you.

``` python
class Api:
    async def fetch(self, url):
        async with httpx.AsyncClient() as client:
            response = await client.get(url)
        return response.text
```

Handlers of events that block the window, such as `before_show`, `before_load` and `closing`, must stay regular functions.

## WinUI 3 backend

There is a new modern Windows backend that hosts WebView2 in WinUI 3 and does not need pythonnet. Install it with `pip install "pywebview[winui3]"` and select it with `gui='winui3'`. pywebview also falls back to it when WinForms cannot be loaded. WinUI 3 needs Python 3.11 or newer and the Windows App Runtime.

## Windows improvements

Transparent windows on Windows have been a problem for a long time. They worked on some systems and not on others, and they could turn opaque after a theme change or after locking and unlocking the PC. In 7.0 transparency is built on the documented DWM per-pixel transparency instead, so I hope this long-standing issue is finally fixed. Transparent windows can also be resized now.

The DPI and scaling logic has been reworked once more. Screen positions and sizes are reported in logical pixels, as documented, `screen.scale` is correct before `webview.start()` and windows created with `screen=` are centered in the right place on scaled displays.

If you still see a transparency or scaling problem on your setup, please [open an issue](https://github.com/r0x0r/pywebview/issues).

## Cancel requests and clear data

A `request_sent` handler can now cancel a request by returning `False`. Windows, Qt and Android can cancel any request. GTK only cancels navigations and macOS only main frame navigations.

`webview.clear_data()` removes cookies, the HTTP cache and web storage for all windows. You can pick what to remove with the `webview.WebsiteData` flags.

``` python
webview.clear_data(webview.WebsiteData.CACHE)
```

## Cookie objects

`window.get_cookies()` now returns `webview.Cookie` objects. A `Cookie` is a `SimpleCookie` subclass, so code written for `SimpleCookie` keeps working. It also has typed read-only attributes: `name`, `value`, `domain`, `path`, `secure`, `httponly`, `samesite`, `expires` and `max_age`.

``` python
for cookie in window.get_cookies():
    print(cookie.name, cookie.value, cookie.expires)
```

`expires` is a timezone-aware `datetime`, or `None` for a session cookie. Cookies that cannot be parsed are left out of the list. Cookie handling is also more consistent between platforms. `get_cookies()` returns the cookies that are sent to the current page everywhere, and `clear_cookies()` waits until the cookies are gone.

## Smaller changes

- `window.minimized` and `window.maximized` report the window state.
- Console log messages include the log level, and `webview.settings['LOG_FORMAT']` changes their format.
- Frameless windows on Windows keep the native resize frame, so snapping and resizing from every edge work as they do for any other window.
- `uv sync` installs the development tools.
- Many bug fixes, especially on Android, Cocoa and in the DOM API and HTTP server.

## Fixes and consistency across platforms

A big part of this release is not new features but work on things that were broken or behaved differently depending on the platform. There are dozens of bug fixes, with most of them on Android, Cocoa, the DOM API and the built-in HTTP server.

The most important ones are the deadlock fixes. Calling a pywebview API such as `evaluate_js()`, `get_cookies()`, `window.width` or a dialog from a blocking event handler (`closing`, `before_show` or `before_load`) could hang the application. The GUI loop now keeps running while such a call waits for its result. Calling `evaluate_js()` when the window closes before the script returns no longer hangs forever either.

The same goes for platform differences. For example, `maximize()` and `restore()` now work and fire events on macOS, unsupported methods on Android log a warning instead of raising an error, and `clear_cookies()` waits until the cookies are gone on every backend.


## Breaking changes

Upgrading from 6.x may require changes in your application. The [migration guide](/guide/migration.html) has a checklist and explains each change. In short:

- Pages that are not loaded from Python and are not listed in `ALLOWED_ORIGINS` do not get the JS API. This includes pages the window reaches through links or redirects.
- `ALLOW_FILE_URLS` is off by default. On Qt, `file://` pages need it to load their own scripts, styles and images.
- `load_url()`, `load_html()`, `expose()`, `evaluate_js()`, `run_js()` and `get_cookies()` cannot be called from Javascript.
- The bridge only calls functions listed in `window.pywebview.api`. Hand-built bridge messages no longer work.
- Links opened in the system browser are limited to `http`, `https` and `mailto`.
- Window moves requested by a page are only accepted for frameless windows.
- Python 3.10 or newer is required.
- The MSHTML renderer is gone. WinForms needs the WebView2 Runtime.
- The CEF renderer is gone. It supported Python 3.9 at most, so it could not load anyway.
- The deprecated `OPEN_DIALOG`, `FOLDER_DIALOG`, `SAVE_DIALOG`, `DRAG_REGION_SELECTOR` and `Window.set_window_size()` are removed. Use `webview.FileDialog`, `webview.settings['DRAG_REGION_SELECTOR']` and `Window.resize()`.

## Learn more

Ready to try _pywebview 7_? Start with the [migration guide](/guide/migration.html), then see the [usage guide](/guide/usage.html), [API reference](/api.html) and [examples](/examples).

## Support the project

_pywebview_ continues to be primarily a one-person project, updated when time allows. Your contributions make a real difference! The best way to help is by submitting pull requests - bug fixes are always welcome, and for new features, please create an issue to discuss first. Check out the [contributing guide](/contributing) to get started.

If _pywebview_ has been useful for your projects and you'd like to see continued development, consider sponsoring the project. Companies can become sponsors to gain exposure and connect with the Python developer community.

<div class="center spc-l spc-vertical">
	<a href="https://github.com/sponsors/r0x0r">
		<img src='/github_sponsor_button.png' alt='Sponsor on Github' style="max-width: 250px"/>
	</a>
</div>

<div class="center spc-l spc-vertical">
	<a href="https://opencollective.com/pywebview/donate" target="_blank">
		<img src="https://opencollective.com/pywebview/donate/button@2x.png?color=blue" width=300 />
	</a>
</div>

<div class="center spc-l spc-vertical">
	<a href="https://www.patreon.com/bePatron?u=13226105" data-patreon-widget-type="become-patron-button">
		<img src='https://c5.patreon.com/external/logo/become_a_patron_button.png' alt='Become a Patron!'/>
	</a>
</div>

<div class="center spc-l spc-vertical">
	<a href="http://bit.ly/2eg2Z5P" target="_blank">
		<img src="/paypal.png"/>
	</a>
</div>
