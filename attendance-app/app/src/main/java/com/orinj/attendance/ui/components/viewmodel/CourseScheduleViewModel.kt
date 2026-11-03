package com.orinj.attendance.ui.components.viewmodel

import androidx.compose.runtime.asIntState
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.lifecycle.ViewModel
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.ui.components.viewmodel.state.CourseScheduleState
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.emptyFlow

class CourseScheduleViewModel: ViewModel() {
    companion object {
        const val INSERT: Int = 0
        const val EDIT: Int = 1
        const val DELETE: Int = 2
        val DEFAULT_STATE: CourseScheduleState = CourseScheduleState.getEmpty()
        const val DEFAULT_FORM_STATE: Boolean = false
        const val DEFAULT_FORM_PURPOSE: Int = INSERT
        val DEFAULT_TARGET: Course? = null
    }

    private val _uiState = MutableStateFlow(DEFAULT_STATE)
    val uiState = _uiState.asStateFlow()

    private val _isInForm = MutableStateFlow(DEFAULT_FORM_STATE)
    val isInForm = _isInForm.asStateFlow()

    private val _formPurpose = mutableIntStateOf(DEFAULT_FORM_PURPOSE)
    val formPurpose = _formPurpose.asIntState()

    private val _targetCourse = MutableStateFlow(DEFAULT_TARGET)
    val targetCourse = _targetCourse.asStateFlow()

    fun resetState() {
        _uiState.value = DEFAULT_STATE
    }

    fun updateState(newState: CourseScheduleState) {
        _uiState.value = newState
    }

    fun setFormState(value: Boolean) {
        _isInForm.value = value
    }

    fun resetFormState() {
        _isInForm.value = DEFAULT_FORM_STATE
    }

    fun setFormPurpose(reason: Int) {
        _formPurpose.intValue = reason
    }

    fun resetFormPurpose() {
        _formPurpose.intValue = DEFAULT_FORM_PURPOSE
    }

    fun setTarget(course: Course) {
        _targetCourse.value = course
    }

    fun resetTarget() {
        _targetCourse.value = DEFAULT_TARGET
    }

    fun resetModel() {
        resetState()
        resetFormState()
        resetFormPurpose()
        resetTarget()
    }
}