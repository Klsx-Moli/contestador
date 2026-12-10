$goalFile = Join-Path $PSScriptRoot ".hermes-goal.txt"
$resultFile = Join-Path $PSScriptRoot ".hermes-result.txt"

if (-not (Test-Path $goalFile)) {
    Write-Host "No hay objetivo guardado. Primero escribe el objetivo en la web y pulsa Iniciar con el agente 'hermes'."
    exit 1
}

$goal = (Get-Content $goalFile -Raw).Trim()
if (-not $goal) {
    Write-Host "El archivo de objetivo está vacío."
    exit 1
}

Write-Host "Ejecutando Hermes con el objetivo:"
Write-Host $goal
Write-Host ""

& hermes --yolo -z $goal --max-turns 100 2>&1 | Tee-Object -FilePath $resultFile

Write-Host ""
Write-Host "Hermes terminó. Resultado guardado en .hermes-result.txt"
