package com.btremote.connection

import com.btremote.i18n.t
import com.btremote.protocol.Incoming
import com.btremote.protocol.RemoteClient
import com.btremote.protocol.RemoteException
import com.btremote.protocol.Transport
import com.btremote.protocol.jsonArgs
import com.btremote.protocol.objectOrEmpty
import com.btremote.protocol.string
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

sealed interface ConnectionState {
    /** Aplikacija nije aktivna (u pozadini) ili još nije pokrenuta. */
    data object Stopped : ConnectionState
    data object NeedsPermission : ConnectionState
    data object BluetoothOff : ConnectionState
    /** Računar još nije izabran. */
    data object NoDevice : ConnectionState
    data class Connecting(val deviceName: String, val attempt: Int) : ConnectionState
    /** wifi = veza ide preko Wi-Fi-ja (inače Bluetooth). */
    data class Connected(
        val deviceName: String,
        val hostname: String,
        val modules: Map<String, List<String>>,
        val wifi: Boolean = false,
    ) : ConnectionState
    /** Spajanje nije uspjelo; sljedeći pokušaj za retryInS sekundi. */
    data class Waiting(val deviceName: String, val retryInS: Int, val error: String) : ConnectionState
}

/** Sve što ConnectionManager treba od Androida; u testovima se zamijeni lažnim. */
interface BluetoothEnv {
    fun hasPermission(): Boolean
    fun isEnabled(): Boolean
    fun deviceName(address: String): String
    suspend fun connect(address: String): Transport

    /** Da li telefon ima Wi-Fi mrežu (preko nje se pokušava brža veza). */
    fun onWifi(): Boolean = false

    /** TLS veza preko Wi-Fi-ja; baca IOException. */
    suspend fun connectWifi(host: String, port: Int, certSha256: String): Transport =
        throw java.io.IOException(t("Wi-Fi nije podržan", "Wi-Fi is not supported"))
}

interface DeviceStore {
    var address: String?

    /** Podaci za Wi-Fi vezu sa ovim računarom (dobijeni preko Bluetooth-a). */
    fun wifiInfo(address: String): WifiInfo? = null
    fun saveWifiInfo(address: String, info: WifiInfo?) {}
}

/**
 * Drži jednu vezu sa izabranim računarom: spaja se, šalje system.hello, i kad veza
 * pukne, ponovo se spaja sa pauzama 1, 2, 5, 10, 10... s.
 *
 * Wi-Fi je brži, pa ima prednost: ako telefon zna podatke za Wi-Fi (dobija ih preko
 * Bluetooth-a akcijom system.wifi) i na Wi-Fi mreži je, prvo pokuša Wi-Fi, pa tek
 * onda Bluetooth. Dok je spojen preko Bluetooth-a, povremeno pokuša preći na Wi-Fi.
 */
