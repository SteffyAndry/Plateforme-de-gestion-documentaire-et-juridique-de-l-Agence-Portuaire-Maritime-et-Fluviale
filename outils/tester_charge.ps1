<#
Test de charge de JDoc APMF (CDC 34, 35) sur une base separee Â« jdoc_charge Â».
Usage, depuis la racine du projet :
  .\outils\tester_charge.ps1 -Documents 300 -Duree 5     essai rapide
  .\outils\tester_charge.ps1                             20 000 documents, mesures de 15 s
  .\outils\tester_charge.ps1 -SansChargement             nouvelle mesure sur la base deja chargee
Arreter runserver, npm run dev et les taches planifiees pendant le test.
#>
param(
    [int]$Documents = 20000,
    [int]$Duree = 15,
    [string]$Niveaux = "1,10,30",
    [string]$Avance = "",
    [switch]$SansChargement
)
$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$env:PYTHONIOENCODING = "utf-8"
$racine = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $racine "backend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

$vars = @{}
Get-Content (Join-Path $backend ".env") | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') { $vars[$Matches[1]] = $Matches[2] }
}
$base = $vars["DB_NAME"]; $hote = $vars["DB_HOST"]; $port = $vars["DB_PORT"]; $proprietaire = $vars["DB_OWNER_USER"]
$cible = "jdoc_charge"
$horodatage = Get-Date -Format "yyyyMMdd_HHmmss"
$dossier = Join-Path $racine "charge\$horodatage"
New-Item -ItemType Directory -Path $dossier -Force | Out-Null

function Sql($baseCible, $commande) {
    $sortie = & psql.exe -U $proprietaire -h $hote -p $port -d $baseCible -t -A -q -c $commande 2>$null
    if ($LASTEXITCODE -ne 0) { throw "psql a echoue sur $baseCible : $commande" }
    return (($sortie | ForEach-Object { "$_" }) -join "`n").Trim()
}

$env:PGPASSWORD = $vars["DB_OWNER_PASSWORD"]
$serveur = $null
try {
    if (-not $SansChargement) {
        Write-Host "--- 1. Creation de la base $cible (copie de $base) ---"
        Sql $base "DROP DATABASE IF EXISTS $cible" | Out-Null
        Sql $base "CREATE DATABASE $cible OWNER $proprietaire" | Out-Null
        $dump = Join-Path $dossier "modele.dump"
        & pg_dump.exe -U $proprietaire -h $hote -p $port -Fc -f $dump $base
        if ($LASTEXITCODE -ne 0) { throw "pg_dump a echoue" }
        & pg_restore.exe -U $proprietaire -h $hote -p $port -d $cible --no-owner $dump 2> (Join-Path $dossier "pg_restore.log")
        Sql $cible "ALTER DATABASE $cible SET default_text_search_config = 'public.fr_unaccent'" | Out-Null
        Sql $cible "REVOKE ALL ON DATABASE $cible FROM PUBLIC" | Out-Null
        Sql $cible "GRANT CONNECT ON DATABASE $cible TO jdoc_app" | Out-Null

        Write-Host "--- 2. Chargement de $Documents documents ---"
        $env:DB_NAME = $cible
        $env:DJANGO_SETTINGS_MODULE = "config.settings_charge"
        & (Join-Path $backend "manage-owner.ps1") charger_charge --documents $Documents
        if ($LASTEXITCODE -ne 0) { throw "Le chargement a echoue (voir le message ci-dessus)." }

        Write-Host "--- 3. VACUUM ANALYZE ---"
        Sql $cible "VACUUM (ANALYZE)" | Out-Null
        $taille = Sql $cible "SELECT pg_size_pretty(pg_database_size(current_database()))"
        Write-Host "Taille de la base : $taille"
    }

    $env:DB_NAME = $cible
    $env:DJANGO_SETTINGS_MODULE = "config.settings_charge"

    Write-Host "--- 4. Serveur d'application (waitress, 8 fils) ---"
    & $python -m pip install waitress -q 2>&1 | Out-Null
    $serveur = Start-Process -FilePath $python `
        -ArgumentList "-m", "waitress", "--listen=127.0.0.1:8765", "--threads=8", "config.wsgi:application" `
        -WorkingDirectory $backend -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $dossier "serveur.out") -RedirectStandardError (Join-Path $dossier "serveur.err")
    $pret = $false
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Seconds 1
        try { if ((Invoke-WebRequest -Uri "http://127.0.0.1:8765/api/public/categories/" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200) { $pret = $true; break } } catch { }
    }
    if (-not $pret) { throw "Le serveur ne repond pas (voir $dossier\serveur.err)." }

    Write-Host "--- 5. Mesures ($Niveaux utilisateurs simultanes, $Duree s par mesure) ---"
    $arguments = @((Join-Path $racine "outils\mesurer_charge.py"), "--base", "http://127.0.0.1:8765", "--duree", $Duree, "--niveaux", $Niveaux, "--sortie", $dossier)
    if ($Avance) { $arguments += @("--avance", $Avance) }
    & $python @arguments 2>&1 | Tee-Object -FilePath (Join-Path $dossier "resultats.txt")
    Write-Host "`nResultats : $dossier\resultats.txt"
}
finally {
    if ($serveur -and -not $serveur.HasExited) { Stop-Process -Id $serveur.Id -Force }
    Remove-Item Env:DB_NAME, Env:DJANGO_SETTINGS_MODULE, Env:PGPASSWORD -ErrorAction SilentlyContinue
}
