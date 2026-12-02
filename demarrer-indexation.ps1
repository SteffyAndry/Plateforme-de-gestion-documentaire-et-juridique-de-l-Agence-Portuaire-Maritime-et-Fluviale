$ErrorActionPreference = "Continue"
$backend = "C:\dev\jdoc-apmf\backend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

Set-Location $backend
Write-Host "Worker INDEXATION actif. Laissez cette fenetre ouverte." -ForegroundColor Green
Write-Host "Commande : traiter_fichiers --boucle"

& $python manage.py traiter_fichiers --boucle

Write-Host "Le worker d'indexation s'est arrete. Code : $LASTEXITCODE" -ForegroundColor Yellow
