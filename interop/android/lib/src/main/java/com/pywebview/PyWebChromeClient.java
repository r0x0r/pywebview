package com.pywebview;

import android.app.AlertDialog;
import android.app.Activity;
import android.app.Dialog;
import android.view.View;
import android.webkit.JsResult;
import android.webkit.WebView;
import android.webkit.WebChromeClient;


public class PyWebChromeClient extends WebChromeClient {
    private EventCallbackWrapper callbackWrapper = null;
    private final Activity activity;
    private Dialog fullscreen;

    public PyWebChromeClient(Activity activity) {
        this.activity = activity;
    }

    @Override
    public void onShowCustomView(View view, CustomViewCallback callback) {
        if (fullscreen != null || activity.isFinishing() || activity.isDestroyed()) {
            callback.onCustomViewHidden();
            return;
        }

        // A separate window preserves the activity's own fullscreen state.
        fullscreen = new Dialog(activity, android.R.style.Theme_Black_NoTitleBar_Fullscreen);
        fullscreen.setContentView(view);
        fullscreen.getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        // Back cancels the dialog. WebView then calls onHideCustomView.
        fullscreen.setOnCancelListener(dialog -> callback.onCustomViewHidden());
        fullscreen.show();
    }

    @Override
    public void onHideCustomView() {
        if (fullscreen != null) {
            fullscreen.dismiss();
            fullscreen = null;
        }
    }

    public void setCallback(EventCallbackWrapper callback) {
        this.callbackWrapper = callback;
    }

    @Override
    public boolean onJsAlert(WebView view, String url, String message, JsResult result) {
        // TODO: This code crashes the app.

        Activity context = (Activity)view.getContext();
        new AlertDialog.Builder(context)
              .setMessage(message)
              .setPositiveButton(android.R.string.ok, (dialog, which) -> result.confirm())
              .setOnCancelListener(dialog -> result.cancel())
              .show();

        return true;
    }

    @Override
    public boolean onJsConfirm(WebView view, String url, String message, JsResult result) {
        new AlertDialog.Builder(view.getContext())
                .setMessage(message)
                .setPositiveButton(android.R.string.ok, (dialog, which) -> result.confirm())
                .setNegativeButton(android.R.string.cancel, (dialog, which) -> result.cancel())
                .setOnCancelListener(dialog -> result.cancel())
                .show();
        return true;
    }

}
