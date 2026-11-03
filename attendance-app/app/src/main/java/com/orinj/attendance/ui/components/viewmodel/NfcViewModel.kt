package com.orinj.attendance.ui.components.viewmodel

import androidx.lifecycle.ViewModel
import com.orinj.attendance.tag.TagContent
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class NfcViewModel: ViewModel() {
    private companion object {
        const val DEFAULT_SCANNER_STATE = false
        val DEFAULT_TAG_CONTENT: TagContent? = null
    }

    private val _isScanning = MutableStateFlow(DEFAULT_SCANNER_STATE)
    val isScanning = _isScanning.asStateFlow()

    private val _tagContent = MutableStateFlow(DEFAULT_TAG_CONTENT)
    val tagContent = _tagContent.asStateFlow()

    fun resetScanningState() {
        _isScanning.value = DEFAULT_SCANNER_STATE
    }

    fun setScanning(enabled: Boolean) {
        _isScanning.value = enabled
    }

    fun toggleScanning() {
        _isScanning.value = !_isScanning.value
    }

    fun setContent(content: TagContent) {
        _tagContent.value = content
    }

    fun resetContent() {
        _tagContent.value = DEFAULT_TAG_CONTENT
    }

    fun resetModel() {
        resetScanningState()
        resetContent()
    }
}