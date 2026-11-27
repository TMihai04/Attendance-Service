package com.orinj.attendance.ble

import android.Manifest
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothGattServer
import android.bluetooth.BluetoothGattServerCallback
import android.bluetooth.BluetoothGattService
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.AdvertiseCallback
import android.bluetooth.le.AdvertiseData
import android.bluetooth.le.AdvertiseSettings
import android.bluetooth.le.BluetoothLeAdvertiser
import android.content.Context
import android.os.ParcelUuid
import android.util.Log
import androidx.annotation.RequiresPermission
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.ble.request.central.ClassDeleted
import com.orinj.attendance.ble.request.central.ClassUpdated
import com.orinj.attendance.ble.request.peripheric.AuthRequest
import com.orinj.attendance.ble.request.peripheric.DeleteAck
import com.orinj.attendance.ble.request.central.LaptopAnnounce
import com.orinj.attendance.ble.request.central.RfidDeleted
import com.orinj.attendance.ble.request.central.StudentDeleted
import com.orinj.attendance.ble.request.central.StudentUpdated
import com.orinj.attendance.ble.request.peripheric.AutoSyncStart
import com.orinj.attendance.ble.request.peripheric.AutoSyncStop
import com.orinj.attendance.ble.request.peripheric.SessionPush
import com.orinj.attendance.ble.request.peripheric.SyncPush
import com.orinj.attendance.ble.response.central.AuthAck
import com.orinj.attendance.ble.response.central.AutoSyncAck
import com.orinj.attendance.ble.response.central.DeleteAckResponse
import com.orinj.attendance.ble.response.central.DisconnectAck
import com.orinj.attendance.ble.response.central.RegisterStudentResponse
import com.orinj.attendance.ble.response.central.SessionPushAck
import com.orinj.attendance.ble.response.central.SyncReply
import com.orinj.attendance.ble.response.central.toEntity
import com.orinj.attendance.persistence.DataRepository
import com.orinj.attendance.persistence.LocalDatabase
import com.orinj.attendance.persistence.OfflineDataRepository
import com.orinj.attendance.persistence.entity.Attendance
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.ui.components.viewmodel.BleConnectorViewModel
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.datastore
import com.orinj.attendance.utils.getPreferencesDbGenerationId
import com.orinj.attendance.utils.getPreferencesSyncTimestamp
import com.orinj.attendance.utils.getUtcNow
import com.orinj.attendance.utils.makeToast
import com.orinj.attendance.utils.setPreferencesDbGenerationId
import com.orinj.attendance.utils.setPreferencesSyncTimestamp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import java.util.UUID
import kotlin.reflect.KClass

object BleManager {
    val TAG = "BleManager"

    private val _bleState = MutableStateFlow(BleConnectorViewModel.DEFAULT_BLE_STATE)
    val bleState = _bleState.asStateFlow()

    private val _isAutoSyncEnabled = MutableStateFlow(BleConnectorViewModel.DEFAULT_AUTO_SYNC)
    val isAutoSyncEnabled = _isAutoSyncEnabled.asStateFlow()

    private val _isProcessingAutoSync = MutableStateFlow(BleConnectorViewModel.DEFAULT_AUTO_SYNC_PROCESSING)
    val isProcessingAutoSync = _isProcessingAutoSync.asStateFlow()

    private val _isSyncing = MutableStateFlow(BleConnectorViewModel.DEFAULT_IS_SYNCING)
    val isSyncing = _isSyncing.asStateFlow()

    private val _connectedDevice = MutableStateFlow<BluetoothDevice?>(null)
    val connectedDevice = _connectedDevice.asStateFlow()

    private val _hasSyncedBefore = MutableStateFlow(false)
    var hasSyncedBefore = _hasSyncedBefore.asStateFlow()

    private var appId: String? = null

    private var bluetoothManager: BluetoothManager? = null
    private var bluetoothAdapter: BluetoothAdapter? = null
    private var advertiser: BluetoothLeAdvertiser? = null
    private var gattServer: BluetoothGattServer? = null

    private var bleWorker: BleBackgroundWorker? = null
    private var bleWorkerCallbacks: Map<KClass<out MessageJSONable>, (MessageJSONable) -> Unit>? = null

    private val coroutineScope = CoroutineScope(Job() + Dispatchers.IO)
    private var sessionExpiryCoroutine: (suspend () -> Unit)? = null
    private var jobHandle: Job? = null

