package com.orinj.attendance.ui.components.viewmodel

import androidx.lifecycle.ViewModel
import com.orinj.attendance.ui.components.viewmodel.state.StudentMenuState
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class StudentMenuViewModel: ViewModel() {
    companion object {
        val DEFAULT_STATE: StudentMenuState = StudentMenuState.getEmpty()
        const val DEFAULT_DIALOG_STATE: Boolean = false
    }

    private val _uiState = MutableStateFlow(DEFAULT_STATE)
    val uiState = _uiState.asStateFlow()

    private val _isDialogOpen = MutableStateFlow(DEFAULT_DIALOG_STATE)
    val isDialogOpen = _isDialogOpen.asStateFlow()

    fun resetModel() {
        resetState()
        resetDialog()
    }

    fun updateState(newState: StudentMenuState) {
        _uiState.value = newState
    }

    fun resetState() {
        _uiState.value = DEFAULT_STATE
    }

    fun setDialog(value: Boolean) {
        _isDialogOpen.value = value
    }

    fun resetDialog() {
        _isDialogOpen.value = DEFAULT_DIALOG_STATE
    }
}