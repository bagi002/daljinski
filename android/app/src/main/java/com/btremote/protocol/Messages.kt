package com.btremote.protocol

import com.btremote.i18n.t
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put
import java.util.UUID

/** Ugovor sa PC servisom: docs/PLAN.md, 3.1. Jedna JSON poruka po liniji. */
object Protocol {
    const val VERSION = 1

    /** Isti UUID registruje PC servis (bt_remote/transport/bluetooth.py). */
    val SERVICE_UUID: UUID = UUID.fromString("5f1b6c2e-8a3d-4f7b-9c1e-2d4a6b8e0f13")

    val json = Json { ignoreUnknownKeys = true }

    fun encodeRequest(id: Int, action: String, args: JsonObject): String =
        buildJsonObject {
            put("v", VERSION)
            put("type", "req")
            put("id", id)
            put("action", action)
            put("args", args)
        }.toString()

    /** Vraća null za poruku koju ne razumijemo (ne smije srušiti vezu). */
    fun parseIncoming(line: String): Incoming? {
        val obj = try {
            json.parseToJsonElement(line).jsonObject
        } catch (e: Exception) {
            return null
        }
        return when (obj.string("type")) {
            "res" -> {
                val ok = (obj["ok"] as? JsonPrimitive)?.booleanOrNull ?: return null
                val id = (obj["id"] as? JsonPrimitive)?.intOrNull
                if (ok) {
                    Incoming.Response(id, obj.objectOrEmpty("data"), null)
                } else {
                    val err = obj["error"] as? JsonObject
                    Incoming.Response(
                        id, JsonObject(emptyMap()),
                        RemoteError(err?.string("code") ?: "internal", err?.string("message") ?: t("nepoznata greška", "unknown error")),
                    )
                }
            }
            "event" -> Incoming.Event(obj.string("name") ?: return null, obj.objectOrEmpty("data"))
            else -> null
        }
    }
}

data class RemoteError(val code: String, val message: String)

sealed interface Incoming {
    /** error == null znači ok:true. id je null kad PC nije mogao pročitati naš zahtjev. */
    data class Response(val id: Int?, val data: JsonObject, val error: RemoteError?) : Incoming
    data class Event(val name: String, val data: JsonObject) : Incoming
}

/** Greška akcije sa PC-a (code iz protokola) ili sa telefona (not_connected, timeout, disconnected). */
class RemoteException(val code: String, message: String) : Exception(message) {
    companion object {
        const val NOT_CONNECTED = "not_connected"
        const val TIMEOUT = "timeout"
        const val DISCONNECTED = "disconnected"
    }
}

// --- male pomoćne funkcije za čitanje JSON-a -----------------------------------------

fun JsonObject.string(key: String): String? = (this[key] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.contentOrNull

fun JsonObject.int(key: String): Int? = (this[key] as? JsonPrimitive)?.intOrNull

fun JsonObject.double(key: String): Double? = (this[key] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull()

fun JsonObject.bool(key: String): Boolean? = (this[key] as? JsonPrimitive)?.booleanOrNull

fun JsonObject.objectOrEmpty(key: String): JsonObject = this[key] as? JsonObject ?: JsonObject(emptyMap())

fun jsonArgs(vararg pairs: Pair<String, Any?>): JsonObject = JsonObject(pairs.associate { (k, v) -> k to toJson(v) })

private fun toJson(v: Any?): JsonElement = when (v) {
    null -> JsonNull
    is JsonElement -> v
    is String -> JsonPrimitive(v)
    is Number -> JsonPrimitive(v)
    is Boolean -> JsonPrimitive(v)
    else -> throw IllegalArgumentException("nepodržan tip argumenta: ${v::class}")
}
