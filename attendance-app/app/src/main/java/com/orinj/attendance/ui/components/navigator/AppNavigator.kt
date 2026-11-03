package com.orinj.attendance.ui.components.navigator

import android.util.Log
import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.asIntState
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.orinj.attendance.persistence.DataRepository
import com.orinj.attendance.persistence.LocalDatabase
import com.orinj.attendance.persistence.OfflineDataRepository
import com.orinj.attendance.persistence.entity.Card
import com.orinj.attendance.persistence.entity.Student
import com.orinj.attendance.ui.components.AttendanceSession
import com.orinj.attendance.ui.components.CourseSchedule
import com.orinj.attendance.ui.components.MainMenu
import com.orinj.attendance.ui.components.NfcAttendance
import com.orinj.attendance.ui.components.NfcRegister
import com.orinj.attendance.ui.components.StudentMenu
import com.orinj.attendance.ui.components.viewmodel.AttendanceSessionViewModel
import com.orinj.attendance.ui.components.viewmodel.CourseScheduleViewModel
import com.orinj.attendance.ui.components.viewmodel.NfcAttendanceViewModel
import com.orinj.attendance.ui.components.viewmodel.NfcRegisterViewModel
import com.orinj.attendance.ui.components.viewmodel.NfcViewModel
import com.orinj.attendance.ui.components.viewmodel.StudentMenuViewModel
import com.orinj.attendance.utils.getActivityOrNull
import com.orinj.attendance.utils.getUtcNow
import com.orinj.attendance.utils.makeToast
import com.orinj.attendance.utils.toEntity
import com.orinj.attendance.utils.toState
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.launch

