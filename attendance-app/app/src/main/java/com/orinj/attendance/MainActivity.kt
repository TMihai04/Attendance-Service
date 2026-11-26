package com.orinj.attendance

import android.content.Context
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.preferencesDataStore
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.viewmodel.compose.viewModel
import com.orinj.attendance.tag.TagContent
import com.orinj.attendance.ui.components.navigator.AppNavigator
import com.orinj.attendance.ui.components.viewmodel.NfcViewModel
import com.orinj.attendance.ui.theme.AttendanceTheme
import com.orinj.attendance.ble.BleManager
import com.orinj.attendance.utils.Constants
import com.orinj.attendance.utils.datastore
import com.orinj.attendance.utils.getPreferencesAppId
import com.orinj.attendance.utils.getPreferencesDbGenerationId
import com.orinj.attendance.utils.getPreferencesSyncTimestamp
import com.orinj.attendance.utils.getUUID4
import com.orinj.attendance.utils.setPreferencesAppId
import com.orinj.attendance.utils.setPreferencesDbGenerationId
import com.orinj.attendance.utils.setPreferencesSyncTimestamp
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking

class MainActivity : ComponentActivity(), NfcAdapter.ReaderCallback {
    val TAG: String = MainActivity::class.simpleName ?: "MainActivity"
    private var nfcAdapter: NfcAdapter? = null
    private val nfcViewModel: NfcViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // Get device NFC adapter
        Log.d(TAG, "Getting default NFC adapter")
        nfcAdapter = NfcAdapter.getDefaultAdapter(this)
        if (nfcAdapter == null) {
            Log.w(TAG, "No NFC adapter available")
        }

        // Initialize preferences
        runBlocking {
            getPreferencesAppId(this@MainActivity) ?: setPreferencesAppId(this@MainActivity, getUUID4())
            getPreferencesSyncTimestamp(this@MainActivity) ?: setPreferencesSyncTimestamp(this@MainActivity, 0L)
            getPreferencesDbGenerationId(this@MainActivity) ?: setPreferencesDbGenerationId(this@MainActivity, "")

            // Initialize BLE manager
            BleManager.init(this@MainActivity)
        }

        enableEdgeToEdge()
        setContent {
            // Set-up nfc adapter logic
            val isScanning by nfcViewModel.isScanning.collectAsState()
            val lifecycleOwner = LocalLifecycleOwner.current

            DisposableEffect(lifecycleOwner, isScanning) {
                val observer = LifecycleEventObserver { _, event ->
                    if (event == Lifecycle.Event.ON_RESUME && isScanning) {
                        val flags = NfcAdapter.FLAG_READER_NFC_A or
                                NfcAdapter.FLAG_READER_NFC_B or
                                NfcAdapter.FLAG_READER_NFC_F or
                                NfcAdapter.FLAG_READER_NFC_V or
                                NfcAdapter.FLAG_READER_NFC_BARCODE

                        nfcAdapter?.enableReaderMode(
                            this@MainActivity,
                            this@MainActivity,
                            flags,
                            null
                        )

                        Log.d(
                            TAG,
                            "Enabled NFC reader mode - event: $event, isScanning: $isScanning"
                        )
                    } else if (event == Lifecycle.Event.ON_PAUSE || !isScanning) {
                        nfcAdapter?.disableReaderMode(this@MainActivity)
                        Log.d(
                            TAG,
                            "Disabled NFC reader mode - event: $event, isScanning: $isScanning"
                        )
                    }
                }

                lifecycleOwner.lifecycle.addObserver(observer)

                // This is the cleanup method, not `onDestroy()`
                onDispose {
                    nfcAdapter?.disableReaderMode(this@MainActivity)
                    lifecycleOwner.lifecycle.removeObserver(observer)
                    Log.d(TAG, "Disabled NFC reader mode - onDispose()")
                }
            }

            // Actual UI
            AttendanceTheme {
                AppNavigator(
                    modifier = Modifier.fillMaxSize()
                )
            }
        }
    }

    override fun onStop() {
        super.onStop()

        BleManager.stopGattServer()
    }

    override fun onTagDiscovered(tag: Tag?) {
        Log.i(TAG, "---\tTAG Discovered\t---")

        val tagContent = TagContent(tag)
        nfcViewModel.setContent(tagContent)
        nfcViewModel.setScanning(false)

        // Handle losing contact with the tag
        nfcAdapter?.ignore(tag, 1000, {
            Log.i(TAG, "---\tTAG Lost\t---")

        }, null)
    }
}