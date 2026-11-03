package com.orinj.attendance.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.window.DialogProperties
import com.orinj.attendance.tag.TagContent
import com.orinj.attendance.ui.components.viewmodel.state.NfcRegisterState
import com.orinj.attendance.ui.theme.AttendanceTheme


@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NfcRegister(
    isScanning: Boolean,
    uiState: NfcRegisterState,
    onValueChanged: (NfcRegisterState) -> Unit,
    onScan: () -> Unit,
    tagContent: TagContent?,
    onCancelAction: () -> Unit,
    onSuccessAction: () -> Unit,
    onSave: () -> Unit,
) {
    Scaffold(
        modifier = Modifier.fillMaxSize(),
        content = { paddingValues ->
            Column(
                modifier = Modifier
                    .padding(paddingValues)
                    .fillMaxSize()
                    .background(Color.DarkGray),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Top
            ) {
                OutlinedCard(
                    modifier = Modifier
                        .padding(10.dp)
                        .fillMaxWidth()
                ) {
                    Column(
                        modifier = Modifier
                            .padding(10.dp)
                            .fillMaxWidth(),
                    ) {
                        OutlinedTextField(
                            value = uiState.serial,
                            onValueChange = { onValueChanged(uiState.copy(serial = it)) },
                            enabled = !isScanning,
                            label = { Text("Serial number*") },
                            placeholder = { Text("LM123456") },
                            singleLine = true,
                            modifier = Modifier
                                .padding(5.dp)
                                .fillMaxWidth(),
                        )
                        OutlinedTextField(
                            value = uiState.studentName,
                            onValueChange = { onValueChanged(uiState.copy(studentName = it)) },
                            enabled = !isScanning,
                            label = { Text("Student name*") },
                            placeholder = { Text("John Doe") },
                            singleLine = true,
                            modifier = Modifier
                                .padding(5.dp)
                                .fillMaxWidth(),
                        )
                        OutlinedTextField(
                            value = uiState.faculty,
                            onValueChange = { onValueChanged(uiState.copy(faculty = it)) },
                            enabled = !isScanning,
                            label = { Text("Faculty*") },
                            placeholder = { Text("AC") },
                            singleLine = true,
                            modifier = Modifier
                                .padding(5.dp)
                                .fillMaxWidth(),
                        )
                        Text("* required fields", fontSize = 3.em)
                    }
                }
                Button(
                    onClick = onScan,
                    enabled = uiState.isValid || isScanning,
                    shape = MaterialTheme.shapes.small,
                    modifier = Modifier
                        .padding(horizontal = 10.dp)
                        .fillMaxWidth()
                ) {
                    Text(
                        text = if (isScanning) "Cancel" else "Register student"
                    )
                }
            }
            if (tagContent != null) {
                AlertDialog(
                    onDismissRequest = {},
                    dismissButton = {
                        Button(onClick = onCancelAction) {
                            Text("Cancel")
                        }
                    },
                    confirmButton = {
                        Button(onClick = { onSave(); onSuccessAction() }) {
                            Text("Save")
                        }
                    },
                    title = {
                        Text("Registration success")
                    },
                    text = {
                        Text(
                            text = """
                                Tag ID: ${tagContent.id}
                                Serial: ${uiState.serial}
                                Student: ${uiState.studentName}
                                Faculty: ${uiState.faculty}
                            """.trimIndent()
                        )
                    },
                    properties = DialogProperties(
                        dismissOnBackPress = false,
                        dismissOnClickOutside = false
                    )
                )
            }
        }
    )
}


@Preview(showBackground = false)
@Composable
fun PreviewNfcRegisterValid() {
    AttendanceTheme {
        NfcRegister(
            isScanning = false,
            uiState = NfcRegisterState(
                studentName = "Vlad Androne",
                serial = "LM123456",
                faculty = "MPT"
            ),
            onValueChanged = {},
            onScan = {},
            tagContent = null,
            onCancelAction = {},
            onSuccessAction = {},
            onSave = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewNfcRegisterInvalid() {
    AttendanceTheme {
        NfcRegister(
            isScanning = false,
            uiState = NfcRegisterState.getEmpty(),
            onValueChanged = {},
            onScan = {},
            tagContent = null,
            onCancelAction = {},
            onSuccessAction = {},
            onSave = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewNfcRegisterGotTag() {
    AttendanceTheme {
        NfcRegister(
            isScanning = false,
            uiState = NfcRegisterState(
                studentName = "Vlad Androne",
                serial = "LM123456",
                faculty = "MPT"
            ),
            onValueChanged = {},
            onScan = {},
            tagContent = TagContent(null),
            onCancelAction = {},
            onSuccessAction = {},
            onSave = {},
        )
    }
}