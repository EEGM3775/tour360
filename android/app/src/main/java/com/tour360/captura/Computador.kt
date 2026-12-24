package com.tour360.captura

import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Callable
import java.util.concurrent.ExecutionException
import java.util.concurrent.ExecutorCompletionService
import java.util.concurrent.Executors

/** Conversa com o Tour360 que roda no computador. */
class Computador(
    val base: String, private val chave: String?,
    private val abrir: (URL) -> HttpURLConnection = { it.openConnection() as HttpURLConnection },
) {
    class NaoPareado : IOException("Este celular precisa ser pareado de novo com o computador.")

    fun parear(codigo: String, aparelho: String): String =
        pedir("POST", "/api/parear", JSONObject().put("codigo", codigo).put("aparelho", aparelho)).getString("chave")

    fun criar(nome: String): String = pedir("POST", "/api/espacos", JSONObject().put("nome", nome)).getString("id")
    fun espaco(id: String): JSONObject = pedir("GET", "/api/espacos/$id", null)
    fun processar(id: String, qualidade: String): JSONObject =
        pedir("POST", "/api/espacos/$id/processar", JSONObject().put("tipo", "360").put("qualidade", qualidade))

    fun apagar(id: String, foto: String) { pedir("DELETE", "/api/espacos/$id/capturas/$foto", null) }

    fun enviar(id: String, foto: File) {
        val marca = "----tour360${System.nanoTime()}"
        val ini = "--$marca\r\nContent-Disposition: form-data; name=\"arquivos\"; filename=\"${foto.name}\"\r\nContent-Type: image/jpeg\r\n\r\n".toByteArray()
        val fim = "\r\n--$marca--\r\n".toByteArray()
        requisitar("POST", "/api/espacos/$id/capturas") { c ->
            c.doOutput = true; c.setRequestProperty("Content-Type", "multipart/form-data; boundary=$marca")
            c.setFixedLengthStreamingMode(ini.size + foto.length() + fim.size)
            c.outputStream.use { s -> s.write(ini); foto.inputStream().use { it.copyTo(s, 1 shl 16) }; s.write(fim) }
        }
    }

    private fun pedir(metodo: String, caminho: String, corpo: JSONObject?) = requisitar(metodo, caminho) { c ->
        if (corpo != null) {
            val b = corpo.toString().toByteArray(); c.doOutput = true; c.setRequestProperty("Content-Type", "application/json")
            c.setFixedLengthStreamingMode(b.size); c.outputStream.use { it.write(b) }
        }
    }

    private fun requisitar(metodo: String, caminho: String, escrever: (HttpURLConnection) -> Unit): JSONObject {
        val c = abrir(URL(base + caminho)).apply { requestMethod = metodo; connectTimeout = 6000; readTimeout = 60000 }
        if (chave != null) c.setRequestProperty("Authorization", "Bearer $chave")
        try {
            escrever(c)
            val cod = c.responseCode
            val texto = (if (cod < 400) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            val j = runCatching { JSONObject(texto) }.getOrDefault(JSONObject())
            if (cod == 401) throw NaoPareado()
            if (cod == 404 && caminho.startsWith("/api/espacos/")) throw EspacoSumiu()
            if (cod >= 400) throw Falha((j.opt("detail") as? String) ?: "O computador recusou o pedido (erro $cod).")
            return j
        } catch (e: Falha) { throw e } catch (e: NaoPareado) { throw e } catch (e: EspacoSumiu) { throw e } catch (_: IOException) {
            throw Falha("O computador não respondeu. Confira se os dois estão no mesmo Wi-Fi.")
        } finally { c.disconnect() }
    }

    class EspacoSumiu : IOException("Este ambiente foi apagado no computador. Toque em enviar para mandar de novo.")

    companion object {
        const val PORTA = 8091

        /** Pergunta a todos os endereços da rede de casa (…1 a …254) quem é o Tour360. */
        fun procurar(meuIp: String, porta: Int = PORTA, abrir: (URL) -> HttpURLConnection): String? {
            val rede = meuIp.substringBeforeLast('.')
            val piscina = Executors.newFixedThreadPool(64)
            try {
                val fila = ExecutorCompletionService<String?>(piscina)
                val alvos = (1..254).map { "http://$rede.$it:$porta" }
                alvos.forEach { b -> fila.submit(Callable { if (responde(b, abrir)) b else null }) }
                repeat(alvos.size) {
                    val achado = try { fila.take().get() } catch (_: ExecutionException) { null }
                    if (achado != null) return achado
                }
                return null
            } finally { piscina.shutdownNow() }
        }

        fun responde(base: String, abrir: (URL) -> HttpURLConnection): Boolean = try {
            val c = abrir(URL("$base/api/ola")).apply { connectTimeout = 1500; readTimeout = 2000 }
            try { c.responseCode == 200 && JSONObject(c.inputStream.bufferedReader().use { it.readText() }).optString("app") == "tour360" } finally { c.disconnect() }
        } catch (_: Exception) { false }
    }
}
