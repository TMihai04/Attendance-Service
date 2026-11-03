package com.orinj.attendance.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CardColors
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.tag.TagContent
import com.orinj.attendance.ui.components.viewmodel.state.NfcAttendanceState
import com.orinj.attendance.ui.theme.AttendanceTheme
import com.orinj.attendance.utils.formatHoursToDay

@Composable
fun NfcAttendance(
    uiState: NfcAttendanceState,
    coursesWithActiveSessions: Map<Course, List<Session>>,
    isSelectorOpen: Boolean,
    onOpenSelector: () -> Unit,
    onValueChanged: (NfcAttendanceState) -> Unit,
    onScan: () -> Unit,
    isScanning: Boolean,
    cardWithStudent: Map<Card, Student>?,
    onAcceptDialog: () -> Unit,
    onCancelDialog: () -> Unit,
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
                        .weight(1f, false)
//                        .animateContentSize()
                ) {
                    Column(
                        modifier = Modifier
                            .padding(10.dp)
                            .fillMaxWidth()
                    ) {
                        OutlinedCard(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable(
                                    enabled = uiState.isValid && !isScanning,
                                    onClick = onOpenSelector,
                                )
                        ) {
                            Box(
                                modifier = Modifier
                                    .padding(10.dp)
                                    .fillMaxWidth(),
                                contentAlignment = Alignment.CenterStart
                            ) {
                                val displayText = if (uiState.isValid) {
                                    val weekParityDisplay = when (uiState.course!!.weekParity) {
                                        null -> "Every week"
                                        false -> "Even weeks"
                                        true -> "Odd weeks"
                                    }

                                    """
                                        Course: ${uiState.course!!.subject} | ${uiState.course!!.type}
                                        ${formatHoursToDay(uiState.course!!.startInHours)} - $weekParityDisplay
                                        Session active for ${uiState.session!!.durationInHours}h
                                    """.trimIndent()
                                } else {
                                    "No session selected"
                                }
                                Text(
                                    text = displayText,
                                    modifier = Modifier
                                        .fillMaxWidth(0.8f)
                                )
                            }
                        }
                        if (isSelectorOpen) {
                            // TODO: If no sessions are available either display a message or keep selector off by default
                            val lazyState = rememberLazyListState()

                            HorizontalDivider(
                                modifier = Modifier
                                    .padding(horizontal = 5.dp, vertical = 10.dp)
                                    .fillMaxWidth()
                            )
                            LazyColumn(
                                modifier = Modifier.fillMaxWidth(),
                                state = lazyState,
                                horizontalAlignment = Alignment.CenterHorizontally
                            ) {
                                coursesWithActiveSessions.forEach { (course, sessions) ->
                                    itemsIndexed(sessions) { index, session ->
                                        val isSelected = uiState.course == course && uiState.session == session

                                        SessionEntry(
                                            uiState = uiState,
                                            course = course,
                                            session = session,
                                            onValueChanged = onValueChanged,
                                            isSelected = isSelected,
                                        )
                                    }
                                }
                            }
                        }

                    }
                }
                Button(
                    onClick = onScan,
                    shape = MaterialTheme.shapes.medium,
                    enabled = uiState.isValid,
                    modifier = Modifier
                        .padding(start = 10.dp, end = 10.dp, bottom = 10.dp)
                        .fillMaxWidth(),
                ) {
                    Text(
                        text = if (isScanning) "Cancel" else "Acknowledge student"
                    )
                }

                if (cardWithStudent != null) {
                    AttendanceDialog(
                        cardWithStudent = cardWithStudent,
                        onAcceptDialog = onAcceptDialog,
                        onCancelDialog = onCancelDialog,
                    )
                }
            }
        }
    )
}


