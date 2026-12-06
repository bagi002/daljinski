package com.btremote

import com.btremote.connection.BluetoothEnv
import com.btremote.connection.ConnectionManager
import com.btremote.connection.ConnectionState
import com.btremote.connection.DeviceStore
import com.btremote.connection.WifiInfo
import com.btremote.protocol.Transport
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.IOException

private val FP = "ab".repeat(32)
private val WIFI_JSON = """{"enabled":true,"port":8766,"addresses":["192.168.0.100","10.0.0.5"],"token":"tajna","cert_sha256":"$FP"}"""
private val INFO = WifiInfo(listOf("192.168.0.100", "10.0.0.5"), 8766, "tajna", FP)

private fun hello() =
    """{"hostname":"moj-pc","modules":{"system":["hello","ping","wifi"],"input":["move"]}}"""

/** Odgovara greškom "unauthorized" na system.hello (računar ima novi ključ). */
private class RejectingTransport : Transport {
    private val inbox = Channel<String>(Channel.UNLIMITED)
    override val incoming: Flow<String> = inbox.receiveAsFlow()
    override suspend fun send(line: String) {
        val id = Json.parseToJsonElement(line).jsonObject["id"]!!.jsonPrimitive.content
        inbox.trySend("""{"v":1,"type":"res","id":$id,"ok":false,"error":{"code":"unauthorized","message":"pogrešan ključ"}}""")
    }
    override fun close() { inbox.close() }
}

private class WifiEnv : BluetoothEnv {
    var wifi = true
    var wifiReachable = true
    /** Koliko sljedećih Wi-Fi veza odbija ključ (stari ključ). */
    var rejectsLeft = 0
    val bt = mutableListOf<FakeTransport>()
    val wifiLinks = mutableListOf<FakeTransport>()
    val wifiHosts = mutableListOf<String>()
    /** Kad je true, Wi-Fi veza ne odgovara na ping (telefon izašao iz dometa). */
    var wifiSilent = false
    /** Adresa koju računar trenutno ima (vraća je system.wifi). */
    var pcAddress = "192.168.0.100"
    var wifiInfoCalls = 0

    override fun hasPermission() = true
    override fun isEnabled() = true
    override fun deviceName(address: String) = "moj-pc"
    override suspend fun connect(address: String): Transport =
        FakeTransport { a ->
            when (a) {
                "system.hello" -> hello()
                "system.wifi" -> {
                    wifiInfoCalls++
                    WIFI_JSON.replace("192.168.0.100", pcAddress)
                }
                else -> """{}"""
            }
        }.also { bt += it }

    override fun onWifi() = wifi
    override suspend fun connectWifi(host: String, port: Int, certSha256: String): Transport {
        wifiHosts += host
        if (!wifiReachable || host != pcAddress) throw IOException("connect timed out")
        assertEquals(FP, certSha256)
        if (rejectsLeft > 0) {
            rejectsLeft--
            return RejectingTransport()
        }
        return FakeTransport { a -> if (a == "system.ping" && wifiSilent) null else if (a == "system.hello") hello() else "{}" }
            .also { wifiLinks += it }
    }
}

private class WifiStore(var info: WifiInfo? = null) : DeviceStore {
    override var address: String? = "AA:BB:CC:DD:EE:01"
    override fun wifiInfo(address: String) = info
    override fun saveWifiInfo(address: String, info: WifiInfo?) { this.info = info }
}

@OptIn(ExperimentalCoroutinesApi::class)
class WifiConnectionTest {
    @Test
    fun parsesWifiInfo() {
        assertEquals(INFO, WifiInfo.parse(Json.parseToJsonElement(WIFI_JSON).jsonObject))
        assertEquals(INFO, WifiInfo.fromJson(INFO.toJson()))
        assertNull(WifiInfo.parse(Json.parseToJsonElement("""{"enabled":false}""").jsonObject))
        assertNull(WifiInfo.fromJson("""{"enabled":true,"port":1,"addresses":["x"],"token":"t","cert_sha256":"kratko"}"""))
    }

    @Test
    fun bluetoothFetchesWifiInfoAndSwitchesToWifi() = runTest {
        val env = WifiEnv()
        val store = WifiStore()
        val m = ConnectionManager(env, store, backgroundScope, "0.5.0")
        m.start()
        runCurrent()
        assertEquals(INFO, store.info)
        val s = m.state.value as ConnectionState.Connected
        assertTrue(s.wifi)
        assertTrue("Bluetooth se zatvori poslije prelaska", env.bt.single().closed)
        assertTrue(env.wifiLinks.single().sent.first().contains("\"token\":\"tajna\""))
        m.call("input.move")
        assertTrue(env.wifiLinks.single().sent.last().contains("input.move"))
    }

