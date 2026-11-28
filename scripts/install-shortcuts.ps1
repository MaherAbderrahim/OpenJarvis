# (Re)cree les raccourcis d'OpenJarvis : le Bureau et le demarrage automatique.
#
#   Bureau   "Jarvis"          -> demarre tout OpenJarvis
#   Bureau   "Arreter Jarvis"  -> arrete tout OpenJarvis
#   Demarrage "Jarvis"         -> demarre tout a l'ouverture de session
#   Demarrage "Ollama"         -> le moteur local
#
# Les icones viennent de assets\ : le logo du projet et un bouton rouge
# d'arret.
#
# Ce script n'ecrit que dans le profil de l'utilisateur (aucun rights
# d'administrateur necessaires).

param(
    [switch]$NoAutostart
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Root

$startup = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'
$desktop = [Environment]::GetFolderPath('Desktop')

$startIcon = Join-Path $Root 'assets\jarvis.ico'
$stopIcon = Join-Path $Root 'assets\jarvis-stop.ico'

# "Arreter Jarvis" : l'accent est construit a partir de son code Unicode
# pour que le script reste lisible par PowerShell 5.1 (ANSI).
$stopName = 'Arr' + [char]0x00EA + 'ter Jarvis'

$shell = New-Object -ComObject WScript.Shell

function New-Shortcut {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Target,
        [string]$Arguments = '',
        [string]$WorkingDirectory = '',
        [string]$IconLocation = ''
    )

    $shortcut = $shell.CreateShortcut($Path)
    $shortcut.TargetPath = $Target
    $shortcut.Arguments = $Arguments
    $shortcut.WorkingDirectory = $WorkingDirectory
    $shortcut.WindowStyle = 7   # minimise
    if ($IconLocation -and (Test-Path $IconLocation)) {
        $shortcut.IconLocation = "$IconLocation,0"
    }
    $shortcut.Save()
    Write-Host "  $Path"
}

Write-Host 'Raccourcis OpenJarvis :' -ForegroundColor Cyan

# --- Bureau -----------------------------------------------------------------
New-Shortcut -Path (Join-Path $desktop 'Jarvis.lnk') `
    -Target 'powershell.exe' `
    -Arguments "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\start-jarvis.ps1`"" `
    -WorkingDirectory $Root `
    -IconLocation $startIcon

New-Shortcut -Path (Join-Path $desktop "$stopName.lnk") `
    -Target 'powershell.exe' `
    -Arguments "-NoProfile -ExecutionPolicy Bypass -File `"$Root\stop-jarvis.ps1`" -DisableAutostart" `
    -WorkingDirectory $Root `
    -IconLocation $stopIcon

# --- Demarrage automatique --------------------------------------------------
if (-not $NoAutostart) {
    New-Item -ItemType Directory -Path $startup -Force | Out-Null

    New-Shortcut -Path (Join-Path $startup 'Jarvis.lnk') `
        -Target 'powershell.exe' `
        -Arguments "-ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\start-jarvis.ps1`" -Startup" `
        -WorkingDirectory $Root `
        -IconLocation $startIcon

    $ollamaApp = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'
    $ollamaIcon = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\app.ico'
    if (Test-Path $ollamaApp) {
        New-Shortcut -Path (Join-Path $startup 'Ollama.lnk') `
            -Target $ollamaApp `
            -WorkingDirectory (Split-Path -Parent $ollamaApp) `
            -IconLocation $ollamaIcon
    }
} else {
    Write-Host '  (demarrage automatique laisse intact)'
}

Write-Host 'Termine.' -ForegroundColor Green
