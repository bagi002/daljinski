package com.btremote

import com.btremote.protocol.Incoming
import com.btremote.protocol.Protocol
import com.btremote.protocol.RemoteError
import com.btremote.protocol.int
import com.btremote.protocol.jsonArgs
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ProtocolTest {
    @Test
    fun encodesRequestAsSingleLineMatchingPcFormat() {
        val line = Protocol.encodeRequest(7, "volume.up", jsonArgs("step" to 10, "muted" to null, "q" to "ćevapi"))
        assertEquals(false, line.contains("\n"))
        assertEquals(
            Json.parseToJsonElement("""{"v":1,"type":"req","id":7,"action":"volume.up","args":{"step":10,"muted":null,"q":"ćevapi"}}"""),
            Json.parseToJsonElement(line),
        )
    }

    @Test
    fun parsesOkResponse() {
        val msg = Protocol.parseIncoming("""{"v":1,"type":"res","id":3,"ok":true,"data":{"level":45,"muted":false}}""")
        msg as Incoming.Response
        assertEquals(3, msg.id)
        assertNull(msg.error)
        assertEquals(45, msg.data.int("level"))
    }

    @Test
    fun parsesErrorResponseWithNullId() {
        val msg = Protocol.parseIncoming(
            """{"v":1,"type":"res","id":null,"ok":false,"error":{"code":"bad_request","message":"neispravan JSON"}}""",
        )
        assertEquals(Incoming.Response(null, JsonObject(emptyMap()), RemoteError("bad_request", "neispravan JSON")), msg)
    }

    @Test
    fun parsesEventAndIgnoresUnknownFields() {
        val msg = Protocol.parseIncoming("""{"v":1,"type":"event","name":"youtube.state","data":{"position_s":63.2},"novo":1}""")
        msg as Incoming.Event
        assertEquals("youtube.state", msg.name)
        assertEquals(JsonPrimitive(63.2), msg.data["position_s"])
    }

    @Test
    fun garbageIsIgnored() {
        listOf("nije json", "[1,2]", """{"type":"res"}""", """{"type":"event"}""", """{"type":"nesto"}""", "")
            .forEach { assertNull(it, Protocol.parseIncoming(it)) }
    }
}
