package com.orinj.attendance.ui.components

import android.util.Log
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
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
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonColors
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarColors
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.core.text.isDigitsOnly
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.orinj.attendance.R
import com.orinj.attendance.persistence.entity.Course
import com.orinj.attendance.persistence.entity.Session
import com.orinj.attendance.ui.components.viewmodel.state.AttendanceSessionState
import com.orinj.attendance.ui.theme.AttendanceTheme
import androidx.compose.ui.unit.Dp
import com.orinj.attendance.utils.formatHoursToDay
import com.orinj.attendance.utils.formatSecondsToHours
import com.orinj.attendance.utils.formatSecondsToDate

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AttendanceSession(
    uiState: AttendanceSessionState,
    coursesWithActiveSessions: Map<Course, List<Session>>,
    coursesWithExpiredSessions: Map<Course, List<Session>>,
    coursesAll: List<Course>,
    onOpenForm: () -> Unit,
    isInForm: Boolean,
    onValueChanged: (AttendanceSessionState) -> Unit,
    onAcceptForm: () -> Unit,
    onCancelForm: () -> Unit,
    onTerminateSession: (Session) -> Unit,
    utcNow: Long,
    showActiveOnly: Boolean = false
) {
    var showActiveOnly by remember { mutableStateOf(showActiveOnly) }

    Scaffold(
        modifier = Modifier.fillMaxSize(),
        topBar = {
            TopAppBar(
                title = {

                },
                actions = {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Switch(
                            checked = showActiveOnly,
                            onCheckedChange = { showActiveOnly = !showActiveOnly },
                            modifier = Modifier.padding(horizontal = 10.dp)
                        )
                        Text(
                            text = "Show active only",
                            color = Color.White
                        )
                    }
                },
                colors = TopAppBarColors(
                    containerColor = Color.DarkGray,
                    scrolledContainerColor = Color.Unspecified,
                    navigationIconContentColor = Color.Unspecified,
                    titleContentColor = Color.Unspecified,
                    actionIconContentColor = Color.Unspecified,
                    subtitleContentColor = Color.Unspecified
                )
            )
        }, floatingActionButton = {
            FloatingActionButton(
                onClick = onOpenForm
            ) {
                Icon(
                    painter = painterResource(R.drawable.ic_add_button),
                    contentDescription = "Session add button"
                )
            }
        }, content = { paddingValues ->
            val isDisplayEmpty = coursesWithActiveSessions.isEmpty() && (showActiveOnly || coursesWithExpiredSessions.isEmpty())

            if (isDisplayEmpty) {
                EmptySessionsDisplay(paddingValues)
            } else {
                val lazyState = rememberLazyListState()

                LazyColumn(
                    modifier = Modifier
                        .padding(paddingValues)
                        .fillMaxSize()
                        .background(Color.Black),
                    verticalArrangement = Arrangement.Top,
                    horizontalAlignment = Alignment.CenterHorizontally,
                    state = lazyState
                ) {
                    // Display active sessions
                    coursesWithActiveSessions.forEach { (course, sessions) ->
                        itemsIndexed(sessions) { index, session ->
                            HorizontalDivider(
                                modifier = Modifier.fillMaxWidth(),
                                color = Color.White
                            )
                            SessionEntry(
                                course = course,
                                session = session,
                                utcNow = utcNow,
                                onTerminateSession = onTerminateSession,
                            )
                        }
                    }

                    // Display expired sessions
                    if (!showActiveOnly) {
                        coursesWithExpiredSessions.forEach { (course, sessions) ->
                            itemsIndexed(sessions) { index, session ->
                                HorizontalDivider(
                                    modifier = Modifier.fillMaxWidth(),
                                    color = Color.White
                                )
                                SessionEntry(
                                    course = course,
                                    session = session,
                                    utcNow = utcNow,
                                    onTerminateSession = {},
                                )
                            }
                        }
                    }

                    item {
                        HorizontalDivider(
                            modifier = Modifier.fillMaxWidth(),
                            color = Color.White
                        )
                    }
                }
            }

            if (isInForm) {
                BoxWithConstraints(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center
                ) {
                    val constraintBoxScope = this
                    val viewportHeightDp = constraintBoxScope.maxHeight

                    SessionFormDialog(
                        uiState = uiState,
                        onValueChanged = onValueChanged,
                        onAcceptForm = onAcceptForm,
                        onCancelForm = onCancelForm,
                        courses = coursesAll,
                        dialogHeight = viewportHeightDp / 2,
                    )
                }
            }
        }
    )
}


