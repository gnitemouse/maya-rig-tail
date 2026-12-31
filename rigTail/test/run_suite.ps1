# Run the Rig Tail headless test suite with one Maya version's mayapy.
#
#   rigTail\test\run_suite.ps1 -Version 2027 -Out <folder>
#   rigTail\test\run_suite.ps1 -Version 2024 -Tests compile,picker -Out <folder>
#
# Writes <test>.log for each test and summary.txt to -Out, and prints PASS or
# FAIL per test. The tests' temp files go to -Out\tmp, so that several versions
# can run at once. Read the log of a failure: the exit code says only that
# something failed, not which check.
param(
    [Parameter(Mandatory)][ValidateSet('2024', '2025', '2027')][string]$Version,
    [Parameter(Mandatory)][string]$Out,
    [string[]]$Tests = @('compile', 'meta', 'matchpose', 'pose', 'space', 'layout', 'removal', 'keep', 'picker', 'ui_sync', 'undo')
)
$ErrorActionPreference = 'Continue'
$env:MAYA_SKIP_USERSETUP_PY = '1'
$mayapy = "C:\Program Files\Autodesk\Maya$Version\bin\mayapy.exe"
if (-not (Test-Path $mayapy)) { throw "No mayapy at $mayapy" }
# This file sits in <repo>\rigTail\test
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
New-Item -ItemType Directory -Force $Out | Out-Null
$Out = (Resolve-Path $Out).Path
$Tests = $Tests | ForEach-Object { $_ -split ',' } | Where-Object { $_ }
# The tests write files with fixed names to the temp folder. Each run gets a
# folder of its own, emptied first, so that the versions can run side by side
$tmp = Join-Path $Out 'tmp'
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
New-Item -ItemType Directory $tmp | Out-Null
$oldTemp = $env:TEMP, $env:TMP
$env:TEMP = $env:TMP = $tmp

$pre = "import sys; sys.path[:0] = ['rigTail/scripts', 'rigTail/test']; "
$std = $pre + "import maya.standalone; maya.standalone.initialize(); "
$png = (Join-Path $Out 'picker.png') -replace '\\', '/'
$cases = [ordered]@{
    # Compiled, not imported, so every file is checked and Maya need not start
    compile   = "import glob, sys; bad = []`nfor f in sorted(glob.glob('rigTail/scripts/*.py') + glob.glob('rigTail/test/*.py')):`n    try: compile(open(f, encoding='utf-8').read(), f, 'exec')`n    except SyntaxError as e: bad.append(f'{f}:{e.lineno}: {e.msg}')`nprint('\n'.join(bad) or 'all modules compile'); sys.exit(1 if bad else 0)"
    meta      = $std + "import rig_tail_meta_test as t; sys.exit(0 if t.run_all() else 1)"
    matchpose = $std + "import rig_tail_matchpose_test as t; sys.exit(0 if t.run_all() else 1)"
    pose      = $std + "import rig_tail_pose_test as t; sys.exit(0 if t.run_all() else 1)"
    space     = $std + "import rig_tail_space_test as t; sys.exit(0 if t.run_all() else 1)"
    layout    = $std + "import rig_tail_layout_test as t; sys.exit(0 if t.run_all() else 1)"
    removal   = $std + "import rig_tail_removal_test as t; sys.exit(0 if t.run_all() else 1)"
    keep      = $std + "import rig_tail_keep_test as t; sys.exit(0 if t.run_all() else 1)"
    # main() makes the offscreen QApplication before Maya starts; True when all pass
    picker    = $pre + "import rig_tail_picker_test as t; sys.exit(0 if t.main('$png') is True else 1)"
    ui_sync   = $pre + "import rig_tail_ui_sync_test as t; sys.exit(0 if t.main() is True else 1)"
    undo      = $pre + "import rig_tail_undo_test as t; sys.exit(0 if t.main() is True else 1)"
}

Push-Location $repo
try {
    $summary = @("Maya $Version  $(Get-Date -Format s)")
    foreach ($name in $Tests) {
        if (-not $cases.Contains($name)) { $summary += "{0,-10} UNKNOWN TEST" -f $name; continue }
        $log = Join-Path $Out "$name.log"
        $sw = [Diagnostics.Stopwatch]::StartNew()
        & $mayapy -c $cases[$name] *> $log
        $code = $LASTEXITCODE
        $fails = @(Select-String -Path $log -Pattern '\bFAIL').Count
        $verdict = if ($code -eq 0) { 'PASS' } else { 'FAIL' }
        $summary += "{0,-10} {1} exit={2} {3:n0}s  FAIL lines in log: {4}" -f $name, $verdict, $code, $sw.Elapsed.TotalSeconds, $fails
    }
    $summary | Set-Content (Join-Path $Out 'summary.txt')
    $summary
} finally {
    Pop-Location
    $env:TEMP, $env:TMP = $oldTemp
}