    private val SERVICE_UUID = UUID.fromString("0e262960-ebfc-4437-9142-ae016b51a917")
    private val CHARACTERISTIC_UUID_RX = UUID.fromString("0e262961-ebfc-4437-9142-ae016b51a917")
    private val CHARACTERISTIC_UUID_TX = UUID.fromString("0e262962-ebfc-4437-9142-ae016b51a917")
    private val CCCD_UUID = UUID.fromString("00002902-0000-1000-8000-00805F9B34FB")
    private val parcelServiceUuid = ParcelUuid(SERVICE_UUID)


    private val advertiseCallback = object : AdvertiseCallback() {
        override fun onStartSuccess(settingsInEffect: AdvertiseSettings?) {
            super.onStartSuccess(settingsInEffect)

            Log.d(TAG, "Successfully started advertiser")
            setBleState(BleConnectorViewModel.BLE_STATE_ADVERTISE)
        }

        override fun onStartFailure(errorCode: Int) {
            super.onStartFailure(errorCode)

            Log.w(TAG, "Failed to start advertiser - code: $errorCode")
            setBleState(BleConnectorViewModel.BLE_STATE_DISCONNECTED)
        }
    }

    private val serverCallback = object : BluetoothGattServerCallback() {
        override fun onServiceAdded(status: Int, service: BluetoothGattService?) {
            super.onServiceAdded(status, service)

            Log.d(TAG, "Added service - ${service?.uuid}")

            gattServer?.services?.forEach { svc ->
                Log.d(TAG, "SVC ${svc.uuid}")
                svc.characteristics.forEach { ch ->
                    Log.d(TAG, "  CHAR ${ch.uuid} props=${ch.properties} perms=${ch.permissions}")
                }
            }

            if (status == BluetoothGatt.GATT_SUCCESS) {
                bleWorker = BleBackgroundWorker(
                    callbacks = bleWorkerCallbacks!!,
                    gattServer = gattServer!!,
                    serviceUuid = SERVICE_UUID,
                    characteristicUuid = CHARACTERISTIC_UUID_TX,
                )

                startAdvertising()
            }
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onConnectionStateChange(device: BluetoothDevice?, status: Int, newState: Int) {
            super.onConnectionStateChange(device, status, newState)

            if (device == null) return

            Log.d(TAG, "status GATT_SUCCESS: ${status == BluetoothGatt.GATT_SUCCESS}")
            Log.d(TAG, "status: $status")
            Log.d(TAG, "state: $newState")
            Log.d(TAG, "mac: ${device.address}")
            when (newState) {
                BluetoothProfile.STATE_CONNECTED -> {
                    if (getConnectedDevice() == device) return
                    if (getConnectedDevice() != null) {
                        gattServer?.cancelConnection(device)
                        return
                    }
                    Log.d(TAG, "Connected a device")

                    setBleState(BleConnectorViewModel.BLE_STATE_CONNECTING)
                    setConnectedDevice(device)
                    stopAdvertising()
                }
                BluetoothProfile.STATE_DISCONNECTED -> {
                    Log.d(TAG, "Disconnected a device")
                    if (getConnectedDevice() == device) {
                        setBleState(BleConnectorViewModel.BLE_STATE_DISCONNECTED)
                        setIsSyncing(false)
                        setAutoSync(false)
                        setConnectedDevice(null)
                    }
                }
            }
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onDescriptorWriteRequest(
            device: BluetoothDevice?,
            requestId: Int,
            descriptor: BluetoothGattDescriptor?,
            preparedWrite: Boolean,
            responseNeeded: Boolean,
            offset: Int,
            value: ByteArray?
        ) {
            super.onDescriptorWriteRequest(
                device,
                requestId,
                descriptor,
                preparedWrite,
                responseNeeded,
                offset,
                value
            )

            if (device == null) return

            if (CCCD_UUID == descriptor?.uuid) {
                if (responseNeeded) {
                    gattServer?.sendResponse(
                        device,
                        requestId,
                        BluetoothGatt.GATT_SUCCESS,
                        offset,
                        null //byteArrayOf(0x00.toByte())
                    )
                }
            } else {
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED,
                    offset,
                    null
                )
            }
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onDescriptorReadRequest(
            device: BluetoothDevice?,
            requestId: Int,
            offset: Int,
            descriptor: BluetoothGattDescriptor?
        ) {
            super.onDescriptorReadRequest(device, requestId, offset, descriptor)

            if (device == null) return

            if (CCCD_UUID == descriptor?.uuid) {
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_SUCCESS,
                    offset,
                    BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
                )
            } else {
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED,
                    offset,
                    null
                )
            }
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onCharacteristicReadRequest(
            device: BluetoothDevice?,
            requestId: Int,
            offset: Int,
            characteristic: BluetoothGattCharacteristic?
        ) {
            super.onCharacteristicReadRequest(device, requestId, offset, characteristic)

            Log.d(TAG, "r: $requestId, of: $offset, ch: ${characteristic?.service?.uuid}")

            if (device == null) return

            if (characteristic?.uuid != CHARACTERISTIC_UUID_TX) {
                Log.w(TAG, "Tried reading unavailable characteristic - ${characteristic?.uuid}")
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED,
                    offset,
                    null
                )
                return
            }

            gattServer?.sendResponse(
                device,
                requestId,
                BluetoothGatt.GATT_SUCCESS,
                offset,
                null
            )
        }

        @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
        override fun onCharacteristicWriteRequest(
            device: BluetoothDevice?,
            requestId: Int,
            characteristic: BluetoothGattCharacteristic?,
            preparedWrite: Boolean,
            responseNeeded: Boolean,
            offset: Int,
            value: ByteArray?
        ) {
            super.onCharacteristicWriteRequest(
                device,
                requestId,
                characteristic,
                preparedWrite,
                responseNeeded,
                offset,
                value
            )

            if (device == null) return

            if (characteristic == null || characteristic.uuid != CHARACTERISTIC_UUID_RX) {
                Log.w(TAG, "Tried writing unavailable characteristic - ${characteristic?.uuid}")
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_REQUEST_NOT_SUPPORTED,
                    offset,
                    null
                )
                return
            }

            if (responseNeeded) {
                Log.d(TAG, "Sent back response in CharacteristicWriteRequest()")
                gattServer?.sendResponse(
                    device,
                    requestId,
                    BluetoothGatt.GATT_SUCCESS,
                    offset,
                    null
                )
            }

            val jsonString = value?.decodeToString()
            Log.d(TAG, "r=$requestId, ch=${characteristic.uuid}, pw=$preparedWrite, rn=$responseNeeded, of=$offset, v=$jsonString")

            bleWorker?.handleRequest(device, offset, value)
        }

