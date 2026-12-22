param(
    [string]$ExePath = "desktop\src-tauri\target\release\musyric-desktop.exe",
    [int]$ColdWaitSec = 30,
    [int]$IdleWaitSec = 60,
    [int]$Runs = 1,
    [string]$OutJson = ""
)

$ErrorActionPreference = "Stop"

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

Add-Type @"
using System;
using System.Runtime.InteropServices;

public static class BenchWin32 {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll")]
    public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);

    [DllImport("user32.dll")]
    public static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowTextW(IntPtr hWnd, System.Text.StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll")]
    public static extern bool IsIconic(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);

    public static IntPtr FindMainWindow(int pid) {
        IntPtr best = IntPtr.Zero;
        long bestArea = -1;
        EnumWindows((hWnd, lParam) => {
            uint wp = 0;
            GetWindowThreadProcessId(hWnd, out wp);
            if ((int)wp != pid || !IsWindowVisible(hWnd)) return true;
            var sb = new System.Text.StringBuilder(128);
            GetWindowTextW(hWnd, sb, sb.Capacity);
            string title = sb.ToString();
            RECT r;
            if (!GetWindowRect(hWnd, out r)) return true;
            long w = r.Right - r.Left;
            long h = r.Bottom - r.Top;
            long area = w * h;
            if (w >= 200 && h >= 100) {
                if (title.Contains("Mu(syr)ic")) area += 1000000000L;
                if (area > bestArea) {
                    bestArea = area;
                    best = hWnd;
                }
            }
            return true;
        }, IntPtr.Zero);
        return best;
    }
}
"@

$SW_MINIMIZE = 6
$SW_RESTORE = 9

$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not [System.IO.Path]::IsPathRooted($ExePath)) {
    $ExePath = Join-Path $repoRoot $ExePath
}
$ExePath = [System.IO.Path]::GetFullPath($ExePath)
if (-not (Test-Path $ExePath)) {
    throw "Executable not found: $ExePath"
}

function Get-Median([double[]]$values) {
    if (-not $values -or $values.Count -eq 0) { return 0.0 }
    $sorted = @($values | Sort-Object)
    $n = $sorted.Count
    if (($n % 2) -eq 1) {
        return [Math]::Round([double]$sorted[[int]($n / 2)], 2)
    }
    return [Math]::Round(([double]$sorted[($n / 2) - 1] + [double]$sorted[$n / 2]) / 2.0, 2)
}

function Stop-MusyricProcesses([int]$targetPid = 0) {
    if ($targetPid -gt 0) {
        $p = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
        if ($p) {
            try {
                if ($p.MainWindowHandle -ne [IntPtr]::Zero) {
                    $null = $p.CloseMainWindow()
                    Start-Sleep -Seconds 2
                }
            } catch {}
            if (-not $p.HasExited) {
                Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue
            }
        }
    }
    Start-Sleep -Milliseconds 500
    Get-Process -Name "musyric-desktop", "musyric-sidecar" -ErrorAction SilentlyContinue |
        Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}

