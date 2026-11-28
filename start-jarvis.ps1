# Lance OpenJarvis : modele local + serveur API + interface web + veille vocale.
# Double-cliquez sur le raccourci "Jarvis" du Bureau pour l'utiliser.
#
# Options :
#   -Startup      Demarrage automatique a l'ouverture de session Windows :
#                 n'ouvre pas de navigateur, lance la veille vocale en
#                 arriere-plan.
#   -NoWake       Ne lance pas la veille vocale "OK Jarvis".
#   -NoBrowser    N'ouvre pas le navigateur.
#   -EnableAutostart  Remet le demarrage automatique en place (apres un
#                      arret definitif : stop-jarvis.ps1 -DisableAutostart).

param(
    [switch]$Startup,
    [switch]$NoWake,
    [switch]$NoBrowser,
    [switch]$EnableAutostart
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

# Le demarrage automatique a pu etre desactive par stop-jarvis.ps1 :
# on remet les raccourcis laisses de cote.
if ($EnableAutostart) {
    $startupFolder = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'
    $parked = Join-Path $env:USERPROFILE '.openjarvis\autostart-disabled'
    New-Item -ItemType Directory -Path $startupFolder -Force | Out-Null
    if (Test-Path $parked) {
        Get-ChildItem -Path $parked -Filter '*.lnk' -ErrorAction SilentlyContinue | ForEach-Object {
            Move-Item -Path $_.FullName -Destination (Join-Path $startupFolder $_.Name) -Force
        }
    }
    $shortcutScript = Join-Path $Root 'scripts\install-shortcuts.ps1'
    if (Test-Path $shortcutScript) {
        & $shortcutScript | Out-Null
    }
    Write-Host 'Demarrage automatique reactive.' -ForegroundColor Green
}

# uv est installe par winget mais n'est pas toujours dans le PATH de la session.
$UvDir = 'C:\Users\maher\AppData\Local\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe'
if (Test-Path $UvDir) {
    $env:PATH = "$UvDir;$Root\.venv\Scripts;$env:PATH"
}

# Parametres Ollama : sans Flash Attention, le kernel FA du pilote Blackwell
# (cudaFuncSetAttribute refuse la memoire dynamique demandee) fait tomber
# llama-server ET corrompt le contexte CUDA du systeme. 16384 aligne la
# fenetre de contexte d'Ollama sur celle du moteur pour eviter tout
# rechargement du runner.
$env:OLLAMA_FLASH_ATTENTION = '0'
$env:OLLAMA_CONTEXT_LENGTH = '16384'
$env:OLLAMA_KEEP_ALIVE = '10m'
$env:OLLAMA_MAX_LOADED_MODELS = '1'

$jarvis = Join-Path $Root '.venv\Scripts\jarvis.exe'
if (-not (Test-Path $jarvis)) {
    Write-Host "OpenJarvis n'est pas installe dans $Root" -ForegroundColor Red
    if (-not $Startup) { Read-Host 'Appuyez sur Entree pour fermer' }
    exit 1
}

# 1. Le moteur local doit tourner (Ollama). On le demarre s'il est absent.
function Test-OllamaUp {
    try {
        $r = Invoke-WebRequest -Uri 'http://127.0.0.1:11434/api/tags' -UseBasicParsing -TimeoutSec 3
        return $r.StatusCode -eq 200
    } catch {
        return $false
    }
}

$ollamaUp = Test-OllamaUp
if (-not $ollamaUp) {
    # Au demarrage de session, l'application Ollama (raccourci "Startup")
    # prend elle-meme le port : on lui laisse le temps avant de lancer notre
    # propre serveur, sinon les deux se disputent le port 11434.
    for ($i = 0; $i -lt 6; $i++) {
        Start-Sleep -Seconds 5
        if (Test-OllamaUp) { $ollamaUp = $true; break }
    }
}
if (-not $ollamaUp) {
    # "Get-Command ollama" echoue dans une session non interactive : on
    # cherche aussi l'installation par defaut.
    $ollamaExe = (Get-Command ollama -ErrorAction SilentlyContinue).Source
    if (-not $ollamaExe) {
        $candidates = @(
            (Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'),
            'C:\Program Files\Ollama\ollama.exe'
        )
        foreach ($candidate in $candidates) {
            if (Test-Path $candidate) { $ollamaExe = $candidate; break }
        }
    }
    if ($ollamaExe) {
        Start-Process -FilePath $ollamaExe -ArgumentList 'serve' -WindowStyle Hidden
        Start-Sleep -Seconds 5
    }
}

# 2. Serveur API + interface.
$guiArgs = @('gui')
if ($NoBrowser -or $Startup) { $guiArgs += '--no-browser' }
Start-Process -FilePath $jarvis -ArgumentList $guiArgs -WorkingDirectory $Root

# 3. Veille vocale "OK Jarvis" : ecoute en permanence, lance l'agent sur la
#    commande dictée et repond a voix haute. Un second "OK Jarvis" clot la
#    commande ; au-dela de 5 minutes de silence elle est abandonnee.
#
# Le daemon est lance via "python -m openjarvis.cli" et NON via jarvis.exe :
# "jarvis gui" demarre l'API avec "uv run", qui reinstalle les scripts de
# console du venv. Si le daemon tenait jarvis.exe ouvert, cette reinstallation
# echoue (os error 32) et l'API ne demarre pas.
if (-not $NoWake) {
    $python = Join-Path $Root '.venv\Scripts\python.exe'
    Start-Process -FilePath $python `
        -ArgumentList '-m', 'openjarvis.cli', 'wake' `
        -WorkingDirectory $Root `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $env:TEMP 'jarvis-wake-out.log') `
        -RedirectStandardError (Join-Path $env:TEMP 'jarvis-wake-err.log')
}

Write-Host 'OpenJarvis demarre : http://127.0.0.1:5173' -ForegroundColor Green
if (-not $NoWake) {
    Write-Host 'Veille vocale active : dites "OK Jarvis", puis votre commande, puis "OK Jarvis".' -ForegroundColor Cyan
}

# 4. Rapport de demarrage : une trace ecrite sur disque de ce que le
# demarrage automatique a reellement obtenu (services, veille vocale, voix,
# connecteurs). Utile meme si la session interactive ne reprend pas.
$reportScript = Join-Path $Root 'scripts\boot-report.ps1'
if (Test-Path $reportScript) {
    Start-Process -FilePath 'powershell.exe' `
        -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-WindowStyle', 'Hidden', `
                      '-File', $reportScript `
        -WindowStyle Hidden
}

if (-not $Startup) {
    Read-Host 'Appuyez sur Entree pour fermer cette fenetre'
}