        override fun onNotificationSent(device: BluetoothDevice?, status: Int) {
            super.onNotificationSent(device, status)

            if (device == null) return

            if (status == BluetoothGatt.GATT_SUCCESS) {
                Log.d(TAG, "Successfully sent notification")
            } else {
                Log.w(TAG, "Failed to send notification")
            }
        }
    }

    suspend fun init(context: Context) {
        // For `BleManager`
        appId = context.datastore.data.map { preferences -> preferences[Constants.Preferences.APP_ID] }.first()
        setHasSyncedBefore(!context.datastore.data.map { preferences -> preferences[Constants.Preferences.DB_GENERATION_ID] }.first().isNullOrEmpty())
        bluetoothManager = context.getSystemService(BluetoothManager::class.java)
        bluetoothAdapter = bluetoothManager?.adapter
        advertiser = bluetoothAdapter?.bluetoothLeAdvertiser

        if (bluetoothAdapter == null) Log.w(TAG, "BluetoothAdapter is null")
        if (advertiser == null) Log.w(TAG, "bluetoothLeAdvertiser is null")

        // For `BleBackgroundWorker`
        val db = LocalDatabase.getDatabase(context)
        val dataRepository = OfflineDataRepository(
            db.cardDao(),
            db.studentDao(),
            db.attendanceDao(),
            db.courseDao(),
            db.sessionDao(),
            db.attendanceCountDao()
        )

        // Session db watcher job
        sessionExpiryCoroutine = suspend {
            while (true) {
                val expiredSessionsWithAttendance = dataRepository.getExpiredSessionsWithAttendance(getUtcNow()).first()

                expiredSessionsWithAttendance.forEach { (session, attendances) ->
                    var result = false

                    try {
                         result = sendMessage(SessionPush.fromData(session, attendances))
                    } catch (e: SecurityException) {
                        e.message?.let { Log.e(TAG, it) }
                    }

                    // TODO: Perhaps move deletion logic to `SESSION_PUSH_ACK` callback
                    if (result) {
                        dataRepository.deleteSession(session)
                    }
                }

                if (!isAutoSyncEnabled.first()) break

                // Sleep for 10 seconds so we don't max out CPU
                delay(10 * 1000)
            }
        }

        // Worker callbacks
        bleWorkerCallbacks = mapOf(
            LaptopAnnounce::class to { _ ->
                try { sendMessage(AuthRequest(deviceId = appId!!)) }
                catch (e: SecurityException) { e.message?.let { Log.e(TAG, it) } }
            },
            AuthAck::class to { _ ->
                setBleState(BleConnectorViewModel.BLE_STATE_CONNECTED)

                try { syncManual(context, dataRepository) }
                catch (e: SecurityException) { e.message?.let { Log.e(TAG, it) } }
            },
            SyncReply::class to { m ->
                val msg = m as SyncReply

                runBlocking {
                    if (msg.fullResyncRequired) {
                        launch {
                            dataRepository.deleteAllCourses()
                            dataRepository.deleteAllStudents()
                        }
                    } else {
                        launch {
                            Log.d(TAG, "rejecting att and reg - START")
                            msg.rejectedAttendances.forEach {
                                dataRepository.deleteAttendance(
                                    Attendance(
                                        id = it,
                                        sessionId = "",
                                        studentId = ""
                                    )
                                )
                            }
                            msg.rejectedRegistrations.forEach {
                                dataRepository.deleteCard(
                                    Card(
                                        rfid = it,
                                        studentId = ""
                                    )
                                )
                            }
                            Log.d(TAG, "rejecting att and reg - DONE")
                        }

                        launch {
                            Log.d(TAG, "deleting tombstones - START")
                            msg.tombstones.classes.forEach {
                                dataRepository.deleteCourse(
                                    Course(
                                        id = it,
                                        subject = "",
                                        type = "",
                                        room = "",
                                        weekParity = null,
                                        startInHours = 0,
                                        duration = 0,
                                    )
                                )
                            }
                            msg.tombstones.rfids.forEach {
                                dataRepository.deleteCard(
                                    Card(
                                        rfid = it,
                                        studentId = ""
                                    )
                                )
                            }
                            msg.tombstones.students.forEach {
                                dataRepository.deleteStudent(
                                    Student(
                                        serial = it,
                                        name = "",
                                        faculty = ""
                                    )
                                )
                            }
                            Log.d(TAG, "deleting tombstones - DONE")
                        }
                    }

                    launch {
                        Log.d(TAG, "Upserting course, student, card - START")
                        msg.serverUpdates.classes.forEach {
                            dataRepository.upsertCourse(it.toEntity())
                        }
                        msg.serverUpdates.students.forEach {
                            dataRepository.upsertStudent(it.toEntity())
                        }
                        msg.serverUpdates.rfids.forEach {
                            dataRepository.upsertCard(it.toEntity())
                        }
                        Log.d(TAG, "Upserting course, student, card - DONE")

                        Log.d(TAG, "Upserting metrics - START")
                        msg.attendanceMetrics.forEach { (serial, metricsByCourse) ->
                            metricsByCourse.forEach { (course, metrics) ->
                                dataRepository.upsertAttendanceCount(metrics.toEntity(serial, course))
                            }
                        }
                        Log.d(TAG, "Upserting metrics - DONE")
                    }
                }

                runBlocking {
                    setPreferencesSyncTimestamp(context, msg.serverTimestamp)
                    setPreferencesDbGenerationId(context, msg.serverDbId)
                    setHasSyncedBefore(true)
                }

                try {
                    sendMessage(
                        DeleteAck.fromData(
                            classes = msg.tombstones.classes,
                            students = msg.tombstones.students,
                            rfids = msg.tombstones.rfids,
                        )
                    )
                } catch(_: SecurityException) { }
            },
            DeleteAckResponse::class to {
                setIsSyncing(false)
            },
            AutoSyncAck::class to { m ->
                val msg = m as AutoSyncAck

                setAutoSync(msg.autoSync)
                setAutoSyncProcessing(false)

                if (msg.autoSync) {
                    try { syncManual(context, dataRepository) }
                    catch (e: SecurityException) { e.message?.let { Log.e(TAG, it) } }

                    jobHandle = coroutineScope.launch { sessionExpiryCoroutine?.invoke() }
                } else {
                    jobHandle?.cancel()
                    jobHandle = null
                }
            },
            RegisterStudentResponse::class to { _ ->
                runBlocking {
                    setPreferencesSyncTimestamp(context, getUtcNow())
                }
            },
            DisconnectAck::class to { _ ->
                jobHandle?.cancel()
                jobHandle = null
            },
            StudentUpdated::class to { m ->
                val msg = m as StudentUpdated
                val (student, cards) = msg.toEntities()

                runBlocking {
                    dataRepository.upsertStudent(student)
                    cards.forEach {
                        dataRepository.upsertCard(it)
                    }

                    setPreferencesSyncTimestamp(context, getUtcNow())
                }
            },
            StudentDeleted::class to { m ->
                val msg = m as StudentDeleted
                val student = msg.toEntity()

                runBlocking {
                    dataRepository.deleteStudent(student)

                    setPreferencesSyncTimestamp(context, getUtcNow())
                }
            },
            RfidDeleted::class to { m ->
                val msg = m as RfidDeleted
                val card = msg.toEntity()

                runBlocking {
                    dataRepository.deleteCard(card)

                    setPreferencesSyncTimestamp(context, getUtcNow())
                }
            },
            ClassUpdated::class to { m ->
                val msg = m as ClassUpdated
                val course = msg.toEntity()

                runBlocking {
                    dataRepository.upsertCourse(course)

                    setPreferencesSyncTimestamp(context, getUtcNow())
                }
            },
            ClassDeleted::class to { m ->
                val msg = m as ClassDeleted
                val course = msg.toEntity()

                runBlocking {
                    dataRepository.deleteCourse(course)

                    setPreferencesSyncTimestamp(context, getUtcNow())
                }
            },
            SessionPushAck::class to { m ->
                val msg = m as SessionPushAck

                runBlocking {
                    msg.attendanceMetrics.forEach { (serial, metricsByCourse) ->
                        metricsByCourse.forEach { (course, metrics) ->
                            dataRepository.upsertAttendanceCount(metrics.toEntity(serial, course))
                        }
                    }
                }
            }
        )
    }

    fun canAdvertise(): Boolean = bluetoothAdapter?.isEnabled == true
            && advertiser != null
            && _bleState.value != BleConnectorViewModel.BLE_STATE_CONNECTING
            && _bleState.value != BleConnectorViewModel.BLE_STATE_CONNECTED

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    fun sendMessage(message: MessageJSONable): Boolean {
        if (getConnectedDevice() == null) return false

        bleWorker?.sendRequest(getConnectedDevice()!!, message) ?: return false
        return true
    }

    fun startAdvertising() {
        if (!canAdvertise()) return

        val settings = AdvertiseSettings.Builder()
            .setAdvertiseMode(AdvertiseSettings.ADVERTISE_MODE_LOW_LATENCY)
            .setTxPowerLevel(AdvertiseSettings.ADVERTISE_TX_POWER_MEDIUM)
            .setConnectable(true)
            .setTimeout(0)
            .build()

        val data = AdvertiseData.Builder()
            .setIncludeDeviceName(false)
            .addServiceUuid(parcelServiceUuid)
            .build()

        val scanResponse = AdvertiseData.Builder()
//            .setIncludeDeviceName(true)
            .addManufacturerData(0x6969, "source:PHONE".toByteArray())
            .build()

        try {
            advertiser?.startAdvertising(settings, data, scanResponse, advertiseCallback)
        } catch (e: SecurityException) {
            e.message?.let { Log.e(TAG, it) }
        }
    }

    fun stopAdvertising() {
        try {
            advertiser?.stopAdvertising(advertiseCallback)
        } catch (e: SecurityException) {
            e.message?.let { Log.e(TAG, it) }
        }
        if (_bleState.value != BleConnectorViewModel.BLE_STATE_CONNECTING) {
            setBleState(BleConnectorViewModel.BLE_STATE_DISCONNECTED)
        }

        Log.d(TAG, "Advertising stopped")
    }

    fun startGattServer(context: Context) {
        Log.d(TAG, "Starting GATT server")

        if (gattServer != null) {
            startAdvertising()
            return
        }

        Log.d(TAG, "Initializing GATT server")
        try {
            val characteristicRx = BluetoothGattCharacteristic(
                CHARACTERISTIC_UUID_RX,
                BluetoothGattCharacteristic.PROPERTY_WRITE or
                        BluetoothGattCharacteristic.PROPERTY_WRITE_NO_RESPONSE,
                BluetoothGattCharacteristic.PERMISSION_WRITE
            )

            val descriptorTx = BluetoothGattDescriptor(
                CCCD_UUID,
                BluetoothGattDescriptor.PERMISSION_READ or
                        BluetoothGattDescriptor.PERMISSION_WRITE
            )
            val characteristicTx = BluetoothGattCharacteristic(
                CHARACTERISTIC_UUID_TX,
                BluetoothGattCharacteristic.PROPERTY_READ or
                        BluetoothGattCharacteristic.PROPERTY_NOTIFY,
                BluetoothGattCharacteristic.PERMISSION_READ
            ).apply { addDescriptor(descriptorTx) }

            val service = BluetoothGattService(
                SERVICE_UUID,
                BluetoothGattService.SERVICE_TYPE_PRIMARY
            ).apply {
                addCharacteristic(characteristicRx)
                addCharacteristic(characteristicTx)
            }

            gattServer = bluetoothManager?.openGattServer(context, serverCallback)?.apply {
                clearServices()
                addService(service)
            }
        } catch (e: SecurityException) {
            e.message?.let { Log.e(TAG, it) }
        }
    }

    fun stopGattServer() {
        Log.d(TAG, "Stopping GATT server")

        disconnectDevice()
        jobHandle?.cancel()
        jobHandle = null
        try {
            gattServer?.close().let { bleWorker = null }
            gattServer = null
        } catch (e: SecurityException) {
            e.message?.let { Log.e(TAG, it) }
        }

        setConnectedDevice(null) // So connection isn't hanging when gatt server dies
        setIsSyncing(false)
        setAutoSyncProcessing(false)
        setAutoSync(false)
        setBleState(BleConnectorViewModel.BLE_STATE_DISCONNECTED)
    }

    fun disconnectDevice() {
        Log.d(TAG, "Disconnecting device")

        setBleState(BleConnectorViewModel.BLE_STATE_DISCONNECTING)

        getConnectedDevice()?.let { it ->
            Log.d(TAG, "Changing device flags")

            try {
                Log.d(TAG, "Canceling device connection from server")

                bleWorker?.disconnectDevice(it)
            } catch (e: SecurityException) {
                e.message?.let { Log.e(TAG, it) }
            }
        }
    }

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    fun startAutoSync() {
        sendMessage(AutoSyncStart())
    }

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    fun stopAutoSync() {
        sendMessage(AutoSyncStop())
    }

    @RequiresPermission(Manifest.permission.BLUETOOTH_CONNECT)
    fun syncManual(
        context: Context,
        dataRepository: DataRepository,
    ): Boolean {
        setIsSyncing(true)

        var result = false
        runBlocking {
            val timestamp = getUtcNow()
            val syncTimestamp = getPreferencesSyncTimestamp(context)!!
            val sessionsAfterTimestamp = dataRepository.getSessionsAfterTimestamp(syncTimestamp).first()
            val attendancesAfterTimestamp = dataRepository.getAttendancesAfterTimestamp(syncTimestamp).first()
            val studentsWithCardAfterTimestamp = dataRepository.getStudentsWithCardAfterTimestamp(syncTimestamp).first()
            val dbGenId = getPreferencesDbGenerationId(context)!!

            result = sendMessage(
                SyncPush.fromData(
                    timestamp = syncTimestamp,
                    sessions = sessionsAfterTimestamp,
                    attendances = attendancesAfterTimestamp,
                    students = studentsWithCardAfterTimestamp,
                    dbGenId = dbGenId,
                )
            )

            if (!result) {
                makeToast(context, "Error syncing with central device")
                setIsSyncing(false)
            } else {
                attendancesAfterTimestamp.forEach { dataRepository.deleteAttendance(it) }
                sessionsAfterTimestamp.forEach { if (it.expiresAt <= timestamp) dataRepository.deleteSession(it) }
            }
        }

        return result
    }

    fun setBleState(newState: Int) {
        _bleState.value = newState
    }

    fun setIsSyncing(newState: Boolean) {
        _isSyncing.value = newState
    }

    fun setAutoSync(newState: Boolean) {
        _isAutoSyncEnabled.value = newState
    }

    fun setAutoSyncProcessing(newState: Boolean) {
        _isProcessingAutoSync.value = newState
    }

    fun setConnectedDevice(device: BluetoothDevice?) {
        _connectedDevice.value = device
    }

    fun getConnectedDevice(): BluetoothDevice? = _connectedDevice.value

    fun setHasSyncedBefore(newState: Boolean) {
        _hasSyncedBefore.value = newState
    }
}