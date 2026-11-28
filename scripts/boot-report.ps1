# Rapport de demarrage automatique d'OpenJarvis.
#
# Lance par start-jarvis.ps1 juste apres le demarrage de l'interface et de la
# veille vocale. Il attend que les services soient repondants, puis ecrit un
# resume dans %USERPROFILE%\.openjarvis\boot-report.txt : utile pour verifier
# d'un coup d'oeil ce que le demarrage automatique a reellement obtenu, et
# pour disposer d'une trace meme si la session interactive ne reprend pas.

param(
    [int]$WaitSeconds = 120,
    [string]$ReportPath = ''
)

$ErrorActionPreference = 'SilentlyContinue'

if (-not $ReportPath) {
    $ReportPath = Join-Path $env:USERPROFILE '.openjarvis\boot-report.txt'
}

function Test-Port {
    param([int]$Port)
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $client.Connect('127.0.0.1', $Port)
        $client.Close()
        return $true
    } catch {
        return $false
    }
}

# Attente que l'API reponde (le lanceur demarre l'interface, qui demarre
# l'API via uv : cela peut prendre quelques secondes).
$deadline = (Get-Date).AddSeconds($WaitSeconds)
while ((Get-Date) -lt $deadline) {
    if (Test-Port -Port 8000) { break }
    Start-Sleep -Seconds 3
}
Start-Sleep -Seconds 5

$lines = @()
$lines += "Rapport de demarrage OpenJarvis - $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
$lines += ''

# Services
$lines += '--- Services ---'
foreach ($port in @(8000, 5173, 11434)) {
    $names = switch ($port) {
        8000  { 'API OpenJarvis' }
        5173  { 'Interface web (Vite)' }
        11434 { 'Moteur Ollama' }
    }
    $state = if (Test-Port -Port $port) { 'en ecoute' } else { 'ABSENT' }
    $lines += ("  {0,-22} port {1,-6} {2}" -f $names, $port, $state)
}

# Veille vocale
# On ne se fie pas au seul fichier PID : apres un redemarrage, le systeme
# reutilise les numeros de PID, et un fichier perime designe alors un
# processus sans rapport. On cherche le vrai processus.
$lines += ''
$lines += '--- Veille vocale "OK Jarvis" ---'
$wakeProc = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'openjarvis\.cli\s+wake' } |
    Select-Object -First 1
if ($wakeProc) {
    $lines += "  daemon ACTIF (PID $($wakeProc.ProcessId), cree $($wakeProc.CreationDate))"
} else {
    $lines += '  daemon INACTIF'
}

$wakeLog = Join-Path $env:USERPROFILE '.openjarvis\wake.log'
if (Test-Path $wakeLog) {
    $lines += '  journal (dernieres lignes) :'
    $tail = Get-Content $wakeLog -Tail 6 -ErrorAction SilentlyContinue
    foreach ($line in $tail) { $lines += "    $line" }
}

# Voix
$lines += ''
$lines += '--- Voix ---'
try {
    $voices = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/v1/speech/tts/voices' -TimeoutSec 15
    $lines += ("  catalogue : {0} voix" -f $voices.voices.Count)
    $lines += ("  moteur    : {0}" -f $voices.backend)
    $lines += ("  active    : {0}" -f $voices.voice_id)
    $fr = @($voices.voices | Where-Object { $_.language -like 'fr*' })
    $lines += ("  francaises: {0}" -f $fr.Count)
} catch {
    $lines += "  catalogue indisponible : $($_.Exception.Message)"
}

# Connecteurs
$lines += ''
$lines += '--- Connecteurs Google ---'
$connectors = Join-Path $env:USERPROFILE '.openjarvis\connectors'
if (Test-Path $connectors) {
    foreach ($name in @('gmail', 'gdrive', 'gcalendar', 'gcontacts', 'google_tasks')) {
        $found = Get-ChildItem $connectors -Filter "*$name*" -ErrorAction SilentlyContinue
        $lines += ("  {0,-14} {1}" -f $name, $(if ($found) { 'connecte' } else { 'absent' }))
    }
} else {
    $lines += '  aucun dossier de connecteurs'
}

$dir = Split-Path -Parent $ReportPath
if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
$lines | Set-Content -Path $ReportPath -Encoding UTF8
Write-Host "Rapport ecrit : $ReportPath"
