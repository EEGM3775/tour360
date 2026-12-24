package com.tour360.captura

import android.app.Activity
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.File

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], qualifiers = "w400dp-h860dp-xhdpi")
class TelasTest {
    private val raiz get() = File(RuntimeEnvironment.getApplication().filesDir, "ambientes").apply { mkdirs() }
    private fun textos(v: View): List<String> = when (v) { is ViewGroup -> (0 until v.childCount).flatMap { textos(v.getChildAt(it)) }; is TextView -> listOf(v.text.toString()); else -> emptyList() }
    private fun panorama(f: File, w: Int = 800, h: Int = 400) = f.outputStream().use { Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.rgb(170, 150, 120)) }.compress(Bitmap.CompressFormat.JPEG, 90, it) }
    /** Com a variável TELAS=pasta, guarda uma imagem de cada tela para conferência visual. */
    private fun ver(a: Activity, nome: String): List<String> {
        val r = a.findViewById<View>(android.R.id.content)
        val pasta = System.getProperty("telas").orEmpty()
        if (pasta.isNotEmpty()) { val b = Bitmap.createBitmap(r.width, r.height, Bitmap.Config.ARGB_8888); r.draw(Canvas(b).apply { drawColor(Color.rgb(243, 245, 247)) }); File(pasta, "$nome.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }
        return textos(r)
    }
    private fun <T : Activity> abrir(c: Class<T>, id: String? = null): T = Robolectric.buildActivity(c, Intent().putExtra("id", id)).setup().get()

    @Test fun inicioListaAmbientes() {
        val a = Ambiente.criar(raiz, "Apartamento 302"); repeat(6) { panorama(a.proximaFoto()) }
        val t = ver(abrir(MainActivity::class.java), "inicio")
        assertTrue("Apartamento 302" in t); assertTrue("6 pontos fotografados" in t); assertTrue("Enviar ao computador" in t); assertTrue(t.any { it.startsWith("Versão 0.") })
    }
    @Test fun capturaComPoucasFotos() {
        val a = Ambiente.criar(raiz, "Sala"); repeat(2) { panorama(a.proximaFoto()) }
        val t = ver(abrir(CapturaActivity::class.java, a.id), "captura")
        assertTrue("Fotografar aqui" in t); assertTrue(t.any { "Faltam 3" in it }); assertFalse("Enviar ao computador" in t)
    }
    @Test fun envioAbre() { val a = Ambiente.criar(raiz, "Sala"); repeat(5) { panorama(a.proximaFoto()) }; assertTrue(ver(abrir(EnvioActivity::class.java, a.id), "envio").any { "Procurando" in it }) }
    @Test fun ambienteInexistenteFecha() { assertTrue(abrir(CapturaActivity::class.java, "../../x").isFinishing) }
    @Test fun numeroNaoSeRepeteDepoisDeApagar() {
        val a = Ambiente.criar(raiz, "Sala"); val f = a.proximaFoto(); panorama(f); f.delete()
        assertEquals("ponto_002.jpg", Ambiente.abrir(raiz, a.id)!!.proximaFoto().name)
    }
    @Test fun guardaOQueJaFoiEnviado() {
        val a = Ambiente.criar(raiz, "Sala"); val f = a.proximaFoto(); panorama(f); a.remoto = "abc"; a.marcarEnviada(f)
        assertEquals(setOf(f.name), Ambiente.abrir(raiz, a.id)!!.enviadas); a.remoto = null; assertTrue(Ambiente.abrir(raiz, a.id)!!.enviadas.isEmpty())
    }
    @Test fun lembraDeApagarNoComputador() {
        val a = Ambiente.criar(raiz, "Sala"); val (f, g) = List(2) { a.proximaFoto().also(::panorama) }
        a.remoto = "abc"; a.marcarEnviada(f); assertTrue(a.mudou); a.marcarEnviada(g); assertFalse(a.mudou)
        a.apagar(f); val b = Ambiente.abrir(raiz, a.id)!!
        assertEquals(setOf(f.name), b.apagadas); assertTrue(b.mudou); assertEquals(1, b.fotos.size)
        b.esquecer(f.name); assertFalse(b.mudou); assertEquals(setOf(g.name), b.enviadas)
    }
}
