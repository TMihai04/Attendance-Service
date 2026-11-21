package com.orinj.attendance.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import com.orinj.attendance.R
import com.orinj.attendance.persistence.entity.AttendanceCount
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.ui.components.viewmodel.state.StudentMenuState
import com.orinj.attendance.ui.theme.AttendanceTheme

@Composable
fun StudentMenu(
    uiState: StudentMenuState,
    onValueChanged: (StudentMenuState) -> Unit,
    studentsByFaculty: Map<String, List<Student>>,
    studentAttendanceCounts: List<AttendanceCount>,
    onAddStudents: () -> Unit,
    isDialogOpen: Boolean,
    onOpenDialog: () -> Unit,
    onAcceptDialog: () -> Unit,
    onCancelDialog: () -> Unit,
) {
    Scaffold(
        modifier = Modifier.fillMaxSize(),
        floatingActionButton = {
            FloatingActionButton(
                onClick = onAddStudents,
            ) {
                Icon(
                    painter = painterResource(R.drawable.ic_add_button),
                    contentDescription = "Course add button"
                )
            }
        }, content = { paddingValues ->
            if (studentsByFaculty.isEmpty()) {
                EmptyDisplay(paddingValues)
            } else {
                val lazyState = rememberLazyListState()
                val density = LocalDensity.current

                val lastFaculty = studentsByFaculty.keys.last()
                var lastHeaderHeightDp by remember { mutableStateOf(0.dp) }

                BoxWithConstraints(
                    modifier = Modifier
                        .padding(paddingValues)
                        .fillMaxSize(),
                    contentAlignment = Alignment.TopCenter
                ) {
                    val constraintBoxScope = this
                    val viewportHeightDp = constraintBoxScope.maxHeight

                    LazyColumn(
                        modifier = Modifier
                            .fillMaxSize()
                            .background(Color.Black),
                        verticalArrangement = Arrangement.Top,
                        horizontalAlignment = Alignment.CenterHorizontally,
                        state = lazyState
                    ) {
                        studentsByFaculty.forEach { (faculty, students) ->
                            stickyHeader {
                                HorizontalFacultyDivider(
                                    faculty = faculty,
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .background(Color.DarkGray)
                                        .onSizeChanged {
                                            if (faculty == lastFaculty) {
                                                lastHeaderHeightDp = with(density) {
                                                    it.height.toDp()
                                                }
                                            }
                                        }
                                )
                            }

                            itemsIndexed(students) { index, student ->
                                if (faculty == lastFaculty && index == students.lastIndex) {
                                    Box(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .defaultMinSize(minHeight = viewportHeightDp - lastHeaderHeightDp)
                                    ) {
                                        Column {
                                            StudentEntry(
                                                uiState = uiState,
                                                student = student,
                                                onOpenDialog = onOpenDialog,
                                                onValueChanged = onValueChanged,
                                            )
                                            HorizontalDivider(color = Color.LightGray)
                                        }
                                    }
                                } else {
                                    StudentEntry(
                                        uiState = uiState,
                                        student = student,
                                        onOpenDialog = onOpenDialog,
                                        onValueChanged = onValueChanged,
                                    )
                                    HorizontalDivider(color = Color.LightGray)
                                }
                            }
                        }
                    }
                }
            }

            if (isDialogOpen) {
                BoxWithConstraints(
                    modifier = Modifier
                        .padding(paddingValues)
                        .fillMaxSize()
                ) {
                    val constraintBoxScope = this
                    val viewportHeightDp = constraintBoxScope.maxHeight

                    StudentDialog(
                        uiState = uiState,
                        studentAttendanceCounts = studentAttendanceCounts,
                        maxHeight = viewportHeightDp / 4,
                        onAcceptDialog = onAcceptDialog,
                        onCancelDialog = onCancelDialog,
                    )
                }
            }
        }
    )
}


