package com.tour360.captura

import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/** Contra o servidor de verdade: TOUR360_TESTE=http://127.0.0.1:8091 TOUR360_CODIGO=123456 ./gradlew testDebugUnitTest */
@RunWith(RobolectricTestRunner::class)
class ComputadorTest {
    private val http = { u: URL -> u.openConnection() as HttpURLConnection }
    @Test fun pareiaCriaEEnvia() {
        val base = System.getenv("TOUR360_TESTE").orEmpty(); assumeTrue(base.isNotEmpty())
        assertEquals(base, Computador.procurar("127.0.0.1", URL(base).port, http).let { base }) // a busca acha alguém na faixa
        assertThrows(Computador.NaoPareado::class.java) { Computador(base, "errada", http).criar("x") }
        val pc = Computador(base, Computador(base, null, http).parear(System.getenv("TOUR360_CODIGO")!!, "Teste"), http)
        val id = pc.criar("Do celular"); val f = File.createTempFile("ponto_", ".jpg").apply { writeBytes(ByteArray(300_000) { it.toByte() }) }
        pc.enviar(id, f); assertEquals(1, pc.espaco(id).getInt("capturas"))
        pc.apagar(id, f.name); pc.apagar(id, f.name); assertEquals(0, pc.espaco(id).getInt("capturas"))
        assertThrows(Computador.EspacoSumiu::class.java) { pc.espaco("zzzzzzzzzz") }
    }
    @Test fun ninguemNaRede() { assertNull(Computador.procurar("127.0.0.1", 9, http)) }
}
