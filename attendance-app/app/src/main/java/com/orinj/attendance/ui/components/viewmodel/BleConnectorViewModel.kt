package com.orinj.attendance.ui.components.viewmodel

import androidx.lifecycle.ViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class BleConnectorViewModel: ViewModel() {
    companion object {
        const val DEFAULT_HAS_PERMISSIONS: Boolean = false
        const val BLE_STATE_DISCONNECTED: Int = 0
        const val BLE_STATE_ADVERTISE: Int = 1
        const val BLE_STATE_CONNECTED: Int = 2
        const val DEFAULT_BLE_STATE: Int = BLE_STATE_DISCONNECTED
    }

    private val _hasPermissions = MutableStateFlow(DEFAULT_HAS_PERMISSIONS)
    val hasPermissions = _hasPermissions.asStateFlow()

    private val _bleState = MutableStateFlow(DEFAULT_BLE_STATE)
    val bleState = _bleState.asStateFlow()

    fun resetModel() {
        resetHasPermissions()
        resetBleState()
    }

    fun setHasPermissions(isAllowed: Boolean) {
        _hasPermissions.value = isAllowed
    }

    fun resetHasPermissions() {
        _hasPermissions.value = DEFAULT_HAS_PERMISSIONS
    }

    fun setBleState(newState: Int) {
        _bleState.value = newState
    }

    fun resetBleState() {
        _bleState.value = DEFAULT_BLE_STATE
    }
}