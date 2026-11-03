package com.orinj.attendance.ui.components

import android.util.Log
import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonColors
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.core.text.isDigitsOnly
import com.orinj.attendance.R
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.ui.components.viewmodel.CourseScheduleViewModel
import com.orinj.attendance.ui.components.viewmodel.state.CourseScheduleState
import com.orinj.attendance.ui.theme.AttendanceTheme
import com.orinj.attendance.utils.formatHoursToDay
import java.time.DayOfWeek
import com.orinj.attendance.utils.lerp

@Composable
fun CourseSchedule(
    uiState: CourseScheduleState,
    courses: List<Course>,
    onOpenForm: () -> Unit,
    isInForm: Boolean,
    formPurpose: Int,
    onValueChanged: (CourseScheduleState) -> Unit,
    onAcceptForm: () -> Unit,
    onCancelForm: () -> Unit,
    onEditCourse: (Course) -> Unit,
    onDeleteCourse: (Course) -> Unit,
) {
    Scaffold(
        modifier = Modifier.fillMaxSize(),
        floatingActionButton = {
            FloatingActionButton(
                onClick = onOpenForm,
            ) {
                Icon(
                    painter = painterResource(R.drawable.ic_add_button),
                    contentDescription = "Course add button"
                )
            }
        }, content = { paddingValues ->
            if (courses.isEmpty()) {
                EmptyCoursesDisplay(paddingValues)
            } else {
                val lazyState = rememberLazyListState()
                val density = LocalDensity.current

                val coursesByDay = courses.groupBy { it.startInHours / 24 + 1 }
                val lastDay = coursesByDay.keys.last()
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
                        coursesByDay.forEach { (day, dayCourses) ->
                            stickyHeader {
                                HorizontalDayDivider(
                                    day = day,
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .background(Color.DarkGray)
                                        .onSizeChanged {
                                            if (day == lastDay) {
                                                lastHeaderHeightDp = with(density) {
                                                    it.height.toDp()
                                                }
                                            }
                                        }
                                )
                            }

                            itemsIndexed(dayCourses) { index, course ->
                                if (day == lastDay && index == dayCourses.lastIndex) {
                                    Box(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .defaultMinSize(minHeight = viewportHeightDp - lastHeaderHeightDp)
                                    ) {
                                        Column {
                                            CourseEntry(
                                                day = day,
                                                course = course,
                                                onEditCourse = onEditCourse,
                                                onDeleteCourse = onDeleteCourse,
                                            )
                                            HorizontalDivider(color = Color.LightGray)
                                        }
                                    }
                                } else {
                                    CourseEntry(
                                        day = day,
                                        course = course,
                                        onEditCourse = onEditCourse,
                                        onDeleteCourse = onDeleteCourse,
                                    )
                                    HorizontalDivider(color = Color.LightGray)
                                }
                            }
                        }
                    }
                }
            }

            if (isInForm) {
                CourseFormDialog(
                    uiState = uiState,
                    onValueChanged = onValueChanged,
                    onAcceptForm = onAcceptForm,
                    onCancelForm = onCancelForm,
                    purpose = formPurpose
                )
            }
        }
    )
}


@Composable
private fun EmptyCoursesDisplay(paddingValues: PaddingValues) {
    Box(
        modifier = Modifier
            .padding(paddingValues)
            .fillMaxSize()
            .background(Color.Black),
        contentAlignment = Alignment.Center
    ) {
        Text("Press  +  to add courses", color = Color.White)
    }
}


@Composable
private fun HorizontalDayDivider(
    day: Int,
    modifier: Modifier,
) {
    val title = if (day in 1..7) DayOfWeek.of(day).name else "Ready to invent a new day?"

    Box(
        modifier = modifier,
        contentAlignment = Alignment.CenterStart
    ) {
        Text(
            text = title,
            color = Color.White,
            modifier = Modifier.padding(10.dp)
        )
    }
}


