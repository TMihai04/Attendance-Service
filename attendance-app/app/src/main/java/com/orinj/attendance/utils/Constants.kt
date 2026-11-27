package com.orinj.attendance.utils

import android.Manifest
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey

object Constants {
    object Db {
        const val DATABASE_NAME = "local_database"
        const val STUDENTS_TABLE_NAME = "students"
        const val ATTENDANCES_TABLE_NAME = "attendances"
        const val COURSES_TABLE_NAME = "courses"
        const val SESSIONS_TABLE_NAME = "sessions"
        const val CARDS_TABLE_NAME = "cards"
        const val ATTENDANCE_COUNTS_TABLE_NAME = "attendance_counts"
    }

    object Permissions {
        val RUNTIME_BLE_PERMISSIONS =  arrayOf(
            Manifest.permission.BLUETOOTH_ADVERTISE,
            Manifest.permission.BLUETOOTH_CONNECT
        )
    }

    object BleAction {
        const val SOURCE = "PHONE"
        const val STATUS_ERROR = "ERROR"
        const val STATUS_SUCCESS = "SUCCESS"
        const val STATUS_AUTHENTICATED = "AUTHENTICATED"
        const val LAPTOP_ANNOUNCE = "LAPTOP_ANNOUNCE"
        const val CONN_REQ = "CONN_REQ"
        const val CONN_ACK = "CONN_ACK"
        const val DISCONNECT_REQ = "DISCONNECT"
        const val DISCONNECT_ACK = "DISCONNECT_ACK"
        const val SYNC_PUSH = "SYNC_PUSH"
        const val SYNC_REPLY = "SYNC_REPLY"
        const val DELETE_ACK = "DELETE_ACK"
        const val AUTO_SYNC_ON = "AUTO_SYNC_ON"
        const val AUTO_SYNC_OFF = "AUTO_SYNC_OFF"
        const val AUTO_SYNC_ACK = "AUTO_SYNC_ACK"
        const val REGISTER_STUDENT = "REGISTER_STUDENT"
        const val STUDENT_UPDATED = "STUDENT_UPDATED"
        const val STUDENT_DELETED = "STUDENT_DELETED"
        const val RFID_DELETED = "RFID_DELETED"
        const val CLASS_UPDATED = "CLASS_UPDATED"
        const val CLASS_DELETED = "CLASS_DELETED"
        const val SESSION_PUSH = "SESSION_PUSH"
        const val SESSION_PUSH_ACK = "SESSION_PUSH_ACK"
    }

    object Preferences {
        const val DOCUMENT_BLE = "ble_config"
        val APP_ID = stringPreferencesKey("app_id")
        val SYNC_TIMESTAMP = longPreferencesKey("sync_timestamp")
        val DB_GENERATION_ID = stringPreferencesKey("db_gen_id")
    }
}