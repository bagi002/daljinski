package com.btremote

import com.btremote.connection.BluetoothEnv
import com.btremote.connection.ConnectionManager
import com.btremote.connection.ConnectionState
import com.btremote.connection.DeviceStore
import com.btremote.features.FeatureRegistry
import com.btremote.features.RemoteFeature
import com.btremote.protocol.RemoteException
import com.btremote.protocol.Transport
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

private const val HELLO =
    """{"server_version":"0.1.0","protocol":1,"hostname":"moj-pc","modules":{"system":["hello","ping"],"volume":["up"]}}"""

private class FakeEnv : BluetoothEnv {
    var permission = true
    var enabled = true
    var failuresLeft = 0
    var securityFailuresLeft = 0
    val transports = mutableListOf<FakeTransport>()
    var connectCalls = 0

    override fun hasPermission() = permission
    override fun isEnabled() = enabled
    override fun deviceName(address: String) = "moj-pc"
    override suspend fun connect(address: String): Transport {
        connectCalls++
        if (securityFailuresLeft > 0) {
            securityFailuresLeft--
            throw SecurityException("Need android.permission.BLUETOOTH_SCAN")
        }
        if (failuresLeft > 0) {
            failuresLeft--
            throw IOException("read failed, socket might closed or timeout")
        }
        return FakeTransport { action -> if (action == "system.hello") HELLO else """{"ok":1}""" }
            .also { transports += it }
    }
}

private class MemStore(override var address: String? = "AA:BB:CC:DD:EE:01") : DeviceStore

@OptIn(ExperimentalCoroutinesApi::class)
class ConnectionManagerTest {
    @Test
    fun connectsAndParsesHello() = runTest {
        val env = FakeEnv()
        val m = ConnectionManager(env, MemStore(), backgroundScope, "0.1.0")
        m.start()
        runCurrent()
        val s = m.state.value as ConnectionState.Connected
        assertEquals("moj-pc", s.hostname)
        assertEquals(mapOf("system" to listOf("hello", "ping"), "volume" to listOf("up")), s.modules)
        assertTrue(env.transports.single().sent.first().contains("\"client\":\"android\""))
        assertEquals("{\"ok\":1}", m.call("volume.up").toString())
    }

    @Test
    fun retriesWithBackoffThenConnects() = runTest {
        val env = FakeEnv().apply { failuresLeft = 3 }
        val m = ConnectionManager(env, MemStore(), backgroundScope, "0.1.0")
        m.start()
        runCurrent()
        assertEquals(ConnectionState.Waiting("moj-pc", 1, "računar nije dostupan (da li je upaljen i u dometu?)"), m.state.value)
        advanceTimeBy(1001)
        assertEquals(2, (m.state.value as ConnectionState.Waiting).retryInS)
        advanceTimeBy(2001)
        assertEquals(5, (m.state.value as ConnectionState.Waiting).retryInS)
        advanceTimeBy(5001)
        assertTrue(m.state.value is ConnectionState.Connected)
        assertEquals(4, env.connectCalls)
    }

    @Test
    fun reconnectsWhenPcDropsConnection() = runTest {
        val env = FakeEnv()
        val m = ConnectionManager(env, MemStore(), backgroundScope, "0.1.0")
        m.start()
        runCurrent()
        env.transports.single().remoteClose()
        runCurrent()
        assertEquals(ConnectionState.Waiting("moj-pc", 1, "veza je prekinuta"), m.state.value)
        try {
            m.call("system.ping")
        } catch (e: RemoteException) {
            assertEquals(RemoteException.NOT_CONNECTED, e.code)
        }
        advanceTimeBy(1001)
        assertTrue(m.state.value is ConnectionState.Connected)
        assertEquals(2, env.transports.size)
    }

    @Test
    fun reportsMissingPermissionDeviceAndBluetooth() = runTest {
        val env = FakeEnv().apply { permission = false }
        val store = MemStore(address = null)
        val m = ConnectionManager(env, store, backgroundScope, "0.1.0")
        m.start(); runCurrent()
        assertEquals(ConnectionState.NeedsPermission, m.state.value)

        env.permission = true
        m.restart(); runCurrent()
        assertEquals(ConnectionState.NoDevice, m.state.value)

        env.enabled = false
        m.selectDevice("AA:BB:CC:DD:EE:01"); runCurrent()
        assertEquals(ConnectionState.BluetoothOff, m.state.value)

        env.enabled = true
        advanceTimeBy(ConnectionManager.POLL_MS + 1)
        assertTrue(m.state.value is ConnectionState.Connected)
    }

    @Test
    fun securityExceptionWithPermissionIsNotPermissionScreen() = runTest {
        val env = FakeEnv().apply { securityFailuresLeft = 1 }
        val m = ConnectionManager(env, MemStore(), backgroundScope, "0.1.0")
        m.start(); runCurrent()
        val s = m.state.value as ConnectionState.Waiting
        assertTrue(s.error.contains("BLUETOOTH_SCAN"))
        advanceTimeBy(1001)
        assertTrue(m.state.value is ConnectionState.Connected)
    }

    @Test
    fun stopClosesConnection() = runTest {
        val env = FakeEnv()
        val m = ConnectionManager(env, MemStore(), backgroundScope, "0.1.0")
        m.start(); runCurrent()
        m.stop(); runCurrent()
        assertEquals(ConnectionState.Stopped, m.state.value)
        assertTrue(env.transports.single().closed)
    }

    @Test
    fun registryShowsOnlyFeaturesPcSupports() {
        val fake = object : RemoteFeature by com.btremote.features.volume.VolumeFeature {
            override val id = "test"
            override val requiredModule = "ne_postoji"
        }
        val modules = mapOf("system" to listOf("hello"), "volume" to listOf("up"), "youtube" to listOf("open"))
        assertEquals(
            listOf("youtube", "volume"),
            FeatureRegistry.available(modules, FeatureRegistry.all + fake).map { it.id },
        )
    }
}
