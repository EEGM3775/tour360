package com.tour360.captura

import android.annotation.SuppressLint
import android.net.Uri
import android.os.Bundle
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient

/** O mesmo visualizador do computador, dentro do aplicativo. */
class TourActivity : Base() {
    private var web: WebView? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val base = ajustes.getString("base", null); val chave = ajustes.getString("chave", null); val id = intent.getStringExtra("espaco")
        if (base == null || chave == null || id == null) return finish()
        val v = WebView(this).apply {
            settings.javaScriptEnabled = true; settings.domStorageEnabled = true; settings.allowFileAccess = false
            settings.userAgentString += " Tour360App" // o visualizador esconde o que não funciona aqui dentro
            webChromeClient = WebChromeClient() // sem isto as perguntas "Apagar?" são recusadas sozinhas
            webViewClient = object : WebViewClient() { // só páginas do próprio computador
                override fun shouldOverrideUrlLoading(w: WebView, r: WebResourceRequest) = r.url.authority != Uri.parse(base).authority
            }
        }
        web = v; respeitarBordas(v); setContentView(v)
        CookieManager.getInstance().setCookie(base, "tour360=$chave; Path=/; HttpOnly; SameSite=Strict") { v.loadUrl("$base/espaco.html?id=$id") }
    }
    @Deprecated("Activity simples, sem AndroidX")
    override fun onBackPressed() { finish() }
    override fun onDestroy() { web?.destroy(); super.onDestroy() }
}
