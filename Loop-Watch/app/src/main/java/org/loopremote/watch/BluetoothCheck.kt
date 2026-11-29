package org.loopremote.watch

import android.annotation.SuppressLint
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.BluetoothLeScanner
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanFilter
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.os.Handler
import android.os.Looper

@SuppressLint("MissingPermission")
internal class BluetoothCheck(private val context: Context, private val onStatus: (String) -> Unit) {
    private val main = Handler(Looper.getMainLooper())
    private var scanner: BluetoothLeScanner? = null
    private var scan: ScanCallback? = null
    private var gatt: BluetoothGatt? = null
    private var generation = 0

    fun start(name: String) {
        release()
        if (name.isBlank()) {
            onStatus("请输入设备的蓝牙名称")
            return
        }
        val revision = generation
        val callback = object : ScanCallback() {
            override fun onScanResult(callbackType: Int, result: ScanResult) {
                main.post {
                    if (generation != revision || scan !== this) return@post
                    if (result.scanRecord?.deviceName != name) return@post
                    stopScan()
                    connect(result.device, revision)
                }
            }

            override fun onScanFailed(errorCode: Int) {
                main.post {
                    if (generation == revision && scan === this) finish("蓝牙扫描失败（$errorCode）")
                }
            }
        }
        try {
            val adapter = context.getSystemService(BluetoothManager::class.java)?.adapter
            val activeScanner = adapter?.bluetoothLeScanner
            if (activeScanner == null) {
                onStatus("请打开蓝牙并确认手表支持 BLE")
                return
            }
            scanner = activeScanner
            scan = callback
            val filters = listOf(ScanFilter.Builder().setDeviceName(name).build())
            val settings = ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build()
            activeScanner.startScan(filters, settings, callback)
            onStatus("正在扫描 $name")
            main.postDelayed({
                if (generation == revision && scan === callback) finish("扫描超时，未找到 $name")
            }, 12_000)
        } catch (_: SecurityException) {
            finish("蓝牙扫描或连接权限不可用")
        } catch (_: IllegalStateException) {
            finish("蓝牙已关闭或扫描不可用")
        }
    }

    private fun connect(device: BluetoothDevice, revision: Int) {
        val callback = object : BluetoothGattCallback() {
            override fun onConnectionStateChange(connection: BluetoothGatt, status: Int, newState: Int) {
                main.post {
                    if (generation != revision || connection !== gatt) return@post
                    when {
                        status != BluetoothGatt.GATT_SUCCESS -> finish("蓝牙连接失败（$status）")
                        newState == BluetoothProfile.STATE_CONNECTED -> {
                            main.removeCallbacksAndMessages(null)
                            onStatus("OrangeLink BLE 已连接 · 仅连通性测试")
                            main.postDelayed({
                                if (generation == revision) finish("BLE 测试成功，连接已释放")
                            }, 5_000)
                        }
                        newState == BluetoothProfile.STATE_DISCONNECTED -> finish("蓝牙已断开")
                    }
                }
            }
        }
        try {
            gatt = device.connectGatt(context, false, callback, BluetoothDevice.TRANSPORT_LE)
            if (gatt == null) {
                finish("无法发起 BLE 连接")
                return
            }
            onStatus("正在连接 OrangeLink")
            main.postDelayed({
                if (generation == revision) finish("蓝牙连接超时")
            }, 12_000)
        } catch (_: SecurityException) {
            finish("蓝牙连接权限不可用")
        }
    }

    fun stop() {
        if (scan != null || gatt != null) finish("蓝牙测试已停止")
    }

    private fun finish(message: String) {
        release()
        onStatus(message)
    }

    private fun stopScan() {
        val active = scanner
        scan?.let { runCatching { active?.stopScan(it) } }
        scan = null
        scanner = null
    }

    private fun release() {
        generation++
        main.removeCallbacksAndMessages(null)
        stopScan()
        gatt?.let { connection ->
            runCatching { connection.disconnect() }
            runCatching { connection.close() }
        }
        gatt = null
    }
}
