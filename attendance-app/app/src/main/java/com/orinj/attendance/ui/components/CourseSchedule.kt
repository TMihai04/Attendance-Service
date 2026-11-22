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
import com.orinj.attendance.ui.theme.AttendanceTheme
import com.orinj.attendance.utils.formatHoursToDay
import java.time.DayOfWeek
import com.orinj.attendance.utils.lerp

@Composable
fun CourseSchedule(
    courses: List<Course>,
) {
    Scaffold(
        modifier = Modifier.fillMaxSize(),
        content = { paddingValues ->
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
                                            )
                                            HorizontalDivider(color = Color.LightGray)
                                        }
                                    }
                                } else {
                                    CourseEntry(
                                        day = day,
                                        course = course,
                                    )
                                    HorizontalDivider(color = Color.LightGray)
                                }
                            }
                        }
                    }
                }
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
        Text("Sync with central for entries", color = Color.White)
    }
}


@Composable
private fun HorizontalDayDivider(
    day: Int,
    modifier: Modifier,
) {
    val title = if (day in 1..7) DayOfWeek.of(day).name else "Ready to invent a new day?"

    Box( // TODO: Swap this for an `OutlinedCard`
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
) {
    val startColorValue = Color(0xFF008800)
    val endColorValue = Color(0xFF003300)
    val backgroundColor: Color = if (day in 1..7) {
        Color.lerp(startColorValue, endColorValue, day / 7f)
    } else {
        Color.LightGray
    }

    Box( // TODO: Swap this with an `OutlinedCard`
        modifier = Modifier
            .fillMaxWidth()
            .background(backgroundColor)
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
                .padding(10.dp),
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewCourseScheduleEmpty() {
    AttendanceTheme {
        CourseSchedule(
            courses = emptyList(),
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewCourseScheduleSome() {
    AttendanceTheme {
        CourseSchedule(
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
        )
    }
}