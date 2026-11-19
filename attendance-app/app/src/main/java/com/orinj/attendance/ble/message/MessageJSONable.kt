package com.orinj.attendance.ble.message

import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

open class MessageJSONable {
    fun toJson(): String = Gson().toJson(this)

//    companion object {
//        inline fun <reified T: Any>fromJson(json: String): T = Gson().fromJson(json, object : TypeToken<T>() {}.type)
//    }
}