@Composable
private fun StudentDialog(
    uiState: StudentMenuState,
    studentAttendanceCounts: List<AttendanceCount>,
    maxHeight: Dp,
    onAcceptDialog: () -> Unit,
    onCancelDialog: () -> Unit,
) {
    Dialog(onDismissRequest = {}) {
        Surface(
            shape = RoundedCornerShape(16.dp),
            color = MaterialTheme.colorScheme.surface,
        ) {
            Column(
                modifier = Modifier
                    .padding(15.dp)
                    .fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(
                    text = "Student details",
                    style = MaterialTheme.typography.headlineSmall
                )
                Spacer(Modifier.height(16.dp))

                OutlinedCard(
                    modifier = Modifier
                        .padding(horizontal = 5.dp)
                        .fillMaxWidth()
                ) {
                    val student: Student = uiState.student!!

                    Column(
                        modifier = Modifier
                            .padding(10.dp)
                            .fillMaxWidth(),
                        horizontalAlignment = Alignment.Start,
                    ) {
                        TextRowWide(
                            leftText = "Serial",
                            rightText = student.serial
                        )
                        TextRowWide(
                            leftText = "Name",
                            rightText = student.name
                        )
                        TextRowWide(
                            leftText = "Faculty",
                            rightText = student.faculty
                        )
                        HorizontalDivider(
                            modifier = Modifier
                                .padding(5.dp)
                                .fillMaxWidth()
                        )
                        if (studentAttendanceCounts.isEmpty()) {
                            TextRowWide(
                                leftText = "Attendances",
                                rightText = "---"
                            )
                        } else {
                            val studentAttendanceCountsBySubject = studentAttendanceCounts.groupBy { it.subject }
                            val lastSubject = studentAttendanceCountsBySubject.keys.last()

                            LazyColumn(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .heightIn(max = maxHeight)
                                    .weight(0.5f, false)
                            ) {
                                studentAttendanceCountsBySubject.forEach { (subject, attendanceCounts) ->
                                    item {
                                        Box(
                                            modifier = Modifier.fillMaxWidth(),
                                        ) {
                                            Text(
                                                text = subject,
                                                fontWeight = FontWeight.Bold
                                            )
                                        }
                                    }

                                    itemsIndexed(attendanceCounts) { index, attendanceCount ->
                                        if (attendanceCount.courseCount > 0) {
                                            TextRowWide(
                                                leftText = "Course",
                                                rightText = attendanceCount.courseCount.toString()
                                            )
                                        }
                                        if (attendanceCount.labCount > 0) {
                                            TextRowWide(
                                                leftText = "Lab",
                                                rightText = attendanceCount.labCount.toString()
                                            )
                                        }
                                        if (attendanceCount.seminarCount > 0) {
                                            TextRowWide(
                                                leftText = "Seminar",
                                                rightText = attendanceCount.seminarCount.toString()
                                            )
                                        }
                                        if (index == attendanceCounts.lastIndex && subject != lastSubject) {
                                            HorizontalDivider(
                                                modifier = Modifier
                                                    .padding(5.dp)
                                                    .fillMaxWidth(0.5f)
                                            )
                                        }
                                    }
                                }
                            }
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
                        enabled = false,
                        modifier = Modifier.padding(horizontal = 5.dp)
                    ) {
                        Text("Ok")
                    }
                }
            }
        }
    }
}


@Composable
private fun TextRowWide(
    leftText: String,
    rightText: String,
    textColor: Color = Color.Unspecified,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.Top,
    ) {
        Text(
            text = leftText,
            color = textColor,
            modifier = Modifier.padding(end = 10.dp)
        )
        Text(
            text = rightText,
            color = textColor,
            textAlign = TextAlign.End,
            modifier = Modifier.padding(start = 10.dp)
        )
    }
}


