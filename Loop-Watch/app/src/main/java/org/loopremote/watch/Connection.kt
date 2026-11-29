package org.loopremote.watch

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.io.IOException
import java.net.URI
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.net.ssl.HttpsURLConnection

internal data class Connection(val endpoint: String, val reader: String, val simulator: String) {
    private val base = URI(endpoint)

    init {
        require(base.scheme == "https" && base.host != null &&
            base.userInfo == null && base.query == null && base.fragment == null)
        require(reader.length >= 32)
        require(simulator.isEmpty() || simulator.length >= 32 && simulator != reader)
    }

    fun request(path: String, token: String, method: String = "GET"): String {
        val url = URI(endpoint.trimEnd('/') + path).toURL()
        val connection = url.openConnection() as HttpsURLConnection
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 5_000
            connection.readTimeout = 5_000
            connection.requestMethod = method
            connection.setRequestProperty("Authorization", "Bearer $token")
            if (connection.responseCode != 200) throw IOException("HTTP ${connection.responseCode}")
            return connection.inputStream.bufferedReader().use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }

    fun read() = JSONObject(request("/v1/status", reader))

    fun toJson() = JSONObject().put("endpoint", endpoint).put("reader", reader)
        .put("simulator", simulator).toString()

    companion object {
        fun fromJson(value: String): Connection = JSONObject(value).let {
            Connection(it.getString("endpoint"), it.getString("reader"), it.getString("simulator"))
        }
    }
}

internal class ConnectionStore(context: Context) {
    private val preferences = context.getSharedPreferences("connection", Context.MODE_PRIVATE)
    private val alias = "loop-remote-connection"

    private fun key(): SecretKey {
        val storage = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (storage.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build())
            generateKey()
        }
    }

    fun load(): Connection? {
        val encrypted = preferences.getString("encrypted", null) ?: return null
        val bytes = Base64.decode(encrypted, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes.copyOfRange(0, 12)))
        return Connection.fromJson(cipher.doFinal(bytes, 12, bytes.size - 12).decodeToString())
    }

    fun save(connection: Connection) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val encrypted = cipher.iv + cipher.doFinal(connection.toJson().encodeToByteArray())
        check(preferences.edit().putString("encrypted", Base64.encodeToString(encrypted, Base64.NO_WRAP)).commit())
    }
}
