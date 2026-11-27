package com.orinj.attendance.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonColors
import androidx.compose.material3.Card
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.orinj.attendance.ui.theme.AttendanceTheme


@Composable
fun MainMenu(
    onNfcRegister: () -> Unit,
    onNfcAttendance: () -> Unit,
    onCourseSchedule: () -> Unit,
    onAttendanceSession: () -> Unit,
    onStudentMenu: () -> Unit,
    onBleConnector: () -> Unit,
    isScannerEnabled: Boolean,
) {
    Scaffold(
        modifier = Modifier.fillMaxSize(),
        content = { paddingValues ->
            Column(
                modifier = Modifier
                    .padding(paddingValues)
                    .fillMaxSize()
                    .background(Color.Black),
                verticalArrangement = Arrangement.Top,
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .fillMaxHeight(0.3f),
                    contentAlignment = Alignment.Center
                ) {
                    Text("Main menu", color = Color.White)
                }
                HorizontalDivider(
                    modifier = Modifier
                        .padding(10.dp)
                        .fillMaxWidth(),
                    color = Color.White
                )
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .fillMaxHeight(),
                    horizontalAlignment = Alignment.CenterHorizontally
                ) {
                    val menuButtonModifier = Modifier
                        .padding(vertical = 2.dp, horizontal = 5.dp)
                        .fillMaxWidth()
                    val menuSectionModifier = Modifier
                        .padding(horizontal = 10.dp, vertical = 5.dp)
                        .fillMaxWidth()

                    MenuSection(
                        title = "Scanner",
                        buttons = mutableListOf(
                            @Composable {
                                MenuButton(
                                    onClick = onNfcRegister,
                                    text = "Register student",
                                    modifier = menuButtonModifier,
                                    enabled = isScannerEnabled,
                                )
                            },
                            @Composable {
                                MenuButton(
                                    onClick = onNfcAttendance,
                                    text = "Attendance",
                                    modifier = menuButtonModifier,
                                    enabled = isScannerEnabled,
                                )
                            },
                        ).let {
                            if (!isScannerEnabled) {
                                it.add(@Composable {
                                    Text(
                                        text = "Note: Feature requires first connect to central device",
                                        modifier = menuButtonModifier,
                                        style = MaterialTheme.typography.bodySmall
                                    )
                                })
                            }
                            it.toList()
                        },
                        modifier = menuSectionModifier
                    )
                    MenuSection(
                        title = "Management",
                        buttons = listOf(
                            {
                                MenuButton(
                                    onClick = onStudentMenu,
                                    text = "Student manager",
                                    modifier = menuButtonModifier
                                )
                            },
                            {
                                MenuButton(
                                    onClick = onAttendanceSession,
                                    text = "Session manager",
                                    modifier = menuButtonModifier
                                )
                            },
                            {
                                MenuButton(
                                    onClick = onCourseSchedule,
                                    text = "Classes",
                                    modifier = menuButtonModifier
                                )
                            },
                        ),
                        modifier = menuSectionModifier
                    )
                    MenuSection(
                        title = "Connectivity",
                        buttons = listOf(
                            {
                                MenuButton(
                                    onClick = onBleConnector,
                                    text = "Connection manager",
                                    modifier = menuButtonModifier
                                )
                            },
                        ),
                        modifier = menuSectionModifier
                    )
                }
            }
        }
    )
}


@Composable
private fun MenuButton(
    onClick: () -> Unit,
    text: String,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    Button(
        shape = MaterialTheme.shapes.small,
        colors = ButtonColors(
            containerColor = Color(0xFF16574E),
            contentColor = Color.Unspecified,
            disabledContainerColor = Color.Unspecified,
            disabledContentColor = Color.Unspecified,
        ),
        onClick = onClick,
        enabled = enabled,
        modifier = modifier,
    ) {
        Text(text, color = Color.White)
    }
}


@Composable
private fun MenuSection(
    title: String,
    buttons: List<@Composable () -> Unit>,
    modifier: Modifier = Modifier
) {
    Card(
        modifier = modifier,
    ) {
        Column(
            modifier = Modifier
                .padding(10.dp)
                .fillMaxWidth(),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Box(modifier = Modifier.fillMaxWidth()) { Text(title) }
            HorizontalDivider(
                modifier = Modifier
                    .padding(5.dp)
                    .fillMaxWidth(),
                color = Color.DarkGray
            )
            for (i in buttons.indices step 2) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    val fraction = if (i + 1 < buttons.size) 0.5f else 1f
                    Box(modifier = Modifier.fillMaxWidth(fraction)) { buttons[i]() }
                    if (i + 1 < buttons.size) {
                        Box(modifier = Modifier.fillMaxWidth()) { buttons[i + 1]() }
                    }
                }
            }
        }
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewMainMenuScannerEnabled() {
    AttendanceTheme {
        MainMenu(
            onNfcRegister = {},
            onNfcAttendance = {},
            onCourseSchedule = {},
            onAttendanceSession = {},
            onStudentMenu = {},
            onBleConnector = {},
            isScannerEnabled = true,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewMainMenuScannerDisabled() {
    AttendanceTheme {
        MainMenu(
            onNfcRegister = {},
            onNfcAttendance = {},
            onCourseSchedule = {},
            onAttendanceSession = {},
            onStudentMenu = {},
            onBleConnector = {},
            isScannerEnabled = false,
        )
    }
}