    @Test
    fun knownWifiConnectsDirectlyWithoutBluetooth() = runTest {
        val env = WifiEnv()
        val m = ConnectionManager(env, WifiStore(INFO), backgroundScope, "0.5.0")
        m.start()
        runCurrent()
        assertTrue((m.state.value as ConnectionState.Connected).wifi)
        assertTrue(env.bt.isEmpty())
    }

    @Test
    fun withoutWifiNetworkStaysOnBluetoothAndRetriesLater() = runTest {
        val env = WifiEnv().apply { wifi = false }
        val m = ConnectionManager(env, WifiStore(INFO), backgroundScope, "0.5.0")
        m.start()
        runCurrent()
        assertFalse((m.state.value as ConnectionState.Connected).wifi)
        assertTrue(env.wifiHosts.isEmpty())

        env.wifi = true // telefon se spojio na kućni Wi-Fi
        advanceTimeBy(ConnectionManager.UPGRADE_INTERVAL_MS + 1)
        assertTrue((m.state.value as ConnectionState.Connected).wifi)
    }

    @Test
    fun rejectedTokenIsForgottenAndBluetoothRefreshesIt() = runTest {
        val env = WifiEnv().apply { rejectsLeft = 1 }
        val store = WifiStore(INFO.copy(token = "stara"))
        val m = ConnectionManager(env, store, backgroundScope, "0.5.0")
        m.start()
        runCurrent()
        // stari ključ odbijen -> Bluetooth -> novi ključ -> Wi-Fi
        assertEquals(1, env.bt.size)
        assertEquals("tajna", store.info?.token)
        assertTrue((m.state.value as ConnectionState.Connected).wifi)
    }

    @Test
    fun deadWifiFallsBackToBluetooth() = runTest {
        val env = WifiEnv()
        val m = ConnectionManager(env, WifiStore(INFO), backgroundScope, "0.5.0")
        m.start()
        runCurrent()
        assertTrue((m.state.value as ConnectionState.Connected).wifi)

        env.wifiSilent = true
        env.wifiReachable = false
        val cycle = ConnectionManager.HEARTBEAT_MS + ConnectionManager.HEARTBEAT_TIMEOUT_MS
        advanceTimeBy(cycle + 1)
        assertTrue("jedan izgubljen ping ne prekida vezu", (m.state.value as ConnectionState.Connected).wifi)
        advanceTimeBy(cycle * (ConnectionManager.MAX_MISSED_PINGS - 1))
        assertTrue(m.state.value is ConnectionState.Waiting)
        advanceTimeBy(1001)
        val s = m.state.value as ConnectionState.Connected
        assertFalse(s.wifi)
        assertEquals(1, env.bt.size)
        assertTrue(env.wifiLinks.single().closed)
    }

    @Test
    fun slowPingThenRecoveryKeepsWifi() = runTest {
        val env = WifiEnv()
        val m = ConnectionManager(env, WifiStore(INFO), backgroundScope, "0.5.0")
        m.start()
        runCurrent()
        env.wifiSilent = true
        advanceTimeBy(ConnectionManager.HEARTBEAT_MS + ConnectionManager.HEARTBEAT_TIMEOUT_MS + 1)
        env.wifiSilent = false
        advanceTimeBy((ConnectionManager.HEARTBEAT_MS + ConnectionManager.HEARTBEAT_TIMEOUT_MS) * 3)
        assertTrue((m.state.value as ConnectionState.Connected).wifi)
        assertEquals(1, env.wifiLinks.size)
        assertTrue(env.bt.isEmpty())
    }

    @Test
    fun newPcAddressIsFetchedAgainOverBluetooth() = runTest {
        val env = WifiEnv().apply { wifiReachable = false }
        val store = WifiStore()
        val m = ConnectionManager(env, store, backgroundScope, "0.5.0")
        m.start()
        runCurrent()
        assertFalse((m.state.value as ConnectionState.Connected).wifi)
        assertEquals(1, env.wifiInfoCalls)

        // ruter je računaru dao novu adresu, i Wi-Fi je sad dostupan
        env.pcAddress = "192.168.0.142"
        env.wifiReachable = true
        advanceTimeBy(ConnectionManager.UPGRADE_INTERVAL_MS * ConnectionManager.REFRESH_EVERY_ATTEMPTS + 1)
        runCurrent()
        assertEquals(2, env.wifiInfoCalls)
        assertEquals(listOf("192.168.0.142", "10.0.0.5"), store.info?.addresses)
        assertTrue((m.state.value as ConnectionState.Connected).wifi)
    }
}
