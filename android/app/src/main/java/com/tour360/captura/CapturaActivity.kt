package com.tour360.captura

import android.app.AlertDialog
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.view.WindowManager
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import java.io.File

class CapturaActivity : Base() {
    private lateinit var a: Ambiente
    private lateinit var estado: TextView
    private lateinit var disparo: Button
    private lateinit var fotos: LinearLayout
    private val camera by lazy { CameraOsc(abrir = wifi::abrir) }
    private var pronta = false
    private var ocupada = false
    private var espera = 5
    private var tentativa = 0 // só a tentativa mais nova continua valendo

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        a = Ambiente.abrir(ambientes, intent.getStringExtra("id").orEmpty()) ?: return finish()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        montar()
        por(titulo(a.nome), 0)
        estado = por(texto("Procurando a câmera", cor = FRACA), 4) as TextView
        por(botao("Abrir configurações de Wi-Fi") { startActivity(Intent(Settings.ACTION_WIFI_SETTINGS)) }, 12)
        disparo = por(botao("Fotografar aqui", true) { fotografar() }, 12, altura = dp(76)) as Button
        disparo.textSize = 20f
        val tempo = por(botao(rotuloEspera()) {}, 8) as Button
        tempo.setOnClickListener { espera = when (espera) { 0 -> 5; 5 -> 10; else -> 0 }; tempo.text = rotuloEspera() }
        por(texto("Ponha a câmera num tripé, sempre na mesma altura, e fotografe a cada 1 metro. Assim um ponto mostra o piso que o tripé esconde no outro.", 15f, FRACA), 16)
        por(texto("Fotografe também o vão de cada porta e os dois cômodos: é o que mede a espessura da parede. Saia do cômodo antes do disparo.", 15f, FRACA), 8)
        por(botao("Adicionar da galeria") {
            startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("image/jpeg").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), 1)
        }, 16)
        fotos = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }; por(fotos, 12)
        listar(); atualizar()
    }
    override fun onResume() { super.onResume(); if (::disparo.isInitialized) { pronta = false; conectar() } }
    override fun onPause() { tentativa++; super.onPause() }
    private fun tentarDepois(ms: Long) { val t = tentativa; depois(ms) { if (t == tentativa) conectar() } }
    private fun rotuloEspera() = if (espera == 0) "Disparar na hora" else "Esperar $espera segundos antes do disparo"
    private fun atualizar() { disparo.isEnabled = pronta && !ocupada }

    private fun conectar() {
        if (pronta || ocupada || isFinishing) return
        val t = ++tentativa
        trabalhar({ val e = camera.estado(); if (e.cartao == null || e.cartao == "pass") camera.preparar(); e }, {
            if (t == tentativa) { estado.text = it.message; atualizar(); tentarDepois(4000) }
        }) { e ->
            if (t != tentativa) return@trabalhar
            pronta = e.cartao == null || e.cartao == "pass"
            estado.text = when (e.cartao) {
                "noCard" -> "${e.modelo}: sem cartão de memória."
                "noSpace" -> "${e.modelo}: cartão de memória cheio."
                null, "pass" -> "${e.modelo} conectada" + (e.bateria?.let { ". Bateria em $it%" } ?: "")
                else -> "${e.modelo}: problema no cartão de memória."
            }
            atualizar(); if (!pronta) tentarDepois(4000)
        }
    }

    private fun fotografar() { ocupada = true; atualizar(); contar(espera) }
    private fun contar(s: Int) {
        if (s > 0) { disparo.text = "$s"; depois(1000) { contar(s - 1) }; return }
        disparo.text = "Fotografando"
        trabalhar({
            val url = camera.fotografar()
            naTela { disparo.text = "Copiando para o celular" }
            val f = a.proximaFoto(); camera.baixar(url, f); conferir(f)
        }, { terminou(); pronta = false; atualizar(); estado.text = it.message; tentarDepois(4000) }) { terminou(); listar() }
    }
    private fun terminou() { ocupada = false; disparo.text = "Fotografar aqui"; atualizar() }

    /** Só entra panorama completo; foto comum ou sem costura estragaria a reconstrução inteira. */
    private fun conferir(f: File) {
        val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }; BitmapFactory.decodeFile(f.path, o)
        if (o.outWidth <= 0 || kotlin.math.abs(o.outWidth - 2 * o.outHeight) > 4) { f.delete(); throw Falha("Esta foto não é um panorama 360 completo (precisa ter o dobro de largura da altura).") }
    }

    @Deprecated("Activity simples, sem AndroidX")
    override fun onActivityResult(pedido: Int, resultado: Int, dados: Intent?) {
        if (pedido != 1 || resultado != RESULT_OK || dados == null) return
        val lista = dados.clipData?.let { c -> (0 until c.itemCount).map { c.getItemAt(it).uri } } ?: listOfNotNull(dados.data)
        ocupada = true; atualizar()
        trabalhar({ lista.count { importar(it) } }, { terminou(); listar(); estado.text = it.message }) { n ->
            terminou(); listar(); if (n < lista.size) estado.text = "${lista.size - n} foto(s) ficaram de fora por não serem panoramas 360."
        }
    }
    private fun importar(u: Uri): Boolean {
        val f = a.proximaFoto()
        contentResolver.openInputStream(u)?.use { e -> f.outputStream().use { e.copyTo(it) } } ?: return false
        return try { conferir(f); true } catch (_: Falha) { false }
    }

    private fun listar() {
        fotos.removeAllViews(); val l = a.fotos
        por(texto(if (l.isEmpty()) "Nenhum ponto fotografado" else "${l.size} ponto(s) fotografado(s)", 18f, forte = true), 8, fotos)
        if (l.size >= 5) por(botao("Enviar ao computador", true) { startActivity(Intent(this, EnvioActivity::class.java).putExtra("id", a.id)) }, 8, fotos)
        else if (l.isNotEmpty()) por(texto("Faltam ${5 - l.size} para poder processar. Um cômodo costuma pedir de 6 a 12.", 15f, FRACA), 2, fotos)
        for (f in l.reversed()) {
            val linha = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; background = fundo(Color.WHITE, 12, LINHA); val p = dp(10); setPadding(p, p, p, p) }
            por(ImageView(this).apply { scaleType = ImageView.ScaleType.CENTER_CROP; setImageBitmap(miniatura(f)); contentDescription = "Panorama do ${nome(f)}" }, 0, linha, dp(130))
            por(botao("Apagar ${nome(f)}") {
                AlertDialog.Builder(this).setMessage("Apagar o ${nome(f)} deste celular?").setNegativeButton("Manter", null).setPositiveButton("Apagar") { _, _ -> a.apagar(f); listar() }.show()
            }, 8, linha)
            por(linha, 10, fotos)
        }
    }
    private fun nome(f: File) = "ponto ${f.nameWithoutExtension.substringAfter('_').trimStart('0')}"
    private fun miniatura(f: File) = BitmapFactory.Options().run {
        inJustDecodeBounds = true; BitmapFactory.decodeFile(f.path, this); inSampleSize = Integer.highestOneBit((outWidth / 800).coerceAtLeast(1)); inJustDecodeBounds = false; BitmapFactory.decodeFile(f.path, this)
    }
}
