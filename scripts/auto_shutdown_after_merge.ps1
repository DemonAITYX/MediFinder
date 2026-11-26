param(
    [int]$DelayMinutes = 15,
    [string]$Reason = "MediFinder: Proses merge dan sync data selesai. Laptop akan shutdown otomatis.",
    [switch]$Cancel,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

if ($Cancel) {
    Write-Host "Membatalkan jadwal auto-shutdown Windows (shutdown /a)..."
    if ($DryRun) {
        Write-Host "[DRY-RUN] shutdown.exe /a"
        exit 0
    }
    shutdown.exe /a
    exit $LASTEXITCODE
}

if ($DelayMinutes -lt 1) {
    throw "DelayMinutes harus >= 1 menit."
}

$delaySeconds = $DelayMinutes * 60
$targetTime = (Get-Date).AddMinutes($DelayMinutes).ToString("yyyy-MM-dd HH:mm:ss")

Write-Host "============================================================"
Write-Host " AUTO-SHUTDOWN DIJADWALKAN ($DelayMinutes menit / $delaySeconds detik)"
Write-Host " Perkiraan mati : $targetTime"
Write-Host " Batalkan cepat : powershell -File scripts/auto_shutdown_after_merge.ps1 -Cancel (atau: shutdown /a)"
Write-Host "============================================================"

if ($DryRun) {
    Write-Host "[DRY-RUN] shutdown.exe /s /t $delaySeconds /c `"$Reason`""
    exit 0
}

shutdown.exe /s /t $delaySeconds /c $Reason
if ($LASTEXITCODE -ne 0) {
    throw "Gagal menjadwalkan shutdown (exit code $LASTEXITCODE)."
}
