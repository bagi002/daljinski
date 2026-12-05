package com.btremote

import com.btremote.protocol.Transport
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.IOException

/** Lažna veza: testovi čitaju poslane linije i ubacuju odgovore sa "PC-a". */
class FakeTransport(
    /** Ako je postavljeno, automatski odgovara na zahtjeve (akcija -> data JSON ili null za bez odgovora). */
    private val autoReply: ((action: String) -> String?)? = null,
) : Transport {
    private val inbox = Channel<String>(Channel.UNLIMITED)
    val sent = mutableListOf<String>()
    var closed = false
        private set
    var failSend = false

    override val incoming: Flow<String> = inbox.receiveAsFlow()

    override suspend fun send(line: String) {
        if (failSend || closed) throw IOException("broken pipe")
        sent += line
        val auto = autoReply ?: return
        val obj = Json.parseToJsonElement(line).jsonObject
        val data = auto(obj["action"]!!.jsonPrimitive.content) ?: return
        push("""{"v":1,"type":"res","id":${obj["id"]!!.jsonPrimitive.int},"ok":true,"data":$data}""")
    }

    fun push(line: String) {
        inbox.trySend(line)
    }

    /** PC zatvara vezu. */
    fun remoteClose() {
        inbox.close()
    }

    override fun close() {
        closed = true
        inbox.close()
    }

    fun lastId(): Int = Json.parseToJsonElement(sent.last()).jsonObject["id"]!!.jsonPrimitive.int
}
