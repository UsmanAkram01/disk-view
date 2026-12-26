# Checks the built exe on a made-up folder, never on a real drive.
#   powershell -File tools\exe_check.ps1 -Fake <folder with generated files> -Files <how many files are in it>
param([Parameter(Mandatory)][string]$Fake, [int]$Files)
$Fake = (Resolve-Path $Fake).ProviderPath   # Explorer doesn't understand forward slashes
$exe = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\dist\Disk View\Disk View.exe'))
$data = Join-Path $env:TEMP ('dv-exe-' + [guid]::NewGuid().ToString('N').Substring(0, 6))
$env:DISKVIEW_DATA_DIR = $data
$env:DISKVIEW_TEST = (@{ roots = @{ T = $Fake }; port = 9421 } | ConvertTo-Json -Compress)
$drive = Join-Path $PSScriptRoot 'exe_check.mjs'

function Get-Mine {   # the app, its scan helpers and its WebView2 processes; nobody else's
    Get-CimInstance Win32_Process | Where-Object {
        ($_.ExecutablePath -and $_.ExecutablePath -eq $exe) -or
        ($_.Name -eq 'msedgewebview2.exe' -and $_.CommandLine -like "*$data*") }
}
function Get-Own {    # memory that is really the app's. Adding up WorkingSetSize counts shared memory once per process.
    $ids = @(Get-Mine).ProcessId
    [math]::Round((Get-CimInstance Win32_PerfRawData_PerfProc_Process | Where-Object { $_.IDProcess -in $ids } | Measure-Object WorkingSetPrivate -Sum).Sum / 1MB)
}
function Wait-Gone($seconds) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while (@(Get-Mine).Count -and $sw.Elapsed.TotalSeconds -lt $seconds) { Start-Sleep -Milliseconds 250 }
    "left running: $(@(Get-Mine).Count) after $([math]::Round($sw.Elapsed.TotalSeconds, 1)) s"
}

if (@(Get-Mine).Count) { 'Disk View.exe is already running: close it first.'; exit 1 }
$app = Start-Process $exe -PassThru
node $drive scan $Files
$mine = @(Get-Mine)
"while idle: $($mine.Count) processes, $(Get-Own) MB"
Add-Type -Namespace DV -Name Win -MemberDefinition '[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int how);'
$app.Refresh(); $window = $app.MainWindowHandle
$null = [DV.Win]::ShowWindow($window, 6); Start-Sleep 6; "minimised: $(Get-Own) MB"
$null = [DV.Win]::ShowWindow($window, 9); Start-Sleep 4; "open again: $(Get-Own) MB"
node $drive alive
$shell = New-Object -ComObject Shell.Application
foreach ($step in @(@('explorer', $Fake), @('here', (Join-Path $Fake 'big, one')))) {   # which button, and the folder Explorer must show
    $before = @($shell.Windows() | ForEach-Object { $_.HWND })
    node $drive $step[0]
    $shown = $null; $sw = [Diagnostics.Stopwatch]::StartNew()
    while (-not $shown -and $sw.Elapsed.TotalSeconds -lt 15) {
        Start-Sleep -Milliseconds 500
        $shown = @($shell.Windows() | Where-Object { try { $_.Document.Folder.Self.Path -eq $step[1] } catch { $false } })[0]
    }
    if ($shown) {
        Start-Sleep 1
        "ok   Explorer shows $(Split-Path $step[1] -Leaf), selected: $(@($shown.Document.SelectedItems() | ForEach-Object { $_.Name }) -join ', ')"
        if ($shown.HWND -in $before) { 'its tab is in a window that was already open: close it by hand' } else { $shown.Quit() }
    } else { "FAIL no Explorer window for $($step[1])" }
}
$ports = @(Get-NetTCPConnection -State Listen -OwningProcess ($mine.ProcessId) -ErrorAction SilentlyContinue | Where-Object LocalPort -ne 9421)
"open ports (not counting the test's own): $($ports.Count)"
$second = Start-Process $exe -PassThru; $null = $second.WaitForExit(15000)
"a second start hands over and exits: $($second.HasExited)"
$cpu = { (Get-Process -Id @(Get-Mine).ProcessId -ErrorAction SilentlyContinue | Measure-Object CPU -Sum).Sum }
$a = & $cpu; Start-Sleep 5; $b = & $cpu
"processor time used in 5 idle seconds: $([math]::Round($b - $a, 2)) s"
$null = $app.CloseMainWindow()
'closed normally, ' + (Wait-Gone 20)

$app = Start-Process $exe -PassThru
node $drive midscan
"helpers during a scan: $(@(Get-Mine | Where-Object { $_.CommandLine -like '*multiprocessing*' }).Count)"
$null = $app.CloseMainWindow()
'closed in the middle of a scan, ' + (Wait-Gone 20)

$app = Start-Process $exe -PassThru
node $drive midscan
Stop-Process -Id $app.Id -Force
'killed in the middle of a scan, ' + (Wait-Gone 20)
"last good scan still there: $(Test-Path "$data\T.scan.gz")"
Get-Content "$data\diskview.log" | Select-String 'ERROR|Traceback'
Remove-Item -Recurse -Force $data -ErrorAction SilentlyContinue
