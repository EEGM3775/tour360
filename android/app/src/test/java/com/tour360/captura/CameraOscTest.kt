package com.tour360.captura

import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import kotlin.concurrent.thread

/** Câmera falsa com as respostas da documentação OSC da Insta360. */
@RunWith(RobolectricTestRunner::class)
class CameraOscTest {
    private lateinit var srv: ServerSocket
    private val comandos = mutableListOf<String>()
    private var consultas = 0
    private var suporte = "\"none\",\"ondevice\""
    private var erro: String? = null
    private var arquivo = "IMG_1.jpg"
    private val base get() = "http://127.0.0.1:${srv.localPort}"

    private fun responder(caminho: String, cabecalhos: Map<String, String>, corpo: String): String = when (caminho) {
        "/osc/info" -> """{"model":"Insta360 X6","apiLevel":[2]}"""
        "/osc/state" -> """{"fingerprint":"F","state":{"_cardState":"pass","batteryLevel":0.81}}"""
        "/osc/commands/status" -> if (++consultas < 3) """{"name":"camera.takePicture","state":"inProgress","id":"7","progress":{"completion":0.5}}"""
            else """{"name":"camera.takePicture","state":"done","results":{"fileUrl":"$base/DCIM/$arquivo"}}"""
        "/osc/commands/execute" -> {
            comandos += corpo
            if (cabecalhos["x-xsrf-protected"] != "1") "faltou o cabeçalho" else erro ?: when (JSONObject(corpo).getString("name")) {
                "camera.getOptions" -> """{"state":"done","results":{"options":{"photoStitchingSupport":[$suporte]}}}"""
                "camera.takePicture" -> """{"name":"camera.takePicture","state":"inProgress","id":"7","progress":{"completion":0}}"""
                else -> """{"state":"done"}"""
            }
        }
        else -> "conteudo-da-foto"
    }

    @Before fun abrir() {
        srv = ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"))
        thread(isDaemon = true) {
            while (!srv.isClosed) try {
                srv.accept().use { c ->
                    val e = c.getInputStream().bufferedReader(); val caminho = e.readLine().split(" ")[1]
                    val cab = generateSequence { e.readLine().ifEmpty { null } }.associate { it.substringBefore(':').lowercase() to it.substringAfter(':').trim() }
                    val corpo = CharArray(cab["content-length"]?.toInt() ?: 0).also { b -> var n = 0; while (n < b.size) n += e.read(b, n, b.size - n) }.concatToString()
                    val r = responder(caminho, cab, corpo).toByteArray()
                    val cod = if (erro != null && caminho.endsWith("execute")) "400 Bad" else "200 OK"
                    c.getOutputStream().run { write("HTTP/1.1 $cod\r\nContent-Length: ${r.size}\r\nConnection: close\r\n\r\n".toByteArray()); write(r); flush() }
                }
            } catch (_: java.io.IOException) {}
        }
    }
    @After fun fechar() = srv.close()
    private fun camera() = CameraOsc(base, 5)

    @Test fun fotografaEBaixa() {
        val c = camera()
        assertEquals(CameraOsc.Estado("Insta360 X6", 81, "pass"), c.estado())
        c.preparar()
        assertTrue(comandos.last().contains("\"photoStitching\":\"ondevice\""))
        val f = File.createTempFile("foto", ".jpg"); c.baixar(c.fotografar(), f)
        assertEquals("conteudo-da-foto", f.readText()); assertEquals(3, consultas)
    }
    private fun mensagem(f: () -> Unit) = assertThrows(Falha::class.java) { f() }.message!!
    @Test fun semCostura() { suporte = "\"none\""; assertTrue(mensagem { camera().preparar() }.contains("costurada")) }
    @Test fun arquivoInsp() { arquivo = "IMG_1.insp"; val c = camera(); assertTrue(mensagem { c.baixar(c.fotografar(), File("/tmp/x")) }.contains("sem costura")) }
    @Test fun naoAtivada() { erro = """{"state":"error","error":{"code":"unactivated","message":"Please activate your camera"}}"""; assertTrue(mensagem { camera().fotografar() }.contains("Ative")) }
    @Test fun outroServidor() { assertTrue(mensagem { camera().baixar("http://10.0.0.9/a.jpg", File("/tmp/x")) }.contains("inesperado")) }
    @Test fun desligada() { val b = base; srv.close(); assertTrue(mensagem { CameraOsc(b).estado() }.contains("Wi-Fi dela")) }
}
