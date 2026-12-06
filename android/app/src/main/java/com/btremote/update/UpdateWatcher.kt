package com.btremote.update

import com.btremote.connection.Remote
import com.btremote.i18n.t
import com.btremote.protocol.bool
import com.btremote.protocol.string
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

/** Stanje ažuriranja servisa na računaru (preživi ponovno spajanje i povratak na ekran). */
object PcUpdateStore {
    /** (verzija na računaru, najnovija na GitHub-u) kad je dostupna novija, inače null. */
    val check = MutableStateFlow<Pair<String, String>?>(null)
    /** Na koju verziju se računar ažurira, dok ne javi da je gotov. */
    val installing = MutableStateFlow<String?>(null)
    val message = MutableStateFlow<String?>(null)
}

/**
 * Računar provjerava GitHub (svakih 5 minuta) i za sebe i za telefon. Telefon ga pita pri
 * svakoj vezi (update.check) i sluša događaj update.available, pa sazna za novu verziju
 * servisa i aplikacije bez obzira na kojem je ekranu.
 */
class UpdateWatcher(private val remote: Remote, private val updater: AppUpdater, private val scope: CoroutineScope) {
    fun start() {
        scope.launch {
            remote.connections.collect {
                try {
                    handle(remote.call("update.check", timeoutMs = 30_000))
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    // bez interneta na računaru ili stariji servis: bez obavještenja
                }
            }
        }
        scope.launch {
            remote.events.collect { if (it.name == "update.available") handle(it.data) }
        }
    }

    private fun handle(r: JsonObject) {
        val current = r.string("current") ?: return
        val latest = r.string("latest") ?: return
        PcUpdateStore.check.value = if (r.bool("available") == true) current to latest else null
        val target = PcUpdateStore.installing.value
        if (target != null && !isNewer(target, current)) {
            PcUpdateStore.installing.value = null
            PcUpdateStore.message.value = t("Računar je ažuriran na $current.", "The computer was updated to $current.")
        }
        // Isto izdanje nosi i APK: ima li i za telefon nova verzija?
        updater.offer(latest, r.string("apk_url"), r.string("notes").orEmpty())
    }
}