@Composable
private fun CourseEntry(
    day: Int,
    course: Course,
    onEditCourse: (Course) -> Unit,
    onDeleteCourse: (Course) -> Unit,
) {
    val startColorValue = Color(0xFF008800)
    val endColorValue = Color(0xFF003300)
    val backgroundColor: Color = if (day in 1..7) {
        Color.lerp(startColorValue, endColorValue, day / 7f)
    } else {
        Color.LightGray
    }

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .background(backgroundColor)
    ) {
        Row(
            modifier = Modifier
                .padding(horizontal = 5.dp)
                .fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.Bottom
        ) {
            val weekParityDisplay = when (course.weekParity) {
                null -> "Every week"
                false -> "Even weeks"
                true -> "Odd weeks"
            }
            Text(
                text = """
                    Subject: ${course.subject}
                    Type: ${course.type}
                    Room: ${course.room}
                    Duration: ${course.duration}h
                    ${formatHoursToDay(course.startInHours)} - $weekParityDisplay
                """.trimIndent(),
                color = Color.White,
                modifier = Modifier
                    .padding(5.dp),
            )
            Row {
                IconButton(
                    onClick = { onEditCourse(course) },
                    shape = MaterialTheme.shapes.small,
                    colors = IconButtonColors(
                        containerColor = Color.Transparent,
                        contentColor = Color.Black,
                        disabledContainerColor = Color.Unspecified,
                        disabledContentColor = Color.Unspecified,
                    )
                ) {
                    Icon(painter = painterResource(R.drawable.ic_edit_button), "Edit course entry")
                }
                IconButton(
                    onClick = { onDeleteCourse(course) },
                    shape = MaterialTheme.shapes.small,
                    colors = IconButtonColors(
                        containerColor = Color(0xFF992222),
                        contentColor = Color.White,
                        disabledContainerColor = Color.Unspecified,
                        disabledContentColor = Color.Unspecified,
                    )
                ) {
                    Icon(painter = painterResource(R.drawable.ic_delete_button), "Delete course entry")
                }
            }
        }
    }
}