function Sample-ProcessTree([int]$rootPid) {
    $all = @(Get-CimInstance Win32_Process | Select-Object ProcessId, ParentProcessId, Name, CommandLine)
    $byPid = @{}
    $byParent = @{}
    foreach ($p in $all) {
        $id = [int]$p.ProcessId
        $pp = [int]$p.ParentProcessId
        $byPid[$id] = $p
        if (-not $byParent.ContainsKey($pp)) {
            $byParent[$pp] = New-Object System.Collections.Generic.List[object]
        }
        $byParent[$pp].Add($p)
    }

    $seen = New-Object 'System.Collections.Generic.HashSet[int]'
    $queue = New-Object 'System.Collections.Generic.Queue[int]'
    $tree = New-Object System.Collections.Generic.List[object]

    if ($seen.Add($rootPid)) { $queue.Enqueue($rootPid) }

    # Seed any WebView2 browser/helper process tied to com.musyric.desktop in case it was reparented.
    foreach ($p in $all) {
        if ($p.Name -match "msedgewebview2" -and $p.CommandLine -match "com\.musyric\.desktop") {
            $id = [int]$p.ProcessId
            if ($seen.Add($id)) { $queue.Enqueue($id) }
        }
    }

    while ($queue.Count -gt 0) {
        $cur = $queue.Dequeue()
        if ($byPid.ContainsKey($cur)) {
            $tree.Add($byPid[$cur])
        }
        if ($byParent.ContainsKey($cur)) {
            foreach ($child in $byParent[$cur]) {
                $cid = [int]$child.ProcessId
                if ($seen.Add($cid)) { $queue.Enqueue($cid) }
            }
        }
    }

    # WorkingSetPrivate matches the Task Manager "Memory" column.
    $perf = @{}
    Get-CimInstance Win32_PerfFormattedData_PerfProc_Process | ForEach-Object {
        $perf[[int]$_.IDProcess] = [double]$_.WorkingSetPrivate
    }

    $rows = @()
    foreach ($p in $tree) {
        $id = [int]$p.ProcessId
        $pp = [int]$p.ParentProcessId
        $gp = Get-Process -Id $id -ErrorAction SilentlyContinue
        if (-not $gp) { continue }
        $privBytes = [double]$gp.PrivateMemorySize64
        $wsPrivBytes = if ($perf.ContainsKey($id)) { $perf[$id] } else { 0.0 }
        $role = ""
        if ($p.CommandLine -match '--type=([^\s"]+)') {
            $role = $Matches[1]
        }
        if ($p.CommandLine -match '--utility-sub-type=([^\s"]+)') {
            $sub = $Matches[1]
            if ($role) { $role = "$role ($sub)" } else { $role = $sub }
        }
        if (-not $role) {
            if ($p.Name -match "msedgewebview2") {
                $role = "webview2-browser"
            } elseif ($p.Name -match "musyric-sidecar") {
                if ($pp -eq $rootPid) { $role = "sidecar-bootloader" } else { $role = "sidecar-python" }
            } elseif ($p.Name -match "conhost") {
                $role = "console-host"
            } elseif ($id -eq $rootPid) {
                $role = "tauri-host"
            } else {
                $role = "child"
            }
        }
        $rows += [PSCustomObject]@{
            PID       = $id
            PPID      = $pp
            Name      = [string]$p.Name
            Role      = $role
            PrivateMB = [Math]::Round($privBytes / 1MB, 2)
            WSPrivMB  = [Math]::Round($wsPrivBytes / 1MB, 2)
        }
    }

    $rows = @($rows | Sort-Object WSPrivMB -Descending)
    $totPriv = [Math]::Round(($rows | Measure-Object PrivateMB -Sum).Sum, 2)
    $totWs = [Math]::Round(($rows | Measure-Object WSPrivMB -Sum).Sum, 2)

    return [PSCustomObject]@{
        TotalProcesses = $rows.Count
        TotalPrivateMB = $totPriv
        TotalWSPrivMB  = $totWs
        Processes      = $rows
    }
}

function Get-WindowWidth([IntPtr]$hwnd) {
    $rect = New-Object BenchWin32+RECT
    if ([BenchWin32]::GetWindowRect($hwnd, [ref]$rect)) {
        return ($rect.Right - $rect.Left)
    }
    return -1
}

