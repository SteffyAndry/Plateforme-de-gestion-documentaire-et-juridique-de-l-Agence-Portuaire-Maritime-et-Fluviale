<#
Test de sauvegarde et de restauration complete de JDoc APMF (CDC 26, 42, 43).
Usage, depuis la racine du projet :   .\outils\tester_restauration.ps1
Sauvegarde la base et les fichiers, restaure dans une base separee (jdoc_restauration par defaut),
compare les deux, reconstruit les index, controle la recherche et lance l'application sur la base restauree.
La base source n'est pas modifiee.
Par defaut la source est la base du fichier backend\.env. Pour tester la base de charge :
  .\outils\tester_restauration.ps1 -BaseSource jdoc_charge -Stockage C:\dev\jdoc-apmf\charge\stockage_mesure -BaseRestauration jdoc_charge_restauration
Arreter le serveur Django et les taches planifiees pendant le test.
#>
param(
    [string]$BaseRestauration = "jdoc_restauration",
    [string]$BaseSource = "",
    [string]$Stockage = ""
)
$ErrorActionPreference = "Continue"
$racine = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $racine "backend"

$vars = @{}
Get-Content (Join-Path $backend ".env") | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') { $vars[$Matches[1]] = $Matches[2] }
}
$base = if ($BaseSource) { $BaseSource } else { $vars["DB_NAME"] }
$hote = $vars["DB_HOST"]
$port = $vars["DB_PORT"]
$proprietaire = $vars["DB_OWNER_USER"]
$stockage = if ($Stockage) { $Stockage } elseif ($vars["JDOC_STOCKAGE_ROOT"]) { $vars["JDOC_STOCKAGE_ROOT"] } else { Join-Path $racine "stockage" }
$python = Join-Path $backend ".venv\Scripts\python.exe"

$horodatage = Get-Date -Format "yyyyMMdd_HHmmss"
$dossier = Join-Path $racine "sauvegardes\$horodatage"
New-Item -ItemType Directory -Path $dossier -Force | Out-Null
$rapport = Join-Path $dossier "rapport.txt"
function Ecrire($texte) { Write-Host $texte; Add-Content -Path $rapport -Value $texte -Encoding UTF8 }

function Sql($baseCible, $sql) {
    $sortie = & psql.exe -U $proprietaire -h $hote -p $port -d $baseCible -t -A -q -c $sql 2>$null
    if ($LASTEXITCODE -ne 0) { throw "psql a echoue sur $baseCible : $sql" }
    return (($sortie | ForEach-Object { "$_" }) -join "`n").Trim()
}

function Mesures($baseCible) {
    $m = [ordered]@{}
    foreach ($t in "accounts_utilisateur", "ged_document", "ged_version", "juridique_textejuridique",
                   "publication_publication", "workflow_workflowtransition", "audit_auditlog") {
        $m["lignes $t"] = Sql $baseCible "SELECT count(*) FROM $t"
        $m["empreinte des id $t"] = Sql $baseCible "SELECT coalesce(md5(string_agg(id::text, ',' ORDER BY id)), 'vide') FROM $t"
    }
    $m["audit : problemes de chaine"] = Sql $baseCible "SELECT count(*) FROM audit_verifier_chaine()"
    $m["declencheurs applicatifs"] = Sql $baseCible "SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal"
    $m["jdoc_app peut ecrire ged_document"] = Sql $baseCible "SELECT has_table_privilege('jdoc_app','ged_document','INSERT')"
    $m["jdoc_app peut se connecter"] = Sql $baseCible "SELECT has_database_privilege('jdoc_app', current_database(), 'CONNECT')"
    $m["recherche : configuration par defaut"] = Sql $baseCible "SHOW default_text_search_config"
    $m["recherche : documents correspondant a redevance"] = Sql $baseCible "SELECT count(*) FROM ged_document WHERE search_vector @@ plainto_tsquery('public.fr_unaccent', 'redevance')"
    $m["recherche : contenus correspondant a redevance"] = Sql $baseCible "SELECT count(*) FROM indexation_contenuindexe WHERE search_vector @@ plainto_tsquery('public.fr_unaccent', 'redevance')"
    return $m
}

