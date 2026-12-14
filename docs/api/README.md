
# API

## webview.active_window

``` python
webview.active_window()
```

Get an instance of the currently active window

## webview.clear_data

``` python
webview.clear_data(data=WebsiteData.ALL)
```

Remove website data from the web engine. Windows share their website data, so the data is removed for all windows. `data` selects the kinds of data to remove. It takes values of the `webview.WebsiteData` enum, which you can combine with `|`:

* `WebsiteData.COOKIES` - cookies, including `HttpOnly` cookies.
* `WebsiteData.CACHE` - the HTTP cache in memory and on disk.
* `WebsiteData.STORAGE` - local storage, session storage, IndexedDB, Cache Storage and service workers.
* `WebsiteData.ALL` - all of the above. This is the default.

Call it after `webview.start()` while a window is open, for example in the function passed to `webview.start()` or in a menu action. It waits until the first window has loaded its first page, and returns once the data is removed. Qt before 6.7 does not report when the cache is removed, so there `clear_data()` waits one second for it instead. A page that is already open can keep data that it has already read, such as local storage values. Reload the page to use the new state.

``` python
from webview import WebsiteData

webview.clear_data(WebsiteData.CACHE | WebsiteData.COOKIES)
```

Qt cannot remove web storage, so `WebsiteData.STORAGE` is ignored there with a warning. On Android, the cache is shared by all WebViews of the application.

::: warning
On Qt, clearing the cache resets the network connection of the web engine. Pages that are open cannot load anything after that, so requests such as `fetch()` fail until the page is reloaded. Reload or navigate the open windows after `webview.clear_data(WebsiteData.CACHE)`, e.g. with `window.load_url(window.get_current_url())`.
:::

#### Examples

* [Clear data](/examples/clear_data.html)

## webview.has_running_instance

``` python
webview.has_running_instance()
```

