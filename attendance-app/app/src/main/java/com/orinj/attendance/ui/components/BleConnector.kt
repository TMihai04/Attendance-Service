package com.orinj.attendance.ui.components

import android.bluetooth.BluetoothDevice
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.orinj.attendance.R
import com.orinj.attendance.ble.BleManager
import com.orinj.attendance.ui.components.viewmodel.BleConnectorViewModel
import com.orinj.attendance.ui.theme.AttendanceTheme

@Composable
fun BleConnector(
    hasPermissions: Boolean,
    bleState: Int,
    onOpenSettings: () -> Unit,
    onAdvertise: () -> Unit,
    isAutoSyncEnabled: Boolean,
    isProcessingAutoSync: Boolean,
    onToggleAutoSync: (Boolean) -> Unit,
    isSyncing: Boolean,
    onSync: () -> Unit,
    connectedDevice: BluetoothDevice?,
) {
    Scaffold(
        modifier = Modifier.fillMaxSize(),
        content = { paddingValues ->
            if (hasPermissions) {
                Column(
                    modifier = Modifier
                        .padding(paddingValues)
                        .fillMaxSize()
                        .background(Color.Black),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.SpaceAround,
                ) {
                    OutlinedCard(
                        modifier = Modifier
                            .padding(15.dp)
                            .fillMaxWidth(),
                    ) {
                        val displayIconId = when (bleState) {
                            BleConnectorViewModel.BLE_STATE_DISCONNECTED -> R.drawable.ic_bt_disconnected
                            BleConnectorViewModel.BLE_STATE_ADVERTISE -> R.drawable.ic_bt_searching
                            BleConnectorViewModel.BLE_STATE_CONNECTING -> R.drawable.ic_bt_searching
                            BleConnectorViewModel.BLE_STATE_CONNECTED -> R.drawable.ic_bt_connected
                            BleConnectorViewModel.BLE_STATE_DISCONNECTING -> R.drawable.ic_bt_connected
                            else -> R.drawable.ic_bt_disconnected
                        }

                        Column(
                            modifier = Modifier
                                .padding(10.dp)
                                .fillMaxWidth(),
                            verticalArrangement = Arrangement.Top,
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.Start
                            ) {
                                val displayText = if (connectedDevice != null) {
                                    try {
                                        """
                                        Device connected
                                        Name: ${connectedDevice.name ?: "No registered name"}
                                        Mac: ${connectedDevice.address}
                                    """.trimIndent()
                                    } catch (_: SecurityException) {
                                        "Security Exception"
                                    }
                                } else {
                                    "No device connected"
                                }

                                OutlinedCard {
                                    Icon(
                                        painter = painterResource(displayIconId),
                                        contentDescription = "Bluetooth state",
                                        modifier = Modifier
                                            .padding(10.dp)
                                            .size(64.dp)
                                    )
                                }
                                Spacer(Modifier.width(16.dp))
                                Text(text = displayText)
                            }

                            if (bleState == BleConnectorViewModel.BLE_STATE_CONNECTED) {
                                Spacer(Modifier.height(16.dp))
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceAround
                                ) {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Switch(
                                            checked = isAutoSyncEnabled,
                                            enabled = !isSyncing && !isProcessingAutoSync,
                                            onCheckedChange = onToggleAutoSync,
                                        )
                                        Text(
                                            text = "Auto-sync",
                                            modifier = Modifier.padding(horizontal = 10.dp)
                                        )
                                    }

                                    Row(
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        var targetValue by remember { mutableFloatStateOf(0f) }
                                        val angle by animateFloatAsState(
                                            targetValue = targetValue,
                                            animationSpec = tween(
                                                durationMillis = 3000,
                                            ),
                                            finishedListener = { _ ->
                                                targetValue -= if (isSyncing) 360f else 0f
                                            }
                                        )

                                        LaunchedEffect(Unit) {
                                            targetValue = if (isSyncing) -360f else 0f
                                        }

                                        Text(
                                            text = "Sync",
                                        )
                                        IconButton(
                                            onClick = {
                                                onSync()
                                                targetValue = -360f
                                            },
                                            enabled = !isAutoSyncEnabled && !isSyncing,
                                            modifier = Modifier.rotate(angle)
                                        ) {
                                            Icon(
                                                painter = painterResource(R.drawable.ic_sync),
                                                contentDescription = "Manual sync icon",
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Button(
                        onClick = onAdvertise,
                        enabled = bleState != BleConnectorViewModel.BLE_STATE_CONNECTING
                                && bleState != BleConnectorViewModel.BLE_STATE_DISCONNECTING
                    ) {
                        Text(
                            text = when (bleState) {
                                BleConnectorViewModel.BLE_STATE_DISCONNECTED -> "Advertise"
                                BleConnectorViewModel.BLE_STATE_ADVERTISE -> "Cancel"
                                BleConnectorViewModel.BLE_STATE_CONNECTING -> "Connecting"
                                BleConnectorViewModel.BLE_STATE_CONNECTED -> "Disconnect"
                                BleConnectorViewModel.BLE_STATE_DISCONNECTING -> "Disconnecting"
                                else -> "Oops"
                            }
                        )
                    }
                }
            } else {
                NoPermissions(
                    paddingValues = paddingValues,
                    onOpenSettings = onOpenSettings,
                )
            }
        }
    )
}


@Composable
private fun NoPermissions(
    paddingValues: PaddingValues,
    onOpenSettings: () -> Unit,
) {
    val contentColor = Color.White
    var targetAngle by remember { mutableFloatStateOf(0f) }
    val angle by animateFloatAsState(
        targetValue = targetAngle,
        animationSpec = tween(
            durationMillis = 5000,
            delayMillis = 500
        ),
        finishedListener = { _ ->
            targetAngle = if (targetAngle == 180f) {
                0f
            } else {
                180f
            }
        }
    )

    LaunchedEffect(Unit) {
        targetAngle = 180f
    }

    Column(
        modifier = Modifier
            .padding(paddingValues)
            .fillMaxSize()
            .background(Color.Black),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center
    ) {
        Icon(
            painter = painterResource(R.drawable.ic_emoticon),
            contentDescription = "No permissions given",
            tint = contentColor,
            modifier = Modifier
                .padding(10.dp)
                .size(64.dp)
                .rotate(angle),
        )
        Text(
            text = "Permissions not granted",
            color = contentColor,
            modifier = Modifier.padding(10.dp)
        )
        Button(
            onClick = onOpenSettings,
            modifier = Modifier.padding(10.dp)
        ) {
            Text("To settings")
        }
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewBleConnectorNoPermissions() {
    AttendanceTheme {
        BleConnector(
            hasPermissions = false,
            bleState = BleConnectorViewModel.BLE_STATE_DISCONNECTED,
            onOpenSettings = {},
            onAdvertise = {},
            isAutoSyncEnabled = false,
            isProcessingAutoSync = false,
            isSyncing = false,
            onToggleAutoSync = {},
            onSync = {},
            connectedDevice = null,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewBleConnectorNoAdvertising() {
    AttendanceTheme {
        BleConnector(
            hasPermissions = true,
            bleState = BleConnectorViewModel.BLE_STATE_DISCONNECTED,
            onOpenSettings = {},
            onAdvertise = {},
            isAutoSyncEnabled = false,
            isProcessingAutoSync = false,
            isSyncing = false,
            onToggleAutoSync = {},
            onSync = {},
            connectedDevice = null,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewBleConnectorAdvertising() {
    AttendanceTheme {
        BleConnector(
            hasPermissions = true,
            bleState = BleConnectorViewModel.BLE_STATE_ADVERTISE,
            onOpenSettings = {},
            onAdvertise = {},
            isAutoSyncEnabled = false,
            isProcessingAutoSync = false,
            isSyncing = false,
            onToggleAutoSync = {},
            onSync = {},
            connectedDevice = null,
        )
    }
}


@Preview(showBackground = false)
@Composable
fun PreviewBleConnectorConnected() {
    AttendanceTheme {
        BleConnector(
            hasPermissions = true,
            bleState = BleConnectorViewModel.BLE_STATE_CONNECTED,
            onOpenSettings = {},
            onAdvertise = {},
            isAutoSyncEnabled = false,
            isProcessingAutoSync = false,
            isSyncing = false,
            onToggleAutoSync = {},
            onSync = {},
            connectedDevice = null,
        )
    }
}