@Composable
private fun EmptySessionsDisplay(paddingValues: PaddingValues) {
    Box(
        modifier = Modifier
            .padding(paddingValues)
            .fillMaxSize()
            .background(Color.Black),
        contentAlignment = Alignment.Center
    ) {
        Text("Click  +  to add sessions", color = Color.White)
    }
}


@Composable
private fun SessionEntry(
    course: Course,
    session: Session,
    utcNow: Long,
    onTerminateSession: (Session) -> Unit,
) {
    val isActive = session.expiresAt > utcNow
    val containerColor = if (isActive) Color(0xFF004607) else Color.DarkGray

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .background(containerColor)
    ) {
        Column(
            modifier = Modifier
                .padding(horizontal = 5.dp)
                .fillMaxWidth(),
            horizontalAlignment = Alignment.Start,
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            val expiresIn = session.expiresAt - utcNow
            val liveExpiryText = if (expiresIn > 0) {
                "Expires in ${formatSecondsToHours(expiresIn)}"
            } else {
                "Lasted ${session.durationInHours}h"
            }
            val weekParityDisplay = when (course.weekParity) {
                null -> "Every week"
                false -> "Even weeks"
                true -> "Odd weeks"
            }

            Text(
                text = """
                    Course: ${course.subject} | ${course.type}
                    ${formatHoursToDay(course.startInHours)} - $weekParityDisplay
                    
                    $liveExpiryText
                    Created at ${formatSecondsToDate(session.createdAt)}
                """.trimIndent(),
                color = Color.White,
                modifier = Modifier.padding(5.dp)
            ) // TODO: Format `createdAt` as date string
            if (isActive) {
                Box(
                    modifier = Modifier.fillMaxWidth(),
                    contentAlignment = Alignment.CenterEnd
                ) {
                    Button(
                        onClick = { onTerminateSession(session) },
                        colors = ButtonColors(
                            containerColor = Color(0xFF992222),
                            contentColor = Color.White,
                            disabledContainerColor = Color.Unspecified,
                            disabledContentColor = Color.Unspecified,
                        )
                    ) {
                        Text("Terminate")
                    }
                }
            }
        }
    }
}


@Composable
private fun SessionFormDialog(
    uiState: AttendanceSessionState,
    onValueChanged: (AttendanceSessionState) -> Unit,
    onAcceptForm: () -> Unit,
    onCancelForm: () -> Unit,
    courses: List<Course>,
    dialogHeight: Dp,
) {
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
                    text = "Create a session",
                    style = MaterialTheme.typography.headlineSmall
                )
                Spacer(Modifier.height(16.dp))

                SessionFormNavigator(
                    uiState = uiState,
                    onValueChanged = onValueChanged,
                    courses = courses,
                    dialogHeight = dialogHeight,
                )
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
                        Text("Create")
                    }
                }
            }
        }
    }
}