function Get-RootElement([int]$rootPid, [int]$timeoutSec = 20) {
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    while ((Get-Date) -lt $deadline) {
        $p = Get-Process -Id $rootPid -ErrorAction SilentlyContinue
        if (-not $p -or $p.HasExited) {
            throw "Process $rootPid exited while waiting for main window."
        }
        $hwnd = [BenchWin32]::FindMainWindow($rootPid)
        if ($hwnd -ne [IntPtr]::Zero) {
            try {
                $el = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
                if ($el) {
                    return [PSCustomObject]@{ Handle = $hwnd; Element = $el }
                }
            } catch {}
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Timed out waiting for main window handle / UIA root element."
}

function Find-ButtonByRegex($rootEl, [string]$pattern, [int]$timeoutSec = 10, [switch]$AllowDisabled) {
    $cond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Button
    )
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    do {
        try {
            $buttons = $rootEl.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
            foreach ($b in $buttons) {
                $name = $b.Current.Name
                if ($name -and $name -match $pattern) {
                    if ($AllowDisabled -or $b.Current.IsEnabled) {
                        return $b
                    }
                }
            }
        } catch {}
        if ($timeoutSec -gt 0) { Start-Sleep -Milliseconds 300 }
    } while ((Get-Date) -lt $deadline)
    return $null
}

function Invoke-Button($btn, [string]$label) {
    if (-not $btn) {
        throw "Button not found: $label"
    }
    $pat = $null
    if (-not $btn.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pat)) {
        throw "Button '$($btn.Current.Name)' does not support InvokePattern."
    }
    $pat.Invoke()
}

function Scroll-Library($rootEl) {
    $scrollCond = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::IsScrollPatternAvailableProperty,
        $true
    )
    $bestEl = $null
    $bestPat = $null
    $bestScore = -1.0

    try {
        $candidates = $rootEl.FindAll([System.Windows.Automation.TreeScope]::Descendants, $scrollCond)
        foreach ($c in $candidates) {
            $pat = $null
            if ($c.TryGetCurrentPattern([System.Windows.Automation.ScrollPattern]::Pattern, [ref]$pat)) {
                if (-not $pat.Current.VerticallyScrollable) { continue }
                $rect = $c.Current.BoundingRectangle
                $score = if ([double]::IsInfinity($rect.Height) -or [double]::IsNaN($rect.Height)) { 0.0 } else { [double]$rect.Height }
                if ($c.Current.ClassName -match "library" -or $c.Current.Name -match "Library|Pustaka") {
                    $score += 10000.0
                }
                if ($score -gt $bestScore) {
                    $bestScore = $score
                    $bestEl = $c
                    $bestPat = $pat
                }
            }
        }
    } catch {
        Write-Warning "Failed to query scrollable containers via UIA: $_"
        return 0
    }

    if (-not $bestPat) {
        Write-Warning "No vertically scrollable UIA container found in Library view."
        return 0
    }

    $steps = 0
    for ($i = 0; $i -lt 12; $i++) {
        try {
            $bestPat.Scroll(
                [System.Windows.Automation.ScrollAmount]::NoAmount,
                [System.Windows.Automation.ScrollAmount]::LargeIncrement
            )
            $steps++
            Start-Sleep -Milliseconds 200
        } catch {
            break
        }
    }
    try {
        $bestPat.SetScrollPercent(
            [System.Windows.Automation.ScrollPattern]::NoScroll,
            0.0
        )
    } catch {}
    return $steps
}

function Print-SnapshotTable([string]$label, $snap, $meta) {
    Write-Host ""
    $metaStr = ""
    if ($meta) {
        $parts = @()
        foreach ($k in $meta.Keys) { $parts += "$k=$($meta[$k])" }
        if ($parts.Count -gt 0) { $metaStr = " [" + ($parts -join ", ") + "]" }
    }
    Write-Host "=== $label$metaStr ==="
    $snap.Processes | Format-Table PID, PPID, Name, Role, PrivateMB, WSPrivMB -AutoSize | Out-String | Write-Host
    Write-Host ("TOTAL ({0} processes): Private={1} MB | WS-Private={2} MB" -f $snap.TotalProcesses, $snap.TotalPrivateMB, $snap.TotalWSPrivMB)
}

