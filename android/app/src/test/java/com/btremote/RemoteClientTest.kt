package com.btremote

import com.btremote.protocol.RemoteClient
import com.btremote.protocol.RemoteException
import com.btremote.protocol.bool
import com.btremote.protocol.int
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

class RemoteClientTest {
    private fun idOf(line: String) = Json.parseToJsonElement(line).jsonObject["id"]!!.jsonPrimitive.int

    @Test
    fun responsesAreMatchedByIdEvenOutOfOrder() = runTest {
        val t = FakeTransport()
        val client = RemoteClient(t, backgroundScope)
        val a = async { client.call("test.slow") }
        val b = async { client.call("system.ping") }
        runCurrent()
        val (idA, idB) = t.sent.map(::idOf)
        t.push("""{"v":1,"type":"res","id":$idB,"ok":true,"data":{"pong":true}}""")
        t.push("""{"v":1,"type":"res","id":$idA,"ok":true,"data":{"n":1}}""")
        assertEquals(true, b.await().bool("pong"))
        assertEquals(1, a.await().int("n"))
    }

    @Test
    fun errorResponseThrowsRemoteException() = runTest {
        val t = FakeTransport()
        val client = RemoteClient(t, backgroundScope)
        val r = async { runCatching { client.call("volume.set") } }
        runCurrent()
        t.push("""{"v":1,"type":"res","id":${t.lastId()},"ok":false,"error":{"code":"bad_args","message":"nedostaje level"}}""")
        val e = r.await().exceptionOrNull() as RemoteException
        assertEquals("bad_args", e.code)
        assertEquals("nedostaje level", e.message)
    }

    @Test
    fun timeoutWhenPcDoesNotAnswer() = runTest {
        val client = RemoteClient(FakeTransport(), backgroundScope)
        try {
            client.call("system.ping", timeoutMs = 1000)
            fail()
        } catch (e: RemoteException) {
            assertEquals(RemoteException.TIMEOUT, e.code)
        }
    }

    @Test
    fun eventsAreDelivered() = runTest {
        val t = FakeTransport()
        val client = RemoteClient(t, backgroundScope)
        val ev = async { client.events.first() }
        runCurrent()
        t.push("""{"v":1,"type":"event","name":"youtube.state","data":{"paused":true}}""")
        val e = ev.await()
        assertEquals("youtube.state", e.name)
        assertEquals(true, e.data.bool("paused"))
    }

    @Test
    fun disconnectFailsPendingAndFutureCalls() = runTest {
        val t = FakeTransport()
        val client = RemoteClient(t, backgroundScope)
        val r = async { runCatching { client.call("system.ping") } }
        runCurrent()
        t.remoteClose()
        assertEquals(RemoteException.DISCONNECTED, (r.await().exceptionOrNull() as RemoteException).code)
        assertTrue(client.closed.isCompleted)
        try {
            client.call("system.ping")
            fail()
        } catch (e: RemoteException) {
            assertEquals(RemoteException.DISCONNECTED, e.code)
        }
    }

    @Test
    fun sendFailureClosesClient() = runTest {
        val t = FakeTransport().apply { failSend = true }
        val client = RemoteClient(t, backgroundScope)
        try {
            client.call("system.ping")
            fail()
        } catch (e: RemoteException) {
            assertEquals(RemoteException.DISCONNECTED, e.code)
        }
        assertTrue(client.closed.isCompleted)
    }

    @Test
    fun garbageLinesDoNotBreakConnection() = runTest {
        val t = FakeTransport()
        val client = RemoteClient(t, backgroundScope)
        val r = async { client.call("system.ping") }
        runCurrent()
        t.push("smeće")
        t.push("""{"v":1,"type":"res","id":999,"ok":true,"data":{}}""") // nepoznat id
        t.push("""{"v":1,"type":"res","id":${t.lastId()},"ok":true,"data":{"pong":true}}""")
        assertEquals(true, r.await().bool("pong"))
    }
}
