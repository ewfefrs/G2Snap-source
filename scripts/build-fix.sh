# Сборка: bash scripts/build-fix.sh [имя.apk] — то же, что scripts/build-fix.ps1.
# Прежняя версия начиналась с `rm -rf build` и стирала диагностику прогонов в build/,
# а также пропускала patch_engine.py; основной путь сборки — PowerShell-скрипт.
set -e
cd "$(dirname "$0")/.."
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-fix.ps1 "$@"
