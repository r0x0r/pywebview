import ctypes
import logging
import os
import signal
import sys
import tempfile
import threading
import winreg
from ctypes import windll
from platform import machine
from threading import Event, Semaphore

import webview
from webview import FileDialog, _state, settings, windows
from webview._pythonnet import clr
from webview.menu import Menu, MenuAction, MenuSeparator
from webview.platforms import win32
from webview.platforms.win32 import (
    DWMSBT_MAINWINDOW,
    DWMSBT_NONE,
    DWMWA_COLOR_DEFAULT,
    DWMWA_COLOR_NONE,
    DWMWA_SYSTEMBACKDROP_TYPE,
    DWMWA_USE_IMMERSIVE_DARK_MODE,
    DWMWA_WINDOW_CORNER_PREFERENCE,
    DWMWCP_DEFAULT,
    DWMWCP_DONOTROUND,
    GWL_EXSTYLE,
    SWP_NOSIZE,
    SWP_NOZORDER,
    SWP_SHOWWINDOW,
    WS_EX_NOACTIVATE,
    dwm_set_window_attribute,
    enable_window_shadow,
    enable_window_transparency,
    remove_caption,
    set_border_color,
)
from webview.screen import Screen
from webview.util import fire_quitting, parse_file_type, set_local_tls_cert
from webview.window import FixPoint

clr.AddReference('System.Windows.Forms')
clr.AddReference('System.Collections')
clr.AddReference('System.Threading')
clr.AddReference('System.Reflection')
if os.environ.get('PYTHONNET_RUNTIME') == 'coreclr':
    clr.AddReference('Microsoft.Win32.SystemEvents')

import Microsoft.Win32 as Win32  # noqa: E402
import System.Windows.Forms as WinForms  # noqa: E402
from System import Array, Environment, Func, Int32, IntPtr, Object, Type, UInt32  # noqa: E402
from System.Drawing import Color, ColorTranslator, Icon, Point, Rectangle, Size, SizeF  # noqa: E402
from System.Reflection import Assembly, BindingFlags  # noqa: E402
from System.Threading import ApartmentState, Thread, ThreadStart  # noqa: E402

SystemEvents = Win32.SystemEvents

kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
logger = logging.getLogger('pywebview')
cache_dir = None
_sigint_received = False


def _sigint_handler(signum, frame):
    """
    Handler for SIGINT signal (Ctrl+C).

    Sets a flag that's checked by the timer in the GUI thread. This is necessary because
    the signal handler runs in the main thread, but Application.Exit() must be called
    from the GUI thread. The timer in create_window() checks this flag periodically and
    exits the application when it's set.
    """
    global _sigint_received
    _sigint_received = True


def _is_new_version(current_version: str, new_version: str) -> bool:
    new_range = new_version.split('.')
    cur_range = current_version.split('.')
    for index, _ in enumerate(new_range):
        if len(cur_range) > index:
            return int(new_range[index]) >= int(cur_range[index])

    return False


def _is_chromium():
    if settings['WEBVIEW2_RUNTIME_PATH']:
        return True

    def edge_build(key_type, key, description=''):
        try:
            if machine() == 'x86' or key_type == 'HKEY_CURRENT_USER':
                path = rf'Microsoft\EdgeUpdate\Clients\{key}'
            else:
                path = rf'WOW6432Node\Microsoft\EdgeUpdate\Clients\{key}'

            with winreg.OpenKey(getattr(winreg, key_type), rf'SOFTWARE\{path}') as windows_key:
                build, _ = winreg.QueryValueEx(windows_key, 'pv')
                return str(build)

        except Exception:
            pass

        return '0'

    is_coreclr = os.environ.get('PYTHONNET_RUNTIME') == 'coreclr'
    net_key = None
    try:
        if not is_coreclr:
            net_key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full'
            )
            version, _ = winreg.QueryValueEx(net_key, 'Release')

            if version < 394802:  # .NET 4.6.2
                return False

        build_versions = [
            {
                'key': '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',
                'description': 'Microsoft Edge WebView2 Runtime',
            },  # runtime
            {
                'key': '{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}',
                'description': 'Microsoft Edge WebView2 Beta',
            },  # beta
            {
                'key': '{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}',
                'description': 'Microsoft Edge WebView2 Developer',
            },  # dev
            {
                'key': '{65C35B14-6C1D-4122-AC46-7148CC9D6497}',
                'description': 'Microsoft Edge WebView2 Canary',
            },  # canary
        ]

        for item in build_versions:
            for key_type in ('HKEY_CURRENT_USER', 'HKEY_LOCAL_MACHINE'):
                build = edge_build(key_type, item['key'], item['description'])
                if _is_new_version('86.0.622.0', build):  # Webview2 86.0.622.0
                    return True

    except Exception as e:
        logger.exception(e)
    finally:
        if net_key is not None:
            winreg.CloseKey(net_key)

    return False


