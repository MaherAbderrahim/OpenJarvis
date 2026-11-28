# Arrete tout OpenJarvis : veille vocale, serveur API, interface web, moteur Ollama.
# Double-cliquez sur le raccourci "Arreter Jarvis" du Bureau pour tout couper.
#
# Options :
#   -DisableAutostart  Coupe aussi le demarrage automatique : au prochain
#                       allumage du PC, ni Jarvis ni Ollama ne se lancent.
#   -Silent            Ne demande rien a la fin (utile en ligne de commande).

param(
    [switch]$DisableAutostart,
    [switch]$Silent
)

$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

$stopped = New-Object System.Collections.ArrayList

function Stop-Matching {
    <#
        Arrete les processus dont la ligne de commande contient $Pattern.
        $Name limite la recherche a un nom de programme.
    #>
    param(
        [Parameter(Mandatory = $true)][string]$Pattern,
        [string]$Name = '',
        [string]$Label = ''
    )

    $processes = Get-CimInstance Win32_Process -Filter "Name='$Name'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like $Pattern }

    foreach ($process in $processes) {
        # On ne s'arrete pas soi-meme.
        if ($process.ProcessId -eq $PID) { continue }
        try {
            Stop-Process -Id $process.ProcessId -Force -ErrorAction Stop
            [void]$stopped.Add(("{0} (PID {1})" -f $Label, $process.ProcessId))
        } catch {
            Write-Host "  Impossible d'arreter $Label (PID $($process.ProcessId))" -ForegroundColor Yellow
        }
    }
}

function Test-PortFree {
    param([int]$Port)
    $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return -not $connection
}

Write-Host 'Arret d''OpenJarvis...' -ForegroundColor Cyan

# 1. La veille vocale.
Stop-Matching -Pattern '*openjarvis.cli wake*' -Name 'python.exe' -Label 'Veille vocale'

# 2. Le serveur API et son lanceur.
Stop-Matching -Pattern '*openjarvis.cli serve*' -Name 'python.exe' -Label 'Serveur API'
Stop-Matching -Pattern '*openjarvis.cli gui*' -Name 'python.exe' -Label 'Interface'
Stop-Matching -Pattern 'gui*' -Name 'jarvis.exe' -Label 'Interface'

# 3. L'interface de developpement (Vite), si elle tourne.
Stop-Matching -Pattern '*vite*' -Name 'node.exe' -Label 'Interface Vite'

# 4. Le moteur local (Ollama).
$ollamaProcesses = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object {
        $_.Name -like 'ollama*' -or
        ($_.CommandLine -and $_.CommandLine -like '*Ollama*ollama*')
    }
foreach ($process in $ollamaProcesses) {
    if ($process.ProcessId -eq $PID) { continue }
    try {
        Stop-Process -Id $process.ProcessId -Force -ErrorAction Stop
        [void]$stopped.Add(("Ollama (PID {0})" -f $process.ProcessId))
    } catch {
        Write-Host "  Impossible d'arreter Ollama (PID $($process.ProcessId))" -ForegroundColor Yellow
    }
}

Start-Sleep -Seconds 1

# 5. Le demarrage automatique.
if ($DisableAutostart) {
    $startup = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'
    $parked = Join-Path $env:USERPROFILE '.openjarvis\autostart-disabled'
    if (-not (Test-Path $parked)) {
        New-Item -ItemType Directory -Path $parked -Force | Out-Null
    }
    foreach ($name in @('Jarvis.lnk', 'Ollama.lnk')) {
        $source = Join-Path $startup $name
        if (-not (Test-Path $source)) { continue }
        # Le fichier peut etre encore verrouille par l'application Ollama
        # qui vient d'etre arretee : on reessaie quelques fois.
        $moved = $false
        for ($attempt = 1; $attempt -le 5 -and -not $moved; $attempt++) {
            try {
                Move-Item -Path $source -Destination (Join-Path $parked $name) -Force -ErrorAction Stop
                $moved = $true
            } catch {
                Start-Sleep -Seconds 1
            }
        }
        if ($moved) {
            [void]$stopped.Add(("Demarrage automatique : $name desactive"))
        } else {
            Write-Host "  Impossible de desactiver le demarrage automatique de $name" -ForegroundColor Yellow
        }
    }
}

Write-Host ''
if ($stopped.Count -gt 0) {
    Write-Host 'Arrete :' -ForegroundColor Green
    foreach ($item in $stopped) {
        Write-Host "  - $item"
    }
} else {
    Write-Host 'Rien ne tournait deja.' -ForegroundColor Green
}

Write-Host ''
foreach ($port in 8000, 5173, 11434) {
    if (Test-PortFree -Port $port) {
        Write-Host ("  port {0} : libre" -f $port)
    } else {
        Write-Host ("  port {0} : encore occupe" -f $port) -ForegroundColor Yellow
    }
}

if ($DisableAutostart) {
    Write-Host ''
    Write-Host 'Demarrage automatique desactive.' -ForegroundColor Cyan
    Write-Host 'Pour le remettre : Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File ""D:\Dev_D\Jarvis\start-jarvis.ps1"" -EnableAutostart" -WindowStyle Hidden'
}

Write-Host ''
Write-Host 'OpenJarvis est arrete.' -ForegroundColor Green

if (-not $Silent) {
    Read-Host 'Appuyez sur Entree pour fermer cette fenetre'
}
