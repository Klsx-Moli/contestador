[CmdletBinding()]
param(
    [ValidateRange(1,65535)][int]$Port=8000,
    [switch]$NoBrowser,
    [switch]$SoloVerificar,
    [string]$ExtraPythonPath=''
)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).Path
Set-Location -LiteralPath $root
$python=Join-Path $root '.venv\Scripts\python.exe'
$runtime=Join-Path $root 'runtime'
if(!(Test-Path -LiteralPath $python -PathType Leaf)){
    if($SoloVerificar){throw 'Entorno Python no instalado.'}
    & python -m venv (Join-Path $root '.venv')
    if($LASTEXITCODE -ne 0){throw 'No se pudo crear el entorno virtual.'}
    & $python -m pip install -r (Join-Path $root 'requirements.txt')
    if($LASTEXITCODE -ne 0){throw 'No se pudieron instalar las dependencias.'}
}
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH=$root
if($ExtraPythonPath){$env:PYTHONPATH="$root;$ExtraPythonPath"}
$env:CONTESTADOR_PORT="$Port"
$exe=Join-Path $runtime 'opencode\opencode.exe'
if(Test-Path -LiteralPath $exe -PathType Leaf){$env:CONTESTADOR_OPENCODE_EXE=$exe}
$version=(& $python -B -c "from contestador import __version__;print(__version__)")
if($LASTEXITCODE -ne 0 -or !$version){throw 'Python no puede importar Contestador desde su ruta.'}
$url="http://127.0.0.1:$Port"
function Get-Health {
    try { Invoke-RestMethod "$url/api/health" -TimeoutSec 2 -ErrorAction Stop } catch { $null }
}
function Is-ThisInstance($h){
    return ($null -ne $h -and $h.service -eq 'contestador' -and $h.version -eq $version -and $h.instance_root -eq $root)
}
$health=Get-Health
if($health -and !(Is-ThisInstance $health)){throw 'Otro servicio u otra copia de Contestador ocupa el puerto. No se inicia un duplicado.'}
if($SoloVerificar){
    [pscustomobject]@{Version=$version;Root=$root;URL=$url;Live=(Is-ThisInstance $health);OpenCodeLocal=(Test-Path -LiteralPath $exe -PathType Leaf)}
    return
}
New-Item -ItemType Directory -Force -Path $runtime|Out-Null
if(!$health){
    if(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue){throw 'Puerto ocupado; no se inicia un duplicado.'}
    $stamp=Get-Date -Format yyyyMMdd-HHmmssfff
    $process=Start-Process -FilePath $python -ArgumentList @('-B','-m','uvicorn','contestador.api.server:app','--host','127.0.0.1','--port',"$Port") -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtime "launcher-$stamp.stdout.log") -RedirectStandardError (Join-Path $runtime "launcher-$stamp.stderr.log") -PassThru
    for($i=0;$i -lt 40;$i++){
        Start-Sleep -Milliseconds 500
        $health=Get-Health
        if($health -or $process.HasExited){break}
    }
    if(!(Is-ThisInstance $health)){throw "Contestador no ha arrancado correctamente. Consulta runtime\launcher-$stamp.stderr.log."}
}
Write-Host "Contestador $version listo: $url"
if(!$health.executor_binary_present){Write-Warning 'No se detecta OpenCode; el agente no puede ejecutar turnos hasta instalarlo o localizarlo.'}
if(!$NoBrowser){Start-Process $url}
