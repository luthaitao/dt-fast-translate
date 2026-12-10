param(
    [switch]$Uninstall
)

# "DT" + Chinese 快翻 (U+5FEB U+7FFB), kept ASCII-only for PowerShell 5.1 encoding safety
$name = [string][char]0x0044 + [char]0x0054 + [char]0x5FEB + [char]0x7FFB
$exeName = $name + '.exe'
$exe = Join-Path $PSScriptRoot ('dist\' + $exeName)
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'

if ($Uninstall) {
    Remove-ItemProperty -Path $runKey -Name $name -ErrorAction SilentlyContinue
    Write-Host 'Autostart removed.'
} else {
    if (-not (Test-Path $exe)) {
        Write-Host ('Not found: ' + $exe)
        exit 1
    }
    $cmd = '"' + $exe + '" --background'
    New-ItemProperty -Path $runKey -Name $name -Value $cmd -PropertyType String -Force | Out-Null
    Write-Host 'Autostart installed: DT Fast Translate starts in background, press Alt+Q to show.'
}
