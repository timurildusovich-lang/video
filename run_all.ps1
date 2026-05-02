# Запуск Flask (http://127.0.0.1:5000) и Telegram-бота в отдельных окнах.
# В .env: API_KEY (ProxyAPI), BOT_TOKEN.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    $py = "python"
}
$appPath = Join-Path $root "app.py"
$botPath = Join-Path $root "bot.py"
$appCmd = "Set-Location -LiteralPath '$root'; & '$py' -u '$appPath'"
$botCmd = "Set-Location -LiteralPath '$root'; & '$py' -u '$botPath'"
Start-Process powershell -WorkingDirectory $root -ArgumentList "-NoExit", "-Command", $appCmd
Start-Process powershell -WorkingDirectory $root -ArgumentList "-NoExit", "-Command", $botCmd
