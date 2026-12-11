param(
  [string]$InputFile = ".chatgpt-review-input.txt",
  [string]$OutputFile = ".chatgpt-review-output.txt",
  [string]$Token = ""
)

$prompt = (Get-Content $InputFile -Raw).Trim()
Set-Clipboard -Value $prompt

$proc = Get-Process | Where-Object {
  $_.MainWindowTitle -like "*ChatGPT*" -or $_.Name -like "*ChatGPT*" -or $_.Name -like "*Codex*"
} | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1

if (-not $proc) {
  Start-Process "shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App"
  Start-Sleep -Seconds 6
  $proc = Get-Process | Where-Object {
    $_.MainWindowTitle -like "*ChatGPT*" -or $_.Name -like "*ChatGPT*" -or $_.Name -like "*Codex*"
  } | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
}

if (-not $proc) {
  Write-Output "$Token`nBLOQUEAR: no se encontró la ventana de ChatGPT" | Set-Content $OutputFile
  exit 1
}

$w = New-Object -ComObject WScript.Shell
$w.AppActivate($proc.Id) | Out-Null
Start-Sleep -Milliseconds 600
$w.SendKeys("^v")
Start-Sleep -Milliseconds 400
$w.SendKeys("{ENTER}")
Start-Sleep -Seconds 30

$w.AppActivate($proc.Id) | Out-Null
Start-Sleep -Milliseconds 400
$w.SendKeys("^a")
Start-Sleep -Milliseconds 300
$w.SendKeys("^c")
Start-Sleep -Milliseconds 500

$clip = Get-Clipboard -Raw
$corrected = "APROBAR: sin respuesta legible"
$match = [regex]::Match($clip, "RESULTADO_CORREGIDO:\s*([\s\S]*?)(?:\r?\n\r?\n|\z)", [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
if ($match.Success) { $corrected = $match.Groups[1].Value.Trim() }

Write-Output "$Token`n$corrected" | Set-Content $OutputFile
