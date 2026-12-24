package com.tour360.captura

import android.app.Activity
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.StateListDrawable
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.URL
import java.util.concurrent.Executors

/** O que as telas têm em comum: coluna rolável, botões, trabalho fora da tela e a rede Wi-Fi. */
abstract class Base : Activity() {
    protected lateinit var coluna: LinearLayout
    private val fila = Executors.newSingleThreadExecutor()
    private val tela = Handler(Looper.getMainLooper())
    protected val ambientes: File get() = File(filesDir, "ambientes").apply { mkdirs() }
    protected val ajustes get() = getSharedPreferences("ajustes", Context.MODE_PRIVATE)
    protected val wifi by lazy { Wifi(applicationContext) }

    override fun onCreate(b: Bundle?) { super.onCreate(b); wifi.ligar() }
    override fun onDestroy() { wifi.desligar(); fila.shutdownNow(); super.onDestroy() }

    protected fun montar() {
        coluna = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; val m = dp(20); setPadding(m, m, m, m) }
        val rolo = ScrollView(this).apply { isFillViewport = true; addView(coluna) }
        respeitarBordas(rolo); setContentView(rolo)
    }

    @Suppress("DEPRECATION")
    protected fun respeitarBordas(v: View) = v.setOnApplyWindowInsetsListener { alvo, i ->
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            val s = i.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime() or WindowInsets.Type.displayCutout())
            alvo.setPadding(s.left, s.top, s.right, s.bottom)
        } else alvo.setPadding(i.systemWindowInsetLeft, i.systemWindowInsetTop, i.systemWindowInsetRight, i.systemWindowInsetBottom)
        i
    }

    /** Roda fora da tela, um trabalho por vez; a resposta só chega se a tela ainda existir. */
    protected fun <T> trabalhar(fazer: () -> T, falhou: (Exception) -> Unit, pronto: (T) -> Unit) {
        if (fila.isShutdown) return
        fila.execute {
            val r = try { Result.success(fazer()) } catch (e: InterruptedException) { return@execute } catch (e: IOException) { Result.failure(e) }
            naTela { r.fold(pronto) { falhou(it as Exception) } }
        }
    }
    protected fun naTela(f: () -> Unit) { tela.post { if (!isDestroyed) f() } }
    protected fun depois(ms: Long, f: () -> Unit) { tela.postDelayed({ if (!isDestroyed) f() }, ms) }

    // ---- peças ----
    protected fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
    protected fun texto(t: String, tam: Float = 16f, cor: Int = TINTA, forte: Boolean = false) = TextView(this).apply {
        text = t; textSize = tam; setTextColor(cor); if (forte) typeface = Typeface.DEFAULT_BOLD
    }
    protected fun titulo(t: String) = texto(t, 24f, forte = true)
    protected fun botao(t: String, cheio: Boolean = false, acao: () -> Unit) = Button(this).apply {
        text = t; isAllCaps = false; textSize = 16f; minHeight = dp(52); stateListAnimator = null
        setTextColor(ColorStateList(arrayOf(intArrayOf(-android.R.attr.state_enabled), intArrayOf()), intArrayOf(FRACA, if (cheio) Color.WHITE else AZUL)))
        background = StateListDrawable().apply {
            addState(intArrayOf(-android.R.attr.state_enabled), fundo(LINHA, 10))
            addState(intArrayOf(), fundo(if (cheio) AZUL else Color.WHITE, 10, if (cheio) AZUL else LINHA))
        }
        setOnClickListener { acao() }
    }
    protected fun fundo(cor: Int, raio: Int, borda: Int? = null) = GradientDrawable().apply { setColor(cor); cornerRadius = dp(raio).toFloat(); if (borda != null) setStroke(dp(1), borda) }
    protected fun por(v: View, acima: Int = 12, pai: LinearLayout = coluna, altura: Int = WRAP_CONTENT) =
        v.also { pai.addView(it, LinearLayout.LayoutParams(MATCH_PARENT, altura).apply { topMargin = dp(acima) }) }
    protected fun caixaAviso(t: String) = texto(t, 15f, Color.parseColor("#8A2F0A")).apply { background = fundo(Color.parseColor("#FFF1E8"), 8); val p = dp(12); setPadding(p, p, p, p) }

    companion object {
        val TINTA = Color.parseColor("#17212B"); val FRACA = Color.parseColor("#55626F"); val AZUL = Color.parseColor("#17324D"); val LINHA = Color.parseColor("#D5DBE1")
    }
}

/**
 * O Wi-Fi da câmera não tem internet, e o Android tende a mandar tudo pelos dados móveis nesse caso.
 * Aqui as conexões saem sempre pela rede Wi-Fi, com ou sem internet.
 */
class Wifi(ctx: Context) {
    private val cm = ctx.getSystemService(ConnectivityManager::class.java)
    @Volatile private var rede: Network? = null
    private var ligado = false
    private val ouvinte = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(n: Network) { rede = n }
        override fun onLost(n: Network) { if (rede == n) rede = null }
    }
    fun ligar() {
        if (ligado) return; ligado = true
        cm.requestNetwork(NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
            .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build(), ouvinte)
    }
    fun desligar() { if (ligado) { ligado = false; cm.unregisterNetworkCallback(ouvinte) } }
    fun abrir(u: URL): HttpURLConnection = (rede ?: throw Falha("O celular está sem Wi-Fi.")).openConnection(u) as HttpURLConnection
    fun meuIp(): String? = rede?.let { cm.getLinkProperties(it) }?.linkAddresses?.map { it.address }?.firstOrNull { it is Inet4Address }?.hostAddress
}
