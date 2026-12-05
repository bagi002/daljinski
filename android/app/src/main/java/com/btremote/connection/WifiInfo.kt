package com.btremote.connection

import com.btremote.protocol.bool
import com.btremote.protocol.int
import com.btremote.protocol.string
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject

/**
 * Podaci za Wi-Fi vezu sa računarom (iz system.wifi, dobijeni preko Bluetooth-a):
 * adrese računara u lokalnoj mreži, port, ključ i SHA-256 otisak TLS sertifikata.
 */
data class WifiInfo(val addresses: List<String>, val port: Int, val token: String, val certSha256: String) {
    fun toJson(): String = JsonObject(
        mapOf(
            "enabled" to JsonPrimitive(true),
            "addresses" to JsonArray(addresses.map { JsonPrimitive(it) }),
            "port" to JsonPrimitive(port),
            "token" to JsonPrimitive(token),
            "cert_sha256" to JsonPrimitive(certSha256),
        ),
    ).toString()

    companion object {
        private val HEX64 = Regex("^[0-9a-f]{64}$")

        /** null kad je Wi-Fi isključen na računaru ili podaci nisu ispravni. */
        fun parse(data: JsonObject): WifiInfo? {
            if (data.bool("enabled") != true) return null
            val addresses = (data["addresses"] as? JsonArray)
                ?.mapNotNull { (it as? JsonPrimitive)?.content?.takeIf { a -> a.isNotBlank() } }
                .orEmpty()
            val port = data.int("port") ?: return null
            val token = data.string("token")?.takeIf { it.isNotEmpty() } ?: return null
            val cert = data.string("cert_sha256")?.lowercase()?.takeIf { HEX64.matches(it) } ?: return null
            if (addresses.isEmpty() || port !in 1..65535) return null
            return WifiInfo(addresses, port, token, cert)
        }

        fun fromJson(s: String?): WifiInfo? =
            s?.let { runCatching { parse(Json.parseToJsonElement(it).jsonObject) }.getOrNull() }
    }
}
