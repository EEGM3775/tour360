package com.tour360.captura

import android.app.AlertDialog
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.text.InputType
import android.view.WindowManager
import android.widget.EditText
import android.widget.ProgressBar

class EnvioActivity : Base() {
    private lateinit var a: Ambiente
    private var visivel = false

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        a = Ambiente.abrir(ambientes, intent.getStringExtra("id").orEmpty()) ?: return finish()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        montar(); procurar()
    }
    override fun onStart() { super.onStart(); visivel = true }
    override fun onStop() { visivel = false; super.onStop() }

    private fun pagina(sub: String) { coluna.removeAllViews(); por(titulo(a.nome), 0); por(texto(sub, cor = FRACA), 4) }
    private fun computador() = Computador(ajustes.getString("base", "")!!, ajustes.getString("chave", null), wifi::abrir)

    private fun procurar() {
        pagina("Procurando o computador na rede Wi-Fi"); por(ProgressBar(this), 24)
        val salvo = ajustes.getString("base", null)
        trabalhar({
            // logo depois de trocar da câmera para o Wi-Fi de casa a rede leva um instante para aparecer
            var ip = wifi.meuIp(); var i = 0; while (ip == null && i++ < 10) { Thread.sleep(500); ip = wifi.meuIp() }
            if (ip == null) throw Falha("O celular está sem Wi-Fi. Conecte na mesma rede do computador.")
            if (salvo != null && Computador.responde(salvo, wifi::abrir)) salvo
            else Computador.procurar(ip, abrir = wifi::abrir) ?: throw Falha("Não achei o computador. Saia do Wi-Fi da câmera, entre na rede de casa e confira se o Tour360 está aberto no computador.")
        }, { erro(it) { procurar() } }) { achado ->
            ajustes.edit().putString("base", achado).apply()
            if (ajustes.getString("chave", null) == null) parear() else situacao()
        }
    }
    private fun erro(e: Exception, denovo: () -> Unit) {
        if (e is Computador.NaoPareado) { ajustes.edit().remove("chave").apply(); return parear(e.message) }
        if (e is Computador.EspacoSumiu) a.remoto = null
        pagina("Envio parado"); por(caixaAviso(e.message ?: "Algo deu errado."), 16)
        por(botao("Tentar de novo", true, denovo)); por(botao("Abrir configurações de Wi-Fi") { startActivity(Intent(android.provider.Settings.ACTION_WIFI_SETTINGS)) }, 8)
    }
    private fun parear(aviso: String? = null) {
        pagina("Computador encontrado"); if (aviso != null) por(caixaAviso(aviso), 16)
        por(texto("Na página do Tour360 no computador, toque em \"Conectar celular\" e digite aqui o código de 6 números."), 16)
        val campo = EditText(this).apply { inputType = InputType.TYPE_CLASS_NUMBER; textSize = 28f; hint = "000000"; contentDescription = "Código de 6 números" }
        por(campo)
        por(botao("Conectar", true) {
            val c = campo.text.toString().trim(); if (c.length != 6) { campo.error = "São 6 números"; return@botao }
            trabalhar({ computador().parear(c, "${Build.MANUFACTURER} ${Build.MODEL}".take(120)) }, { parear(it.message) }) { ajustes.edit().putString("chave", it).apply(); situacao() }
        })
    }
    private fun situacao() {
        val r = a.remoto ?: return revisar()
        pagina("Consultando o computador")
        trabalhar({ computador().espaco(r) }, { erro(it) { procurar() } }) { acompanhar(it) }
    }
    private fun revisar() {
        val falta = a.fotos.count { it.name !in a.enviadas }
        pagina("${a.fotos.size} ponto(s) fotografado(s)")
        if (a.fotos.size < 5) { por(caixaAviso("Fotografe pelo menos 5 pontos antes de enviar."), 16); return }
        por(texto(if (falta == 0) "Todas as fotos deste ambiente já foram enviadas." else "$falta foto(s) para enviar. Deixe esta tela aberta até terminar."), 16)
        for ((q, t) in listOf("normal" to "Enviar e processar", "rapida" to "Enviar em qualidade rápida, para testar")) por(botao(t, q == "normal") { enviar(q) })
    }
    private fun enviar(qualidade: String) {
        pagina("Enviando ao computador"); val barra = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal); por(barra, 24)
        val conta = texto("", 15f, FRACA); por(conta, 4)
        trabalhar({
            val pc = computador(); val id = a.remoto ?: pc.criar(a.nome).also { a.remoto = it }
            for (n in a.apagadas) { pc.apagar(id, n); a.esquecer(n) }
            val fotos = a.fotos.filter { it.name !in a.enviadas }
            fotos.forEachIndexed { i, f ->
                naTela { barra.max = fotos.size; barra.progress = i; conta.text = "Foto ${i + 1} de ${fotos.size}" }
                pc.enviar(id, f); a.marcarEnviada(f)
            }
            pc.processar(id, qualidade)
        }, { erro(it) { procurar() } }) { acompanhar(it) }
    }
    private fun acompanhar(e: org.json.JSONObject) {
        when (e.optString("estado")) {
            "processando" -> {
                pagina("O computador está montando o 3D")
                por(ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 100; progress = e.optInt("progresso") }, 24)
                por(texto("${e.optString("mensagem")}. ${e.optInt("progresso")}%", 15f, FRACA), 4)
                por(texto("Você pode fechar o aplicativo. O computador continua sozinho.", 15f, FRACA), 12)
                depois(5000) { if (visivel) trabalhar({ computador().espaco(a.remoto!!) }, { erro(it) { procurar() } }) { acompanhar(it) } }
            }
            "pronto" -> {
                pagina("Pronto")
                por(botao("Abrir em 3D", true) { startActivity(Intent(this, TourActivity::class.java).putExtra("espaco", a.remoto)) }, 20)
                por(botao(if (a.mudou) "Enviar as mudanças e processar de novo" else "Processar de novo") {
                    AlertDialog.Builder(this).setMessage("O tour será refeito. A escala e as notas dele serão apagadas.")
                        .setNegativeButton("Manter como está", null).setPositiveButton("Processar de novo") { _, _ -> enviar("normal") }.show()
                })
            }
            "erro" -> { pagina("O processamento parou"); por(caixaAviso(e.optString("mensagem")), 16); por(botao("Tentar de novo", true) { enviar("normal") }) }
            else -> revisar()
        }
    }
    override fun onRestart() { super.onRestart(); if (ajustes.getString("chave", null) != null && a.remoto != null) situacao() }
}
