@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Run setup.cmd first.
  exit /b 1
)
if not defined DEAN_JWT_SECRET_HEX for /f %%K in ('%PY% -c "import secrets;print(secrets.token_hex(32))"') do set "DEAN_JWT_SECRET_HEX=%%K"
"%PY%" -m app.db.initialize || exit /b 1
"%PY%" -m app.practice06.migration || exit /b 1
"%PY%" -m app.practice07.audit || exit /b 1
"%PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log --no-proxy-headers