@Composable
private fun SessionEntry(
    uiState: NfcAttendanceState,
    course: Course,
    session: Session,
    onValueChanged: (NfcAttendanceState) -> Unit,
    isSelected: Boolean,
) {
    val cardColor = if (isSelected) {
        Color(0xFF103B00)
    } else {
        Color.DarkGray
    }
    val borderStroke = if (isSelected) {
        BorderStroke(1.dp, Color.LightGray)
    } else {
        BorderStroke(1.dp, Color.DarkGray)
    }

    OutlinedCard(
        modifier = Modifier
            .padding(bottom = 5.dp)
            .fillMaxWidth()
            .clickable(
                onClick = { onValueChanged(uiState.copy(
                    course = course,
                    session = session,
                )) },
            ),
        colors = CardColors(
            containerColor = cardColor,
            contentColor = Color.White,
            disabledContainerColor = Color.Unspecified,
            disabledContentColor = Color.Unspecified
        ),
        border = borderStroke
    ) {
        Box(
            modifier = Modifier
                .padding(10.dp)
                .fillMaxWidth(),
            contentAlignment = Alignment.CenterStart
        ) {
            val weekParityDisplay = when (course.weekParity) {
                null -> "Every week"
                false -> "Even weeks"
                true -> "Odd weeks"
            }

            Text(
                text = """
                    Course: ${course.subject} | ${course.type}
                    ${formatHoursToDay(course.startInHours)} - $weekParityDisplay
                    Session active for ${session.durationInHours}h
                """.trimIndent()
            )
        }
    }
}


