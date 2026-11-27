package com.orinj.attendance.utils

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

val Context.datastore: DataStore<Preferences> by preferencesDataStore(name = Constants.Preferences.DOCUMENT_BLE)

suspend fun getPreferencesAppId(context: Context): String? = context.datastore.data.map { preferences ->
    preferences[Constants.Preferences.APP_ID]
}.first()

suspend fun setPreferencesAppId(context: Context, appId: String) {
    context.datastore.updateData {
        it.toMutablePreferences().also { preferences ->
            preferences[Constants.Preferences.APP_ID] = appId
        }
    }
}

suspend fun getPreferencesSyncTimestamp(context: Context): Long? = context.datastore.data.map { preferences ->
    preferences[Constants.Preferences.SYNC_TIMESTAMP]
}.first()

suspend fun setPreferencesSyncTimestamp(context: Context, timestamp: Long) {
    context.datastore.updateData {
        it.toMutablePreferences().also { preferences ->
            preferences[Constants.Preferences.SYNC_TIMESTAMP] = timestamp
        }
    }
}


suspend fun getPreferencesDbGenerationId(context: Context): String? = context.datastore.data.map { preferences ->
    preferences[Constants.Preferences.DB_GENERATION_ID]
}.first()

suspend fun setPreferencesDbGenerationId(context: Context, genId: String) {
    context.datastore.updateData {
        it.toMutablePreferences().also { preferences ->
            preferences[Constants.Preferences.DB_GENERATION_ID] = genId
        }
    }
}