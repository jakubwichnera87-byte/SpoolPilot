' Silent background launcher for BambuSpool (zero console window).
' Safe to run multiple times: checks if port 8090 is already listening first.

Option Explicit

Dim fso, shell, appDir, pywExe, checkCmd, rc
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

appDir = fso.GetParentFolderName(WScript.ScriptFullName)
pywExe = appDir & "\.venv\Scripts\pythonw.exe"

If Not fso.FileExists(pywExe) Then
    WScript.Quit 1
End If

' Check if port 8090 is already listening
checkCmd = "powershell.exe -NoProfile -WindowStyle Hidden -Command ""if (Get-NetTCPConnection -LocalPort 8090 -State Listen -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"""
rc = shell.Run(checkCmd, 0, True)

If rc <> 0 Then
    shell.CurrentDirectory = appDir
    shell.Run """" & pywExe & """ """ & appDir & "\run_server.py""", 0, False
End If
