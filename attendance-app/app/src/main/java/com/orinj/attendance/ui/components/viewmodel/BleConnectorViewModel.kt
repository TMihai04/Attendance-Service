package com.orinj.attendance.ui.components.viewmodel

import androidx.lifecycle.ViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class BleConnectorViewModel: ViewModel() {
    companion object {
        const val DEFAULT_HAS_PERMISSIONS: Boolean = false
        const val DEFAULT_ADVERTISE_STATE: Boolean = false
    }

    private val _hasPermissions = MutableStateFlow(DEFAULT_HAS_PERMISSIONS)
    val hasPermissions = _hasPermissions.asStateFlow()

    private val _isAdvertising = MutableStateFlow(DEFAULT_ADVERTISE_STATE)
    val isAdvertising = _isAdvertising.asStateFlow()

    fun resetModel() {
        resetHasPermissions()
        resetAdvertising()
    }

    fun setHasPermissions(isAllowed: Boolean) {
        _hasPermissions.value = isAllowed
    }

    fun resetHasPermissions() {
        _hasPermissions.value = DEFAULT_HAS_PERMISSIONS
    }

    fun toggleAdvertising() {
        _isAdvertising.value = !_isAdvertising.value
    }

    fun setAdvertising(value: Boolean) {
        _isAdvertising.value = value
    }

    fun resetAdvertising() {
        _isAdvertising.value = DEFAULT_ADVERTISE_STATE
    }
}