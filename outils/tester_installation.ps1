<#
Test d'installation sur environnement propre (CDC 44 : procedure d'installation).
Cree un environnement Python vierge dans charge\venv_installation, y installe backend\requirements.txt,
verifie les imports, lance la verification Django et des suites de tests avec ce nouvel environnement,
puis ecrit backend\requirements.lock.txt (versions exactes validees) si tout a reussi.
Usage, depuis la racine du projet :   .\outils\tester_installation.ps1
Necessite un acces Internet (pip) et le fichier backend\.env. Le venv actif sert seulement a creer le nouveau.
#>
param([string[]]$Tests = @("apps.indexation", "apps.ged", "apps.recherche"))
$ErrorActionPreference = "Continue"
$utf8 = New-Object System.Text.UTF8Encoding($false)
$racine = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $racine "backend"
$venv = Join-Path $racine "charge\venv_installation"
$py = Join-Path $venv "Scripts\python.exe"

function Verifier($etape) { if ($LASTEXITCODE -ne 0) { throw "Echec : $etape (code $LASTEXITCODE)" } }

if (Test-Path $venv) { Remove-Item -Recurse -Force $venv }

Write-Host "--- 1. Environnement vierge ---"
python -m venv $venv
Verifier "creation de l'environnement"

Write-Host "--- 2. Installation de backend\requirements.txt ---"
& $py -m pip install --upgrade pip -q
Verifier "mise a jour de pip"
& $py -m pip install -r (Join-Path $backend "requirements.txt") -q
Verifier "installation des dependances"

Write-Host "--- 3. Imports ---"
& $py -c "import django, rest_framework, psycopg, environ, pyotp, cryptography, segno, pypdf, pypdfium2, PIL; print('Imports OK, Django', django.get_version())"
Verifier "imports"

Write-Host "--- 4. Verification Django et tests avec le nouvel environnement ---"
$vars = @{}
Get-Content (Join-Path $backend ".env") | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') { $vars[$Matches[1]] = $Matches[2] }
}
$env:DB_USER = $vars["DB_OWNER_USER"]
$env:DB_PASSWORD = $vars["DB_OWNER_PASSWORD"]
Push-Location $backend
try {
    & $py manage.py check
    Verifier "manage.py check"
    foreach ($t in $Tests) {
        & $py manage.py test $t --noinput
        Verifier "tests $t"
    }
}
finally {
    Pop-Location
    Remove-Item Env:DB_USER, Env:DB_PASSWORD -ErrorAction SilentlyContinue
}

Write-Host "--- 5. Versions exactes validees ---"
$gel = & $py -m pip freeze
[System.IO.File]::WriteAllLines((Join-Path $backend "requirements.lock.txt"), [string[]]$gel, $utf8)
Write-Host ("backend\requirements.lock.txt : {0} paquets" -f $gel.Count)
$gel
Write-Host "`n=== INSTALLATION PROPRE VALIDEE ==="
