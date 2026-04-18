@echo off
setlocal
set "PGROOT=C:\Program Files\PostgreSQL\16\bin"
set "PGDATA=%~dp0.postgres\live"
set "PGPORT=5440"

if not exist "%PGDATA%\PG_VERSION" (
  echo Local PostgreSQL cluster not found at "%PGDATA%".
  exit /b 1
)

"%PGROOT%\postgres.exe" -D "%PGDATA%" -p %PGPORT%