if not _is_chromium():
    raise RuntimeError(
        'Edge WebView2 Runtime (86.0.622.0 or newer) and either the .NET 6.0+ Desktop Runtime '
        'or .NET Framework 4.6.2 or newer are required. '
        'See https://pywebview.flowrl.com/guide/web_engine.html'
    )

from . import edgechromium as Chromium  # noqa: E402

logger.debug('Using WinForms / Chromium')
renderer = 'edgechromium'


class BrowserView:
    instances = {}

    class BrowserForm(WinForms.Form):
        def __init__(self, window, cache_dir):
            super().__init__()
            self.uid = window.uid
            self.pywebview_window = window
            self.pywebview_window.native = self
            self.real_url = None
            self.Text = window.title
            # Store initial window size as logical pixels, will be converted later
            self._initial_width = window.initial_width
            self._initial_height = window.initial_height

            self.AutoScaleDimensions = SizeF(96.0, 96.0)
            self.AutoScaleMode = WinForms.AutoScaleMode.Dpi

            # Always use Manual before Handle is accessed so WinForms never tries
            # to auto-center with the default form size (CenterScreen in
            # OnHandleCreated runs before we set self.Size, so the window gets
            # centered for the wrong dimensions and ends up off-screen).
            self.StartPosition = WinForms.FormStartPosition.Manual

            # Now safe to access Handle / DPI.
            scale = self._scale
            self.Size = Size(int(window.initial_width * scale), int(window.initial_height * scale))
            self.MinimumSize = Size(
                int(window.min_size[0] * scale), int(window.min_size[1] * scale)
            )

            if window.initial_x is not None and window.initial_y is not None:
                # Convert logical pixel coordinates to physical for WinForms
                self.Location = Point(
                    int(window.initial_x * scale),
                    int(window.initial_y * scale),
                )
            elif window.screen:
                # Screen coordinates are in logical pixels, center the window
                # Calculate center position in logical pixels first, then convert to physical
                logical_x = window.screen.x + (window.screen.width - window.initial_width) // 2
                logical_y = window.screen.y + (window.screen.height - window.initial_height) // 2
                self.Location = Point(int(logical_x * scale), int(logical_y * scale))
            else:
                # Size is now correct; CenterToScreen() uses the actual current
                # size and places the window in the middle of the primary screen.
                self.CenterToScreen()

            if not window.resizable:
                self.FormBorderStyle = WinForms.FormBorderStyle.FixedSingle
                self.MaximizeBox = False

            if window.maximized:
                self.WindowState = WinForms.FormWindowState.Maximized
            elif window.minimized:
                self.WindowState = WinForms.FormWindowState.Minimized

            self.old_state = self.WindowState

            # Application icon. The form does not dispose an icon assigned to it, so keep a
            # reference to dispose it in on_close.
            self._icon = None
            if _state['icon'] and os.path.isfile(_state['icon']):
                self._icon = Icon(_state['icon'])
            else:
                handle = kernel32.GetModuleHandleW(None)
                icon_handle = windll.shell32.ExtractIconW(handle, sys.executable, 0)

                if icon_handle != 0:
                    self._icon = Icon.FromHandle(IntPtr.op_Explicit(Int32(icon_handle))).Clone()
                    windll.user32.DestroyIcon(icon_handle)

            if self._icon is not None:
                self.Icon = self._icon

            self.closed = window.events.closed
            self._pending_clears = set()
            self.shown = window.events.shown
            self.loaded = window.events.loaded
            self.url = window.real_url
            self.TopMost = window.on_top

            self.is_fullscreen = False
            if window.fullscreen:
                self.toggle_fullscreen()

            hwnd = self.Handle.ToInt32()

            if window.shadow and not window.transparent:
                # Should do this before set frameless
                enable_window_shadow(hwnd)

            if window.frameless:
                self.apply_frameless_style()

            if window.menu or _state['menu']:
                self.set_window_menu(window.menu or _state['menu'])

            self.browser = Chromium.EdgeChrome(self, window, cache_dir)
            self.webview = self.browser.webview

            if window.transparent:
                # DWM shows black pixels as transparent once transparency is enabled
                self.BackColor = Color.Black
            else:
                self.BackColor = ColorTranslator.FromHtml(window.background_color)

            if not window.focus:
                windll.user32.SetWindowLongW(
                    self.Handle.ToInt32(),
                    GWL_EXSTYLE,
                    windll.user32.GetWindowLongW(self.Handle.ToInt32(), GWL_EXSTYLE)
                    | WS_EX_NOACTIVATE,
                )

            self.HandleCreated += self.on_handle_created
            self.Activated += self.on_activated
            self.Shown += self.on_shown
            self.FormClosed += self.on_close
            self.FormClosing += self.on_closing
            self.Resize += self.on_resize
            self.Move += self.on_move

            self.localization = window.localization

            self.update_title_bar_theme()
            SystemEvents.UserPreferenceChanged += self.on_system_theme_changed

        def __str__(self):
            return f'<System.Windows.Forms object with {self.Handle} handle>'

        @property
        def _scale(self):
            """Logical-to-physical pixel scale for the monitor this window is on."""
            try:
                # Use per-window DPI for accurate multi-monitor support
                return windll.user32.GetDpiForWindow(self.Handle.ToInt32()) / 96
            except Exception as e:
                logger.warning(f'Failed to get DPI for window: {e}')
                return 1.0

        def on_handle_created(self, sender, args):
            # A recreated handle gets its styles from CreateParams, which include the caption
            if self.pywebview_window.frameless:
                self.apply_frameless_style()
                # WinForms resets the styles again after this event while it recreates the handle
                self.BeginInvoke(Func[Type](self.apply_frameless_style))
            # DWM attributes do not carry over to a recreated handle either
            self.update_title_bar_theme()

        def apply_frameless_style(self):
            # Python subclasses cannot override CreateParams, so the live handle is changed
            if not self.is_fullscreen:
                window = self.pywebview_window
                # The resize frame of a transparent window shows as a white strip at the top,
                # a border, rounded corners and a shadow around the transparent area
                keep_frame = not window.transparent
                remove_caption(self.Handle.ToInt32(), window.resizable, keep_frame)

        def on_system_theme_changed(self, sender, e):
            self.update_title_bar_theme()
            if self.pywebview_window.frameless and not self.is_fullscreen:
                set_border_color(self.Handle.ToInt32(), DWMWA_COLOR_NONE)

        def update_title_bar_theme(self):
            hwnd = self.Handle.ToInt32()
            is_dark = self.is_dark_theme()
            dwm_set_window_attribute(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if is_dark else 0)

            if self.pywebview_window.transparent:
                # Mica would fill the transparent area, so transparency sets no backdrop
                enable_window_transparency(hwnd)
            else:
                backdrop = DWMSBT_MAINWINDOW if is_dark else DWMSBT_NONE
                dwm_set_window_attribute(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, backdrop)

        def is_dark_theme(self):
            try:
                personalize_key = winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize',
                    0,
                    winreg.KEY_READ,
                )
                system_theme, _ = winreg.QueryValueEx(personalize_key, 'AppsUseLightTheme')
                winreg.CloseKey(personalize_key)
                if system_theme == 0:
                    return True
                else:
                    return False
            except Exception as e:
                logger.debug(f'Error while getting system theme: {e}')
                return None

        def on_activated(self, *_):
            if not self.pywebview_window.focus:
                windll.user32.SetWindowLongW(
                    self.Handle.ToInt32(),
                    GWL_EXSTYLE,
                    windll.user32.GetWindowLongW(self.Handle.ToInt32(), GWL_EXSTYLE)
                    | WS_EX_NOACTIVATE,
                )

        def on_shown(self, *_):
            self.shown.set()
            self.browser.webview.Focus()

        def on_close(self, *_):
            def _shutdown():
                self.hide()
                self.browser.clear_user_data(process_id)
                WinForms.Application.Exit()

            # stop waiting for any pending JS results and data clearing
            for res in list(self.browser.js_results.values()):
                res['semaphore'].release()
            for semaphore in list(self._pending_clears):
                semaphore.release()

            core_webview = self.browser.webview.CoreWebView2
            process_id = int(core_webview.BrowserProcessId) if core_webview else 0
            self.browser.webview.Dispose()

            # SystemEvents is static and would keep the closed form alive
            SystemEvents.UserPreferenceChanged -= self.on_system_theme_changed
            self.HandleCreated -= self.on_handle_created
            self.Activated -= self.on_activated
            self.Shown -= self.on_shown
            self.FormClosed -= self.on_close
            self.FormClosing -= self.on_closing
            self.Resize -= self.on_resize
            self.Move -= self.on_move

            if self._icon is not None:
                self.Icon = None
                self._icon.Dispose()
                self._icon = None

            del BrowserView.instances[self.uid]

            # during tests windows is empty for some reason. no idea why.
            if self.pywebview_window in windows:
                windows.remove(self.pywebview_window)

            self.closed.set()

            if len(BrowserView.instances) == 0:
                self.Invoke(Func[Type](_shutdown))

        def on_closing(self, sender, args):
            should_cancel = self.pywebview_window.events.closing.set()
            if should_cancel:
                args.Cancel = True

            if not args.Cancel:
                if self.pywebview_window.confirm_close:
                    result = WinForms.MessageBox.Show(
                        self.localization['global.quitConfirmation'],
                        self.Text,
                        WinForms.MessageBoxButtons.OKCancel,
                        WinForms.MessageBoxIcon.Asterisk,
                    )

                    if result == WinForms.DialogResult.Cancel:
                        args.Cancel = True

            if not args.Cancel and fire_quitting(self.pywebview_window):
                args.Cancel = True

        def on_resize(self, sender, args):
            if (
                self.is_fullscreen
                and self.browser._page_entered_fullscreen
                and self.WindowState == WinForms.FormWindowState.Normal
            ):
                # A native restore left borderless maximization. Restore the frame.
                self.toggle_fullscreen()

            if self.WindowState == WinForms.FormWindowState.Maximized:
                self.pywebview_window.events.maximized.set()

            if self.WindowState == WinForms.FormWindowState.Minimized:
                self.pywebview_window.events.minimized.set()

            if self.WindowState == WinForms.FormWindowState.Normal and self.old_state in (
                WinForms.FormWindowState.Minimized,
                WinForms.FormWindowState.Maximized,
            ):
                self.pywebview_window.events.restored.set()

            self.old_state = self.WindowState

            # Convert physical pixel dimensions to logical pixels for the API
            scale = self._scale
            self.pywebview_window.events.resized.set(
                int(self.Width / scale), int(self.Height / scale)
            )

        def on_move(self, sender, args):
            # Convert physical pixel location to logical pixels for the API
            scale = self._scale
            self.pywebview_window.events.moved.set(
                int(self.Location.X / scale),
                int(self.Location.Y / scale),
            )

        def evaluate_js(self, script, parse_json):
            result = self.browser.evaluate_js(script, parse_json)
            return result

        def clear_data(self, data):
            def _clear_data():
                self.browser.clear_data(data, semaphore)

            semaphore = Semaphore(0)
            # WebView2 does not complete the clearing if the window closes first
            self._pending_clears.add(semaphore)
            try:
                self.Invoke(Func[Type](_clear_data))
                Chromium.wait(semaphore, self)
            finally:
                self._pending_clears.discard(semaphore)

            if self.closed.is_set():
                logger.warning('The window closed before website data was cleared')

        def get_cookies(self):
            def _get_cookies():
                self.browser.get_cookies(cookies, semaphore)

            cookies = []
            self.browser.raise_if_in_navigation_completed('get_cookies')
            semaphore = Semaphore(0)

            self.Invoke(Func[Type](_get_cookies))
            Chromium.wait(semaphore, self)

            return cookies

        def load_html(self, content, base_uri):
            def _load_html():
                self.browser.load_html(content, base_uri)

            self.Invoke(Func[Type](_load_html))

        def load_url(self, url):
            def _load_url():
                self.browser.load_url(url)

            self.Invoke(Func[Type](_load_url))

        def hide(self):
            self.Invoke(Func[Type](self.Hide))

        def show(self):
            def _show():
                self.Show()
                self.Activate()

            if self.InvokeRequired:
                self.Invoke(Func[Type](_show))
            else:
                _show()

        def set_window_menu(self, menu_list):
            def _set_window_menu():
                def create_action_item(menu_line_item):
                    action_item = WinForms.ToolStripMenuItem(menu_line_item.title)
                    # Don't run action function on main thread
                    action_item.Click += lambda _, __, menu_line_item=menu_line_item: (
                        threading.Thread(target=menu_line_item.function).start()
                    )
                    return action_item

                def create_submenu(title, line_items, supermenu=None):
                    m = WinForms.ToolStripMenuItem(title)
                    for menu_line_item in line_items:
                        if isinstance(menu_line_item, MenuSeparator):
                            m.DropDownItems.Add(WinForms.ToolStripSeparator())
                            continue
                        elif isinstance(menu_line_item, MenuAction):
                            m.DropDownItems.Add(create_action_item(menu_line_item))
                        elif isinstance(menu_line_item, Menu):
                            create_submenu(menu_line_item.title, menu_line_item.items, m)

                    if supermenu:
                        supermenu.DropDownItems.Add(m)

                    return m

                top_level_menu = WinForms.MenuStrip()

                for menu in menu_list:
                    # Ignore '__app__' menus (macOS-only feature)
                    if isinstance(menu, Menu) and menu.title == '__app__':
                        continue
                    if isinstance(menu, Menu):
                        top_level_menu.Items.Add(create_submenu(menu.title, menu.items))
                    elif isinstance(menu, MenuAction):
                        top_level_menu.Items.Add(create_action_item(menu))

                top_level_menu.MenuActivate += lambda s, e: top_level_menu.Focus()
                top_level_menu.MenuDeactivate += lambda s, e: self.browser.webview.Focus()

                self.Controls.Add(top_level_menu)

            if self.InvokeRequired:
                self.Invoke(Func[Type](_set_window_menu))
            else:
                _set_window_menu()

        def toggle_fullscreen(self, *, from_page=False):
            def _toggle():
                if not self.is_fullscreen:
                    self.old_size = self.Size
                    self.old_state = self.WindowState
                    self.old_style = self.FormBorderStyle
                    self.old_location = self.Location
                    if from_page:
                        self._before_fullscreen = self.WindowState
                        self._page_restore_bounds = self.RestoreBounds
                    self.old_screen = WinForms.Screen.FromControl(self)
                    self.FormBorderStyle = getattr(WinForms.FormBorderStyle, 'None')
                    self.Bounds = WinForms.Screen.FromControl(self).Bounds
                    self.WindowState = WinForms.FormWindowState.Maximized
                    self.is_fullscreen = True
                    windll.user32.SetWindowPos(
                        self.Handle.ToInt32(),
                        None,
                        self.old_screen.Bounds.X,
                        self.old_screen.Bounds.Y,
                        self.old_screen.Bounds.Width,
                        self.old_screen.Bounds.Height,
                        SWP_SHOWWINDOW,
                    )
                    # disable window rounding
                    dwm_set_window_attribute(
                        self.Handle.ToInt32(), DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_DONOTROUND
                    )
                    # hide window border
                    set_border_color(self.Handle.ToInt32(), DWMWA_COLOR_NONE)
                else:
                    self.browser._page_entered_fullscreen = False
                    self.WindowState = WinForms.FormWindowState.Normal
                    self.FormBorderStyle = self.old_style
                    self.is_fullscreen = False
                    valid_location = any(
                        screen == self.old_screen for screen in WinForms.Screen.AllScreens
                    )

                    # Explicit API exits always use the original window geometry.
                    if from_page and self._before_fullscreen == WinForms.FormWindowState.Maximized:
                        self.old_location = self._page_restore_bounds.Location
                        self.old_size = self._page_restore_bounds.Size

                    if not valid_location:
                        self.Size = self.old_size
                        self.CenterToScreen()
                    else:
                        self.Location = self.old_location
                        self.Size = self.old_size

                    if from_page:
                        self.WindowState = self._before_fullscreen

                    # enable window rounding
                    dwm_set_window_attribute(
                        self.Handle.ToInt32(), DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_DEFAULT
                    )

                    if self.pywebview_window.frameless:
                        # restoring FormBorderStyle brings the caption back
                        self.apply_frameless_style()
                    else:
                        set_border_color(self.Handle.ToInt32(), DWMWA_COLOR_DEFAULT)

            if self.InvokeRequired:
                self.Invoke(Func[Type](_toggle))
            else:
                _toggle()

        def resize(self, width, height, fix_point):
            # Input width/height are in logical pixels, need to convert to physical
            scale = self._scale
            phys_width = int(width * scale)
            phys_height = int(height * scale)

            # Location is already in physical pixels
            x = self.Location.X
            y = self.Location.Y

            if fix_point & FixPoint.EAST:
                x = x + self.Width - phys_width

            if fix_point & FixPoint.SOUTH:
                y = y + self.Height - phys_height

            windll.user32.SetWindowPos(
                self.Handle.ToInt32(), None, x, y, phys_width, phys_height, SWP_SHOWWINDOW
            )

        def move(self, x, y):
            # Input x/y are in logical pixels, need to convert to physical
            scale = self._scale
            if scale != 1:
                # Convert logical pixels to physical pixels
                x_phys = int(x * scale)
                y_phys = int(y * scale)
            else:
                x_phys = int(x)
                y_phys = int(y)

            windll.user32.SetWindowPos(
                self.Handle.ToInt32(),
                None,
                x_phys,
                y_phys,
                0,
                0,
                SWP_NOSIZE | SWP_NOZORDER | SWP_SHOWWINDOW,
            )

        def maximize(self):
            def _maximize():
                self.WindowState = WinForms.FormWindowState.Maximized

            self.Invoke(Func[Type](_maximize))

        def minimize(self):
            def _minimize():
                self.WindowState = WinForms.FormWindowState.Minimized

            self.Invoke(Func[Type](_minimize))

        def restore(self):
            def _restore():
                # A minimized window that was maximized is maximized again, as on other platforms
                if (
                    self.WindowState == WinForms.FormWindowState.Minimized
                    and self.pywebview_window.maximized
                ):
                    self.WindowState = WinForms.FormWindowState.Maximized
                else:
                    self.WindowState = WinForms.FormWindowState.Normal

            self.Invoke(Func[Type](_restore))

        def set_on_top(self, on_top):
            def _set_on_top():
                self.TopMost = on_top

            if self.InvokeRequired:
                self.Invoke(Func[Type](_set_on_top))
            else:
                _set_on_top()


