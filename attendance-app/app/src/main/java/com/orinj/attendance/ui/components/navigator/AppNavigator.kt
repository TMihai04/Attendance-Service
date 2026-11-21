package com.orinj.attendance.ui.components.navigator

import android.app.Activity
import android.bluetooth.BluetoothAdapter
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.asIntState
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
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
import com.orinj.attendance.ui.components.BleConnector
import com.orinj.attendance.ui.components.CourseSchedule
import com.orinj.attendance.ui.components.MainMenu
import com.orinj.attendance.ui.components.NfcAttendance
import com.orinj.attendance.ui.components.NfcRegister
import com.orinj.attendance.ui.components.StudentMenu
import com.orinj.attendance.ui.components.viewmodel.AttendanceSessionViewModel
import com.orinj.attendance.ui.components.viewmodel.BleConnectorViewModel
import com.orinj.attendance.ui.components.viewmodel.CourseScheduleViewModel
import com.orinj.attendance.ui.components.viewmodel.NfcAttendanceViewModel
import com.orinj.attendance.ui.components.viewmodel.NfcRegisterViewModel
import com.orinj.attendance.ui.components.viewmodel.NfcViewModel
import com.orinj.attendance.ui.components.viewmodel.StudentMenuViewModel
import com.orinj.attendance.ble.BleManager
import com.orinj.attendance.ble.request.SyncPush
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.getActivityOrNull
import com.orinj.attendance.utils.getPreferencesSyncTimestamp
import com.orinj.attendance.utils.getUtcNow
import com.orinj.attendance.utils.makeToast
import com.orinj.attendance.utils.toEntity
import com.orinj.attendance.utils.toState
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.first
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
                onStudentMenu = { navController.navigate(StudentMenuRoute) },
                onBleConnector = { navController.navigate(BleConnectorRoute) }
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

            if (coursesWithActiveSessions.isEmpty()) {
                attendanceViewModel.setSelectorState(true)
            }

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

            DisposableEffect(Unit) {
                onDispose {
                    studentMenuViewModel.resetModel()
                }
            }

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

        composable<BleConnectorRoute> {
            val bleConnectorViewModel: BleConnectorViewModel = viewModel(viewModelStoreOwner = activity)
            val hasPermissions by bleConnectorViewModel.hasPermissions.collectAsState()
            val bleState by bleConnectorViewModel.bleState.collectAsState()
            val isAutoSyncEnabled by bleConnectorViewModel.isAutoSyncEnabled.collectAsState()
            val isSyncing by bleConnectorViewModel.isSyncing.collectAsState()

            val permissionsRequester = rememberLauncherForActivityResult(
                ActivityResultContracts.RequestMultiplePermissions()
            ) { permissions ->
                bleConnectorViewModel.setHasPermissions(/*permissions.isNotEmpty() && */permissions.all { it.value })
            }
            val bluetoothActivator = rememberLauncherForActivityResult(
                ActivityResultContracts.StartActivityForResult()
            ) { result ->
                if (result.resultCode == Activity.RESULT_OK) BleManager.startGattServer(context)
            }

            val coroutineScope = rememberCoroutineScope()

            LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
                if (Constants.Permissions.RUNTIME_BLE_PERMISSIONS.all {
                        ContextCompat.checkSelfPermission(context, it) == PackageManager.PERMISSION_GRANTED
                    }) {
                    bleConnectorViewModel.setHasPermissions(true)
                }
            }

            DisposableEffect(Unit) {
                if (!hasPermissions) {
                    permissionsRequester.launch(Constants.Permissions.RUNTIME_BLE_PERMISSIONS)
                }

                onDispose {
                    bleConnectorViewModel.resetModel()
                }
            }

            // TODO: When bluetooth gets turned off during any point, it breaks :)) FIXME
            BleConnector(
                hasPermissions = hasPermissions,
                bleState = bleState,
                onOpenSettings = {
                    val settingsIntent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                        data = Uri.fromParts("package", activity.packageName, null)
//                        flags = Intent.FLAG_ACTIVITY_NEW_TASK // Use this so Settings open in new window
                    }
                    activity.startActivity(settingsIntent)
                },
                onAdvertise = {
                    if (bleState == BleConnectorViewModel.BLE_STATE_CONNECTED) {
                        BleManager.disconnectDevice()
                    } else if (BleManager.canAdvertise()) {
                        if (bleState != BleConnectorViewModel.BLE_STATE_ADVERTISE) {
                            BleManager.startGattServer(context)
                        } else {
                            BleManager.stopAdvertising()
                        }
                    } else {
                        val activateBtIntent = Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE)
                        bluetoothActivator.launch(activateBtIntent)
                    }
                },
                isAutoSyncEnabled = isAutoSyncEnabled,
                onToggleAutoSync = { value -> BleManager.setAutoSync(value) },
                isSyncing = isSyncing,
                onSync = {
                    BleManager.setIsSyncing(true)

                    coroutineScope.launch {
                        val timestamp = getUtcNow()
                        val result = BleManager.sendMessage(
                            SyncPush.fromData(
                                timestamp = getPreferencesSyncTimestamp(context)!!,
                                sessions = dataRepository.getSessionsAfterTimestamp(timestamp)
                                    .first(),
                                attendances = dataRepository.getAttendancesAfterTimestamp(timestamp)
                                    .first(),
                                students = dataRepository.getStudentsWithCardAfterTimestamp(
                                    timestamp
                                ).first()
                            )
                        )
                        // TODO: Delete sessions and attendances after sending. Attendance delete after send, Session delete after send (if ended)

                        if (!result) {
                            makeToast(context, "Error syncing with central device")
                            BleManager.setIsSyncing(false)
                        }
                    }
                }
            )
        }
    }
}