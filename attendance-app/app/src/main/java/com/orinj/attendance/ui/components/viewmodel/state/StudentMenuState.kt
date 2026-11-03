package com.orinj.attendance.ui.components.viewmodel.state

import com.orinj.attendance.persistence.entity.Student

data class StudentMenuState(
    val student: Student?,
    // TODO: Add attendance counts
) {
    val isValid: Boolean = isStudentValid()

    companion object {
        fun getEmpty() = StudentMenuState(null)
    }

    fun isStudentValid() = student != null
}