class OpenFolderDialog:
    foldersFilter = 'Folders|\n'
    flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic
    windowsFormsAssembly = Assembly.LoadWithPartialName('System.Windows.Forms')
    _vista_dialog_ready = None

    @classmethod
    def _initialize_vista_dialog(cls):
        if cls._vista_dialog_ready is not None:
            return cls._vista_dialog_ready

        open_file_dialog_type = cls.windowsFormsAssembly.GetType(
            'System.Windows.Forms.OpenFileDialog'
        )
        file_dialog_type = cls.windowsFormsAssembly.GetType('System.Windows.Forms.FileDialog')
        i_file_dialog_type = cls.windowsFormsAssembly.GetType(
            'System.Windows.Forms.FileDialogNative+IFileDialog'
        )
        fos_type = cls.windowsFormsAssembly.GetType('System.Windows.Forms.FileDialogNative+FOS')
        vista_dialog_events_type = cls.windowsFormsAssembly.GetType(
            'System.Windows.Forms.FileDialog+VistaDialogEvents'
        )

        if (
            open_file_dialog_type is None
            or file_dialog_type is None
            or i_file_dialog_type is None
            or fos_type is None
            or vista_dialog_events_type is None
        ):
            cls._vista_dialog_ready = False
            return False

        cls.createVistaDialogMethodInfo = open_file_dialog_type.GetMethod(
            'CreateVistaDialog', cls.flags
        )
        cls.onBeforeVistaDialogMethodInfo = open_file_dialog_type.GetMethod(
            'OnBeforeVistaDialog', cls.flags
        )
        cls.getOptionsMethodInfo = file_dialog_type.GetMethod('GetOptions', cls.flags)
        cls.setOptionsMethodInfo = i_file_dialog_type.GetMethod('SetOptions', cls.flags)
        cls.fosPickFoldersBitFlag = fos_type.GetField('FOS_PICKFOLDERS').GetValue(None)
        cls.vistaDialogEventsConstructorInfo = vista_dialog_events_type.GetConstructor(
            cls.flags, None, [file_dialog_type], []
        )
        cls.adviseMethodInfo = i_file_dialog_type.GetMethod('Advise')
        cls.unadviseMethodInfo = i_file_dialog_type.GetMethod('Unadvise')
        cls.showMethodInfo = i_file_dialog_type.GetMethod('Show')
        cls._vista_dialog_ready = True
        return True

    @classmethod
    def _show_folder_browser_dialog(
        cls, parent=None, initialDirectory=None, allow_multiple=False, title=None
    ):
        dialog = WinForms.FolderBrowserDialog()
        dialog.InitialDirectory = initialDirectory
        if hasattr(dialog, 'Multiselect'):
            dialog.Multiselect = allow_multiple
        if title:
            dialog.Description = title
            dialog.UseDescriptionForTitle = True

        result = dialog.ShowDialog(parent)
        if result != WinForms.DialogResult.OK:
            return None

        if allow_multiple and hasattr(dialog, 'SelectedPaths'):
            return tuple(dialog.SelectedPaths)

        return (dialog.SelectedPath,)

    @classmethod
    def show(cls, parent=None, initialDirectory=None, allow_multiple=False, title=None):
        if not cls._initialize_vista_dialog():
            return cls._show_folder_browser_dialog(parent, initialDirectory, allow_multiple, title)

        openFileDialog = WinForms.OpenFileDialog()
        openFileDialog.InitialDirectory = initialDirectory
        openFileDialog.Title = title
        openFileDialog.Filter = OpenFolderDialog.foldersFilter
        openFileDialog.AddExtension = False
        openFileDialog.CheckFileExists = False
        openFileDialog.DereferenceLinks = True
        openFileDialog.Multiselect = allow_multiple
        openFileDialog.RestoreDirectory = True

        iFileDialog = OpenFolderDialog.createVistaDialogMethodInfo.Invoke(openFileDialog, [])
        OpenFolderDialog.onBeforeVistaDialogMethodInfo.Invoke(openFileDialog, [iFileDialog])
        options = OpenFolderDialog.getOptionsMethodInfo.Invoke(openFileDialog, [])
        options = options.op_BitwiseOr(OpenFolderDialog.fosPickFoldersBitFlag)
        OpenFolderDialog.setOptionsMethodInfo.Invoke(iFileDialog, [options])
        adviseParametersWithOutputConnectionToken = Array[Object](
            [
                OpenFolderDialog.vistaDialogEventsConstructorInfo.Invoke([openFileDialog]),
                UInt32(0),
            ]
        )
        OpenFolderDialog.adviseMethodInfo.Invoke(
            iFileDialog, adviseParametersWithOutputConnectionToken
        )
        dwCookie = adviseParametersWithOutputConnectionToken.GetValue(1)
        try:
            result = OpenFolderDialog.showMethodInfo.Invoke(
                iFileDialog, [parent.Handle if parent else None]
            )
            if result == 0:
                return tuple(openFileDialog.FileNames)

            return None

        finally:
            OpenFolderDialog.unadviseMethodInfo.Invoke(iFileDialog, [UInt32(dwCookie)])


