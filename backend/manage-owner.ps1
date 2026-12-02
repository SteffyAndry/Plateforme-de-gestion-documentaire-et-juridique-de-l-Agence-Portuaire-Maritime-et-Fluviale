param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)

$envFile = Join-Path $PSScriptRoot ".env"
$vars = @{}
Get-Content $envFile | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
        $vars[$Matches[1]] = $Matches[2]
    }
}

$env:DB_USER = $vars["DB_OWNER_USER"]
$env:DB_PASSWORD = $vars["DB_OWNER_PASSWORD"]
try {
    python (Join-Path $PSScriptRoot "manage.py") @Arguments
}
finally {
    Remove-Item Env:DB_USER -ErrorAction SilentlyContinue
    Remove-Item Env:DB_PASSWORD -ErrorAction SilentlyContinue
}