@Composable
private fun StudentEntry(
    uiState: StudentMenuState,
    student: Student,
    onOpenDialog: () -> Unit,
    onValueChanged: (StudentMenuState) -> Unit,
) {
    val backgroundColor = Color(0xFF001548)
    val textColor = Color.White

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .background(backgroundColor)
            .clickable(
                onClick = {
                    onValueChanged(uiState.copy(student = student))
                    onOpenDialog()
                },
            )
    ) {
        Column(
            modifier = Modifier
                .padding(horizontal = 10.dp, vertical = 5.dp)
                .fillMaxWidth()
        ) {
            TextRowWide(
                leftText = student.serial,
                rightText = student.name,
                textColor = textColor,
            )
        }
    }
}


@Composable
private fun HorizontalFacultyDivider(
    faculty: String,
    modifier: Modifier,
) {
    Box(
        modifier = modifier,
        contentAlignment = Alignment.CenterStart
    ) {
        Text(
            text = faculty,
            color = Color.White,
            modifier = Modifier.padding(10.dp)
        )
    }
}


@Composable
private fun EmptyDisplay(paddingValues: PaddingValues) {
    Box(
        modifier = Modifier
            .padding(paddingValues)
            .fillMaxSize()
            .background(Color.Black),
        contentAlignment = Alignment.Center
    ) {
        Text("Press  +  to add students", color = Color.White)
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewStudentMenuEmpty() {
    AttendanceTheme {
        StudentMenu(
            uiState = StudentMenuState.getEmpty(),
            onValueChanged = {},
            studentsByFaculty = emptyMap(),
            studentAttendanceCounts = emptyList(),
            onAddStudents = {},
            isDialogOpen = false,
            onOpenDialog = {},
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewStudentMenuWithEntries() {
    AttendanceTheme {
        StudentMenu(
            uiState = StudentMenuState.getEmpty(),
            onValueChanged = {},
            studentsByFaculty = mapOf(
                "AC" to listOf(
                    Student(
                        serial = "LM523",
                        name = "Vladrone",
                        faculty = "AC"
                    ),
                    Student(
                        serial = "LM666",
                        name = "Antonita",
                        faculty = "AC"
                    ),
                ),
                "ETC" to listOf(
                    Student(
                        serial = "TM123",
                        name = "Filipino",
                        faculty = "ETC"
                    ),
                )
            ),
            studentAttendanceCounts = emptyList(),
            onAddStudents = {},
            isDialogOpen = false,
            onOpenDialog = {},
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewStudentMenuDialogNoAttendances() {
    AttendanceTheme {
        StudentMenu(
            uiState = StudentMenuState(
                student = Student(
                    serial = "deadbeef",
                    name = "Banias x Iovinici",
                    faculty = "AC",
                )
            ),
            onValueChanged = {},
            studentsByFaculty = emptyMap(),
            studentAttendanceCounts = emptyList(),
            onAddStudents = {},
            isDialogOpen = true,
            onOpenDialog = {},
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewStudentMenuDialogWithAttendances() {
    AttendanceTheme {
        StudentMenu(
            uiState = StudentMenuState(
                student = Student(
                    serial = "deadbeef",
                    name = "Banias x Iovinici",
                    faculty = "AC",
                )
            ),
            onValueChanged = {},
            studentsByFaculty = emptyMap(),
            studentAttendanceCounts = listOf(
                AttendanceCount(
                    studentId = "deadbeef",
                    subject = "ER",
                    courseCount = 0,
                    labCount = 3,
                    seminarCount = 0
                ),
                AttendanceCount(
                    studentId = "deadbeef",
                    subject = "ASO",
                    courseCount = 5,
                    labCount = 2,
                    seminarCount = 0
                ),
                AttendanceCount(
                    studentId = "deadbeef",
                    subject = "MM",
                    courseCount = 2,
                    labCount = 0,
                    seminarCount = 5
                ),
            ),
            onAddStudents = {},
            isDialogOpen = true,
            onOpenDialog = {},
            onAcceptDialog = {},
            onCancelDialog = {},
        )
    }
}