# Attendance-Service

## Ignored directory

Am ales sa avem un directory standardizat pentru chestii locale ca sa nu mai tot modificam fisierul de `.gitignore`, si anume `ignore/`. Folder-ul poate exista la orice nivel in ierarhia proiectului si v-a fi ignorat regardless.

```
Attendance-Service
+-- ignore/             // will be ignored
|   `-- foo.bar
...
`-- README.md
```

```
Attendance-Service
+-- Desktop App
|   +-- ignore/         // will be ignored also
|   |   `-- foo.bar
...
`-- README.md
```