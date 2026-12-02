param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)

$ErrorActionPreference = "Stop"

$envFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envFile)) {
    throw "Fichier .env introuvable."
}

$vars = @{}
Get-Content $envFile | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
        $vars[$Matches[1]] = $Matches[2]
    }
}

$required = @(
    "DB_OWNER_USER",
    "DB_OWNER_PASSWORD",
    "DB_USER",
    "DB_PASSWORD"
)

foreach ($name in $required) {
    if (-not $vars.ContainsKey($name) -or [string]::IsNullOrWhiteSpace($vars[$name])) {
        throw "Variable $name absente ou vide dans .env."
    }
}

# Création des bases et migrations sous le propriétaire.
$env:DB_USER = $vars["DB_OWNER_USER"]
$env:DB_PASSWORD = $vars["DB_OWNER_PASSWORD"]

# Identifiants applicatifs transmis au runner Python sans les afficher.
$env:JDOC_TEST_APP_USER = $vars["DB_USER"]
$env:JDOC_TEST_APP_PASSWORD = $vars["DB_PASSWORD"]

try {
    $runner = "apps.ged.test_runner.ApplicationRoleDiscoverRunner"
    python (Join-Path $PSScriptRoot "manage.py") @Arguments "--testrunner=$runner"
    exit $LASTEXITCODE
}
finally {
    Remove-Item Env:DB_USER -ErrorAction SilentlyContinue
    Remove-Item Env:DB_PASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:JDOC_TEST_APP_USER -ErrorAction SilentlyContinue
    Remove-Item Env:JDOC_TEST_APP_PASSWORD -ErrorAction SilentlyContinue
}