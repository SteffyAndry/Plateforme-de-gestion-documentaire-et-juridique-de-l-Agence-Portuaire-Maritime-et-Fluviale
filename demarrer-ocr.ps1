$ErrorActionPreference = "Continue"
$backend = "C:\dev\jdoc-apmf\backend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

Set-Location $backend
Write-Host "Worker OCR actif. Laissez cette fenetre ouverte." -ForegroundColor Green
Write-Host "Commande : traiter_ocr --boucle"

& $python manage.py traiter_ocr --boucle

Write-Host "Le worker OCR s'est arrete. Code : $LASTEXITCODE" -ForegroundColor Yellow
