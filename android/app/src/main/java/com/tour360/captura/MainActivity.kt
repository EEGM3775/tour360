package com.tour360.captura

import android.content.Intent
import android.os.Bundle
import android.widget.EditText
import android.widget.LinearLayout
import android.graphics.Color

class MainActivity : Base() {
    override fun onCreate(b: Bundle?) { super.onCreate(b); montar() }
    override fun onResume() { super.onResume(); mostrar() }

    private fun mostrar() {
        coluna.removeAllViews()
        por(titulo("Tour360"), 0)
        por(texto("Fotografe o ambiente com a câmera 360 e veja em 3D pelo computador.", cor = FRACA), 4)
        val nome = EditText(this).apply { hint = "Nome do ambiente"; setSingleLine(); textSize = 17f; contentDescription = "Nome do ambiente" }
        por(nome, 20)
        por(botao("Começar captura", true) {
            val n = nome.text.toString().trim()
            if (n.isEmpty()) nome.error = "Dê um nome, por exemplo: Apartamento 302"
            else abrir(CapturaActivity::class.java, Ambiente.criar(ambientes, n.take(120)).id)
        }, 8)
        val lista = Ambiente.listar(ambientes)
        if (lista.isNotEmpty()) por(texto("Ambientes neste celular", 18f, forte = true), 28)
        for (a in lista) {
            val c = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; background = fundo(Color.WHITE, 12, LINHA); val p = dp(16); setPadding(p, p, p, p) }
            por(texto(a.nome, 18f, forte = true), 0, c)
            val n = a.fotos.size
            por(texto(if (n == 1) "1 ponto fotografado" else "$n pontos fotografados", 15f, FRACA), 2, c)
            por(botao("Fotografar") { abrir(CapturaActivity::class.java, a.id) }, 12, c)
            if (n > 0) por(botao(if (a.remoto == null) "Enviar ao computador" else "Ver no computador", true) { abrir(EnvioActivity::class.java, a.id) }, 8, c)
            por(c, 12)
        }
        por(texto("Versão ${versao()}", 13f, FRACA), 28)
    }
    private fun versao() = packageManager.getPackageInfo(packageName, 0).versionName
    private fun abrir(t: Class<*>, id: String) = startActivity(Intent(this, t).putExtra("id", id))
}
