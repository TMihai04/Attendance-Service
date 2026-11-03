package com.orinj.attendance.ui.components.viewmodel

import androidx.lifecycle.ViewModel
import com.orinj.attendance.ui.components.viewmodel.state.AttendanceSessionState
import com.orinj.attendance.utils.getUtcNow
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.flow
import kotlin.time.Duration.Companion.milliseconds

class AttendanceSessionViewModel: ViewModel() {
    companion object {
        val DEFAULT_STATE: AttendanceSessionState = AttendanceSessionState.getEmpty()
        const val DEFAULT_FORM_STATE: Boolean = false
    }

    private val _uiState = MutableStateFlow(DEFAULT_STATE)
    val uiState = _uiState.asStateFlow()

    private val _isInForm = MutableStateFlow(DEFAULT_FORM_STATE)
    val isInForm = _isInForm.asStateFlow()

    val timer = flow<Long> {
        while (true) {
            emit(getUtcNow())
            delay(1000.milliseconds)
        }
    }

    fun resetState() {
        _uiState.value = DEFAULT_STATE
    }

    fun updateState(newState: AttendanceSessionState) {
        _uiState.value = newState
    }

    fun resetFormState() {
        _isInForm.value = DEFAULT_FORM_STATE
    }

    fun setFormState(value: Boolean) {
        _isInForm.value = value
    }

    fun resetModel() {
        resetState()
        resetFormState()
    }
}