$allRuns = @()
$scenarioOrder = @("cold_idle_30s", "library_scroll_idle_60s", "mini_idle_60s", "minimized_paused_60s", "minimized_playing_60s")

for ($runIdx = 1; $runIdx -le $Runs; $runIdx++) {
    Write-Host ""
    Write-Host "=========================================================="
    Write-Host "BENCHMARK RUN $runIdx / $Runs  (exe=$ExePath)"
    Write-Host "=========================================================="

    Stop-MusyricProcesses
    $proc = Start-Process -FilePath $ExePath -WorkingDirectory (Split-Path $ExePath) -PassThru
    $rootPid = $proc.Id
    $snapshots = [ordered]@{}

    try {
        $win = Get-RootElement -rootPid $rootPid -timeoutSec 20
        $hwnd = $win.Handle
        $rootEl = $win.Element
        Write-Host "Launched PID=$rootPid HWND=$hwnd"

        # (a) Cold start idle
        Write-Host "Waiting ${ColdWaitSec}s for cold_idle_30s..."
        Start-Sleep -Seconds $ColdWaitSec
        $sCold = Sample-ProcessTree $rootPid
        $mCold = [ordered]@{ WindowWidth = (Get-WindowWidth $hwnd); IsIconic = ([BenchWin32]::IsIconic($hwnd)) }
        Print-SnapshotTable "Run $runIdx - cold_idle_30s" $sCold $mCold
        $snapshots["cold_idle_30s"] = [PSCustomObject]@{ Meta = $mCold; Sample = $sCold }

        # (b) Open Library + scroll + idle
        Write-Host "Opening Library..."
        $libBtn = Find-ButtonByRegex $rootEl '^(Library|Pustaka)$' -timeoutSec 10
        Invoke-Button $libBtn "Library"
        Start-Sleep -Seconds 3
        $scrollSteps = Scroll-Library $rootEl
        Write-Host "Scrolled Library ($scrollSteps steps). Waiting ${IdleWaitSec}s for library_scroll_idle_60s..."
        Start-Sleep -Seconds $IdleWaitSec
        $sLib = Sample-ProcessTree $rootPid
        $mLib = [ordered]@{ ScrollSteps = $scrollSteps; WindowWidth = (Get-WindowWidth $hwnd) }
        Print-SnapshotTable "Run $runIdx - library_scroll_idle_60s" $sLib $mLib
        $snapshots["library_scroll_idle_60s"] = [PSCustomObject]@{ Meta = $mLib; Sample = $sLib }

        # (c) Mini player + idle
        Write-Host "Switching to Mini Player..."
        $miniBtn = Find-ButtonByRegex $rootEl 'Mini player|Pemutar mini' -timeoutSec 10
        Invoke-Button $miniBtn "Mini player"
        Start-Sleep -Seconds 2
        $miniWidth = Get-WindowWidth $hwnd
        Write-Host "Mini player width=${miniWidth}px. Waiting ${IdleWaitSec}s for mini_idle_60s..."
        Start-Sleep -Seconds $IdleWaitSec
        $sMini = Sample-ProcessTree $rootPid
        $mMini = [ordered]@{ WindowWidth = $miniWidth; IsIconic = ([BenchWin32]::IsIconic($hwnd)) }
        Print-SnapshotTable "Run $runIdx - mini_idle_60s" $sMini $mMini
        $snapshots["mini_idle_60s"] = [PSCustomObject]@{ Meta = $mMini; Sample = $sMini }

        # (d1) Minimized while paused
        Write-Host "Ensuring paused before minimized_paused_60s..."
        $pauseBtn = Find-ButtonByRegex $rootEl '^(Pause|Jeda)\b' -timeoutSec 2
        if ($pauseBtn) {
            Invoke-Button $pauseBtn "Pause"
            Start-Sleep -Seconds 1
        }
        $null = [BenchWin32]::ShowWindow($hwnd, $SW_MINIMIZE)
        Start-Sleep -Seconds 1
        $iconicPaused = [BenchWin32]::IsIconic($hwnd)
        Write-Host "Minimized (paused, IsIconic=$iconicPaused). Waiting ${IdleWaitSec}s..."
        Start-Sleep -Seconds $IdleWaitSec
        $sMinPaused = Sample-ProcessTree $rootPid
        $mMinPaused = [ordered]@{ IsIconic = ([BenchWin32]::IsIconic($hwnd)) }
        Print-SnapshotTable "Run $runIdx - minimized_paused_60s" $sMinPaused $mMinPaused
        $snapshots["minimized_paused_60s"] = [PSCustomObject]@{ Meta = $mMinPaused; Sample = $sMinPaused }

        # (d2) Minimized while playing
        Write-Host "Restoring window to start playback for minimized_playing_60s..."
        $null = [BenchWin32]::ShowWindow($hwnd, $SW_RESTORE)
        Start-Sleep -Seconds 1
        $isPlayingBefore = $false
        if (Find-ButtonByRegex $rootEl '^(Pause|Jeda)\b' -timeoutSec 1) {
            $isPlayingBefore = $true
        } else {
            $playBtn = Find-ButtonByRegex $rootEl '^(Play|Putar)\s*\(|^(Play|Putar)$' -timeoutSec 3
            if ($playBtn) {
                Invoke-Button $playBtn "Play"
                Start-Sleep -Seconds 2
                $isPlayingBefore = [bool](Find-ButtonByRegex $rootEl '^(Pause|Jeda)\b' -timeoutSec 3)
            } else {
                # Queue is empty: expand -> Library -> Play all
                Write-Host "Play button disabled/absent; expanding to Library to click Play all..."
                $expandBtn = Find-ButtonByRegex $rootEl 'Back to full window|Kembali ke jendela penuh' -timeoutSec 5
                if ($expandBtn) {
                    Invoke-Button $expandBtn "Expand"
                    Start-Sleep -Seconds 2
                }
                $libBtn2 = Find-ButtonByRegex $rootEl '^(Library|Pustaka)$' -timeoutSec 5
                if ($libBtn2) {
                    Invoke-Button $libBtn2 "Library"
                    Start-Sleep -Seconds 2
                }
                $playAllBtn = Find-ButtonByRegex $rootEl 'Play all|Putar semua' -timeoutSec 5
                if ($playAllBtn) {
                    Invoke-Button $playAllBtn "Play all"
                    Start-Sleep -Seconds 2
                    $isPlayingBefore = [bool](Find-ButtonByRegex $rootEl '^(Pause|Jeda)\b' -timeoutSec 4)
                }
            }
        }
        # Advance once to a fresh track (0:00) so it does not end naturally during the 60s minimized check.
        $nextBtn = Find-ButtonByRegex $rootEl 'Next|Berikutnya' -timeoutSec 2
        if ($nextBtn) {
            Invoke-Button $nextBtn "Next"
            Start-Sleep -Seconds 2
            $isPlayingBefore = [bool](Find-ButtonByRegex $rootEl '^(Pause|Jeda)\b' -timeoutSec 4)
        }
        $null = [BenchWin32]::ShowWindow($hwnd, $SW_MINIMIZE)
        Start-Sleep -Seconds 1
        $iconicPlaying = [BenchWin32]::IsIconic($hwnd)
        Write-Host "Minimized (playing=$isPlayingBefore, IsIconic=$iconicPlaying). Waiting ${IdleWaitSec}s..."
        Start-Sleep -Seconds $IdleWaitSec
        $sMinPlay = Sample-ProcessTree $rootPid
        $null = [BenchWin32]::ShowWindow($hwnd, $SW_RESTORE)
        Start-Sleep -Seconds 1
        $stillPlaying = [bool](Find-ButtonByRegex $rootEl '^(Pause|Jeda)\b' -timeoutSec 3)
        $mMinPlay = [ordered]@{
            IsIconic           = $iconicPlaying
            AudioStarted       = $isPlayingBefore
            AudioStillPlaying  = $stillPlaying
        }
        Print-SnapshotTable "Run $runIdx - minimized_playing_60s" $sMinPlay $mMinPlay
        $snapshots["minimized_playing_60s"] = [PSCustomObject]@{ Meta = $mMinPlay; Sample = $sMinPlay }

        $allRuns += [PSCustomObject]@{
            Run       = $runIdx
            RootPid   = $rootPid
            Snapshots = $snapshots
        }
    } finally {
        Stop-MusyricProcesses -targetPid $rootPid
    }
}