@Composable
private fun AttendanceDialog(
    cardWithStudent: Map<Card, Student>,
    onAcceptDialog: () -> Unit,
    onCancelDialog: () -> Unit,
) {
    val bodyText = if (cardWithStudent.isEmpty()) {
        "No student registered for this card"
    } else {
        "Add attendance for this student?"
    }

    Dialog(onDismissRequest = {}) {
        Surface(
            shape = RoundedCornerShape(16.dp),
            color = MaterialTheme.colorScheme.surface
        ) {
            Column(
                modifier = Modifier
                    .padding(15.dp)
                    .fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(
                    text = "Card found",
                    style = MaterialTheme.typography.headlineSmall
                )
                Spacer(Modifier.height(16.dp))

                Text(text = bodyText)
                if (cardWithStudent.isNotEmpty()) {
                    val card: Card = cardWithStudent.keys.elementAt(0)
                    val student: Student = cardWithStudent[card]!!

                    Spacer(Modifier.height(16.dp))
                    OutlinedCard(
                        modifier = Modifier
                            .padding(horizontal = 5.dp)
                            .fillMaxWidth()
                    ) {
                        Column(
                            modifier = Modifier
                                .padding(10.dp)
                                .fillMaxWidth(),
                            horizontalAlignment = Alignment.Start,
                        ) {
                            TextRowWide(
                                textLeft = "Card",
                                textRight = card.rfid,
                            )
                            HorizontalDivider(
                                modifier = Modifier
                                    .padding(vertical = 5.dp)
                                    .fillMaxWidth()
                            )
                            TextRowWide(
                                textLeft = "Serial",
                                textRight = student.serial,
                            )
                            TextRowWide(
                                textLeft = "Name",
                                textRight = student.name,
                            )
                            TextRowWide(
                                textLeft = "Faculty",
                                textRight = student.faculty,
                            )
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.End
                ) {
                    Button(
                        onClick = onCancelDialog,
                        modifier = Modifier.padding(horizontal = 5.dp)
                    ) {
                        Text("Cancel")
                    }
                    Button(
                        onClick = onAcceptDialog,
                        enabled = cardWithStudent.isNotEmpty(),
                        modifier = Modifier.padding(horizontal = 5.dp)
                    ) {
                        Text("Add")
                    }
                }
            }
        }
    }
}


@Composable
private fun TextRowWide(
    textLeft: String,
    textRight: String,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.Top,
    ) {
        Text(
            text = textLeft,
            modifier = Modifier.padding(end = 15.dp)
        )
        Text(
            text = textRight,
            textAlign = TextAlign.End,
            modifier = Modifier.padding(start = 15.dp)
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewNfcAttendanceEmpty() {
    AttendanceTheme {
        NfcAttendance(
            uiState = NfcAttendanceState.getEmpty(),
            coursesWithActiveSessions = mapOf(
                Course(
                    id = "deadbeef",
                    subject = "Algebra",
                    type = "Laboratory",
                    room = "A203",
                    startInHours = 16,
                    duration = 2,
                    createdAt = 123456,
                    weekParity = null,
                ) to listOf(
                    Session(
                        id = "otherid",
                        courseId = "deadbeef",
                        durationInHours = 2,
                        expiresAt = 999999,
                        createdAt = 123456,
                    )
                ),
                Course(
                    id = "deadbeef2",
                    subject = "Algebra2",
                    type = "Laboratory2",
                    room = "B502",
                    startInHours = 40,
                    duration = 4,
                    createdAt = 234567,
                    weekParity = false,
                ) to listOf(
                    Session(
                        id = "otherid2",
                        courseId = "deadbeef2",
                        durationInHours = 4,
                        expiresAt = 999999,
                        createdAt = 234567,
                    )
                ),
            ),
            isSelectorOpen = true,
            onOpenSelector = {},
            onScan = {},
            isScanning = false,
            onValueChanged = {},
            cardWithStudent = null,
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewNfcAttendanceSelectedSession() {
    AttendanceTheme {
        NfcAttendance(
            uiState = NfcAttendanceState(
                session = Session(
                    id = "deadbeef",
                    courseId = "courseDead",
                    durationInHours = 2,
                    expiresAt = 123456
                ),
                course = Course(
                    id = "courseDead",
                    subject = "Algebruh",
                    type = "Lab",
                    room = "B502",
                    startInHours = 40,
                    duration = 2,
                    weekParity = true,
                )
            ),
            coursesWithActiveSessions = emptyMap(),
            isSelectorOpen = false,
            onOpenSelector = {},
            onScan = {},
            isScanning = false,
            onValueChanged = {},
            cardWithStudent = null,
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewNfcAttendanceSelectedSessionAndList() {
    AttendanceTheme {
        NfcAttendance(
            uiState = NfcAttendanceState(
                session = Session(
                    id = "otherid",
                    courseId = "deadbeef",
                    durationInHours = 2,
                    expiresAt = 999999,
                    createdAt = 123456,
                ),
                course = Course(
                    id = "deadbeef",
                    subject = "Algebra",
                    type = "Laboratory",
                    room = "A203",
                    startInHours = 16,
                    duration = 2,
                    createdAt = 123456,
                    weekParity = null,
                )
            ),
            coursesWithActiveSessions = mapOf(
                Course(
                    id = "deadbeef",
                    subject = "Algebra",
                    type = "Laboratory",
                    room = "A203",
                    startInHours = 16,
                    duration = 2,
                    createdAt = 123456,
                    weekParity = null,
                ) to listOf(
                    Session(
                        id = "otherid",
                        courseId = "deadbeef",
                        durationInHours = 2,
                        expiresAt = 999999,
                        createdAt = 123456,
                    )
                ),
                Course(
                    id = "deadbeef2",
                    subject = "Algebra2",
                    type = "Laboratory2",
                    room = "B502",
                    startInHours = 40,
                    duration = 4,
                    createdAt = 234567,
                    weekParity = false,
                ) to listOf(
                    Session(
                        id = "otherid2",
                        courseId = "deadbeef2",
                        durationInHours = 4,
                        expiresAt = 999999,
                        createdAt = 234567,
                    )
                ),
            ),
            isSelectorOpen = true,
            onOpenSelector = {},
            onScan = {},
            isScanning = false,
            onValueChanged = {},
            cardWithStudent = null,
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewNfcAttendanceScannedStudent() {
    AttendanceTheme {
        NfcAttendance(
            uiState = NfcAttendanceState(
                session = Session(
                    id = "deadbeef",
                    courseId = "courseDead",
                    durationInHours = 2,
                    expiresAt = 123456
                ),
                course = Course(
                    id = "courseDead",
                    subject = "Algebruh",
                    type = "Lab",
                    room = "B502",
                    startInHours = 40,
                    duration = 2,
                    weekParity = true,
                )
            ),
            coursesWithActiveSessions = emptyMap(),
            isSelectorOpen = false,
            onOpenSelector = {},
            onScan = {},
            isScanning = false,
            onValueChanged = {},
            cardWithStudent = mapOf(
                Card(
                    rfid = "deadbeef",
                    studentId = "student01",
                ) to Student(
                    serial = "student01",
                    name = "Vlad Androne",
                    faculty = "AC"
                )
            ),
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewNfcAttendanceScannedEmpty() {
    AttendanceTheme {
        NfcAttendance(
            uiState = NfcAttendanceState(
                session = Session(
                    id = "deadbeef",
                    courseId = "courseDead",
                    durationInHours = 2,
                    expiresAt = 123456
                ),
                course = Course(
                    id = "courseDead",
                    subject = "Algebruh",
                    type = "Lab",
                    room = "B502",
                    startInHours = 40,
                    duration = 2,
                    weekParity = true,
                )
            ),
            coursesWithActiveSessions = emptyMap(),
            isSelectorOpen = false,
            onOpenSelector = {},
            onScan = {},
            isScanning = false,
            onValueChanged = {},
            cardWithStudent = emptyMap(),
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}