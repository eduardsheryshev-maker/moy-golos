# Установка «Мой голос» для Windows. Всё складывается в папку runtime рядом с программой.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
$run = Join-Path $root 'runtime'
$py = Join-Path $run 'env\Scripts\python.exe'
$done = Join-Path $run 'env\gotovo.txt'  # библиотеки встали целиком
function Say($t) { Write-Host ''; Write-Host $t -ForegroundColor Cyan }
function Stop-Install($t) { Write-Host ''; Write-Host $t -ForegroundColor Red; exit 1 }
function Run([string]$exe, [string[]]$a, [string]$why) { & $exe @a; if ($LASTEXITCODE -ne 0) { Stop-Install $why } }

Say 'Проверяю компьютер'
if (-not [Environment]::Is64BitOperatingSystem) { Stop-Install 'Нужна 64-разрядная Windows 10 или 11.' }
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if (-not $smi) { Stop-Install 'Видеокарта NVIDIA не найдена. Программе нужна карта NVIDIA от 6 ГБ и свежий драйвер с сайта nvidia.com.' }
$card = "$(& nvidia-smi --query-gpu=memory.total,compute_cap --format=csv,noheader,nounits | Select-Object -First 1)"
if ($card -notmatch '^\s*(\d+)\s*,\s*(\d+)') { Stop-Install 'Видеокарта не отвечает. Поставьте свежий драйвер с сайта nvidia.com, перезагрузите компьютер и запустите установку ещё раз.' }
$mem = [int]$Matches[1]
if ([int]$Matches[2] -ge 10) { Stop-Install 'Карты GeForce RTX 50 программа пока не поддерживает.' }
if ($mem -lt 3900) { Stop-Install "На видеокарте $mem МБ памяти, а нужно хотя бы 4096." }
$free = (Get-Item -LiteralPath $root).PSDrive.Free / 1GB
if ($free -lt 12 -and -not (Test-Path -LiteralPath $done)) { Stop-Install ('На диске свободно {0:N0} ГБ, для установки нужно 12.' -f $free) }

[IO.Directory]::CreateDirectory($run) | Out-Null
$ownCache = -not $env:UV_CACHE_DIR
if ($ownCache) { $env:UV_CACHE_DIR = Join-Path $run 'cache' }
$env:UV_LINK_MODE = if ($ownCache) { 'hardlink' } else { 'copy' }  # скачанное лежит на том же диске: второй раз не копируем
$env:UV_PYTHON_INSTALL_DIR = Join-Path $run 'python'
$env:UV_HTTP_TIMEOUT = '300'
$env:PYTHONUTF8 = '1'
$uv = Join-Path $run 'uv\uv.exe'
if (-not (Test-Path -LiteralPath $uv)) {
  Say 'Скачиваю установщик Python'
  $zip = Join-Path $run 'uv.zip'
  Run 'curl.exe' @('--proto', '=https', '-L', '--fail', '--retry', '8', '--retry-delay', '3', '-C', '-', '--progress-bar', '-o', "$zip.part", 'https://github.com/astral-sh/uv/releases/download/0.11.18/uv-x86_64-pc-windows-msvc.zip') 'Не скачалось. Проверьте интернет и запустите установку ещё раз.'
  Move-Item -Force -LiteralPath "$zip.part" $zip
  if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne 'BF8E0021336B7C77BD80A078B612125F385B08F541437EDAEA8C8CA9E574DB0D') {
    Remove-Item -LiteralPath $zip
    Stop-Install 'Скачанный файл повреждён. Запустите установку ещё раз.'
  }
  $part = Join-Path $run 'uv.part'
  if (Test-Path -LiteralPath $part) { Remove-Item -Recurse -Force -LiteralPath $part }
  Expand-Archive -LiteralPath $zip $part -Force
  Move-Item -LiteralPath $part (Split-Path $uv)
  Remove-Item -LiteralPath $zip
}
$ok = $false
if (Test-Path -LiteralPath $py) { try { & $py -c 'pass' 2>$null; $ok = $LASTEXITCODE -eq 0 } catch {} }
$whole = Test-Path -LiteralPath $done
if (-not $ok -or -not $whole) {
  Say 'Ставлю Python'
  $how = if ($whole) { '--allow-existing' } else { '--clear' }  # папку перенесли: библиотеки на месте. Прервали посередине: заново, скачанное осталось
  Run $uv @('venv', '--python', '3.12', '--managed-python', $how, (Join-Path $run 'env')) 'Python не установился. Проверьте интернет и запустите установку ещё раз.'
}
Say 'Ставлю программу озвучки, 3 ГБ'
Remove-Item -LiteralPath $done -ErrorAction SilentlyContinue
Run $uv @('pip', 'install', '--python', $py, '--no-deps', '--require-hashes', '-r', (Join-Path $PSScriptRoot 'requirements.txt'), '--extra-index-url', 'https://download.pytorch.org/whl/cu124', '--index-strategy', 'unsafe-best-match') 'Программа озвучки не установилась. Проверьте интернет и место на диске и запустите установку ещё раз.'
Set-Content -LiteralPath $done -Value 'ok'
Say 'Скачиваю модели'
Run $py @((Join-Path $PSScriptRoot 'models.py')) 'Модели не скачались. Проверьте интернет и запустите установку ещё раз.'
Say 'Проверяю, что всё работает'
& $py (Join-Path $PSScriptRoot 'check.py')
if ($LASTEXITCODE -eq 2) { Stop-Install 'Видеокарта не отвечает. Обновите драйвер NVIDIA и запустите установку ещё раз.' }
if ($LASTEXITCODE -ne 0) { Remove-Item -LiteralPath $done; Stop-Install 'Часть библиотек не установилась. Запустите установку ещё раз.' }
if ($ownCache) {
  Say 'Убираю лишнее после установки'
  & cmd.exe /d /c rd /s /q "$env:UV_CACHE_DIR"
}
Say 'Готово'
Write-Host 'Откройте файл «Мой голос» в этой папке.'