@Composable
private fun SessionFormNavigator(
    uiState: AttendanceSessionState,
    onValueChanged: (AttendanceSessionState) -> Unit,
    courses: List<Course>,
    dialogHeight: Dp,
) {
    val formNav = rememberNavController()
    var targetCourse by remember { mutableStateOf<Course?>(null) }

    val chooseCourseRoute = "ChooseCourseRoute"
    val chooseDurationRoute = "ChooseDurationRoute"

    if (courses.isEmpty()) {
        Box(
            modifier = Modifier.fillMaxWidth(),
            contentAlignment = Alignment.Center
        ) {
            Text("No courses available")
        }
        return // Maybe not a good idea to use `return` instead of `else` ... ?
    }

    NavHost(
        navController = formNav,
        startDestination = chooseCourseRoute,
        modifier = Modifier.height(dialogHeight)
    ) {
        composable(chooseCourseRoute) {
            LazyColumn(
                modifier = Modifier.fillMaxWidth()
            ) {
                itemsIndexed(courses) { index, course ->
                    HorizontalDivider(
                        modifier = Modifier
                            .padding(horizontal = 5.dp, vertical = 5.dp)
                            .fillMaxWidth()
                    )
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable(
                                onClick = {
                                    targetCourse = course
                                    formNav.navigate(chooseDurationRoute)
                                }
                            ),
                        contentAlignment = Alignment.CenterStart
                    ) {
                        val weekParityDisplay = when (course.weekParity) {
                            null -> "Every week"
                            false -> "Even weeks"
                            true -> "Odd weeks"
                        }

                        Text(
                            text = """
                                ${course.subject} | ${course.type} ${course.duration}h
                                Room: ${course.room}
                                ${formatHoursToDay(course.startInHours)} - $weekParityDisplay
                            """.trimIndent(),
                            modifier = Modifier.padding(5.dp)) // TODO: Format `startInHours` as datetime string
                    }
                    if (index == courses.lastIndex) {
                        HorizontalDivider(
                            modifier = Modifier
                                .padding(horizontal = 10.dp, vertical = 5.dp)
                                .fillMaxWidth()
                        )
                    }
                }
            }
        }

        composable(chooseDurationRoute) {
            onValueChanged(uiState.copy(course = targetCourse))
            Log.d("clickable", uiState.toString())

            Column(
                modifier = Modifier
                    .fillMaxWidth()
            ) {
                HorizontalDivider(
                    modifier = Modifier
                        .padding(horizontal = 10.dp, vertical = 5.dp)
                        .fillMaxWidth()
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Box(
                        modifier = Modifier.fillMaxWidth(0.8f),
                        contentAlignment = Alignment.CenterStart
                    ) {
                        val weekParityDisplay = when (targetCourse!!.weekParity) {
                            null -> "Every week"
                            false -> "Even weeks"
                            true -> "Odd weeks"
                        }

                        Text(
                            text = """
                                ${targetCourse!!.subject} | ${targetCourse!!.type} ${targetCourse!!.duration}h
                                Room: ${targetCourse!!.room}
                                ${formatHoursToDay(targetCourse!!.startInHours)} - $weekParityDisplay
                            """.trimIndent(),
                            modifier = Modifier.padding(5.dp)) // TODO: Format `startInHours` as datetime string
                    }
                    IconButton(
                        onClick = { formNav.popBackStack() },
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Icon(painter = painterResource(R.drawable.ic_arrow_left), "Return to course select")
                    }
                }
                HorizontalDivider(
                    modifier = Modifier
                        .padding(horizontal = 10.dp, vertical = 5.dp)
                        .fillMaxWidth()
                )
                var duration by remember {
                    val remember =
                        if (uiState.isDurationValid()) uiState.durationInHours.toString() else ""
                    mutableStateOf(remember)
                }
                OutlinedTextField(
                    value = duration,
                    onValueChange = {
                        if (it.length < 3 && (it.isDigitsOnly() || it.isEmpty()))
                            duration = it
                        if (duration.isNotEmpty())
                            onValueChanged(uiState.copy(durationInHours = duration.toInt()))
                        else
                            onValueChanged(uiState.copy(durationInHours = 0))
                    },
                    enabled = true,
                    label = { Text("Duration*") },
                    placeholder = { Text("2") },
                    singleLine = true,
                    modifier = Modifier
                        .padding(5.dp)
                        .fillMaxWidth(0.5f),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)
                )
            }
        }
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewAttendanceSessionEmpty() {
    AttendanceTheme {
        AttendanceSession(
            uiState = AttendanceSessionState.getEmpty(),
            coursesWithActiveSessions = emptyMap(),
            coursesWithExpiredSessions = emptyMap(),
            coursesAll = emptyList(),
            onOpenForm = {},
            isInForm = false,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onTerminateSession = {},
            utcNow = 0,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewAttendanceSessionContent() {
    AttendanceTheme {
        AttendanceSession(
            uiState = AttendanceSessionState.getEmpty(),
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
                )
            ),
            coursesWithExpiredSessions = mapOf(
                Course(
                    id = "deadbeef2",
                    subject = "Algebra2",
                    type = "Laboratory2",
                    room = "2A203",
                    startInHours = 16,
                    duration = 2,
                    createdAt = 123456,
                    weekParity = true,
                ) to listOf(
                    Session(
                        id = "otherid2",
                        courseId = "deadbeef2",
                        durationInHours = 2,
                        expiresAt = 222222,
                        createdAt = 123456,
                    )
                )
            ),
            coursesAll = emptyList(),
            onOpenForm = {},
            isInForm = false,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onTerminateSession = {},
            utcNow = 444444
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewAttendanceSessionContentFilterExpired() {
    AttendanceTheme {
        AttendanceSession(
            uiState = AttendanceSessionState.getEmpty(),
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
                )
            ),
            coursesWithExpiredSessions = mapOf(
                Course(
                    id = "deadbeef2",
                    subject = "Algebra2",
                    type = "Laboratory2",
                    room = "2A203",
                    startInHours = 16,
                    duration = 2,
                    createdAt = 123456,
                    weekParity = true,
                ) to listOf(
                    Session(
                        id = "otherid2",
                        courseId = "deadbeef2",
                        durationInHours = 2,
                        expiresAt = 222222,
                        createdAt = 123456,
                    )
                )
            ),
            coursesAll = emptyList(),
            onOpenForm = {},
            isInForm = false,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onTerminateSession = {},
            utcNow = 444444,
            showActiveOnly = true
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewAttendanceSessionFormNoCourses() {
    AttendanceTheme {
        AttendanceSession(
            uiState = AttendanceSessionState.getEmpty(),
            coursesWithActiveSessions = emptyMap(),
            coursesWithExpiredSessions = emptyMap(),
            coursesAll = emptyList(),
            onOpenForm = {},
            isInForm = true,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onTerminateSession = {},
            utcNow = 0,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewAttendanceSessionFormEmpty() {
    AttendanceTheme {
        AttendanceSession(
            uiState = AttendanceSessionState.getEmpty(),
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
                )
            ),
            coursesWithExpiredSessions = mapOf(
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
                        id = "otherid3",
                        courseId = "deadbeef3",
                        durationInHours = 2,
                        expiresAt = 999999,
                        createdAt = 123456,
                    )
                ),
                Course(
                    id = "deadbeef2",
                    subject = "Algebra2",
                    type = "Laboratory2",
                    room = "2A203",
                    startInHours = 16,
                    duration = 2,
                    createdAt = 123456,
                    weekParity = null,
                ) to listOf(
                    Session(
                        id = "otherid2",
                        courseId = "deadbeef2",
                        durationInHours = 2,
                        expiresAt = 222222,
                        createdAt = 123456,
                    )
                )
            ),
            coursesAll = listOf(
                Course(
                    id = "deadbeef",
                    subject = "Algebra",
                    type = "Laboratory",
                    room = "A203",
                    startInHours = 16,
                    duration = 2,
                    createdAt = 123456,
                    weekParity = null,
                ),
                Course(
                    id = "deadbeef2",
                    subject = "Algebra2",
                    type = "Laboratory2",
                    room = "A204",
                    startInHours = 16,
                    duration = 2,
                    createdAt = 123456,
                    weekParity = null,
                )
            ),
            onOpenForm = {},
            isInForm = true,
            onValueChanged = {},
            onAcceptForm = {},
            onCancelForm = {},
            onTerminateSession = {},
            utcNow = 444444,
        )
    }
}