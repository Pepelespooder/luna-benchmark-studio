param(
    [string]$Runner = '',
    [string]$KitRoot = '',
    [Parameter(ValueFromRemainingArguments=$true)]
    [string[]]$RunnerArgs = @()
)
$ErrorActionPreference = 'Continue'
# luna-perm-reset v3 begin function
function Reset-KitPermissions([string[]]$Paths) {
    try {
        $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
            [Security.Principal.WindowsBuiltInRole]::Administrator)
        if (-not $admin) { return }
        foreach ($p in $Paths) {
            if (-not $p -or -not (Test-Path -LiteralPath $p)) { continue }
            try {
                takeown /F $p /R /A /D Y 2>&1 | Out-Null
                if ($LASTEXITCODE -ne 0) { Write-Warning ("Reset-KitPermissions: takeown failed for {0} (exit {1})" -f $p, $LASTEXITCODE) }
            } catch { Write-Warning ("Reset-KitPermissions: takeown failed for {0}: {1}" -f $p, $_.Exception.Message) }
            try {
                icacls $p /reset /T /C /Q 2>&1 | Out-Null
                if ($LASTEXITCODE -ne 0) { Write-Warning ("Reset-KitPermissions: icacls failed for {0} (exit {1})" -f $p, $LASTEXITCODE) }
            } catch { Write-Warning ("Reset-KitPermissions: icacls failed for {0}: {1}" -f $p, $_.Exception.Message) }
        }
    } catch { Write-Warning ("Reset-KitPermissions failed: " + $_.Exception.Message) }
}
# luna-perm-reset v3 end function
$lunaResetPaths = @((Join-Path $KitRoot 'logs'), (Join-Path $KitRoot 'out'), (Join-Path $KitRoot 'zips'), (Join-Path $KitRoot 'failed_runs'))
# luna-perm-reset v3 begin pre
try { Reset-KitPermissions $lunaResetPaths } catch { Write-Warning ("Reset-KitPermissions failed: " + $_.Exception.Message) }
# luna-perm-reset v3 end pre
function ConvertTo-LunaQuotedArgument([string]$Value) {
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append('"')
    $bs = 0
    foreach ($ch in $Value.ToCharArray()) {
        if ($ch -eq '\') { $bs++ }
        elseif ($ch -eq '"') {
            [void]$sb.Append('\', (2 * $bs) + 1)
            [void]$sb.Append('"')
            $bs = 0
        } else {
            if ($bs -gt 0) { [void]$sb.Append('\', $bs); $bs = 0 }
            [void]$sb.Append($ch)
        }
    }
    if ($bs -gt 0) { [void]$sb.Append('\', 2 * $bs) }
    [void]$sb.Append('"')
    return $sb.ToString()
}
$code = 1
try {
    $lunaPowerShell = Join-Path $PSHOME 'powershell.exe'
    if (-not (Test-Path -LiteralPath $lunaPowerShell)) { $lunaPowerShell = 'powershell.exe' }
    $lunaArgLine = New-Object System.Text.StringBuilder
    [void]$lunaArgLine.Append('-NoProfile -ExecutionPolicy Bypass -File ')
    [void]$lunaArgLine.Append((ConvertTo-LunaQuotedArgument $Runner))
    foreach ($lunaArg in @($RunnerArgs)) {
        [void]$lunaArgLine.Append(' ')
        [void]$lunaArgLine.Append((ConvertTo-LunaQuotedArgument ([string]$lunaArg)))
    }
    $lunaPsi = New-Object System.Diagnostics.ProcessStartInfo
    $lunaPsi.FileName = $lunaPowerShell
    $lunaPsi.Arguments = $lunaArgLine.ToString()
    $lunaPsi.WorkingDirectory = [System.IO.Directory]::GetCurrentDirectory()
    $lunaPsi.UseShellExecute = $false
    $lunaProc = [System.Diagnostics.Process]::Start($lunaPsi)
    $lunaProc.WaitForExit()
    $global:LASTEXITCODE = $lunaProc.ExitCode
    $code = $LASTEXITCODE
} catch {
    Write-Warning ("FairBench runner failed: " + $_.Exception.Message)
    $code = 1
} finally {
    # luna-perm-reset v3 begin post
    $saved = $LASTEXITCODE
    if ($null -eq $saved) { $saved = 0 }
    try { Reset-KitPermissions $lunaResetPaths } catch { Write-Warning ("Reset-KitPermissions failed: " + $_.Exception.Message) }
    $global:LASTEXITCODE = $saved
    # luna-perm-reset v3 end post
}
exit $code
