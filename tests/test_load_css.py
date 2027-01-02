import time

import webview

from .util import run_test

CSS = """
body
.b { color: rgb(1, 2, 3) }
.b::before { content: "\\201C" }
.b::after { content: "it's" }
"""


def test_load_css():
    window = webview.create_window('Load CSS test', html='<p class="b">TEST</p>')
    run_test(webview, window, load_css_test)


def load_css_test(window):
    window.load_css(CSS)
    time.sleep(0.5)  # the style is added from a timer

    style = "getComputedStyle(document.querySelector('.b')%s).%s"
    assert window.evaluate_js(style % ('', 'color')) == 'rgb(1, 2, 3)'
    assert window.evaluate_js(style % (", '::before'", 'content')) == '"\u201c"'
    assert window.evaluate_js(style % (", '::after'", 'content')) == '"it\'s"'
