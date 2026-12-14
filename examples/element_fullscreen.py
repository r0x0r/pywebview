"""Click the button to enter or leave HTML fullscreen."""

import webview

html = """
<p>This text stays outside the fullscreen element.</p>
<button onclick="document.fullscreenElement ? document.exitFullscreen() : this.requestFullscreen()">
    Toggle element fullscreen
</button>
"""

if __name__ == '__main__':
    webview.create_window('Element fullscreen', html=html)
    webview.start()
