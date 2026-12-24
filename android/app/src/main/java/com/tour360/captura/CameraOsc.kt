package com.tour360.captura

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Erro com mensagem pronta para a tela. */
class Falha(mensagem: String) : IOException(mensagem)

/**
 * Controla a câmera pelo OSC (Open Spherical Camera), que a Insta360 documenta para a X6 e as anteriores.
 * Regras da câmera: um comando por vez e no máximo uma consulta por segundo.
 */
class CameraOsc(
    private val base: String = "http://192.168.42.1:80",
    private val esperaMs: Long = 1000,
    private val abrir: (URL) -> HttpURLConnection = { it.openConnection() as HttpURLConnection },
) {
    data class Estado(val modelo: String, val bateria: Int?, val cartao: String?)

    fun estado(): Estado {
        val info = pedir("GET", "/osc/info", null)
        val e = pedir("POST", "/osc/state", JSONObject()).optJSONObject("state") ?: JSONObject()
        val bat = if (e.has("batteryLevel")) (e.getDouble("batteryLevel") * 100).toInt().coerceIn(0, 100) else null
        return Estado(info.optString("model", "Câmera 360"), bat, e.optString("_cardState").ifEmpty { null })
    }

    /** Modo foto com a costura feita na própria câmera, para já sair o panorama 2:1 pronto. */
    fun preparar() {
        val r = comando("camera.getOptions", JSONObject().put("optionNames", JSONArray(listOf("photoStitchingSupport"))))
        val aceita = r.optJSONObject("results")?.optJSONObject("options")?.optJSONArray("photoStitchingSupport")
        if (aceita == null || (0 until aceita.length()).none { aceita.optString(it) == "ondevice" })
            throw Falha("Esta câmera não entrega a foto costurada pelo Wi-Fi. Exporte em 360 pelo aplicativo da Insta360 e use \"Adicionar da galeria\".")
        comando("camera.setOptions", JSONObject().put("options",
            JSONObject().put("captureMode", "image").put("photoStitching", "ondevice")))
    }

    /** Dispara, espera a costura e devolve o endereço da foto na câmera. */
    fun fotografar(limiteS: Int = 90): String {
        var r = comando("camera.takePicture", null)
        val id = r.optString("id")
        val fim = System.nanoTime() + limiteS * 1_000_000_000L
        while (r.optString("state") == "inProgress") {
            if (System.nanoTime() > fim) throw Falha("A câmera demorou demais para terminar a foto.")
            Thread.sleep(esperaMs)
            r = conferir(pedir("POST", "/osc/commands/status", JSONObject().put("id", id)))
        }
        val res = r.optJSONObject("results")
        return res?.optString("fileUrl")?.ifEmpty { null }
            ?: res?.optJSONArray("_fileGroup")?.optString(0)?.ifEmpty { null }
            ?: throw Falha("A câmera não informou onde guardou a foto.")
    }

    fun baixar(endereco: String, destino: File) {
        val url = URL(endereco)
        if (url.host != URL(base).host) throw Falha("Endereço de foto inesperado.")
        if (!url.path.lowercase().endsWith(".jpg")) throw Falha("A foto veio sem costura. Ligue a costura na câmera (In-camera Stitching) e tente de novo.")
        val c = abrir(url).apply { connectTimeout = 8000; readTimeout = 30000 }
        val tmp = File(destino.path + ".parcial")
        try {
            if (c.responseCode != 200) throw Falha("A câmera não entregou a foto (erro ${c.responseCode}).")
            val total = c.contentLengthLong
            tmp.outputStream().use { s -> c.inputStream.use { it.copyTo(s, 1 shl 16) } }
            if (total >= 0 && tmp.length() != total) throw Falha("A foto chegou incompleta. Aproxime o celular da câmera.")
            if (!tmp.renameTo(destino)) throw Falha("Não consegui salvar a foto no celular.")
        } finally { tmp.delete(); c.disconnect() }
    }

    private fun comando(nome: String, parametros: JSONObject?): JSONObject {
        val j = JSONObject().put("name", nome); if (parametros != null) j.put("parameters", parametros)
        return conferir(pedir("POST", "/osc/commands/execute", j))
    }

    private fun conferir(r: JSONObject): JSONObject {
        val e = r.optJSONObject("error") ?: if (r.optString("state") == "error") JSONObject() else return r
        val texto = "${e.optString("code")} ${e.optString("message")}"
        throw Falha(when {
            "activat" in texto -> "Ative a câmera primeiro no aplicativo oficial da Insta360."
            "disabledCommand" in texto -> "A câmera não está no modo foto."
            else -> "A câmera recusou o comando: ${e.optString("message").ifEmpty { "sem detalhe" }}"
        })
    }

    @Synchronized
    private fun pedir(metodo: String, caminho: String, corpo: JSONObject?): JSONObject {
        val c = try { abrir(URL(base + caminho)) } catch (_: IOException) { throw Falha(SEM_CAMERA) }
        c.apply {
            requestMethod = metodo; connectTimeout = 5000; readTimeout = 20000
            setRequestProperty("Content-Type", "application/json;charset=utf-8")
            setRequestProperty("Accept", "application/json")
            setRequestProperty("X-XSRF-Protected", "1")
        }
        try {
            if (corpo != null) {
                val b = corpo.toString().toByteArray(); c.doOutput = true; c.setFixedLengthStreamingMode(b.size)
                c.outputStream.use { it.write(b) }
            }
            val fluxo = if (c.responseCode < 400) c.inputStream else c.errorStream
            val texto = fluxo?.bufferedReader()?.use { it.readText() }.orEmpty()
            return try { JSONObject(texto) } catch (_: org.json.JSONException) { throw Falha("Resposta inesperada da câmera (erro ${c.responseCode}).") }
        } catch (e: Falha) { throw e } catch (_: IOException) {
            throw Falha(SEM_CAMERA)
        } finally { c.disconnect() }
    }

    private companion object { const val SEM_CAMERA = "Não achei a câmera. Conecte o celular ao Wi-Fi dela." }
}
