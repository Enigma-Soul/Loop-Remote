package org.loopremote.watch

import android.app.Activity
import android.app.AlertDialog
import android.content.DialogInterface
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.text.InputType
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONArray
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private val network = Executors.newSingleThreadExecutor()
    private val timer = Runnable { refresh() }
    private lateinit var store: ConnectionStore
    private lateinit var readingView: TextView
    private lateinit var statusView: TextView
    private var connection: Connection? = null
    private var latest: Snapshot? = null
    private var lastSyncTime = 0L
    private var generation = 0
    private var foreground = false
    private var inFlight = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = ConnectionStore(this)
        connection = runCatching { store.load() }.getOrNull()
        val body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            val inset = (24 * resources.displayMetrics.density).toInt()
            setPadding(inset, inset, inset, inset)
        }
        readingView = TextView(this).apply { textSize = 24f; gravity = Gravity.CENTER }
        statusView = TextView(this).apply { gravity = Gravity.CENTER }
        body.addView(readingView)
        body.addView(statusView)
        body.addView(Button(this).apply {
            text = "连接设置"
            setOnClickListener { configure() }
        })
        setContentView(ScrollView(this).apply { addView(body) })
        show(if (connection == null) "请配置服务器" else "正在连接")
    }

    override fun onStart() {
        super.onStart()
        foreground = true
        refresh()
    }

    override fun onStop() {
        foreground = false
        main.removeCallbacks(timer)
        super.onStop()
    }

    override fun onDestroy() {
        generation++
        network.shutdownNow()
        super.onDestroy()
    }

    private fun refresh() {
        val target = connection ?: return
        if (inFlight) return
        main.removeCallbacks(timer)
        inFlight = true
        val revision = generation
        network.execute {
            val result = runCatching {
                val status = target.read()
                val reading = status.optJSONObject("reading")
                reading?.let {
                    Snapshot(
                        glucose = it.getDouble("glucose_mg_dl").also { value ->
                            require(value.isFinite() && value > 0)
                        },
                        measured = OffsetDateTime.parse(it.getString("measured_at")),
                        ageSeconds = status.getLong("age_seconds"),
                        stale = status.getString("state") == "stale",
                    )
                }
            }
            main.post {
                inFlight = false
                if (!foreground || revision != generation) {
                    if (foreground) refresh()
                    return@post
                }
                result.onSuccess {
                    latest = it
                    lastSyncTime = SystemClock.elapsedRealtime()
                    show(null)
                }.onFailure { show("离线") }
                main.postDelayed(timer, 30_000)
            }
            if (target.simulator.isNotEmpty()) runCatching { runProbes(target) }
        }
    }

    private fun runProbes(target: Connection) {
        val pending = JSONArray(target.request("/v1/sim/probes", target.simulator))
        for (index in 0 until pending.length()) {
            val id = pending.getJSONObject(index).getString("probe_id")
            if (id.matches(Regex("[A-Za-z0-9_.:-]{1,128}")) && id != "." && id != "..") {
                // 台架探针仅回送收到的标识。
                target.request("/v1/sim/probes/$id/receipt", target.simulator, "POST")
            }
        }
    }

    private fun show(state: String?) {
        val reading = latest
        if (reading == null) {
            readingView.text = "—"
            statusView.text = state ?: "暂无读数"
            return
        }
        val age = reading.ageSeconds +
            (SystemClock.elapsedRealtime() - lastSyncTime) / 1000
        val measured = reading.measured
            .atZoneSameInstant(ZoneId.systemDefault())
            .format(DateTimeFormatter.ofPattern("MM-dd HH:mm"))
        val status = when {
            state != null -> "$state · 历史读数"
            age >= 900 || reading.stale -> "数据已过期"
            else -> "在线"
        }
        readingView.text = "%.1f mg/dL".format(reading.glucose)
        statusView.text = "$status\n$measured · ${age / 60} 分钟前"
    }

    private fun configure() {
        val form = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        fun field(label: String, initial: String = "", secret: Boolean = false) = EditText(this).apply {
            hint = label
            inputType = InputType.TYPE_CLASS_TEXT or
                if (secret) InputType.TYPE_TEXT_VARIATION_PASSWORD else InputType.TYPE_TEXT_VARIATION_URI
            setSingleLine()
            setText(initial)
            form.addView(this)
        }
        val endpoint = field("HTTPS 地址", connection?.endpoint.orEmpty())
        val reader = field("读取令牌", connection?.reader.orEmpty(), secret = true)
        val simulator = field("台架令牌（可选）", connection?.simulator.orEmpty(), secret = true)
        val dialog = AlertDialog.Builder(this)
            .setTitle("连接设置")
            .setView(ScrollView(this).apply { addView(form) })
            .setNegativeButton("取消", null)
            .setPositiveButton("保存", null)
            .create()
        dialog.setOnShowListener {
            dialog.getButton(DialogInterface.BUTTON_POSITIVE).setOnClickListener {
                val result = runCatching {
                    Connection(endpoint.text.toString().trim(), reader.text.toString().trim(),
                        simulator.text.toString().trim()).also { store.save(it) }
                }
                result.onSuccess {
                    connection = it
                    generation++
                    latest = null
                    show("正在连接")
                    refresh()
                    dialog.dismiss()
                }.onFailure {
                    Toast.makeText(this, "请检查 HTTPS 地址和令牌", Toast.LENGTH_SHORT).show()
                }
            }
        }
        dialog.show()
    }

    private data class Snapshot(
        val glucose: Double,
        val measured: OffsetDateTime,
        val ageSeconds: Long,
        val stale: Boolean,
    )
}
