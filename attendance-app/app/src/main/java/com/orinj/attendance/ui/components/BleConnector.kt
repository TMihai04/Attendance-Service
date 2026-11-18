package com.orinj.attendance.ui.components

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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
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
import com.orinj.attendance.ui.components.viewmodel.BleConnectorViewModel
import com.orinj.attendance.ui.theme.AttendanceTheme

@Composable
fun BleConnector(
    hasPermissions: Boolean,
    bleState: Int,
    onOpenSettings: () -> Unit,
    onAdvertise: () -> Unit,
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
                            BleConnectorViewModel.BLE_STATE_CONNECTED -> R.drawable.ic_bt_connected
                            else -> R.drawable.ic_bt_disconnected
                        }

                        Row(
                            modifier = Modifier
                                .padding(10.dp)
                                .fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.Start
                        ) {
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
                            Text("This will show the bluetooth state. Maybe add a `Row()` instead of only a `Text()` composable")
                        }
                    }

                    Button(
                        onClick = onAdvertise,
                    ) {
                        Text(
                            text = when (bleState) {
                                BleConnectorViewModel.BLE_STATE_DISCONNECTED -> "Advertise"
                                BleConnectorViewModel.BLE_STATE_ADVERTISE -> "Cancel"
                                BleConnectorViewModel.BLE_STATE_CONNECTED -> "Disconnect"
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
        )
    }
}