_main_window_created = Event()
_main_window_created.clear()

_already_set_up_app = False


def init_storage():
    global cache_dir

    if not _state['private_mode'] or _state['storage_path']:
        try:
            data_folder = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData)

            if not os.access(data_folder, os.W_OK):
                data_folder = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)

            cache_dir = _state['storage_path'] or os.path.join(data_folder, 'pywebview')

            if not os.path.exists(cache_dir):
                os.makedirs(cache_dir)
        except Exception:
            logger.exception(f'Cache directory {cache_dir} creation failed')
    else:
        cache_dir = tempfile.TemporaryDirectory().name


def setup_app():
    # MUST be called before create_window
    global _already_set_up_app
    if _already_set_up_app:
        return

    WinForms.Application.EnableVisualStyles()
    WinForms.Application.SetCompatibleTextRenderingDefault(False)
    _already_set_up_app = True


def create_window(window):
    def create():
        browser = BrowserView.BrowserForm(window, cache_dir)
        BrowserView.instances[window.uid] = browser
        window.events.before_show.set()

        if window.hidden:
            browser.Opacity = 0
            browser.Show()
            browser.Hide()
            browser.Opacity = 1
        elif window.transparent:
            # hack to make transparent window work
            # window is started hidden and shown on Navigating event.
            # no idea why this works
            browser.Show()
            browser.Hide()
        else:
            browser.Show()

        _main_window_created.set()

        if window.uid == 'master':

            def timer_tick(sender, e):
                # Check if SIGINT was received and exit from GUI thread
                global _sigint_received
                if _sigint_received:
                    app.Exit()

            # Create a timer to periodically allow the Python interpreter to run
            # This enables the signal handler to be called even when the WinForms event loop is running
            timer = WinForms.Timer()
            timer.Interval = 500  # 500ms
            timer.Tick += timer_tick
            timer.Start()

            app.Run()

    app = WinForms.Application

    if window.uid == 'master':
        # Set up Ctrl+C handler in main thread (before starting GUI thread)
        signal.signal(signal.SIGINT, _sigint_handler)

        init_storage()

        if sys.getwindowsversion().major >= 6:
            windll.user32.SetProcessDPIAware()

        thread = Thread(ThreadStart(create))
        thread.SetApartmentState(ApartmentState.STA)
        thread.Start()

        # Don't use thread.Join() as it blocks the main thread indefinitely,
        # preventing signal handlers from being processed. Instead, periodically
        # check if the thread is still alive, which allows the Python interpreter
        # to process pending signals (like SIGINT from Ctrl+C)
        while thread.IsAlive:
            thread.Join(500)

    else:
        _main_window_created.wait()
        i = list(BrowserView.instances.values())[0]  # arbitrary instance
        i.Invoke(Func[Type](create))


