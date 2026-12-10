$goalFile = Join-Path $PSScriptRoot ".chatgpt-goal.txt"

if (-not (Test-Path $goalFile)) {
    Write-Host "No hay objetivo guardado para ChatGPT."
    exit 1
}

$goal = (Get-Content $goalFile -Raw).Trim()
if (-not $goal) { exit 1 }

Set-Clipboard -Value $goal

$appId = "OpenAI.Codex_2p2nqsd0c76g0!App"
Start-Process "shell:AppsFolder\$appId"
Start-Sleep -Seconds 5

$proc = Get-Process | Where-Object {
    $_.MainWindowTitle -like "*ChatGPT*" -or $_.Name -like "*ChatGPT*" -or $_.Name -like "*Codex*"
} | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1

if ($proc) {
    $wshell = New-Object -ComObject WScript.Shell
    $wshell.AppActivate($proc.Id) | Out-Null
    Start-Sleep -Milliseconds 600
    $wshell.SendKeys("^v")
    Start-Sleep -Milliseconds 400
    $wshell.SendKeys("{ENTER}")
    Write-Host "ChatGPT abierto y objetivo pegado."
} else {
    Write-Host "ChatGPT abierto. El objetivo está en el portapapeles: pega con Ctrl+V."
}