class ConnectionManager(
    private val env: BluetoothEnv,
    private val store: DeviceStore,
    private val scope: CoroutineScope,
    private val appVersion: String,
) : Remote {
    private val _state = MutableStateFlow<ConnectionState>(ConnectionState.Stopped)
    val state: StateFlow<ConnectionState> = _state.asStateFlow()

    private val _wifiProblem = MutableStateFlow<String?>(null)
    /** Zašto zadnji pokušaj Wi-Fi veze nije uspio (null: uspio ili još nije pokušan). Za prikaz na ekranu. */
    val wifiProblem: StateFlow<String?> = _wifiProblem.asStateFlow()

    private val client = MutableStateFlow<RemoteClient?>(null)
    private var loop: Job? = null

    @OptIn(ExperimentalCoroutinesApi::class)
    override val events: Flow<Incoming.Event> = client.flatMapLatest { it?.events ?: emptyFlow() }

    override val connections: Flow<Unit> = client.filterNotNull().map { }

    override suspend fun call(action: String, args: JsonObject, timeoutMs: Long): JsonObject {
        val c = client.value ?: throw RemoteException(RemoteException.NOT_CONNECTED, t("nisi spojen na računar", "not connected to the computer"))
        return c.call(action, args, timeoutMs)
    }

    val selectedAddress: String? get() = store.address

    /** Pokreće (ili nastavlja) održavanje veze. Poziva se kad je aplikacija u prvom planu. */
    fun start() {
        if (loop?.isActive == true) return
        loop = scope.launch { run() }
    }

    /** Prekida vezu (aplikacija u pozadini). */
    fun stop() {
        loop?.cancel()
        loop = null
        dropClient()
        _state.value = ConnectionState.Stopped
    }

    /** Ponovni pokušaj odmah (npr. korisnik dao dozvolu ili uključio Bluetooth). */
    fun restart() {
        stop()
        start()
    }

    fun selectDevice(address: String) {
        store.address = address
        restart()
    }

    private fun dropClient() {
        client.value?.close()
        client.value = null
    }

    private class Link(val client: RemoteClient, val hello: JsonObject, val wifi: Boolean)

    private suspend fun run() {
        var failures = 0
        while (true) {
            if (!env.hasPermission()) {
                _state.value = ConnectionState.NeedsPermission
                return // UI traži dozvolu i zove restart()
            }
            val address = store.address
            val wifiPossible = address != null && store.wifiInfo(address) != null && env.onWifi()
            if (!env.isEnabled() && !wifiPossible) {
                _state.value = ConnectionState.BluetoothOff
                delay(POLL_MS)
                continue
            }
            if (address == null) {
                _state.value = ConnectionState.NoDevice
                return // UI nudi izbor računara i zove selectDevice()
            }
            val name = env.deviceName(address)
            _state.value = ConnectionState.Connecting(name, failures + 1)
            var error: String
            try {
                val link = tryWifi(address)
                    ?: if (env.isEnabled()) connectBluetooth(address) else throw java.io.IOException(t("računar nije dostupan preko Wi-Fi-ja", "the computer is not reachable over Wi-Fi"))
                failures = 0
                serve(link, name, address)
                error = t("veza je prekinuta", "the connection was lost")
            } catch (e: CancellationException) {
                throw e
            } catch (e: SecurityException) {
                if (!env.hasPermission()) {
                    _state.value = ConnectionState.NeedsPermission
                    return
                }
                error = t("Android je odbio Bluetooth operaciju: ${e.message}", "Android refused the Bluetooth operation: ${e.message}")
            } catch (e: Exception) {
                error = describe(e)
            }
            val wait = BACKOFF_S[minOf(failures, BACKOFF_S.lastIndex)]
            failures++
            _state.value = ConnectionState.Waiting(name, wait, error)
            delay(wait * 1000L)
        }
    }

    private suspend fun hello(c: RemoteClient, token: String? = null): JsonObject {
        val args = mutableListOf<Pair<String, Any?>>("client" to "android", "app_version" to appVersion)
        if (token != null) args += "token" to token
        return c.call("system.hello", jsonArgs(*args.toTypedArray()))
    }

    private suspend fun connectBluetooth(address: String): Link {
        val c = RemoteClient(env.connect(address), scope)
        try {
            return Link(c, hello(c), wifi = false)
        } catch (e: Throwable) {
            c.close()
            throw e
        }
    }

    /** Wi-Fi veza ako je moguća, inače null (bez čekanja ako telefon nije na Wi-Fi-ju). */
    private suspend fun tryWifi(address: String): Link? {
        val info = store.wifiInfo(address) ?: run {
            _wifiProblem.value = t("računar još nije poslao podatke za Wi‑Fi", "the computer has not sent Wi‑Fi details yet")
            return null
        }
        if (!env.onWifi()) {
            _wifiProblem.value = t("telefon nije na Wi‑Fi mreži", "the phone is not on Wi‑Fi")
            return null
        }
        if (info.addresses.isEmpty()) {
            _wifiProblem.value = t("računar nije javio svoju adresu u mreži", "the computer reported no network address")
            return null
        }
        for (host in info.addresses) {
            val transport = try {
                env.connectWifi(host, info.port, info.certSha256)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _wifiProblem.value = t("ne mogu do $host:${info.port}", "cannot reach $host:${info.port}") + " (${reason(e)})"
                continue
            }
            val c = RemoteClient(transport, scope)
            try {
                return Link(c, hello(c, info.token), wifi = true).also { _wifiProblem.value = null }
            } catch (e: CancellationException) {
                c.close()
                throw e
            } catch (e: RemoteException) {
                c.close()
                _wifiProblem.value = t("računar je odbio prijavu", "the computer refused the login") + " (${e.message})"
                // Računar ima novi ključ: stari zaboravi, novi stiže preko Bluetooth-a.
                if (e.code == UNAUTHORIZED) store.saveWifiInfo(address, null)
                return null
            } catch (e: Exception) {
                c.close()
                _wifiProblem.value = t("prijava preko Wi‑Fi-ja nije uspjela", "Wi‑Fi login failed") + " (${reason(e)})"
            }
        }
        return null
    }

    /** Drži vezu dok ne pukne; preko Bluetooth-a usput pokušava preći na Wi-Fi. */
    private suspend fun serve(first: Link, name: String, address: String) = coroutineScope {
        var link = first
        while (true) {
            val c = link.client
            client.value = c
            _state.value = ConnectionState.Connected(
                name, link.hello.string("hostname") ?: name, parseModules(link.hello), wifi = link.wifi,
            )
            var upgraded: Link? = null
            val current = link
            val helper = launch {
                if (current.wifi) {
                    heartbeat(c)
                } else {
                    upgraded = upgradeToWifi(c, current, address)
                    if (upgraded != null) c.close()
                }
            }
            try {
                c.closed.await()
            } finally {
                helper.cancel()
                if (client.value === c) client.value = null
                c.close()
            }
            link = upgraded ?: return@coroutineScope
        }
    }

    /** Wi-Fi veza može tiho nestati (telefon izašao iz kuće): provjerava je pingom. */
    /**
     * Wi-Fi telefona zna na trenutak zakasniti i po nekoliko sekundi, pa se veza proglasi
     * mrtvom tek kad računar ne odgovori na MAX_MISSED_PINGS pingova zaredom.
     * Prekinuta veza se prekida odmah.
     */
    private suspend fun heartbeat(c: RemoteClient) {
        var missed = 0
        while (true) {
            delay(HEARTBEAT_MS)
            try {
                c.call("system.ping", timeoutMs = HEARTBEAT_TIMEOUT_MS)
                missed = 0
            } catch (e: CancellationException) {
                throw e
            } catch (e: RemoteException) {
                if (e.code == RemoteException.TIMEOUT && ++missed < MAX_MISSED_PINGS) continue
                c.close()
                return
            } catch (e: Exception) {
                c.close()
                return
            }
        }
    }

    private fun reason(e: Exception): String = listOfNotNull(e.javaClass.simpleName, e.message).joinToString(": ")

    /** Preuzme (osvježi) podatke za Wi-Fi preko Bluetooth-a, pa povremeno pokušava Wi-Fi. */
    private suspend fun upgradeToWifi(c: RemoteClient, link: Link, address: String): Link? {
        if ("wifi" !in parseModules(link.hello)["system"].orEmpty()) {
            _wifiProblem.value = t("servis na računaru ne podržava Wi‑Fi", "the computer's service does not support Wi‑Fi")
            return null // stariji PC servis
        }
        suspend fun refresh() {
            try {
                val info = WifiInfo.parse(c.call("system.wifi"))
                if (info == null) _wifiProblem.value = t("Wi‑Fi je isključen na računaru", "Wi‑Fi is turned off on the computer")
                store.saveWifiInfo(address, info)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _wifiProblem.value = t("ne mogu dobiti podatke za Wi‑Fi", "cannot get Wi‑Fi details") + " (${reason(e)})"
                // nije presudno: ostajemo na Bluetooth-u
            }
        }
        refresh()
        var attempts = 0
        while (true) {
            tryWifi(address)?.let { return it }
            delay(UPGRADE_INTERVAL_MS)
            // Računar je možda dobio novu IP adresu (ili je ranije nije imao): povremeno
            // ponovo pitaj za adrese preko Bluetooth-a.
            if (++attempts % REFRESH_EVERY_ATTEMPTS == 0) refresh()
        }
    }

    private fun describe(e: Exception): String = when {
        e is RemoteException -> e.message ?: e.code
        e.message?.contains("read failed", ignoreCase = true) == true ||
            e.message?.contains("timeout", ignoreCase = true) == true ->
            t("računar nije dostupan (da li je upaljen i u dometu?)", "the computer is not reachable (is it on and in range?)")
        else -> e.message ?: e.javaClass.simpleName
    }

    companion object {
        val BACKOFF_S = listOf(1, 2, 5, 10)
        const val POLL_MS = 2_000L
        const val UNAUTHORIZED = "unauthorized"
        const val HEARTBEAT_MS = 5_000L
        const val HEARTBEAT_TIMEOUT_MS = 4_000L
        const val MAX_MISSED_PINGS = 2
        const val UPGRADE_INTERVAL_MS = 15_000L
        /** Svaki 4. neuspjeli pokušaj (~1 min) osvježi adrese preko Bluetooth-a. */
        const val REFRESH_EVERY_ATTEMPTS = 4

        fun parseModules(hello: JsonObject): Map<String, List<String>> =
            hello.objectOrEmpty("modules").mapValues { (_, v) ->
                (v as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList()
            }
    }
}
