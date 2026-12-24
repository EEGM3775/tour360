package com.tour360.captura

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

/** Um ambiente capturado: pasta no celular com as fotos e um ambiente.json. */
class Ambiente(val pasta: File, private val j: JSONObject) {
    val id: String get() = pasta.name
    val nome: String get() = j.getString("nome")
    val criado: Long get() = j.getLong("criado")
    var remoto: String?
        get() = j.optString("remoto").ifEmpty { null }
        set(v) { j.put("remoto", v ?: ""); if (v == null) { j.put("enviadas", JSONArray()); j.put("apagadas", JSONArray()) }; salvar() }
    val fotos: List<File> get() = pasta.listFiles { f -> f.name.endsWith(".jpg") }.orEmpty().sortedBy { it.name }
    val enviadas: Set<String> get() = nomes("enviadas")
    /** Apagadas aqui depois de enviadas: o computador ainda precisa tirá-las. */
    val apagadas: Set<String> get() = nomes("apagadas")
    val mudou: Boolean get() = apagadas.isNotEmpty() || fotos.any { it.name !in enviadas }
    private fun nomes(chave: String) = j.optJSONArray(chave)?.let { a -> (0 until a.length()).map(a::getString).toSet() }.orEmpty()

    fun apagar(f: File) { if (f.name in enviadas) { j.put("apagadas", JSONArray((apagadas + f.name).toList())); salvar() }; f.delete() }
    fun esquecer(nome: String) { for (c in listOf("enviadas", "apagadas")) j.put(c, JSONArray((nomes(c) - nome).toList())); salvar() }

    fun marcarEnviada(f: File) { j.put("enviadas", JSONArray((enviadas + f.name).toList())); salvar() }

    /** O número nunca se repete, nem depois de apagar uma foto: o computador usa o nome para saber qual é qual. */
    @Synchronized fun proximaFoto(): File {
        val n = j.optInt("contador", 0) + 1; j.put("contador", n); salvar()
        return File(pasta, "ponto_%03d.jpg".format(java.util.Locale.ROOT, n))
    }

    @Synchronized private fun salvar() {
        val tmp = File(pasta, "ambiente.tmp"); tmp.writeText(j.toString()); check(tmp.renameTo(File(pasta, "ambiente.json")))
    }

    companion object {
        fun criar(raiz: File, nome: String): Ambiente {
            val p = File(raiz, UUID.randomUUID().toString()); check(p.mkdirs())
            return Ambiente(p, JSONObject().put("nome", nome).put("criado", System.currentTimeMillis())).also { it.salvar() }
        }
        fun abrir(raiz: File, id: String): Ambiente? {
            val p = File(raiz, File(id).name); val f = File(p, "ambiente.json")
            return if (f.isFile) Ambiente(p, JSONObject(f.readText())) else null
        }
        fun listar(raiz: File) = raiz.list().orEmpty().mapNotNull { abrir(raiz, it) }.sortedByDescending { it.criado }
    }
}
