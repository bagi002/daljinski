package com.btremote.connection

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
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.emptyFlow
import kotlinx.coroutines.flow.flatMapLatest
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
    data class Connected(val deviceName: String, val hostname: String, val modules: Map<String, List<String>>) : ConnectionState
    /** Spajanje nije uspjelo; sljedeći pokušaj za retryInS sekundi. */
    data class Waiting(val deviceName: String, val retryInS: Int, val error: String) : ConnectionState
}

/** Sve što ConnectionManager treba od Androida; u testovima se zamijeni lažnim. */
interface BluetoothEnv {
    fun hasPermission(): Boolean
    fun isEnabled(): Boolean
    fun deviceName(address: String): String
    suspend fun connect(address: String): Transport
}

interface DeviceStore {
    var address: String?
}

/**
 * Drži jednu vezu sa izabranim računarom: spaja se, šalje system.hello, i kad veza
 * pukne, ponovo se spaja sa pauzama 1, 2, 5, 10, 10... s.
 */
class ConnectionManager(
    private val env: BluetoothEnv,
    private val store: DeviceStore,
    private val scope: CoroutineScope,
    private val appVersion: String,
) : Remote {
    private val _state = MutableStateFlow<ConnectionState>(ConnectionState.Stopped)
    val state: StateFlow<ConnectionState> = _state.asStateFlow()

    private val client = MutableStateFlow<RemoteClient?>(null)
    private var loop: Job? = null

    @OptIn(ExperimentalCoroutinesApi::class)
    override val events: Flow<Incoming.Event> = client.flatMapLatest { it?.events ?: emptyFlow() }

    override suspend fun call(action: String, args: JsonObject, timeoutMs: Long): JsonObject {
        val c = client.value ?: throw RemoteException(RemoteException.NOT_CONNECTED, "nisi spojen na računar")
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

    private suspend fun run() {
        var failures = 0
        while (true) {
            if (!env.hasPermission()) {
                _state.value = ConnectionState.NeedsPermission
                return // UI traži dozvolu i zove restart()
            }
            if (!env.isEnabled()) {
                _state.value = ConnectionState.BluetoothOff
                delay(POLL_MS)
                continue
            }
            val address = store.address
            if (address == null) {
                _state.value = ConnectionState.NoDevice
                return // UI nudi izbor računara i zove selectDevice()
            }
            val name = env.deviceName(address)
            _state.value = ConnectionState.Connecting(name, failures + 1)
            var error: String
            try {
                val c = RemoteClient(env.connect(address), scope)
                try {
                    val hello = c.call("system.hello", jsonArgs("client" to "android", "app_version" to appVersion))
                    client.value = c
                    _state.value = ConnectionState.Connected(name, hello.string("hostname") ?: name, parseModules(hello))
                    failures = 0
                    c.closed.await()
                    error = "veza je prekinuta"
                } finally {
                    if (client.value === c) client.value = null
                    c.close()
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: SecurityException) {
                if (!env.hasPermission()) {
                    _state.value = ConnectionState.NeedsPermission
                    return
                }
                error = "Android je odbio Bluetooth operaciju: ${e.message}"
            } catch (e: Exception) {
                error = describe(e)
            }
            val wait = BACKOFF_S[minOf(failures, BACKOFF_S.lastIndex)]
            failures++
            _state.value = ConnectionState.Waiting(name, wait, error)
            delay(wait * 1000L)
        }
    }

    private fun describe(e: Exception): String = when {
        e is RemoteException -> e.message ?: e.code
        e.message?.contains("read failed", ignoreCase = true) == true ||
            e.message?.contains("timeout", ignoreCase = true) == true ->
            "računar nije dostupan (da li je upaljen i u dometu?)"
        else -> e.message ?: e.javaClass.simpleName
    }

    companion object {
        val BACKOFF_S = listOf(1, 2, 5, 10)
        const val POLL_MS = 2_000L

        fun parseModules(hello: JsonObject): Map<String, List<String>> =
            hello.objectOrEmpty("modules").mapValues { (_, v) ->
                (v as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList()
            }
    }
}