$env:PGPASSWORD = $vars["DB_OWNER_PASSWORD"]
$ecarts = 0
try {
    Ecrire "=== Test de restauration JDoc APMF - $horodatage ==="
    Ecrire "Base source : $base | base de restauration : $BaseRestauration | fichiers : $stockage | dossier : $dossier"

    Ecrire "`n--- 1. Mesures de la base source ---"
    $avant = Mesures $base
    Ecrire ("Taille de la base source : " + (Sql $base "SELECT pg_size_pretty(pg_database_size(current_database()))"))

    Ecrire "`n--- 2. Sauvegarde ---"
    $dump = Join-Path $dossier "$base.dump"
    $chrono = [System.Diagnostics.Stopwatch]::StartNew()
    & pg_dump -U $proprietaire -h $hote -p $port -Fc -f $dump $base
    if ($LASTEXITCODE -ne 0) { throw "pg_dump a echoue" }
    $chrono.Stop()
    Ecrire ("Dump : {0:N2} Mo en {1:N1} s" -f ((Get-Item $dump).Length / 1MB), $chrono.Elapsed.TotalSeconds)

    & pg_dumpall -U $proprietaire -h $hote -p $port --globals-only --no-role-passwords -f (Join-Path $dossier "roles.sql") 2>$null
    Ecrire ("Roles (globals) : " + $(if (Test-Path (Join-Path $dossier "roles.sql")) { "ecrits" } else { "NON ECRITS (droits insuffisants, a faire avec un superutilisateur)" }))

    & robocopy $stockage (Join-Path $dossier "stockage") /E /XD _tmp /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy a echoue (code $LASTEXITCODE)" }
    Copy-Item (Join-Path $backend ".env") (Join-Path $dossier "env.sauvegarde") -Force
    Ecrire "Fichiers originaux et .env copies (le dossier contient des secrets : ne jamais le partager)."

    Ecrire "`n--- 3. Restauration dans $BaseRestauration ---"
    Sql $base "DROP DATABASE IF EXISTS $BaseRestauration" | Out-Null
    Sql $base "CREATE DATABASE $BaseRestauration OWNER $proprietaire" | Out-Null
    $journalRestauration = Join-Path $dossier "pg_restore.log"
    $chrono = [System.Diagnostics.Stopwatch]::StartNew()
    & pg_restore -U $proprietaire -h $hote -p $port -d $BaseRestauration --no-owner $dump 2> $journalRestauration
    $codeRestauration = $LASTEXITCODE
    $chrono.Stop()
    $erreurs = @(Select-String -Path $journalRestauration -Pattern "error|erreur" -ErrorAction SilentlyContinue)
    Ecrire ("pg_restore : code {0}, {1} ligne(s) d'erreur dans pg_restore.log, duree {2:N1} s" -f $codeRestauration, $erreurs.Count, $chrono.Elapsed.TotalSeconds)
    $erreurs | Select-Object -First 12 | ForEach-Object { Ecrire ("   " + $_.Line.Trim()) }

    Ecrire "Elements hors dump de base, retablis apres restauration (reglages de base de donnees) :"
    Sql $BaseRestauration "ALTER DATABASE $BaseRestauration SET default_text_search_config = 'public.fr_unaccent'" | Out-Null
    Sql $BaseRestauration "REVOKE ALL ON DATABASE $BaseRestauration FROM PUBLIC" | Out-Null
    Sql $BaseRestauration "GRANT CONNECT ON DATABASE $BaseRestauration TO jdoc_app" | Out-Null
    Ecrire "   default_text_search_config, REVOKE PUBLIC, GRANT CONNECT jdoc_app"

    Ecrire "`n--- 4. Comparaison des bases ---"
    $apres = Mesures $BaseRestauration
    foreach ($cle in $avant.Keys) {
        if ($avant[$cle] -eq $apres[$cle]) {
            Ecrire ("OK     {0} : {1}" -f $cle, $avant[$cle])
        } else {
            Ecrire ("ECART  {0} : source={1} | restauration={2}" -f $cle, $avant[$cle], $apres[$cle])
            $ecarts++
        }
    }

    Ecrire "`n--- 4b. Reconstruction des index de la base restauree ---"
    $chrono = [System.Diagnostics.Stopwatch]::StartNew()
    Sql $BaseRestauration "REINDEX SCHEMA public" | Out-Null
    $chrono.Stop()
    Ecrire ("REINDEX SCHEMA public : {0:N1} s" -f $chrono.Elapsed.TotalSeconds)
    $apresIndex = Mesures $BaseRestauration
    foreach ($cle in @($avant.Keys | Where-Object { $_ -like "recherche : *" })) {
        if ($avant[$cle] -eq $apresIndex[$cle]) {
            Ecrire ("OK     apres reindexation, {0} : {1}" -f $cle, $apresIndex[$cle])
        } else {
            Ecrire ("ECART  apres reindexation, {0} : source={1} | restauration={2}" -f $cle, $avant[$cle], $apresIndex[$cle])
            $ecarts++
        }
    }

    Ecrire "`n--- 5. Comparaison des fichiers (SHA-256) ---"
    function Empreintes($racineFichiers) {
        if (-not (Test-Path $racineFichiers)) { return @() }
        $prefixe = (Resolve-Path $racineFichiers).Path.TrimEnd('\')
        Get-ChildItem $racineFichiers -Recurse -File |
            Where-Object { $_.FullName -notmatch '\\_tmp\\' } |
            ForEach-Object { "{0}|{1}" -f $_.FullName.Substring($prefixe.Length), (Get-FileHash $_.FullName -Algorithm SHA256).Hash } |
            Sort-Object
    }
    $f1 = @(Empreintes $stockage)
    $f2 = @(Empreintes (Join-Path $dossier "stockage"))
    $diff = @(Compare-Object $f1 $f2)
    if ($f1.Count -gt 0 -and $diff.Count -eq 0) {
        Ecrire "OK     $($f1.Count) fichier(s) identiques (chemins et empreintes)"
    } else {
        Ecrire "ECART  fichiers : source=$($f1.Count) copie=$($f2.Count) differences=$($diff.Count)"
        $ecarts++
    }

    Ecrire "`n--- 6. Application sur la base restauree ---"
    Push-Location $backend
    $env:DB_NAME = $BaseRestauration
    try {
        & $python manage.py check 2>&1 | ForEach-Object { Ecrire ("   " + $_) }
        $nonAppliquees = @(& $python manage.py showmigrations --plan 2>$null | Select-String "\[ \]")
        Ecrire ("Migrations non appliquees : {0}" -f $nonAppliquees.Count)
        if ($nonAppliquees.Count -gt 0) { $ecarts++ }
        $lecture = & $python manage.py shell -c "from apps.ged.models import Document; print(Document.objects.count())" 2>$null
        Ecrire ("Documents lisibles par le compte applicatif : {0}" -f (($lecture | Select-Object -Last 1)))
    } finally {
        Remove-Item Env:DB_NAME -ErrorAction SilentlyContinue
        Pop-Location
    }

    Ecrire ("`n=== RESULTAT : " + $(if ($ecarts -eq 0) { "RESTAURATION CONFORME (0 ecart) ===" } else { "$ecarts ECART(S) A ANALYSER ===" }))
    Ecrire "Rapport : $rapport"
    Ecrire "Pour supprimer la base de test : psql -U $proprietaire -d $base -c `"DROP DATABASE $BaseRestauration`""
}
finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}