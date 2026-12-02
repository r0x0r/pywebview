"""Clear cookies, the HTTP cache and web storage with webview.clear_data()."""

import webview
from webview import WebsiteData
from webview.menu import Menu, MenuAction


def clear(data):
    def action():
        # The data is shared by all windows, so it is removed for all of them
        webview.clear_data(data)
        # Reload the page to use the cleared data. On Qt, a page cannot load anything after the
        # cache is cleared until it is reloaded.
        window.load_url(window.get_current_url())

    return action


if __name__ == '__main__':
    window = webview.create_window('Clear data example', 'https://pywebview.flowrl.com/')

    menu = [
        Menu(
            'Clear data',
            [
                MenuAction('Clear cookies', clear(WebsiteData.COOKIES)),
                MenuAction('Clear cache', clear(WebsiteData.CACHE)),
                MenuAction('Clear storage', clear(WebsiteData.STORAGE)),
                MenuAction('Clear all data', clear(WebsiteData.ALL)),
            ],
        )
    ]

    # Keep data between runs, so that there is something to clear
    webview.start(menu=menu, private_mode=False)
