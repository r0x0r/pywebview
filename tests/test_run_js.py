import pytest

import webview
from webview.errors import JavascriptException

from .util import run_test


@pytest.fixture
def window():
    return webview.create_window(
        'Run JS test', html='<html><body><div id="node">TEST</div></body></html>'
    )


def test_string(window):
    run_test(webview, window, string_test)


def test_int(window):
    run_test(webview, window, int_test)


def test_numeric(window):
    run_test(webview, window, numeric_test)


def test_stringify(window):
    run_test(webview, window, stringify_test)


def test_types(window):
    run_test(webview, window, types_test)


def test_csp():
    window = webview.create_window(
        'Run JS CSP test',
        html='<html><head><meta http-equiv="Content-Security-Policy" content="script-src \'none\'"></head></html>',
    )
    run_test(webview, window, csp_test)


def string_test(window):
    result = window.run_js(
        """
    "this is only a test"
    """
    )
    assert result == 'this is only a test'


def int_test(window):
    result = window.run_js(
        """
    420
    """
    )
    assert result == 420


def numeric_test(window):
    result = window.run_js(
        """
    '420'
    """
    )
    assert result == '420'


def stringify_test(window):
    window.events.loaded.wait()
    result = window.run_js(
        """
    var obj = {a: 420};
    var value = pywebview.stringify(obj);
    value;
    """
    )
    assert result == '{"a":420}'


def types_test(window):
    window.events.loaded.wait()
    cases = {
        '1 + 1': 2,
        '1.5': 1.5,
        'true': True,
        'false': False,
        'null': None,
        'undefined': None,
        '[1, "a", null]': [1, 'a', None],
        '({a: 1, b: [true]})': {'a': 1, 'b': [True]},
        'var x = 3; x * 2': 6,
    }
    for script, expected in cases.items():
        result = window.run_js(script)
        assert result == expected and type(result) is type(expected), (script, result)


def csp_test(window):
    window.events.loaded.wait()
    assert window.run_js('1 + 1') == 2
    with pytest.raises(JavascriptException):
        window.evaluate_js('1 + 1')
