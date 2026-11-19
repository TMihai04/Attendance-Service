package com.orinj.attendance.utils

import android.content.Context
import android.util.Log
import android.widget.Toast
import java.time.DayOfWeek
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Calendar
import java.util.UUID

fun getUtcNow(): Long = Calendar.getInstance().time.time / 1000


fun formatSecondsToHours(
    timestamp: Long,
    separator: Char = ':'
): String {
    val seconds = timestamp % 3600 % 60
    val minutes = timestamp % 3600 / 60
    val hours = timestamp / 3600

    val hh = (if (hours < 10) "0" else "") + hours.toString()
    val mm = (if (minutes < 10) "0" else "") + minutes.toString()
    val ss = (if (seconds < 10) "0" else "") + seconds.toString()

    return "$hh$separator$mm$separator$ss"
}


fun formatSecondsToDate(timestamp: Long): String = DateTimeFormatter.ISO_LOCAL_DATE_TIME
    .withZone(ZoneId.systemDefault())
    .format(Instant.ofEpochSecond(timestamp))


fun formatHoursToDay(hours: Int): String {
    val day = hours / 24 + 1
    val hour = hours % 24

    return "${DayOfWeek.of(day)} at $hour:00"
}


fun getUUID4() = UUID.randomUUID().toString()

fun makeToast(
    context: Context,
    text: String,
    isLong: Boolean = true
) {
    Toast.makeText(
        context,
        text,
        if (isLong) Toast.LENGTH_LONG else Toast.LENGTH_SHORT
    ).show()
}


fun checkSecurityException(
    tag: String = "checkSecurityException",
    block: () -> Any,
) {
    try {
        block()
    } catch (e: SecurityException) {
        e.message?.let { Log.e(tag, it) }
    }
}