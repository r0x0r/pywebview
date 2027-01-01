"""Start in fullscreen mode, toggle window fullscreen and show one HTML element in fullscreen."""

import webview

html = """
<h1>Fullscreen</h1>
<p>The window starts in fullscreen mode.</p>
<button onclick="pywebview.api.toggle_fullscreen()">Toggle window fullscreen</button>

<div id="element" style="margin-top: 1em; padding: 1em; background: #ddd">
    <p>Only this element is shown in element fullscreen.</p>
    <button onclick="toggleElementFullscreen()">Toggle element fullscreen</button>
</div>

<script>
    function toggleElementFullscreen() {
        if (document.fullscreenElement) {
            document.exitFullscreen()
        } else {
            document.getElementById('element').requestFullscreen()
        }
    }
</script>
"""


def toggle_fullscreen():
    window.toggle_fullscreen()


if __name__ == '__main__':
    window = webview.create_window('Fullscreen', html=html, fullscreen=True)
    window.expose(toggle_fullscreen)
    webview.start()