Return `True` if another instance of the application is running in [single instance mode](#webview-start), and `False` otherwise, including when called in the running instance itself. Use it to run code that a launch handing over to the running instance does not need. The result is advisory, as an instance may start or exit right after the check, so `webview.start(single_instance=True)` remains the authoritative check.

``` python
if not webview.has_running_instance():
    load_expensive_resources()
```

## webview.create_window

``` python
webview.create_window(title, url=None, html=None, js_api=None, width=800, height=600,
                      x=None, y=None, screen=None, resizable=True, fullscreen=False,
                      min_size=(200, 100), hidden=False, frameless=False,
                      easy_drag=True, shadow=True, focus=True, minimized=False, maximized=False, menu=[],
                      on_top=False, confirm_close=False, background_color='#FFFFFF',
                      transparent=False, text_select=False, zoomable=False,
                      draggable=False, vibrancy=False, server=None, http_port=None, server_args={},
                      localization=None)
```

Create a new _pywebview_ window and returns its instance. Can be used to create multiple windows (except Android). Window is not shown until the GUI loop is started. If the function is invoked during the GUI loop, the window is displayed immediately.

* `title` - Window title
* `url` - URL to load. If the URL does not have a protocol prefix, it is resolved as a path relative to the application entry point. Alternatively a WSGI server object can be passed to start a local web server.
* `html` - HTML code to load. If both URL and HTML are specified, HTML takes precedence.
* `js_api` - Expose a python object to the Javascript domain of the current `pywebview` window. Methods of the `js_api` object can be invoked from Javascript by calling `window.pywebview.api.<methodname>(<parameters>)` functions. Exposed function return a promise that return once function returns. Only basic Python objects (like int, str, dict, ...) can be returned to Javascript. Methods can be `async`; the promise resolves to the coroutine's result. Coroutines run on the event loop passed to `webview.start(event_loop=...)`, or on one started automatically.
* `width` - Window width in logical pixels. Default is 800px.
* `height` - Window height in logical pixels. Default is 600px.
* `x` - Window x coordinate in logical pixels. Default is centered.
* `y` - Window y coordinate in logical pixels. Default is centered.
* `screen` - Screen to display window on. `screen` is a screen instance returned by `webview.screens`.
* `resizable` - Whether window can be resized. Default is True
* `fullscreen` - Start in fullscreen mode. Default is False
* `min_size` - a (width, height) tuple that specifies a minimum window size in logical pixels. Default is 200x100
* `hidden` - Create a window hidden by default. Default is False
* `frameless` - Create a frameless window. Default is False.
* `easy_drag` - Easy drag mode for frameless windows. Window can be moved by dragging any point. Default is True. Note that easy_drag has no effect with normal windows. To control dragging on an element basis, see [drag area](#drag-area) for details.
* `shadow` - Add window shadow. Default is True. _Windows only_.
* `focus` - Create a non-focusable window if False. Default is True.
* `minimized` - Display window minimized
* `maximized` - Display window maximized
* `menu` - A list of `Menu` objects to create a window specific menu. This menu overrides the application menu specified in `webview.start`. Not supported on GTK.
* `on_top` - Set window to be always on top of other windows. Default is False.
* `confirm_close` - Whether to display a window close confirmation dialog. Default is False
* `background_color` - Background color of the window displayed before WebView is loaded. Specified as a hex color. Default is white.
* `transparent` - Create a transparent window. On Windows, supported only by the WinForms backend with EdgeChromium. Default is False. Note that this setting does not hide or make window chrome transparent. To hide window chrome set `frameless` to True. On Windows, a transparent frameless window has no native resize frame, so it cannot be resized or snapped from its edges.
* `text_select` - Enables document text selection. Default is False. To control text selection on per element basis, use [user-select](https://developer.mozilla.org/en-US/docs/Web/CSS/user-select) CSS property.
* `zoomable` - Enable document zooming. Default is False
* `draggable` - Enable image and link object dragging. Default is False
* `vibrancy` - Enable window vibrancy. Default is False. macOS only.
* `server` - A custom WSGI server class for this window. Defaults to the `server` passed to `webview.start()`, which defaults to BottleServer.
* `http_port` - Port number for the HTTP server of this window. By default the port is randomized.
* `server_args` - Dictionary of arguments to pass through to the server instantiation
* `localization` - pass a localization dictionary for per window localization.

## webview.start

``` python
webview.start(func=None, args=None, localization={}, gui=None, debug=False,
              http_server=False, http_port=None, user_agent=None, private_mode=True,
              storage_path=None, menu=[], server=http.BottleServer, ssl=False,
              server_args={}, icon=None, event_loop=None, single_instance=False):
```

Start a GUI loop and display previously created windows. This function must be called from a main thread.

* `func` - function to invoke upon starting the GUI loop. Can be an `async` function, in which case it runs on the asyncio event loop (see `event_loop`).
* `args` - function arguments. Can be either a single value or a tuple of values.
* `localization` - a dictionary with localized strings. Default strings and their keys are defined in localization.py
* `gui` - force a specific GUI. Allowed values are `qt`, `gtk`, `edgechromium` or `winui3` depending on a platform. See [Web Engine](/guide/web_engine.md) for details.
* `debug` - enable debug mode. See [Debugging](/guide/debugging.md) for details.
* `http_server` - enable built-in HTTP server for absolute local paths. For relative paths HTTP server is started automatically and cannot be disabled. For each window, a separate HTTP server is spawned. This option is ignored for non-local URLs.
* `http_port` - specify a port number for the HTTP server. By default port is randomized.
* `user_agent` - change user agent string.
* `private_mode` - Control whether cookies and other persistant objects are stored between session. By default private mode is on and nothing is stored between sessions.
* `storage_path` - An optional location on hard drive where to store persistant objects like cookies and local storage. By default `~/.pywebview` is used on *nix systems and `%APPDATA%\pywebview` on Windows.
* `menu` - Pass a list of Menu objects to create an application menu. See [this example](/examples/menu.html) for usage details.
* `server` - A custom WSGI server instance. Defaults to BottleServer.
* `ssl` - If using the default BottleServer (and for now the GTK backend), will use SSL encryption between the webview and the internal server. You need to have `cryptography` pip dependency installed in order to use `ssl`. It is not installed by default.
* `server_args` - Dictionary of arguments to pass through to the server instantiation
* `icon` - path to application icon. Generally icon should be specified during bundling, but if you need to set it manually, you can use this parameter. Supported formats are `.ico` on Windows and `.icns` on macOS. On Linux support depends on the desktop environment, but generally `.png` icons are supported.
* `event_loop` - an asyncio event loop for `async` JS API functions and event handlers. If the loop is not running, _pywebview_ runs it in a background thread. Do not pass the loop that calls `webview.start`: `start` blocks that loop, so a `WebViewException` is raised. If `event_loop` is not set, _pywebview_ starts a loop when the first coroutine runs and closes it when the GUI loop exits. Pending pywebview callback submissions are cancelled on exit, including when a loop is supplied. A supplied loop and its unrelated tasks are left running; stopping and closing that loop is the caller's responsibility.
* `single_instance` - allow only one running instance of the application. A later launch hands its command line to the running instance, and `webview.start` returns in the later process without starting the GUI. The running instance restores its window if it is minimized, shows and focuses it, and fires [webview.events.started](#webview-events-started) with the command line of the later launch. The application is identified by the path of its executable or main script, so copies of the application in different folders run separately. A symbolic link to the application identifies the same application. Instances of different users do not see each other. On Windows, a launch hands over only to a running instance of the same user. Code that runs before `webview.start` runs in every launch, including in launches that hand over to the running instance. Use [webview.has_running_instance](#webview-has-running-instance) to skip it.

#### Examples

* [Simple window](/examples/simple_browser.html)
* [Multi-window](/examples/multiple_windows.html)

## webview.events

Application events, which are not bound to a window. Subscribe to them before calling `webview.start()`, using the same `+=` and `-=` syntax as [window events](#window-events). Handlers do not receive a window. Use [webview.active_window](#webview-active-window) or `webview.windows` to reach one.

### webview.events.started

The event is fired when the application starts and whenever the running application is asked to open files or URLs:

* once on every call of `webview.start()`, when the GUI loop is running and the first window is shown, or closed before it was shown
* on macOS, for files and URLs opened through Finder or the `open` command while the application is running
* on Android, for `VIEW` intents while the application is running
* in [single instance mode](#webview-start), for every later launch of the application, also one without arguments

The handler receives a dictionary:

* `files` - absolute paths of the files the operating system asks to open. Empty for a command line.
* `urls` - URLs the operating system asks to open, e.g. `myapp://item/1` for a custom URL scheme registered by the application. Empty for a command line.
* `argv` - command line arguments of the launch. Empty when the operating system delivers files or URLs without a command line, and on later calls of `webview.start()` in the same process.
* `cwd` - working directory of the launch

How files and URLs arrive depends on the platform:

* On Windows and Linux, the operating system passes files and URLs on the command line, and there is no other channel to deliver them. _pywebview_ does not guess which arguments name files, as only the application knows its own options, so `files` and `urls` are empty and the arguments are in `argv`. Resolve relative paths against `cwd`. Opening a file while the application is running starts a new instance of the application, unless `webview.start(single_instance=True)` is used, which fires the event in the running instance instead.
* On macOS, files and URLs opened at launch are delivered with the first event of `webview.start()`.
* On Android, documents are copied to the cache directory of the application, and `files` contains the paths of the copies. A document that is still being copied when the window is shown is delivered with an event of its own.

Handle every event the same way, whether it is the first one or a later one. The application must register the file types and URL schemes it opens, see [Opening files](/guide/freezing.html#opening-files). A handler that takes no arguments is called without the dictionary. This event is non-blocking, but its handlers run one launch after another, so that launches are delivered in order. A handler that takes long holds up later launches, so return quickly and run long tasks in a thread.

``` python
def on_started(launch):
    # On Windows and Linux, files arrive as command line arguments
    paths = [os.path.join(launch['cwd'], arg) for arg in launch['argv']]
    files = launch['files'] + [path for path in paths if os.path.isfile(path)]

    for path in files:
        webview.windows[0].evaluate_js(f'openDocument({json.dumps(path)})')

webview.events.started += on_started
```

[Example](/examples/open_file.html)

### webview.events.quitting

The event is fired when the application is about to quit: when the last window passes its [closing](#window-events-closing) event and its close confirmation, when the last window is closed with [window.destroy()](#window-destroy), or when the application is quit on macOS, e.g. with Cmd+Q. It is not fired when the Android back button moves the application to the background. If the event handler returns `False`, quitting is cancelled and the windows stay open. It is not fired if closing is cancelled, also not by the user in the close confirmation. Use it to ask whether to save changes once for the whole application. This event is blocking. Handlers must be regular functions.

## webview.screens

``` python
webview.screens
```

Return a list of available displays (as `Screen` objects) with the primary display as the first element of the list.

#### Examples

* [Simple window](/examples/screens.html)

## webview.settings

``` python
webview.settings = {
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
  'WEBVIEW2_RUNTIME_PATH': None
}
```

Additional options that override default behaviour of _pywebview_ to address popular feature requests.

* `ALLOW_DOWNLOADS` Allow file downloads. Disabled by default.
* `ALLOW_FILE_URLS` Allow scripts on `file://` pages to read other local files. Disabled by default. On Qt, it must be enabled for `file://` pages to load their own scripts, styles and images. See [Security](/guide/security.md#local-files).
* `ALLOWED_ORIGINS` Additional origins, such as `'https://example.com'`, whose pages get the JS API: the functions in `window.pywebview.api`, `window.pywebview.token` and `window.state`. Pages loaded from Python with `create_window`, `load_url` or `load_html` get it automatically, except plain `http://` URLs on another machine, which can be modified in transit and must be listed here (loopback addresses such as the built-in HTTP server are not affected). Pages the window navigates to on its own, by following a link or a redirect, get it only if their origin is listed. Other pages still get `window.pywebview` for `evaluate_js()` and the DOM API. `['*']` allows every origin. Empty by default. Changes apply from the next page load; an open page keeps the access it was given when it loaded. See [Security](/guide/security.md#which-pages-get-the-js-api).
* `DRAG_REGION_SELECTOR` CSS selector for a drag region in easy drag mode. Default selector is `.pywebview-drag-region`.
* `DRAG_REGION_DIRECT_TARGET_ONLY` When set to True, only elements that directly match the drag region selector are draggable. When False, child elements of a drag region are also draggable. Default is False.
* `DEFAULT_HTTP_PORT` Port used for the internal HTTP server when private mode is disabled and no explicit port is given. Default is 42001.
* `IGNORE_SSL_ERRORS` Ignore SSL errors. Disabled by default.
* `JS_API_MAX_DEPTH` Maximum depth of nested `js_api` objects that are walked when exposing functions to Javascript. Guards against runaway recursion into objects whose attributes return a fresh object on every access (e.g. native GUI objects). Default is 10.
* `LOG_FORMAT` Format of pywebview's console log messages, using Python's [`logging.Formatter`](https://docs.python.org/3/library/logging.html#logging.Formatter) percent-style syntax. Default is `'[%(name)s] %(levelname)-8s %(message)s'`, with left-aligned log levels so messages line up. Changes take effect on the next log message, including before `webview.start()`. For example, set `webview.settings['LOG_FORMAT'] = '%(asctime)s [%(levelname)s] %(message)s'` to include timestamps. This does not change application-provided logging handlers or the log level selected by `PYWEBVIEW_LOG` and debug mode.
* `OPEN_EXTERNAL_LINKS_IN_BROWSER`. Open `target=_blank` link in an external browser. Enabled by default.
* `OPEN_DEVTOOLS_IN_DEBUG` Open devtools automatically in debug mode. Enabled by default.
* `REMOTE_DEBUGGING_PORT` Enable remote debugging when using `edgechromium`, `winui3` or `qt`. Disabled by default.
* `SHOW_DEFAULT_MENUS` Show default menu on Cocoa. Enabled by default.
* `WEBVIEW2_RUNTIME_PATH` Path to WebView2 runtime. You can use relative paths, which will be resolved relative to the application entry point with support of path resolution for most bundlers. If not set, the system installed runtime is used if present.

#### Examples

* [File downloads](/examples/downloads.html)


## webview.token

``` python
webview.token
```

A CSRF token property unique to the session. The same token is exposed as `window.pywebview.token`. See [Security](/guide/security.md) for usage details.

## webview.dom

### webview.dom.DOMEventHandler

``` python
DOMEventHandler(callback, prevent_default=False, stop_propagation=False, stop_immediate_propagation=False, debounce=0)
```

A container for an event handler used to control propagation or default behaviour of the event. If `debounce` is greater than zero, Python event handler is debounced by a specified number of milliseconds. This can be useful for events like `dragover` and `mouseover` that generate a constant stream of events resulting in poor performance.

`DOMEventHandler` can be used to get a full path of droppped files in `drop` event on the Python side. The file path information is stored in `event['dataTransfer']['files'][0]['pywebviewFullPath']` property of the event object. See [this example](/examples/drag_drop.html) for details.

#### Examples

``` python
element.events.click += DOMEventHandler(on_click, prevent_default=True, stop_propagation=True, stop_immediate_propagation=True)
element.events.mouseover += DOMEventHandler(on_click, debounce=500)
```

### webview.dom.ManipulationMode

Enum that sets the position of a manipulated DOM element. Possible values are:

* `LastChild` - element is inserted as a last child of the target
* `FirstChild` - element is inserted as a firt child of the target
* `Before` - element is inserted before the target
* `After` - element is inserted after the target
* `Replace` - element is inserted replacing the target

Used by `element.append`, `element.copy`, `element.move` and `window.dom.create_element` functions.

## webview.Element

### element.attributes

Get or modify element's attributes. `attributes` is a `PropsDict` dict-like object that implements most of dict functions. To add an attribute, you can simply assign a value to a key in `attributes`. Similarly, to remove an attribute, you can set its value to None.

#### Examples

``` python
element.attributes['id'] = 'container-id' # set element's id
element.attributes['data-flag'] = '1337'
element.attributes['id'] = None # remove element's id
del element.attributes['data-flag'] # remove element's data-flag attribute
```

### element.classes

``` python
element.classes
```

Get or set element's classes. `classes` is a `ClassList` list-like object that implements a subset of list functions like `append`, `remove` and `clear`. Additionally it has a `toggle` function for toggling a class.

#### Examples

``` python
element.classes = ['container', 'red', 'dotted'] # overwrite element's classes
element.classes.remove('red') # remove red class
element.classes.add('blue') # add blue class
element.classes.toggle('dotted')
```

### element.append

``` python
element.append(html, mode=webview.dom.ManipulationMode.LastChild)
```

Insert HTML content to the element as a last child. To control the position of the new element, use the `mode` parameter. See [Manipulation mode](/api.html#webviewdommanipulationmode) for possible values.

### element.blur

``` python
element.blur()
```

Blur element.

### element.children

``` python
element.children
```

Get element's children elements. Returns a list of `Element` objects.

### element.copy

``` python
element.copy(target=None, mode=webview.dom.ManipulationMode.LastChild, id=None)
```

Create a new copy of the element. `target` can be either another `Element` or a DOM selector string. If target is omitted, a copy is created in the current element's parent. To control the position of the new element, use the `mode` parameter. See [Manipulation mode](/api.html#webviewdommanipulationmode) for possible values. The id parameter is stripped from the copy. Optionally you can set the id of the copy by specifying the `id` parameter.

### element.empty

``` python
element.empty()
```

Empty element by removing all its children.

### element.events

``` python
element.events
```

A container object of element's all DOM events, ie `events.click`, `event.keydown`. This container is dynamically populated and its contents depend on the events a node has. To subscribe to a DOM event, use the `+=` syntax, e.g. `element.events.click += callback`. Similarly to remove an event listener use `-=`, eg. `element.events.click -= callback`. Callback can be either a function or an instance of `DOMEventHandler` if you need to control propagation of the event. The callback can be an `async` function. Coroutines run on the event loop passed to `webview.start(event_loop=...)`, or on one started automatically.

### element.focus

``` python
element.focus()
```

Focus element.

### element.focused

``` python
element.focused
```

Get whether the element is focused.

### element.hide

``` python
element.hide()
```

Hide element by setting `display: none`.

### element.id

``` python
element.id
```

Get or set element's id. None if id is not set.

### element.move

``` python
element.move(target, mode=webview.dom.ManipulationMode.LastChild)
```

Move element to the `target` that can be either another `Element` or a DOM selector string.  To control the position of the new element, use the `mode` parameter. See [Manipulation mode](/api.html#webviewdommanipulationmode) for possible values.

#### Examples

[DOM Manipulation](/examples/dom_manipulation.html)

### element.next

``` python
element.next
```

Get element's next sibling. None if no sibling is present.

### element.off

``` python
element.off(event, callback)
```

Remove an event listener. Identical to `element.event.event_name -= callback`.

#### Examples

``` python
# these two are identical
element.off('click', callback_func)
element.events.click -= callback_func
```

[DOM Events](/examples/dom_events.html)

### element.on

``` python
element.on(event, callback)
```

Add an event listener to a DOM event. Callback can be either a function or an instance of `DOMEventHandler` if you need to control propagation of the event. Identical to `element.event.event_name += callback`.

#### Examples

```
# these two are identical
element.on('click', callback_func)
element.events.click += callback_func
```

[DOM Events](/examples/dom_events.html)

### element.parent

``` python
element.parent
```

Get element's parent `Element` or None if root element is reached.

### element.previous

``` python
element.previous
```

Get element's previous sibling. None if no sibling is present.

### element.remove

``` python
element.remove()
```

Remove element from DOM. `Element` object is not destroyed, but marked as removed. Trying to access any properties or invoke any functions of the element will result in a warning.

[DOM Manipulation](/examples/dom_manipulation.html)


### element.show

``` python
element.show()
```

Show hidden element. If element was hidden with `element.hide()`, a previous display value is restored. Otherwise `display: block` is set.

[DOM Manipulation](/examples/dom_manipulation.html)


### element.style

Get or modify element's styles. `style` is a `PropsDict` dict-like object that implements most of dict functions. To add a style declraration, you can simply assign a value to a key in `attributes`. Similarly, to reset a declaration, you can set its value to None.

#### Examples

``` python
element.style['width'] = '100px' # set element's width to 100px
element.style['display'] = 'flex' # set element's display property to flex
element.style['width'] = None # reset width to auto
del element.attributes['display'] # reset display property to block
```

### element.tabindex

``` python
element.tabindex
```

Get or set element's tabindex.

### element.tag

``` python
element.tag
```

Get element's tag name.

### element.text

``` python
element.text
```

Get or set element's text content.

### element.toggle

``` python
element.toggle()
```

Toggle element's visibility.

### element.value

``` python
element.value
```

Get or set element's value. Applicable only to input elements that have a value.

### element.visible

``` python
element.visible
```

Get whether the element is visible.

## webview.Menu

Used to create an application menu. See [this example](/examples/menu.html) for usage details.

### menu.Menu

`Menu(title, items=[])`.
Instantiate to create a menu that can be either top level menu or a nested menu. `title` is the title of the menu and `items` is a list of actions, separators or other menus. If title is `"__app__"`, then the menu is treated as an application menu on macOS and ignored on other platforms.

### menu.MenuAction

`MenuAction(title, function)`
Instantiate to create a menu item. `title` is the name of the item and function is a callback that should be called when menu action is clicked. The callback can be an `async` function. Coroutines run on the event loop passed to `webview.start(event_loop=...)`, or on one started automatically.

### menu.MenuSeparator

`MenuSeparator()`
Instantiate to create a menu separator.

## webview.Screen

Represents a display found on the systems. A list of `Screen` objects is returned by `webview.screens` property.

All coordinate and dimension properties (`x`, `y`, `width`, `height`) are in logical pixels. Use the `physical_*` properties to access physical pixel values.

### screen.height

``` python
screen.height
```

Get display height in logical pixels.

### screen.width

``` python
screen.width
```

Get display width in logical pixels.

### screen.x

``` python
screen.x
```

Get X coordinate of the top-left corner of the display in logical pixels.

### screen.y

``` python
screen.y
```

Get Y coordinate of the top-left corner of the display in logical pixels.

### screen.scale

``` python
screen.scale
```

Get the scale factor (DPI scale) for this display. For example, a value of `2.0` indicates a Retina or HiDPI display with 2x scaling, while `1.0` indicates a standard DPI display.

### screen.physical_width

``` python
screen.physical_width
```

Get display width in physical pixels. Equal to `width * scale` on most platforms. On the WinUI3 backend with a mixed-DPI multi-monitor setup, see the note under `screen.physical_x` below — the same exception applies here.

### screen.physical_height

``` python
screen.physical_height
```

Get display height in physical pixels. Equal to `height * scale` on most platforms; see `screen.physical_x` below for the WinUI3 mixed-DPI exception.

### screen.physical_x

``` python
screen.physical_x
```

Get X coordinate of the top-left corner of the display in physical pixels. Equal to `x * scale` on most platforms. On the **WinUI3** backend with a mixed-DPI multi-monitor setup, every screen's `x`/`y`/`width`/`height` are reported in a single desktop-wide coordinate system shared by every screen (so screens tile without overlapping), computed using a single scale factor that can differ from this screen's own `scale` (which still reflects its true DPI, e.g. for `dpi`) — in that case `physical_x`/`physical_y`/`physical_width`/`physical_height` reflect the true physical geometry using that shared scale instead of `scale`. Other backends (WinForms, GTK, Qt, Cocoa) always use `scale` directly.

### screen.physical_y

``` python
screen.physical_y
```

Get Y coordinate of the top-left corner of the display in physical pixels. Equal to `y * scale` on most platforms; see `physical_x` above for the WinUI3 mixed-DPI exception.

### screen.dpi

``` python
screen.dpi
```

Get the DPI (dots per inch) for this display. Calculated as `scale * 96`. Standard DPI is 96, so a 2x scaled display would report 192 DPI.


## webview.Window

Represents a window that hosts webview. `window` object is returned by `create_window` function.

### window.title

``` python
window.title
```

Get or set title of the window.

### window.on_top

``` python
window.on_top
```

Get or set whether the window is always on top.

### window.minimized

``` python
window.minimized
```

Get whether the window is minimized. The value is updated by the [minimized](#window-events-minimized), [maximized](#window-events-maximized) and [restored](#window-events-restored) events. Before the window is shown, it is the `minimized` argument of `create_window`. Read only.

### window.maximized

``` python
window.maximized
```

Get whether the window is maximized (fullscreen on macOS). A maximized window that is minimized stays maximized. The value is updated by the [maximized](#window-events-maximized) and [restored](#window-events-restored) events. Before the window is shown, it is the `maximized` argument of `create_window`. Read only.

### window.x

``` python
window.x
```

Get X coordinate of the top-left corner of the window in logical pixels.

### window.y

``` python
window.y
```

Get Y coordinate of the top-left corner of the window in logical pixels. For macOS Y-coordinate is measured from the bottom of the screen, but for consistency with other platforms it is converted to a coordinate system with Y=0 at the top of the screen.

### window.width

``` python
window.width
```

Get width of the window in logical pixels.

### window.height

``` python
window.height
```

Get height of the window in logical pixels.

### window.clear_cookies

``` python
window.clear_cookies()
```

Clear all the cookies including `HttpOnly` ones.

#### Example

* [Cookies](/examples/cookies.html)


### window.create\_confirmation\_dialog

``` python
window.create_confirmation_dialog(title, message)
```

Create a confirmation (Ok / Cancel) dialog.

### window.create\_file\_dialog

``` python
window.create_file_dialog(dialog_type=FileDialog.OPEN, directory='', allow_multiple=False, save_filename='', file_types=())
```

Create an open file (`webview.FileDialog.OPEN`), open folder (`webview.FileDialog.FOLDER`) or save file (`webview.FileDialog.SAVE`) dialog.

Return a tuple of selected files, None if cancelled.

* `allow_multiple=True` enables multiple selection.
* `directory` Initial directory.
* `save_filename` Default filename for save file dialog.
* `file_types` A tuple of supported file type strings in the open file dialog. A file type string must follow this format `"Description (*.ext1;*.ext2...)"`.

If the argument is not specified, then the `"All files (*.*)"` mask is used by default. The 'All files' string can be changed in the localization dictionary.

#### Examples

* [Open-file dialog](/examples/open_file_dialog.html)
* [Save-file dialog](/examples/save_file_dialog.html)

### window.destroy

``` python
window.destroy()
```

Destroy the window. The window fires its [closing](#window-events-closing) event and shows the close confirmation first, and its closing can be cancelled, as when the user closes it.

[Example](/examples/destroy_window.html)

### window.evaluate_js

``` python
window.evaluate_js(script, callback=None)
```

Execute Javascript code. `evaluate_js` cannot be called from Javascript, even if the window is reachable through `js_api`. The last evaluated expression is returned. If callback function is supplied, then promises are resolved and the callback function is called with the result as a parameter. Javascript types are converted to Python types, eg. JS objects to dicts, arrays to lists, undefined to None. DOM nodes are serialized using custom serialization. Functions are omitted and circular references are converted to the `[Circular Reference]` string literal. `webview.error.JavascriptException` is thrown if executed codes raises an error. The callback can be an `async` function. Coroutines run on the event loop passed to `webview.start(event_loop=...)`, or on one started automatically.
r-strings is a recommended way to load Javascript. Note that the `evaluate_js` employs `eval`, which will fail if `unsafe-eval` CSP is set. Alternatively you may use `window.run_js(code)` that executes Javascript code as is without returning a result.

### window.expose

Expose a Python function or functions to JS API. Functions are exposed as `window.pywebview.api.func_name`. Functions can be `async`. Coroutines run on the event loop passed to `webview.start(event_loop=...)`, or on one started automatically. `expose` cannot be called from Javascript, and raises `webview.errors.SecurityException` if passed a protected `Window` method, such as `load_url`. See [Security](/guide/security.md#protected-methods). `SecurityException` is a subclass of `WebViewException`.

[Example](/examples/expose.html)

### window.get_cookies

``` python
window.get_cookies()
```

Return a list of all the cookies set for the current website. The list includes `HttpOnly` cookies, which Javascript cannot read. Each item is a `webview.Cookie`, which holds one cookie. `Cookie` is a subclass of [SimpleCookie](https://docs.python.org/3/library/http.cookies.html), so code written for `SimpleCookie` keeps working. It also has these read-only attributes:

* `name` - cookie name
* `value` - cookie value, as the browser stores it
* `domain` - cookie domain, as the platform reports it. Some platforms add a leading dot.
* `path` - cookie path
* `secure` - `True` if the cookie is sent only over HTTPS
* `httponly` - `True` if the cookie is hidden from JavaScript
* `samesite` - the SameSite policy the browser engine applies: `'strict'`, `'lax'` or `'none'`, or `None` if the platform does not report it. For a cookie set without SameSite, WebKit (Cocoa) reports `'none'` and Chromium (EdgeChromium, WinUI3) reports `'lax'`.
* `expires` - expiry time as a timezone-aware `datetime`, or `None` if not set
* `max_age` - lifetime in seconds, or `None` if not set. GTK and Qt can report this instead of `expires`.

``` python
for cookie in window.get_cookies():
    print(cookie.name, cookie.value, cookie.expires)
```

`get_cookies` cannot be called from Javascript, even if the window is reachable through `js_api`.

### window.get_current_url

``` python
window.get_current_url()
```

Return the current URL. None if no url is loaded.

[Example](/examples/get_current_url.html)

### window.get_elements

``` python
window.get_elements(selector)
```

*DEPRECATED*. Use `window.dom.get_elements` instead.

[Example](/examples/get_elements.html)

### window.hide

``` python
window.hide()
```

Hide the window.

[Example](/examples/hide_window.html)


### window.load_css

``` python
window.load_css(stylesheet)
```

Load CSS as a string.

[Example](/examples/load_css.html)


### window.load_html

``` python
window.load_html(html, base_uri=base_uri())
```

Load HTML code. Base URL for resolving relative URLs is set to the directory the program is launched from. Note that you cannot use hashbang anchors when HTML is loaded this way. `load_html` cannot be called from Javascript, even if the window is reachable through `js_api`.

[Example](/examples/load_html.html)

### window.load_url

``` python
window.load_url(url)
```

Load a new URL. A local file must be inside the folder served by the window's HTTP server; for a file outside it, `load_url` raises `webview.SecurityException`. `load_url` cannot be called from Javascript, even if the window is reachable through `js_api`.

[Example](/examples/change_url.html)

### window.maximize

``` python
window.maximize()
```

Maximize window.

[Example](/examples/window_state.html)

### window.minimize

``` python
window.minimize()
```

Minimize window.

[Example](/examples/window_state.html)

### window.move

``` python
window.move(x, y)
```

Move window to a new position. `x` and `y` are in logical pixels.

[Example](/examples/move_window.html)


### window.native

``` python
window.native.Handle # get application window handle on Windows
```

Get a native window object. This can be useful for applying custom styling to the window. Object type depends on the platform

`System.Windows.Form` - Windows
`AppKit.NSWindow` - macOS
`Gtk.ApplicationWindow` - GTK
`QMainWindow` - QT
`kivy.uix.widget.Widget` - Android

The `native` property is available after the `before_show` event is fired.

You can also each platform's WebView object via `window.native.webview`. WebView's types are as follows.

`Microsoft.Web.WebView2.WinForms.WebView2` - Windows / EdgeChromium
`WebKit.WKWebView` - macOS
`gi.repository.WebKit2.WebView` - GTK
`QtWebEngineWidgets.QWebEngineView` /  `QtWebKitWidgets.QWebView`- QT
`android.webkit.WebView` - Android


### window.resize

``` python
window.resize(width, height, fix_point=FixPoint.NORTH | FixPoint.WEST)
```

Resize window. `width` and `height` are in logical pixels. Optional parameter fix_point specifies in respect to which point the window is resized. The parameter accepts values of the `webview.window.FixPoint` enum (`NORTH`, `SOUTH`, `EAST`, `WEST`)

[Example](/examples/window_state.html)

### window.restore

``` python
window.restore()
```

Restore a minimized or maximized window. A minimized window that was maximized is maximized again.

[Example](/examples/window_state.html)

### window.run_js

``` python
window.run_js('document.body.style.color = "deepred"')
```

Execute Javascript as is without wrapping it in `eval` and helper code. The value of the last expression is returned, converted to a Python value as in `evaluate_js`. Errors in the code are not reported, and promises, DOM nodes and circular references are not converted. `None` is returned when the code returns nothing, or when `run_js` is called from the GUI thread, for example in a `before_show` handler. `run_js` cannot be called from Javascript, even if the window is reachable through `js_api`.

[Example](/examples/run_js.html)


### window.set_title

``` python
window.set_title(title)
```

*DEPRECATED*. Use `window.title` instead. Change the title of the window.

[Example](/examples/window_title_change.html)

### window.show

``` python
window.show()
```

Show the window if it is hidden. Has no effect otherwise

[Example](/examples/hide_window.html)

### window.toggle_fullscreen

``` python
window.toggle_fullscreen()
```

Toggle fullscreen mode on the active monitor.

[Example](/examples/toggle_fullscreen.html)

### window.dom.body

``` python
window.body
```

Get document's body as an `Element` object

### window.dom.create_element

``` python
window.create_element(html, parent=None, mode=webview.dom.ManipulationMode.LastChild)
```

Insert HTML content and returns the Element of the root object. `parent` can be either another `Element` or a DOM selector string. If parent is omitted, created DOM is attached to document's body. To control the position of the new element, use the `mode` parameter. See [Manipulation mode](/api.html#webviewdommanipulationmode) for possible values.

### window.dom.document

``` python
window.document
```

Get `window.document` of the loaded page as an `Element` object

### window.dom.get_element

``` python
window.dom.get_element(selector: str)
```

Get a first `Element` matching the selector. None if not found.

### window.dom.get_elements

``` python
window.dom.get_elements(selector: str)
```

Get a list of `Element` objects matching the selector.

### window.dom.window

Get DOM document's window `window` as an `Element` object

## Window events

Window object exposes lifecycle and window management events. To subscribe to an event, use the `+=` syntax, e.g. `window.events.loaded += func`. To unsubscribe, use the `-=` syntax, e.g. `window.events.loaded -= func`. Duplicate subscriptions are ignored. To access the window object from a handler, add a `window` parameter as the first positional argument of the handler.

Events are either blocking or non-blocking:

| Event | Type | When the handler runs | Async handlers |
| --- | --- | --- | --- |
| `before_show`, `before_load`, `closing`, `initialized`, `request_sent` | Blocking | _pywebview_ waits for the handler to return and uses its result | Not allowed |
| All other events | Non-blocking | In a separate thread. _pywebview_ does not wait for it | Allowed |

Blocking events wait for their handlers, because the result controls what happens next. For example, if a `closing` handler returns `False`, the window stays open. Because of this, handlers of blocking events must be regular functions. Subscribing an `async` function to a blocking event raises `TypeError`. To run async code before the window closes, see [this example](/examples/async_api.html). Blocking handlers should return quickly, because the window or the HTTP request waits for them. Where a `request_sent` handler runs depends on the backend; see its own entry below.

Handlers of non-blocking events can be `async` functions. Their coroutines run on the event loop passed to `webview.start(event_loop=...)`, or on a loop that _pywebview_ starts.

#### Calling pywebview from a blocking handler

The blocking events - `closing`, `before_show` and `before_load` - run their handlers on the GUI thread. pywebview API calls work from these handlers: while a call waits for its result, the GUI event loop keeps running, the same way a modal dialog does. This means other events can be processed before the call returns. `window.evaluate_js()` and `window.get_cookies()` need the page to be loaded, so calling them from `before_show` or from the first `before_load` raises `WebViewException`. On Android and WinUI3, `window.evaluate_js()` and `window.get_cookies()` cannot be called from a blocking handler and raise `RuntimeError`, as do most dialogs on WinUI3, and on EdgeChromium the same two raise `RuntimeError` from a `before_load` handler; call them from another thread instead.

### window.events.before_show

This event is fired just before pywebview window is shown. This is the earliest event that exposes `window.native` property. This event is blocking. Handlers must be regular functions.

### window.events.before_load

The event is fired right before _pywebview_ code is injected into the page. The event roughly corresponds to `DOMContentLoaded` DOM event. This event is blocking. Handlers must be regular functions.

### window.events.closed

The event is fired just before _pywebview_ window is closed.

[Example](/examples/events.html)

### window.events.closing

The event is fired when _pywebview_ window is about to be closed. If confirm_close is set, then this event is fired before the close confirmation is displayed. If event handler returns False, the close operation will be cancelled. This event is blocking. Handlers must be regular functions. To run async code before the window closes, see [this example](/examples/async_api.html).

[Example](/examples/events.html)

### window.events.initialized

The event is fired right after GUI is chosen and HTTP server is started (if applicable). The first parameter `renderer` has a value of the chosen GUI library / web renderer. If event handler returns False, the window creation will be cancelled and GUI loop will not be started (for windows created before the GUI loop is started). This event is blocking. Handlers must be regular functions.

[Example](/examples/events.html)

### window.events.loaded

The event is fired when DOM is ready.

[Example](/examples/events.html)

### window.events.maximized

The event is fired when window is maximized (fullscreen on macOS)

### window.events.minimized

The event is fired when window is minimized.

[Example](/examples/events.html)

### window.events.moved

The event is fired when window is moved.

[Example](/examples/events.html)

### window.events.request_sent

The event is fired when a HTTP request is sent. The event is emitted for every HTTP request, except on macOS where it is emitted only for the main document. Unlike most window events, this event is blocking: the request is held up until the handler returns, so it must return promptly. Where the handler actually runs is backend-dependent: on GTK it runs inline on the main/webview thread (WebKitGTK has no way to defer the request), so it must not call APIs that need to run on that same thread (e.g. `evaluate_js`), or an exception will be raised; on macOS and Windows it runs on a separate worker thread instead, matching most other window events. This event is blocking. Handlers must be regular functions.
The event handler can accept a single argument - a `Request` object that contains the following properties:

* `url` - URL of the request
* `method` - HTTP method
* `headers` - HTTP request headers as a dictionary. If you mutate headers, modified headers will be used for the request.

Return `False` from the handler to cancel the request. Header changes are ignored for a cancelled request.

``` python
def on_request(request):
    if 'ads.example.com' in request.url:
        return False
```

Header modification and cancelling are not applied to every request on every platform. Header changes that cannot be applied are ignored without a warning.

If you cancel a navigation started with `window.load_url`, the window shows an empty page.

| Platform | Requests that use modified headers | Requests that can be cancelled | Notes |
| --- | --- | --- | --- |
| Windows | All | All | A cancelled request receives an empty `204 No Content` response, so a cancelled navigation stays on the current page |
| QT | All | All | Headers can be added or changed, but not removed. A cancelled navigation shows an empty error page |
| GTK | `GET` requests for the window URL and URLs loaded with `load_url` | Navigations | For navigations, the handler receives the headers before WebKit adds `Sec-Fetch-*` and `Upgrade-Insecure-Requests`. Cancelling any other request logs a warning |
| macOS | Main frame navigations only | Main frame navigations | The navigation is restarted with the modified headers and an additional `X-Handled: true` header |
| Android | `https://` and non-loopback `http://` URLs | All | Pages served from `localhost`, `127.0.0.1` or `::1`, including the built-in HTTP server, do not use modified headers. Affected requests are resent without their body, so POST data is lost. A cancelled request receives an empty `204 No Content` response |

[Example](/examples/headers.html)


### window.events.response_received

The event is fired when a HTTP response is received. The event is emitted for every HTTP response, except on QT where it is emitted only for the main document.
The event handler can accept a single argument - a `Response` object that contains the following properties:

* `url` - URL of the response
* `status_code` - HTTP status code
* `headers` - HTTP response headers as a dictionary

On QT, the event requires Qt 6.6 or newer, is not emitted for redirects, and its headers do not include `Set-Cookie`. On macOS, subresource responses are reported through a private WebKit API; where it is unavailable, only navigation responses are reported.

[Example](/examples/headers.html)

### window.events.restored

The event is fired when window is restored.

[Example](/examples/events.html)

### window.events.resized

The event is fired when pywebview window is resized. Event handler can either have no or accept (width, height) arguments.

[Example](/examples/events.html)

### window.events.shown

The event is fired when pywebview window is shown.

[Example](/examples/events.html)

### window.state

An observable class object that holds the state shared between Python and Javascript. Setting any property of this state will result in `pywebview.state` having updated on the Javascript side and vice versa. Both class (`state.<property>`) and index (`state['property']`) notations are supported. Object mutations are not detected. State is unique to a window and is preserved between page loads. State changes fire events that can be subscribed as `pywebview.state += lambda event_type, key, value: pass`. `event_type` is either `change` or `delete`. `key` is a property name and `value` for its value (`None` for delete events). Handlers can be `async` functions. Coroutines run on the event loop passed to `webview.start(event_loop=...)`, or on one started automatically. See also [Javascript state events](#state-events)

## Javascript API

_pywebview_ create a global Javascript object `window.pywebview` that has following properties

### window.pywebview

A global Javascript object that exposes the following properties:

* `api` - A namespace for Python functions exposed via `window.expose` or `js_api` argument.
* `platform` - Current renderer in use.
* `token` - A CSRF token unique to the session that matches `webview.token` on the Python side.
* `state` - A shared state object between Python and Javascript.

## DOM events

### pywebviewready

_pywebview_ exposes a `window.pywebviewready` event that is fired after `window.pywebview` object is fully created.

[Example](/examples/js_api.html)

### State events

`pywebview.state` is an `EventTarget` object that fires two events `change` and `delete`. To subscribe to an event, use
`pywebview.state.addEventListener('change', (e) => {})` or `pywebview.state.addEventListener('delete', (e) => {})`. State change is stored in the `event.detail` object in form of `{ key, value }`

## Drag area

With a frameless _pywebview_ window, A window can be moved or dragged by adding a special class called `pywebview-drag-region` to any element.

```html
<div class='pywebview-drag-region'>Now window can be moved by dragging this DIV.</div>
```

The magic class name can be overriden by re-assigning the `webview.settings['DRAG_REGION_SELECTOR']` property.

[Example](/examples/drag_region.html)
