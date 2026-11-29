package org.loopremote.watch

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.DialogInterface
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import java.util.concurrent.Executors

class MainActivity : Activity() {
    private val main = Handler(Looper.getMainLooper())
    private val network = Executors.newSingleThreadExecutor()
    private val timer = Runnable { refresh() }
    private lateinit var store: ConnectionStore
    private lateinit var probes: ProbePoller
    private lateinit var statusView: TextView
    private lateinit var bluetoothCheck: BluetoothCheck
    private var connection: Connection? = null
    private var generation = 0
    private var foreground = false
    private var inFlight = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = ConnectionStore(this)
        probes = ProbePoller(this)
        connection = runCatching { store.load() }.getOrNull()
        val body = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            val inset = (24 * resources.displayMetrics.density).toInt()
            setPadding(inset, inset, inset, inset)
        }
        statusView = TextView(this).apply { gravity = Gravity.CENTER }
        body.addView(statusView)
        body.addView(Button(this).apply {
            text = "连接设置"
            setOnClickListener { configure() }
        })
        val bluetoothStatus = TextView(this).apply {
            gravity = Gravity.CENTER
            text = "OrangeLink 蓝牙未测试"
        }
        bluetoothCheck = BluetoothCheck(this) { bluetoothStatus.text = it }
        body.addView(bluetoothStatus)
        body.addView(Button(this).apply {
            text = "测试 OrangeLink 蓝牙"
            setOnClickListener { requestBluetoothCheck() }
        })
        body.addView(Button(this).apply {
            text = "断开蓝牙测试"
            setOnClickListener { bluetoothCheck.stop() }
        })
        setContentView(ScrollView(this).apply { addView(body) })
        statusView.text = if (connection == null) "请配置服务器" else "正在连接"
    }

    override fun onStart() {
        super.onStart()
        foreground = true
        refresh()
    }

    override fun onStop() {
        foreground = false
        main.removeCallbacks(timer)
        bluetoothCheck.stop()
        super.onStop()
    }

    private fun requestBluetoothCheck() {
        val required = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
        } else {
            arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
        }
        val missing = required.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (missing.isEmpty()) configureBluetoothCheck()
        else requestPermissions(missing.toTypedArray(), BLUETOOTH_CHECK_PERMISSION)
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != BLUETOOTH_CHECK_PERMISSION) return
        if (grantResults.isNotEmpty() && grantResults.all { it == PackageManager.PERMISSION_GRANTED }) {
            configureBluetoothCheck()
        } else {
            Toast.makeText(this, "蓝牙测试需要扫描和连接权限", Toast.LENGTH_SHORT).show()
        }
    }

    private fun configureBluetoothCheck() {
        val name = EditText(this).apply {
            setSingleLine()
            setText("OrangeLink")
        }
        AlertDialog.Builder(this)
            .setTitle("输入 OrangeLink 的蓝牙名称")
            .setView(name)
            .setNegativeButton("取消", null)
            .setPositiveButton("扫描并连接") { _, _ -> bluetoothCheck.start(name.text.toString().trim()) }
            .show()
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
            val result = runCatching { probes.poll(target) }
            main.post {
                inFlight = false
                if (!foreground || revision != generation) {
                    if (foreground) refresh()
                    return@post
                }
                statusView.text = result.fold(
                    onSuccess = { status ->
                        buildList {
                            add("台架连接正常")
                            if (status.confirmed > 0) add("回执已确认 ${status.confirmed} 条")
                            if (status.unavailable > 0) add("探针已结束 ${status.unavailable} 条")
                        }.joinToString("\n")
                    },
                    onFailure = { failure ->
                        when ((failure as? HttpStatusException)?.statusCode) {
                            401, 403 -> "台架令牌未获授权"
                            else -> "台架通信或记录失败，将重试"
                        }
                    },
                )
                main.postDelayed(timer, 30_000)
            }
        }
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
        val simulator = field("台架令牌", connection?.simulator.orEmpty(), secret = true)
        val dialog = AlertDialog.Builder(this)
            .setTitle("连接设置")
            .setView(ScrollView(this).apply { addView(form) })
            .setNegativeButton("取消", null)
            .setPositiveButton("保存", null)
            .create()
        dialog.setOnShowListener {
            dialog.getButton(DialogInterface.BUTTON_POSITIVE).setOnClickListener {
                val result = runCatching {
                    Connection(endpoint.text.toString().trim(), simulator.text.toString().trim())
                        .also { store.save(it) }
                }
                result.onSuccess {
                    connection = it
                    generation++
                    statusView.text = "正在连接"
                    refresh()
                    dialog.dismiss()
                }.onFailure {
                    Toast.makeText(this, "请检查 HTTPS 地址和令牌", Toast.LENGTH_SHORT).show()
                }
            }
        }
        dialog.show()
    }

    private companion object {
        const val BLUETOOTH_CHECK_PERMISSION = 10
    }
}