def set_title(title, uid):
    def _set_title():
        if i.pywebview_window.frameless:
            # Setting Text to or from empty makes WinForms add the caption back and resize the
            # window to keep its client size. A maximized window then restores to that size.
            windll.user32.SetWindowTextW(i.Handle.ToInt32(), title)
        else:
            i.Text = title

    i = BrowserView.instances.get(uid)

    if not i:
        return
    elif i.InvokeRequired:
        i.Invoke(Func[Type](_set_title))
    else:
        _set_title()


def create_confirmation_dialog(title, message, uid):
    i = BrowserView.instances.get(uid)

    if not i:
        return

    result = WinForms.MessageBox.Show(message, title, WinForms.MessageBoxButtons.OKCancel)
    return result == WinForms.DialogResult.OK


def create_file_dialog(dialog_type, directory, allow_multiple, save_filename, file_types, uid):
    i = BrowserView.instances.get(uid)

    if not i:
        return

    if not directory:
        directory = os.environ.get('USERPROFILE') or (
            os.environ.get('HOMEDRIVE', '') + os.environ.get('HOMEPATH', '')
        )

    try:
        if dialog_type == FileDialog.FOLDER:
            file_path = OpenFolderDialog.show(i, directory, allow_multiple)

        elif dialog_type == FileDialog.OPEN:
            dialog = WinForms.OpenFileDialog()

            dialog.Multiselect = allow_multiple
            dialog.InitialDirectory = directory

            if len(file_types) > 0:
                dialog.Filter = '|'.join(
                    ['{0} ({1})|{1}'.format(*parse_file_type(f)) for f in file_types]
                )
            else:
                dialog.Filter = i.localization['windows.fileFilter.allFiles'] + ' (*.*)|*.*'
            dialog.RestoreDirectory = True

            result = dialog.ShowDialog(i)
            if result == WinForms.DialogResult.OK:
                file_path = tuple(dialog.FileNames)
            else:
                file_path = None

        elif dialog_type == FileDialog.SAVE:
            dialog = WinForms.SaveFileDialog()
            if len(file_types) > 0:
                dialog.Filter = '|'.join(
                    ['{0} ({1})|{1}'.format(*parse_file_type(f)) for f in file_types]
                )
            else:
                dialog.Filter = i.localization['windows.fileFilter.allFiles'] + ' (*.*)|*.*'
            dialog.InitialDirectory = directory
            dialog.RestoreDirectory = True
            dialog.FileName = save_filename

            result = dialog.ShowDialog(i)
            if result == WinForms.DialogResult.OK:
                file_path = (dialog.FileName,)
            else:
                file_path = None

        return file_path
    except Exception as e:
        logger.exception(f'Error invoking {dialog_type} dialog: {e}')
        return None