$summary = [ordered]@{}
foreach ($sc in $scenarioOrder) {
    $privs = @()
    $wsPrivs = @()
    $procCounts = @()
    $roleTotals = @{}

    foreach ($r in $allRuns) {
        $snap = $r.Snapshots[$sc].Sample
        $privs += [double]$snap.TotalPrivateMB
        $wsPrivs += [double]$snap.TotalWSPrivMB
        $procCounts += [double]$snap.TotalProcesses

        $runRolePriv = @{}
        $runRoleWs = @{}
        foreach ($p in $snap.Processes) {
            if (-not $runRolePriv.ContainsKey($p.Role)) {
                $runRolePriv[$p.Role] = 0.0
                $runRoleWs[$p.Role] = 0.0
            }
            $runRolePriv[$p.Role] += [double]$p.PrivateMB
            $runRoleWs[$p.Role] += [double]$p.WSPrivMB
        }
        foreach ($rk in $runRolePriv.Keys) {
            if (-not $roleTotals.ContainsKey($rk)) {
                $roleTotals[$rk] = @{ Priv = @(); Ws = @() }
            }
            $roleTotals[$rk].Priv += $runRolePriv[$rk]
            $roleTotals[$rk].Ws += $runRoleWs[$rk]
        }
    }

    $byRole = @()
    foreach ($rk in $roleTotals.Keys) {
        $byRole += [PSCustomObject]@{
            Role            = $rk
            MedianPrivateMB = Get-Median $roleTotals[$rk].Priv
            MedianWSPrivMB  = Get-Median $roleTotals[$rk].Ws
        }
    }
    $byRole = @($byRole | Sort-Object MedianWSPrivMB -Descending)

    $summary[$sc] = [PSCustomObject]@{
        MedianProcesses = Get-Median $procCounts
        MedianPrivateMB = Get-Median $privs
        MedianWSPrivMB  = Get-Median $wsPrivs
        ByRole          = $byRole
    }
}

Write-Host ""
Write-Host "================ SUMMARY (MEDIAN ACROSS $Runs RUN(S)) ================"
$sumRows = foreach ($sc in $scenarioOrder) {
    $s = $summary[$sc]
    [PSCustomObject]@{
        Scenario        = $sc
        MedianProcesses = $s.MedianProcesses
        MedianPrivateMB = $s.MedianPrivateMB
        MedianWSPrivMB  = $s.MedianWSPrivMB
    }
}
$sumRows | Format-Table -AutoSize | Out-String | Write-Host

if ($OutJson) {
    $dir = Split-Path -Parent $OutJson
    if ($dir -and -not (Test-Path $dir)) {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
    }
    $payload = [PSCustomObject]@{
        ExePath     = $ExePath
        Timestamp   = (Get-Date).ToString("o")
        Runs        = $Runs
        ColdWaitSec = $ColdWaitSec
        IdleWaitSec = $IdleWaitSec
        Summary     = $summary
        Details     = $allRuns
    }
    $payload | ConvertTo-Json -Depth 10 | Set-Content -Path $OutJson -Encoding UTF8
    Write-Host "Saved JSON benchmark to: $OutJson"
}
