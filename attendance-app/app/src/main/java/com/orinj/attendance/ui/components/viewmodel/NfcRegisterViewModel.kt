package com.orinj.attendance.ui.components.viewmodel

import androidx.lifecycle.ViewModel
import com.orinj.attendance.ui.components.viewmodel.state.NfcRegisterState
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class NfcRegisterViewModel: ViewModel() {
    companion object {
        val DEFAULT_STATE: NfcRegisterState = NfcRegisterState.getEmpty()
    }

    private val _uiState = MutableStateFlow(DEFAULT_STATE)
    val uiState = _uiState.asStateFlow()

    fun resetState() {
        _uiState.value = DEFAULT_STATE
    }

    fun updateState(newState: NfcRegisterState) {
        _uiState.value = newState
    }
}