@Composable
fun AppNavigator(
    modifier: Modifier = Modifier
) {
    val navController = rememberNavController()

    val context = LocalContext.current.getActivityOrNull()!!
    val activity = context as ComponentActivity

    val dataRepository: DataRepository by lazy {
        val db = LocalDatabase.getDatabase(context)
        OfflineDataRepository(
            db.cardDao(),
            db.studentDao(),
            db.attendanceDao(),
            db.courseDao(),
            db.sessionDao(),
            db.attendanceCountDao()
        )
    }

    NavHost(
        navController = navController,
        startDestination = MainMenuRoute,
        modifier = modifier
    ) {
        composable<MainMenuRoute> {
            MainMenu(
                onNfcRegister = { navController.navigate(NfcRegisterRoute) },
                onNfcAttendance = { navController.navigate(NfcAttendanceRoute) },
                onCourseSchedule = { navController.navigate(CourseScheduleRoute) },
                onAttendanceSession = { navController.navigate(AttendanceSessionRoute) },
                onStudentMenu = { navController.navigate(StudentMenuRoute) }
            )
        }

        composable<NfcRegisterRoute> {
            val nfcViewModel: NfcViewModel = viewModel(viewModelStoreOwner = activity)
            val isScanning by nfcViewModel.isScanning.collectAsState()
            val tagContent by nfcViewModel.tagContent.collectAsState()

            val registerViewModel: NfcRegisterViewModel = viewModel(viewModelStoreOwner = activity)
            val uiState by registerViewModel.uiState.collectAsState()

            val coroutineScope = rememberCoroutineScope()

            DisposableEffect(Unit) {
                onDispose {
                    nfcViewModel.resetModel()
                    registerViewModel.resetState()
                }
            }

            NfcRegister(
                isScanning = isScanning,
                uiState = uiState,
                onValueChanged = registerViewModel::updateState,
                onScan = nfcViewModel::toggleScanning,
                tagContent = tagContent,
                onCancelAction = {
                    nfcViewModel.resetContent()
                },
                onSuccessAction = {
                    nfcViewModel.resetModel()
                    registerViewModel.resetState()
                },
                onSave = {
                    coroutineScope.launch {
                        val result = dataRepository.insertStudentAndCard(
                            student = uiState.toEntity(),
                            card = Card(
                                rfid = tagContent!!.id,
                                studentId = uiState.serial
                            )
                        )
                        if (result == -1L) {
                            makeToast(context, "Student with this card already registered")
                        }
                    }
                }
            )
        }

        composable<NfcAttendanceRoute> {
            val nfcViewModel: NfcViewModel = viewModel(viewModelStoreOwner = activity)
            val isScanning by nfcViewModel.isScanning.collectAsState()
            val tagContent by nfcViewModel.tagContent.collectAsState()

            val attendanceViewModel: NfcAttendanceViewModel = viewModel(viewModelStoreOwner = activity)
            val uiState by attendanceViewModel.uiState.collectAsState()
            val isSelectorOpen by attendanceViewModel.isSelectorOpen.collectAsState()

            val coroutineScope = rememberCoroutineScope()
            val coursesWithActiveSessions by remember {
                dataRepository.getCourseWithActiveSessions(getUtcNow())
            }.collectAsState(emptyMap())
            val cardWithStudent: Map<Card, Student>? by remember(tagContent?.id) {
                tagContent?.let {
                    dataRepository.getCardWithStudent(it.id)
                } ?: flowOf(null)
            }.collectAsState(null)
            Log.d("android-nfc", cardWithStudent.toString())

            DisposableEffect(Unit) {
                onDispose {
                    nfcViewModel.resetModel()
                    attendanceViewModel.resetModel()
                }
            }

            NfcAttendance(
                uiState = uiState,
                coursesWithActiveSessions = coursesWithActiveSessions,
                isSelectorOpen = isSelectorOpen,
                onOpenSelector = { attendanceViewModel.setSelectorState(true) },
                onValueChanged = { newState ->
                    attendanceViewModel.updateState(newState)
                    attendanceViewModel.setSelectorState(false)
                },
                onScan = nfcViewModel::toggleScanning,
                isScanning = isScanning,
                cardWithStudent = cardWithStudent,
                onAcceptDialog = {
                    if (cardWithStudent != null && (cardWithStudent as Map<out Any?, Any?>).isNotEmpty()) {
                        val card: Card = cardWithStudent!!.keys.elementAt(0)
                        val student: Student = cardWithStudent!![card]!!
                        coroutineScope.launch {
                            val result = dataRepository.insertAttendance(uiState.toEntity(student))
                            if (result == -1L) {
                                makeToast(context, "Student already attended this session")
                            }
                        }
                    }
                    nfcViewModel.resetModel()
                },
                onCancelDialog = {
                    nfcViewModel.resetModel()
                },
            )
        }

        composable<CourseScheduleRoute> {
            val courseViewModel: CourseScheduleViewModel = viewModel(viewModelStoreOwner = activity)
            val uiState by courseViewModel.uiState.collectAsState()
            val isInForm by courseViewModel.isInForm.collectAsState()
            val formPurpose by courseViewModel.formPurpose.asIntState()
            val target by courseViewModel.targetCourse.collectAsState()

            val coroutineScope = rememberCoroutineScope()
            val courses by remember {
                dataRepository.getAllCourses()
            }.collectAsState(emptyList())

            DisposableEffect(Unit) {
                onDispose {
                    courseViewModel.resetModel()
                }
            }

            CourseSchedule(
                uiState = uiState,
                courses = courses,
                onOpenForm = { courseViewModel.setFormState(true) },
                isInForm = isInForm,
                formPurpose = formPurpose,
                onValueChanged = courseViewModel::updateState,
                onAcceptForm = {
                    when (formPurpose) {
                        CourseScheduleViewModel.INSERT -> coroutineScope.launch { dataRepository.insertCourse(uiState.toEntity()) }
                        CourseScheduleViewModel.EDIT -> coroutineScope.launch { dataRepository.updateCourse(uiState.toEntity(target!!.id)) }
                        CourseScheduleViewModel.DELETE -> coroutineScope.launch { dataRepository.deleteCourse(target!!) }
                    }
                    courseViewModel.resetModel()
                },
                onCancelForm = courseViewModel::resetModel,
                onEditCourse = { course ->
                    courseViewModel.setFormState(true)
                    courseViewModel.setFormPurpose(CourseScheduleViewModel.EDIT)
                    courseViewModel.updateState(course.toState())
                    courseViewModel.setTarget(course)
                },
                onDeleteCourse = { course ->
                    courseViewModel.setFormState(true)
                    courseViewModel.setFormPurpose(CourseScheduleViewModel.DELETE)
                    courseViewModel.updateState(course.toState())
                    courseViewModel.setTarget(course)
                },
            )
        }

        composable<AttendanceSessionRoute> {
            val sessionVewModel: AttendanceSessionViewModel = viewModel(viewModelStoreOwner = activity)
            val uiState by sessionVewModel.uiState.collectAsState()
            val isInForm by sessionVewModel.isInForm.collectAsState()
            val utcNow by sessionVewModel.timer.collectAsState(getUtcNow())

            val coroutineScope = rememberCoroutineScope()
            val coursesWithActiveSessions by remember {
                dataRepository.getCourseWithActiveSessions(getUtcNow())
            }.collectAsState(emptyMap())
            val coursesWithExpiredSessions by remember {
                dataRepository.getCourseWithExpiredSessions(getUtcNow())
            }.collectAsState(emptyMap())
            val coursesAll by remember {
                dataRepository.getAllCourses()
            }.collectAsState(emptyList())

            DisposableEffect(Unit) {
                onDispose {
                    sessionVewModel.resetModel()
                }
            }

            AttendanceSession(
                uiState = uiState,
                coursesWithActiveSessions = coursesWithActiveSessions,
                coursesWithExpiredSessions = coursesWithExpiredSessions,
                coursesAll = coursesAll,
                onOpenForm = { sessionVewModel.setFormState(true) },
                isInForm = isInForm,
                onValueChanged = sessionVewModel::updateState,
                onAcceptForm = {
                    coroutineScope.launch { dataRepository.insertSession(uiState.toEntity()) }
                    sessionVewModel.resetModel()
                },
                onCancelForm = sessionVewModel::resetModel,
                onTerminateSession = { session ->
                    session.expiresAt = session.createdAt
                    coroutineScope.launch { dataRepository.updateSession(session) }
                },
                utcNow = utcNow,
            )
        }

        composable<StudentMenuRoute> {
            val studentMenuViewModel: StudentMenuViewModel = viewModel(viewModelStoreOwner = activity)
            val uiState by studentMenuViewModel.uiState.collectAsState()
            val isDialogOpen by studentMenuViewModel.isDialogOpen.collectAsState()

            val studentsWithFaculty by remember {
                dataRepository.getAllStudentsWithFaculty()
            }.collectAsState(emptyMap())
            val studentAttendanceCounts by remember(uiState.isValid) {
                uiState.student?.let {
                    dataRepository.getAllAttendanceCountsByStudentId(it.serial)
                } ?: flowOf(emptyList())
            }.collectAsState(emptyList())

            StudentMenu(
                uiState = uiState,
                onValueChanged = studentMenuViewModel::updateState,
                studentsByFaculty = studentsWithFaculty,
                studentAttendanceCounts = studentAttendanceCounts,
                onAddStudents = { navController.navigate(NfcRegisterRoute) },
                isDialogOpen = isDialogOpen,
                onOpenDialog = { studentMenuViewModel.setDialog(true) },
                onAcceptDialog = {}, // TODO: Maybe add some functionality here
                onCancelDialog = studentMenuViewModel::resetModel
            )
        }
    }
}