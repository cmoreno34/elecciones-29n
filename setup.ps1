# Instala y arranca el proyecto en otro PC (Windows). Uso, en PowerShell:
#   irm https://raw.githubusercontent.com/cmoreno34/elecciones-29n/main/setup.ps1 | iex
$ErrorActionPreference = "Stop"
$dir = Join-Path $HOME "elecciones-29n"

foreach ($t in "git", "python", "gh") {
  if (-not (Get-Command $t -ErrorAction SilentlyContinue)) { Write-Host "Falta '$t'. Instálalo y vuelve a ejecutar." -ForegroundColor Red; return }
}
gh auth status 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "Inicia sesión en GitHub con: gh auth login" -ForegroundColor Yellow; gh auth login }
gh auth setup-git

if (Test-Path $dir) { git -C $dir pull -q } else { gh repo clone cmoreno34/elecciones-29n $dir }
python -m pip install -q numpy

New-Item -ItemType Directory -Force (Join-Path $dir "raw") | Out-Null
$py = (Get-Command python).Source
Start-Process -WindowStyle Hidden -FilePath $py -ArgumentList "`"$dir\src\watcher.py`"" -WorkingDirectory $dir `
  -RedirectStandardOutput "$dir\raw\watcher.out" -RedirectStandardError "$dir\raw\watcher.err"

Write-Host ""
Write-Host "Vigilante arrancado en $dir" -ForegroundColor Green
Write-Host "Ahora abre la app de Claude (pestaña Code) en la carpeta $dir y escribe:"
Write-Host "   Sigue SETUP.md y arranca el colector" -ForegroundColor Cyan
