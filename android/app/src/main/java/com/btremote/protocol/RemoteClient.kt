package com.btremote.protocol

import com.btremote.i18n.t
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.JsonObject
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

/**
 * Zahtjev/odgovor preko jedne veze: svaki zahtjev dobija id, a odgovor se
 * pronalazi po istom id-u (odgovori mogu stići drugim redom). Događaji idu u [events].
 */
class RemoteClient(private val transport: Transport, scope: CoroutineScope) {
    private val ids = AtomicInteger(0)
    private val pending = ConcurrentHashMap<Int, CompletableDeferred<Incoming.Response>>()
    private val _events = MutableSharedFlow<Incoming.Event>(
        extraBufferCapacity = 64, onBufferOverflow = BufferOverflow.DROP_OLDEST,
    )
    val events: SharedFlow<Incoming.Event> = _events.asSharedFlow()

    /** Završi se kad veza prestane da radi (null = uredno zatvorena, inače uzrok). */
    val closed = CompletableDeferred<Throwable?>()

    private val reader = scope.launch {
        try {
            transport.incoming.collect { line -> dispatch(line) }
            finish(null)
        } catch (e: CancellationException) {
            finish(null)
            throw e
        } catch (e: Throwable) {
            finish(e)
        }
    }

    private fun dispatch(line: String) {
        when (val msg = Protocol.parseIncoming(line)) {
            is Incoming.Response -> msg.id?.let { pending[it]?.complete(msg) }
            is Incoming.Event -> _events.tryEmit(msg)
            null -> Unit // nepoznata poruka se preskače
        }
    }

    private fun finish(cause: Throwable?) {
        if (closed.complete(cause)) {
            val err = RemoteException(RemoteException.DISCONNECTED, t("veza sa računarom je prekinuta", "the connection to the computer was lost"))
            pending.values.forEach { it.completeExceptionally(err) }
        }
    }

    suspend fun call(action: String, args: JsonObject = JsonObject(emptyMap()), timeoutMs: Long = DEFAULT_TIMEOUT_MS): JsonObject {
        if (closed.isCompleted) throw RemoteException(RemoteException.DISCONNECTED, t("veza sa računarom je prekinuta", "the connection to the computer was lost"))
        val id = ids.incrementAndGet()
        val deferred = CompletableDeferred<Incoming.Response>()
        pending[id] = deferred
        try {
            try {
                transport.send(Protocol.encodeRequest(id, action, args))
            } catch (e: IOException) {
                finish(e)
                throw RemoteException(RemoteException.DISCONNECTED, t("veza sa računarom je prekinuta", "the connection to the computer was lost"))
            }
            val response = try {
                withTimeout(timeoutMs) { deferred.await() }
            } catch (e: TimeoutCancellationException) {
                throw RemoteException(RemoteException.TIMEOUT, t("računar nije odgovorio na vrijeme", "the computer did not respond in time"))
            }
            response.error?.let { throw RemoteException(it.code, it.message) }
            return response.data
        } finally {
            pending.remove(id)
        }
    }

    fun close() {
        transport.close()
        reader.cancel()
        finish(null)
    }

    companion object {
        const val DEFAULT_TIMEOUT_MS = 8_000L
    }
}
