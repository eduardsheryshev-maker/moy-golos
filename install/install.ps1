# Установка «Мой голос» для Windows. Всё складывается в папку runtime рядом с программой.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
$run = Join-Path $root 'runtime'
$py = Join-Path $run 'env\Scripts\python.exe'
function Say($t) { Write-Host ''; Write-Host $t -ForegroundColor Cyan }
function Stop-Install($t) { Write-Host ''; Write-Host $t -ForegroundColor Red; exit 1 }
function Run([string]$exe, [string[]]$a, [string]$why) { & $exe @a; if ($LASTEXITCODE -ne 0) { Stop-Install $why } }

Say 'Проверяю компьютер'
if (-not [Environment]::Is64BitOperatingSystem) { Stop-Install 'Нужна 64-разрядная Windows 10 или 11.' }
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if (-not $smi) { Stop-Install 'Видеокарта NVIDIA не найдена. Программе нужна карта NVIDIA от 6 ГБ и свежий драйвер с сайта nvidia.com.' }
$mem = [int]((& nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | Select-Object -First 1).Trim())
if ($mem -lt 3900) { Stop-Install "На видеокарте $mem МБ памяти, а нужно хотя бы 4096." }
$free = (Get-Item $root).PSDrive.Free / 1GB
if ($free -lt 18 -and -not (Test-Path $py)) { Stop-Install ('На диске свободно {0:N0} ГБ, для установки нужно 18.' -f $free) }

New-Item -ItemType Directory -Force $run | Out-Null
$ownCache = -not $env:UV_CACHE_DIR
if ($ownCache) { $env:UV_CACHE_DIR = Join-Path $run 'cache' }
$env:UV_PYTHON_INSTALL_DIR = Join-Path $run 'python'
$env:UV_LINK_MODE = 'copy'
$env:UV_HTTP_TIMEOUT = '300'
$env:PYTHONUTF8 = '1'
$uv = Join-Path $run 'uv\uv.exe'
if (-not (Test-Path $uv)) {
  Say 'Скачиваю установщик Python'
  $zip = Join-Path $run 'uv.zip'
  Run 'curl.exe' @('-L', '--fail', '--retry', '8', '--retry-delay', '3', '-C', '-', '--progress-bar', '-o', "$zip.part", 'https://github.com/astral-sh/uv/releases/download/0.11.18/uv-x86_64-pc-windows-msvc.zip') 'Не скачалось. Проверьте интернет и запустите установку ещё раз.'
  Move-Item -Force "$zip.part" $zip
  Expand-Archive $zip (Join-Path $run 'uv') -Force
  Remove-Item $zip
}
if (-not (Test-Path $py)) {
  Say 'Ставлю Python'
  Run $uv @('venv', '--python', '3.12', '--managed-python', (Join-Path $run 'env')) 'Python не установился. Проверьте интернет и запустите установку ещё раз.'
}
Say 'Ставлю программу озвучки, 3 ГБ'
Run $uv @('pip', 'install', '--python', $py, '-r', (Join-Path $PSScriptRoot 'requirements.txt'), '--extra-index-url', 'https://download.pytorch.org/whl/cu124', '--index-strategy', 'unsafe-best-match') 'Программа озвучки не установилась. Проверьте интернет и место на диске и запустите установку ещё раз.'
Say 'Скачиваю модели'
Run $py @((Join-Path $PSScriptRoot 'models.py')) 'Модели не скачались. Проверьте интернет и запустите установку ещё раз.'
Say 'Проверяю видеокарту'
Run $py @('-c', 'import torch,sys; sys.exit(0 if torch.cuda.is_available() else 1)') 'Видеокарта не отвечает. Обновите драйвер NVIDIA и запустите установку ещё раз.'
if ($ownCache) { Remove-Item -Recurse -Force $env:UV_CACHE_DIR -ErrorAction SilentlyContinue }
Say 'Готово'
Write-Host 'Откройте файл «Мой голос» в этой папке.'
