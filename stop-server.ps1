# Stops any running BambuSpool background server process on port 8090 or detached run_server.py.
$conns = Get-NetTCPConnection -LocalPort 8090 -State Listen -ErrorAction SilentlyContinue
if ($conns) {
    $pids = $conns | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($p in $pids) {
        Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
        Write-Host "Zatrzymano proces BambuSpool na porcie 8090 (PID: $p)."
    }
}
$extraPy = Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe' OR Name = 'python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*run_server.py*" }
foreach ($ep in $extraPy) {
    Stop-Process -Id $ep.ProcessId -Force -ErrorAction SilentlyContinue
    Write-Host "Zatrzymano proces tła run_server.py (PID: $($ep.ProcessId))."
}