def clear_cookies(uid):
    if uid not in BrowserView.instances:
        return

    instances = list(BrowserView.instances.values())
    current = next((i for i in instances if i.browser.in_navigation_completed()), None)
    if current:
        # The completion cannot be awaited in a before_load handler, so start the removal and return
        current.browser.clear_data(webview.WebsiteData.COOKIES, Semaphore(0))
    else:
        clear_data(webview.WebsiteData.COOKIES)


def clear_data(data):
    # A before_load handler of any window may be running inside NavigationCompleted
    for instance in list(BrowserView.instances.values()):
        instance.browser.raise_if_in_navigation_completed('clear_data')

    # All windows share one WebView2 profile
    i = next(iter(BrowserView.instances.values()), None)
    if i:
        i.clear_data(data)


def get_cookies(uid):
    i = BrowserView.instances.get(uid)

    if i:
        return i.get_cookies()


def get_current_url(uid):
    i = BrowserView.instances.get(uid)
    if i:
        return i.browser.url


def load_url(url, uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.load_url(url)


def load_html(content, base_uri, uid):
    i = BrowserView.instances.get(uid)

    if i:
        i.load_html(content, base_uri)


def get_active_window():
    active_window = None
    try:
        active_window = WinForms.Form.ActiveForm
    except Exception:
        return None

    if active_window:
        for uid, browser_view_instance in BrowserView.instances.items():
            if browser_view_instance.Handle == active_window.Handle:
                return browser_view_instance.pywebview_window

    return None


def show(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.show()


def hide(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.hide()


def toggle_fullscreen(uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.toggle_fullscreen()


def set_on_top(uid, on_top):
    i = BrowserView.instances.get(uid)
    if i:
        i.set_on_top(on_top)


def resize(width, height, uid, fix_point):
    i = BrowserView.instances.get(uid)
    if i:
        i.resize(width, height, fix_point)


def move(x, y, uid):
    i = BrowserView.instances.get(uid)
    if i:
        i.move(x, y)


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


def destroy_window(uid):
    def _close():
        i.Close()

    i = BrowserView.instances.get(uid)
    if not i:
        return

    # i.Close() synchronously raises FormClosed, which runs on_close() and
    # already releases any pending JS results before Invoke() returns here.
    i.Invoke(Func[Type](_close))


def evaluate_js(script, uid, parse_json):
    i = BrowserView.instances.get(uid)
    if i:
        return i.evaluate_js(script, parse_json)


def get_position(uid):
    i = BrowserView.instances.get(uid)
    if i:
        # Convert physical pixel position to logical pixels
        scale = i._scale
        return int(i.Left / scale), int(i.Top / scale)


def get_size(uid):
    i = BrowserView.instances.get(uid)
    if i:
        # Size is in physical pixels, convert to logical pixels
        size = i.Size
        scale = i._scale
        return int(size.Width / scale), int(size.Height / scale)


def get_screens():
    """Get all screens with coordinates in logical pixels."""
    screens = []

    # Bounds are logical before the GUI starts and the process becomes DPI-aware, and in
    # system-DPI pixels after. Dividing every screen by the same system scale gives logical
    # pixels in both cases and keeps the screens adjacent on mixed-DPI setups.
    system_scale = win32.get_system_scale()

    # WinForms.Screen caches its bounds, which go stale once the process becomes DPI-aware
    for bounds, work in win32.get_monitors():
        width = bounds.right - bounds.left
        height = bounds.bottom - bounds.top
        scale = win32.get_monitor_scale(bounds.left, bounds.top, width, height)
        frame = Rectangle(
            int(work.left / system_scale),
            int(work.top / system_scale),
            int((work.right - work.left) / system_scale),
            int((work.bottom - work.top) / system_scale),
        )

        screens.append(
            Screen(
                bounds.left / system_scale,
                bounds.top / system_scale,
                width / system_scale,
                height / system_scale,
                frame,
                scale,
            )
        )

    return screens


def add_tls_cert(certfile):
    set_local_tls_cert(certfile)
