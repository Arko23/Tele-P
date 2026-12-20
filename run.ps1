$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $ScriptDir ".venv\Scripts\python.exe"
$PythonWExe = Join-Path $ScriptDir ".venv\Scripts\pythonw.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtual environment not found at '$ScriptDir\.venv'. Run: py -3 -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt"
    exit 1
}

if ($args.Count -gt 0 -and $args[0] -eq "--cli") {
    $rest = if ($args.Count -gt 1) { $args[1..($args.Count - 1)] } else { @() }
    & $PythonExe (Join-Path $ScriptDir "copilot.py") @rest
    exit $LASTEXITCODE
}

if (Test-Path $PythonWExe) {
    Start-Process -FilePath $PythonWExe -ArgumentList (@(Join-Path $ScriptDir "gui.py") + $args)
} else {
    & $PythonExe (Join-Path $ScriptDir "gui.py") @args
}
