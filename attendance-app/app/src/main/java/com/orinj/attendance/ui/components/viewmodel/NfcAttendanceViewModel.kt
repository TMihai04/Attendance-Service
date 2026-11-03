package com.orinj.attendance.ui.components.viewmodel

import androidx.lifecycle.ViewModel
import com.orinj.attendance.ui.components.viewmodel.state.NfcAttendanceState
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class NfcAttendanceViewModel: ViewModel() {
    companion object {
        val DEFAULT_STATE: NfcAttendanceState = NfcAttendanceState.getEmpty()
        const val DEFAULT_SELECTION_STATE: Boolean = true
    }

    private val _uiState = MutableStateFlow(DEFAULT_STATE)
    val uiState = _uiState.asStateFlow()

    private val _isSelectorOpen = MutableStateFlow(DEFAULT_SELECTION_STATE)
    val isSelectorOpen = _isSelectorOpen.asStateFlow()

    fun resetState() {
        _uiState.value = DEFAULT_STATE
    }

    fun updateState(newState: NfcAttendanceState) {
        _uiState.value = newState
    }

    fun resetSelectorState() {
        _isSelectorOpen.value = DEFAULT_SELECTION_STATE
    }

    fun setSelectorState(value: Boolean) {
        _isSelectorOpen.value = value
    }

    fun resetModel() {
        resetState()
        resetSelectorState()
    }
}