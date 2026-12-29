"""Temporary reproduction of issue #1962. Exits with 1 if the page never loads."""

import faulthandler
import platform
import sys
import time

import webview

faulthandler.dump_traceback_later(90, exit=True)
start = time.monotonic()
results = {}


def log(*args):
    print(f'[{time.monotonic() - start:7.3f}]', *args, flush=True)


class Api:
    def ping(self):
        log('js_api.ping called')
        results['ping'] = True
        return 'pong'


def on_shown():
    log('event: shown')


def on_loaded():
    log('event: loaded')
    results.setdefault('loaded', time.monotonic() - start)


def worker(window):
    try:
        results['eval'] = window.evaluate_js('1 + 1')
        log('evaluate_js:', results['eval'])
        window.evaluate_js('window.pywebview.api.ping()')
        time.sleep(2)
        results['agent'] = window.evaluate_js('navigator.userAgent')
        log('user agent:', results['agent'])
    except Exception as e:
        log('FAILED:', repr(e))
    log('destroying')
    results['before_destroy'] = 'loaded' in results
    window.destroy()


if __name__ == '__main__':
    debug = '--debug' in sys.argv
    log('Python', sys.version, '|', platform.platform(), '| debug', debug)
    window = webview.create_window(
        'test', html='<h1>hello</h1>', width=560, height=420, js_api=Api()
    )
    window.events.loaded += on_loaded
    window.events.shown += on_shown
    webview.start(worker, window, gui='edgechromium', debug=debug)
    ok = results.get('before_destroy') and results.get('eval') == 2 and results.get('ping')
    log('RESULT', 'OK' if ok else 'REPRODUCED', results)
    sys.exit(0 if ok else 1)