@Composable
private fun CourseFormDialog(
    uiState: CourseScheduleState,
    onValueChanged: (CourseScheduleState) -> Unit,
    onAcceptForm: () -> Unit,
    onCancelForm: () -> Unit,
    purpose: Int,
) {
    val title = when (purpose) {
        CourseScheduleViewModel.INSERT -> "Create new course"
        CourseScheduleViewModel.EDIT -> "Edit course details"
        CourseScheduleViewModel.DELETE -> "Delete course"
        else -> "Title (bug)"
    }
    val acceptText = when (purpose) {
        CourseScheduleViewModel.INSERT -> "Create"
        CourseScheduleViewModel.EDIT -> "Apply"
        CourseScheduleViewModel.DELETE -> "Delete"
        else -> "Confirm"
    }

    Dialog(onDismissRequest = {}) {
        Surface(
            shape = RoundedCornerShape(16.dp),
            color = MaterialTheme.colorScheme.surface
        ) {
            Column(
                modifier = Modifier
                    .padding(15.dp)
                    .fillMaxWidth()
            ) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.headlineSmall
                )
                Spacer(Modifier.height(16.dp))

                if (purpose == CourseScheduleViewModel.DELETE) {
                    Text("Are you sure you want to delete this course?")
                } else {
                    OutlinedTextField(
                        value = uiState.subject,
                        onValueChange = { onValueChanged(uiState.copy(subject = it)) },
                        enabled = true,
                        label = { Text("Subject*") },
                        placeholder = { Text("Robotics") },
                        singleLine = true,
                        modifier = Modifier
                            .padding(5.dp)
                            .fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = uiState.type,
                        onValueChange = { onValueChanged(uiState.copy(type = it)) },
                        enabled = true,
                        label = { Text("Type*") },
                        placeholder = { Text("Laboratory") },
                        singleLine = true,
                        modifier = Modifier
                            .padding(5.dp)
                            .fillMaxWidth(),
                    )
                    Row(
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        OutlinedTextField(
                            value = uiState.room,
                            onValueChange = { onValueChanged(uiState.copy(room = it)) },
                            enabled = true,
                            label = { Text("Room*") },
                            placeholder = { Text("B502") },
                            singleLine = true,
                            modifier = Modifier
                                .padding(5.dp)
                                .fillMaxWidth(0.5f),
                        )

                        var day by remember { // TODO: Make this a drop down for the user Monday -> Sunday
                            val remember = if (uiState.isDayValid()) uiState.day.toString() else ""
                            mutableStateOf(remember)
                        }
                        OutlinedTextField(
                            value = day,
                            onValueChange = {
                                if (it.length < 3 && (it.isDigitsOnly() || it.isEmpty()))
                                    day = it
                                if (day.isNotEmpty())
                                    onValueChanged(uiState.copy(day = day.toInt()))
                                else
                                    onValueChanged(uiState.copy(day = 0))
                            },
                            enabled = true,
                            label = { Text("Day*") },
                            placeholder = { Text("Monday") },
                            singleLine = true,
                            modifier = Modifier
                                .padding(5.dp)
                                .fillMaxWidth(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)
                        )
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        var hour by remember {
                            val remember =
                                if (uiState.isHourValid()) uiState.hour.toString() else ""
                            mutableStateOf(remember)
                        }
                        OutlinedTextField(
                            value = hour,
                            onValueChange = {
                                if (it.length < 3 && (it.isDigitsOnly() || it.isEmpty()))
                                    hour = it
                                if (hour.isNotEmpty())
                                    onValueChanged(uiState.copy(hour = hour.toInt()))
                                else
                                    onValueChanged(uiState.copy(hour = -1))
                            },
                            enabled = true,
                            label = { Text("Start hour*") },
                            placeholder = { Text("8") },
                            singleLine = true,
                            modifier = Modifier
                                .padding(5.dp)
                                .fillMaxWidth(0.5f),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)
                        )

                        var duration by remember {
                            val remember =
                                if (uiState.isDurationValid()) uiState.duration.toString() else ""
                            mutableStateOf(remember)
                        }
                        OutlinedTextField(
                            value = duration,
                            onValueChange = {
                                if (it.length < 3 && (it.isDigitsOnly() || it.isEmpty()))
                                    duration = it
                                if (duration.isNotEmpty())
                                    onValueChanged(uiState.copy(duration = duration.toInt()))
                                else
                                    onValueChanged(uiState.copy(duration = 0))
                            },
                            enabled = true,
                            label = { Text("Duration*") },
                            placeholder = { Text("2") },
                            singleLine = true,
                            modifier = Modifier
                                .padding(5.dp)
                                .fillMaxWidth(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)
                        )
                    }
                }
                var isPeriodic by remember { mutableStateOf(
                    value = uiState.weekParity != null
                ) }
                var weekParity by remember { mutableStateOf(
                    value = uiState.weekParity == true
                ) }
                Log.d("course", uiState.weekParity.toString())
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Row(
                        horizontalArrangement = Arrangement.Start,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(
                            checked = isPeriodic,
                            onCheckedChange = { isChecked ->
                                isPeriodic = isChecked
                                onValueChanged(uiState.copy(
                                    weekParity = if (isPeriodic) weekParity else null
                                ))
                            }
                        )
                        Text("Periodic")
                    }
                    Row(
                        horizontalArrangement = Arrangement.End,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        val displayText = when (weekParity) {
                            false if isPeriodic -> "Odd"
                            true if isPeriodic -> "Even"
                            else -> "ඞා"
                        }
                        Text(
                            text = displayText,
                            modifier = Modifier.padding(horizontal = 5.dp)
                        )
                        Switch(
                            checked = weekParity,
                            enabled = isPeriodic,
                            onCheckedChange = { isSwitched ->
                                weekParity = isSwitched
                                onValueChanged(uiState.copy(weekParity = weekParity))
                          },
                            modifier = Modifier.padding(horizontal = 5.dp)
                        )
                    }
                }
                Spacer(Modifier.height(16.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.End
                ) {
                    Button(
                        onClick = onCancelForm,
                        modifier = Modifier.padding(horizontal = 5.dp)
                    ) {
                        Text("Cancel")
                    }
                    Button(
                        onClick = onAcceptForm,
                        enabled = uiState.isValid,
                        modifier = Modifier.padding(horizontal = 5.dp)
                    ) {
                        Text(acceptText)
                    }
                }
            }
        }
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewCourseScheduleEmpty() {
    AttendanceTheme {
        CourseSchedule(
            uiState = CourseScheduleState.getEmpty(),
            courses = emptyList(),
            onOpenForm = {},
            isInForm = false,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onEditCourse = {},
            onDeleteCourse = {},
            formPurpose = CourseScheduleViewModel.INSERT,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewCourseScheduleSome() {
    AttendanceTheme {
        CourseSchedule(
            uiState = CourseScheduleState.getEmpty(),
            courses = listOf(
                Course(
                    id = "deadbeef0",
                    subject = "math",
                    type = "lab",
                    room = "A123",
                    startInHours = 32,
                    duration = 2,
                    createdAt = 123000,
                    weekParity = false,
                ),
                Course(
                    id = "deadbeef1",
                    subject = "English",
                    type = "lecture",
                    room = "B502",
                    startInHours = 52,
                    duration = 4,
                    createdAt = 123456,
                    weekParity = true,
                ),
            ),
            onOpenForm = {},
            isInForm = false,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onEditCourse = {},
            onDeleteCourse = {},
            formPurpose = CourseScheduleViewModel.INSERT,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewCourseScheduleFormEmpty() {
    AttendanceTheme {
        CourseSchedule(
            uiState = CourseScheduleState.getEmpty(),
            courses = emptyList(),
            onOpenForm = {},
            isInForm = true,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onEditCourse = {},
            onDeleteCourse = {},
            formPurpose = CourseScheduleViewModel.INSERT,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewCourseScheduleFormContent() {
    AttendanceTheme {
        CourseSchedule(
            uiState = CourseScheduleState(
                subject = "Algebra",
                type = "Lecture",
                room = "D1",
                day = 1,
                hour = 8,
                duration = 2,
                weekParity = false,
            ),
            courses = emptyList(),
            onOpenForm = {},
            isInForm = true,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onEditCourse = {},
            onDeleteCourse = {},
            formPurpose = CourseScheduleViewModel.INSERT,
        )
    }
}