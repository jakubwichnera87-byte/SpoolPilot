# Restarts the BambuSpool background server cleanly (detached via WMI).
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
& "$here\stop-server.ps1"
Start-Sleep -Milliseconds 800
$null = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = "`"$here\.venv\Scripts\pythonw.exe`" `"$here\run_server.py`""
    CurrentDirectory = $here
}
Write-Host "Uruchomiono ponownie BambuSpool w tle (http://localhost:8090)."
