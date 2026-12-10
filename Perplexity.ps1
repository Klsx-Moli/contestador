param(
  [string]$InputFile = ".perplexity-input.txt",
  [string]$OutputFile = ".perplexity-output.txt",
  [string]$Token = ""
)

$prompt = (Get-Content $InputFile -Raw).Trim()
Set-Clipboard -Value $prompt

$exe = "C:\Program Files\Perplexity\Comet\Application\comet.exe"
if (-not (Test-Path $exe)) {
  Write-Output "$Token`nERROR: no se encontro Comet en $exe" | Set-Content $OutputFile
  exit 1
}

Start-Process $exe
Start-Sleep -Seconds 7

$proc = Get-Process comet -ErrorAction SilentlyContinue |
  Where-Object { $_.MainWindowHandle -ne 0 } |
  Select-Object -First 1

if (-not $proc) {
  Write-Output "$Token`nERROR: no se encontro la ventana de Comet" | Set-Content $OutputFile
  exit 1
}

$w = New-Object -ComObject WScript.Shell
$w.AppActivate($proc.Id) | Out-Null
Start-Sleep -Milliseconds 700
$w.SendKeys("^v")
Start-Sleep -Milliseconds 500
$w.SendKeys("{ENTER}")

Start-Sleep -Seconds 45

$w.AppActivate($proc.Id) | Out-Null
Start-Sleep -Milliseconds 400
$w.SendKeys("^a")
Start-Sleep -Milliseconds 300
$w.SendKeys("^c")
Start-Sleep -Milliseconds 500

$clip = Get-Clipboard -Raw
$corrected = "SIN_RESPUESTA"
$match = [regex]::Match($clip, "RESULTADO_CORREGIDO:\s*([\s\S]*?)(?:\r?\n\r?\n|\z)", [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
if ($match.Success) {
  $corrected = $match.Groups[1].Value.Trim()
  if ($corrected.Length -gt 1500) { $corrected = $corrected.Substring(0, 1500) }
}

Write-Output "$Token`n$corrected" | Set-Content $OutputFile
