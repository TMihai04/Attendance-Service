package com.orinj.attendance.utils

import androidx.compose.ui.graphics.Color

fun Color.Companion.lerp(start: Color, end: Color, fraction: Float, alpha: Float = 1f): Color {
    fun interpolate(x: Float, y: Float, f: Float): Float = x + (y - x) * f

    return Color(
        red = interpolate(start.red, end.red, fraction),
        blue = interpolate(start.blue, end.blue, fraction),
        green = interpolate(start.green, end.green, fraction),
        alpha = alpha,
    )
}