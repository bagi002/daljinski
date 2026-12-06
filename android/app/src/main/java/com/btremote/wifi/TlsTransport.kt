package com.btremote.wifi

import com.btremote.i18n.t
import android.annotation.SuppressLint
import com.btremote.protocol.Transport
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.BufferedReader
import java.io.IOException
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.SocketFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager
import kotlin.concurrent.thread

/**
 * TLS veza do računara preko Wi-Fi-ja. Ne vjeruje nijednom izdavaču sertifikata:
 * prihvata samo sertifikat čiji SHA-256 otisak je računar dao preko Bluetooth-a.
 */
class TlsTransport private constructor(private val socket: SSLSocket) : Transport {
    private val reader = BufferedReader(InputStreamReader(socket.inputStream, Charsets.UTF_8))
    private val writer = OutputStreamWriter(socket.outputStream, Charsets.UTF_8)
    private val writeLock = Mutex()

    override val incoming: Flow<String> = flow {
        while (true) {
            val line = reader.readLine() ?: break
            if (line.isNotBlank()) emit(line)
        }
    }.flowOn(Dispatchers.IO)

    override suspend fun send(line: String) {
        writeLock.withLock {
            withContext(Dispatchers.IO) {
                writer.write(line)
                writer.write("\n")
                writer.flush()
            }
        }
    }

    /**
     * Zatvaranje TLS veze šalje računaru poruku (close_notify), a mrežu Android ne dozvoljava
     * na glavnoj niti (NetworkOnMainThreadException). Zato se zatvara u pozadini i nikad
     * ne baca izuzetak pozivaocu.
     */
    override fun close() {
        thread(name = "daljinski-tls-close", isDaemon = true) {
            try {
                socket.close()
            } catch (_: Exception) {
            }
        }
    }

    /** Prihvata samo sertifikat sa tačno ovim otiskom. */
    @SuppressLint("CustomX509TrustManager")
    private class PinnedTrustManager(private val sha256: String) : X509TrustManager {
        override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) =
            throw CertificateException("nije podržano")

        override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
            val cert = chain?.firstOrNull() ?: throw CertificateException(t("računar nije poslao sertifikat", "the computer sent no certificate"))
            if (fingerprint(cert) != sha256) throw CertificateException(t("sertifikat računara se ne poklapa", "the computer's certificate does not match"))
        }

        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
    }

    companion object {
        const val CONNECT_TIMEOUT_MS = 3_000 // Wi-Fi telefona koji „drijema“ zna kasniti 2-3 s
        private const val HANDSHAKE_TIMEOUT_MS = 4_000

        fun fingerprint(cert: X509Certificate): String =
            MessageDigest.getInstance("SHA-256").digest(cert.encoded).joinToString("") { "%02x".format(it) }

        /**
         * Spaja se na host:port. socketFactory je fabrika Wi-Fi mreže (da veza ide preko
         * Wi-Fi-ja i kad Android za internet koristi mobilne podatke). Baca IOException.
         */
        suspend fun connect(host: String, port: Int, certSha256: String, socketFactory: SocketFactory): TlsTransport =
            withContext(Dispatchers.IO) {
                val raw: Socket = socketFactory.createSocket()
                try {
                    raw.tcpNoDelay = true // pokreti miša odmah, bez čekanja
                    raw.connect(InetSocketAddress(host, port), CONNECT_TIMEOUT_MS)
                    val ctx = SSLContext.getInstance("TLS").apply { init(null, arrayOf(PinnedTrustManager(certSha256)), null) }
                    val ssl = ctx.socketFactory.createSocket(raw, host, port, true) as SSLSocket
                    ssl.soTimeout = HANDSHAKE_TIMEOUT_MS
                    ssl.startHandshake()
                    ssl.soTimeout = 0
                    TlsTransport(ssl)
                } catch (e: Exception) {
                    try {
                        raw.close()
                    } catch (_: IOException) {
                    }
                    throw if (e is IOException) e else IOException(e.message, e)
                }
            }
    }
}
