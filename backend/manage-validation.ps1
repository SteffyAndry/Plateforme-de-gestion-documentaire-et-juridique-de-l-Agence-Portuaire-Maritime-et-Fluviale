param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Arguments
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$tag = "jdoc_owner_privileged"

Write-Host "`n===== PHASE 1 : TESTS SOUS JDOC_APP =====" -ForegroundColor Cyan

& (Join-Path $PSScriptRoot "manage-test-app.ps1") `
    @Arguments "--exclude-tag=$tag"

$statutApp = $LASTEXITCODE

if ($statutApp -ne 0) {
    Write-Host "`nECHEC DES TESTS SOUS JDOC_APP." -ForegroundColor Red
    exit $statutApp
}

Write-Host "`n===== PHASE 2 : TESTS SOUS JDOC_OWNER =====" -ForegroundColor Cyan

& (Join-Path $PSScriptRoot "manage-owner.ps1") `
    @Arguments "--tag=$tag"

$statutOwner = $LASTEXITCODE

if ($statutOwner -ne 0) {
    Write-Host "`nECHEC DES TESTS PRIVILEGIES." -ForegroundColor Red
    exit $statutOwner
}

Write-Host "`n===== VALIDATION COMPLETE REUSSIE =====" -ForegroundColor Green
exit 0
