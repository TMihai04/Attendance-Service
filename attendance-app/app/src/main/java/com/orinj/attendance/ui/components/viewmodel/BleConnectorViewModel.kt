package com.orinj.attendance.ui.components.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.orinj.attendance.ble.BleManager
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn

class BleConnectorViewModel: ViewModel() {
    companion object {
        const val DEFAULT_HAS_PERMISSIONS: Boolean = false
        const val BLE_STATE_DISCONNECTED: Int = 0
        const val BLE_STATE_ADVERTISE: Int = 1
        const val BLE_STATE_CONNECTING: Int = 2
        const val BLE_STATE_CONNECTED: Int = 3
        const val BLE_STATE_DISCONNECTING: Int = 4
        const val DEFAULT_BLE_STATE: Int = BLE_STATE_DISCONNECTED
        const val DEFAULT_AUTO_SYNC: Boolean = false
        const val DEFAULT_AUTO_SYNC_PROCESSING: Boolean = false
        const val DEFAULT_IS_SYNCING: Boolean = false
    }

    private val _hasPermissions = MutableStateFlow(DEFAULT_HAS_PERMISSIONS)
    val hasPermissions = _hasPermissions.asStateFlow()

    val bleState = BleManager.bleState.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5000),
        initialValue = BleManager.bleState.value
    )

    val isAutoSyncEnabled = BleManager.isAutoSyncEnabled.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5000),
        initialValue = BleManager.isAutoSyncEnabled.value
    )

    val isProcessingAutoSync = BleManager.isProcessingAutoSync.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5000),
        initialValue = BleManager.isProcessingAutoSync.value
    )

    val isSyncing = BleManager.isSyncing.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5000),
        initialValue = BleManager.isSyncing.value
    )

    val connectedDevice = BleManager.connectedDevice.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5000),
        initialValue = BleManager.connectedDevice.value
    )

    val hasSyncedBefore = BleManager.hasSyncedBefore.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5000),
        initialValue = BleManager.hasSyncedBefore.value
    )

    fun resetModel() {
        resetHasPermissions()
    }

    fun setHasPermissions(isAllowed: Boolean) {
        _hasPermissions.value = isAllowed
    }

    fun resetHasPermissions() {
        _hasPermissions.value = DEFAULT_HAS_PERMISSIONS
    }
}