package com.orinj.attendance.ble.request.peripheric

import android.os.Build
import com.google.gson.annotations.SerializedName
import com.orinj.attendance.ble.message.MessageJSONable
import com.orinj.attendance.utils.Constants

data class DeleteAck(
    @SerializedName("action") val action: String = Constants.BleAction.DELETE_ACK,
    @SerializedName("device_id") val deviceId: String = Build.MODEL,
    @SerializedName("deleted_confirmed") val deleted: DeletedObject,
): MessageJSONable() {
    data class DeletedObject(
        @SerializedName("classes") val classes: List<String>,
        @SerializedName("students") val students: List<String>,
        @SerializedName("rfids") val rfids: List<String>
    ): MessageJSONable()

    companion object {
        fun fromData(
            classes: List<String>,
            students: List<String>,
            rfids: List<String>
        ): DeleteAck {
            return DeleteAck(
                deleted = DeletedObject(
                    classes = classes,
                    students = students,
                    rfids = rfids
                )
            )
        }
    }
}