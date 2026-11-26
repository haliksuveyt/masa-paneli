# Stops the Masa Paneli server: only Python processes running server\panel.py.
$procs = Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
  Where-Object { $_.CommandLine -like '*server\panel.py*' }
if (-not $procs) { 'Panel calismiyor.'; return }
foreach ($p in $procs) { Stop-Process -Id $p.ProcessId; "Durduruldu: PID $($p.ProcessId)" }
