package org.loopremote.watch

import android.content.Context
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest

internal class ProbePoller(context: Context) {
    private val journal = context.getSharedPreferences("probe-journal", Context.MODE_PRIVATE)

    fun poll(connection: Connection): ProbePollResult = synchronized(journalLock) {
        val scope = connectionScope(connection)
        var result = ProbePollResult()
        val saved = journal.getString("active", null)?.let(::JSONObject)
        if (saved?.optString("scope") == scope) {
            result = result.record(
                process(connection, scope, saved.getString("probe_id"), saved.getBoolean("acknowledged"))
            )
        }

        val pending = JSONArray(connection.request("/v1/sim/probes"))
        for (index in 0 until pending.length()) {
            val id = pending.getJSONObject(index).getString("probe_id")
            if (id.matches(probeIdPattern) && id != "." && id != "..") {
                result = result.record(process(connection, scope, id, acknowledged = false))
            }
        }
        result
    }

    private fun process(connection: Connection, scope: String, id: String, acknowledged: Boolean): Boolean {
        try {
            if (!acknowledged) {
                save(scope, id, acknowledged = false)
                connection.request("/v1/sim/probes/$id/delivery", "POST")
                // 模拟器的唯一动作是持久记录该合成探针已获确认。
                save(scope, id, acknowledged = true)
            }
            connection.request("/v1/sim/probes/$id/receipt", "POST")
        } catch (failure: HttpStatusException) {
            if (failure.statusCode !in terminalStatuses) throw failure
            clear()
            return false
        }
        clear()
        return true
    }

    private fun save(scope: String, id: String, acknowledged: Boolean) {
        val entry = JSONObject().put("scope", scope).put("probe_id", id)
            .put("acknowledged", acknowledged)
        check(journal.edit().putString("active", entry.toString()).commit())
    }

    private fun clear() {
        check(journal.edit().remove("active").commit())
    }

    private fun connectionScope(connection: Connection): String {
        val input = (connection.endpoint.trimEnd('/') + "\n" + connection.simulator).encodeToByteArray()
        val hash = MessageDigest.getInstance("SHA-256").digest(input)
        return Base64.encodeToString(hash, Base64.NO_WRAP)
    }

    private companion object {
        val journalLock = Any()
        val probeIdPattern = Regex("[A-Za-z0-9_.:-]{1,128}")
        val terminalStatuses = setOf(404, 409, 410)
    }
}

internal data class ProbePollResult(val confirmed: Int = 0, val unavailable: Int = 0) {
    fun record(success: Boolean): ProbePollResult =
        if (success) copy(confirmed = confirmed + 1) else copy(unavailable = unavailable + 1)
}
