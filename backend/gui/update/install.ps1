param(
    [Parameter(Mandatory=$true)][int]$OldProcess,
    [Parameter(Mandatory=$true)][string]$Executable,
    [Parameter(Mandatory=$true)][string]$Package,
    [ValidateSet("inno", "win-portable")][string]$Kind
)
$ErrorActionPreference = "Stop"
$work = $PSScriptRoot
$target = Split-Path -Parent $Executable
$previous = Join-Path $work "previous"
$saved = @()
$placed = @()
$keepBackup = $false
# Keep other instances out after the old Qt process releases its application lock.
$sha = [Security.Cryptography.SHA256]::Create()
$hash = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Executable.ToUpperInvariant()))
$mutexName = "Local\WenCe-Update-" + [BitConverter]::ToString($hash)
$mutex = [Threading.Mutex]::new($false, $mutexName)
try {
    if (!$mutex.WaitOne(0)) { exit 8 }
} catch [Threading.AbandonedMutexException] {
    # The previous helper exited without releasing ownership.
}
function Show-UpdateError([string]$message) {
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($message, "WenCe AI", "OK", "Error")
}
try {
    [IO.File]::WriteAllText((Join-Path $work "ready"), "")
    $old = Get-Process -Id $OldProcess -ErrorAction SilentlyContinue
    if ($old -and !$old.WaitForExit(60000)) { throw "WenCe AI is still running." }
    if ($Kind -eq "inno") {
        $setup = Start-Process -FilePath $Package -ArgumentList @('/SILENT', '/NORESTART', '/NOCLOSEAPPLICATIONS', "/DIR=`"$target`"") -Wait -PassThru
        if ($setup.ExitCode -notin 0, 2, 5) { throw "Setup failed (exit $($setup.ExitCode))." }
    } else {
        New-Item -ItemType Directory -Path $previous | Out-Null
        try {
            foreach ($name in @("_internal", "wence_ai.exe")) {
                $current = Join-Path $target $name
                Move-Item -LiteralPath $current -Destination $previous
                $saved += $name
                Move-Item -LiteralPath (Join-Path $work "wence_ai/$name") -Destination $current
                $placed += $name
            }
        } catch {
            $keepBackup = $true
            foreach ($name in $placed) {
                Move-Item -LiteralPath (Join-Path $target $name) -Destination (Join-Path $work "wence_ai/$name")
            }
            foreach ($name in $saved) {
                Move-Item -LiteralPath (Join-Path $previous $name) -Destination (Join-Path $target $name)
            }
            $keepBackup = $false
            throw
        }
    }
} catch {
    Show-UpdateError $_.Exception.Message
}
try {
    if (!$old -or $old.HasExited) { Start-Process -FilePath $Executable -WorkingDirectory $target }
} catch {
    Show-UpdateError $_.Exception.Message
} finally {
    $mutex.ReleaseMutex()
    $mutex.Dispose()
    Set-Location ([IO.Path]::GetTempPath())
    if (!$keepBackup) { Remove-Item -LiteralPath $work -Recurse -Force }
}
