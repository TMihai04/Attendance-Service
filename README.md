# Attendance Service - Release Notes

Attendance Service is a system for managing courses, students, and their attendance. The professor creates the schedule and manages sessions, and students scan their card to register. The whole system runs locally, with no internet connection required, and uses BLE for communication between components.

## Desktop Application

The desktop app is the central control center.

- Python-based, backed by a local SQLite database
- Connects over BLE to ESP32 RFID scanners
- Two-way synchronization with companion mobile phones, for offline use
- Live monitoring of incoming data
- Manual editing of records
- Export, import, and wipe of the master database

## Mobile Application

The mobile app is a portable scanner and viewer for attendance information.

- Kotlin-based Android application
- Communicates with the desktop app over BLE using an event-based protocol
- Can work independently of the central server, with some limitations imposed by the syncing rules
- Stores data in a local database on the device

## ESP32 Scanner

The ESP32 RFID scanner firmware can be obtained from the project's source code.

## General Features

- Works fully offline, without an internet connection
- Local backups and local imports
- Simple, interactive interface
- Applications can run independently or together as a complete system