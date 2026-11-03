package com.orinj.attendance.tag

import android.nfc.Tag

class TagContent(/* val */ tag: Tag?) {
    val id: String = if (tag != null) tag.id!!.toHexString(HexFormat.UpperCase) else "null"

    // Add other formatted nfc content here
}