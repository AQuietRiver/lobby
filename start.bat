@echo off
setlocal
cd /d "%~dp0"

echo LobbyTrace launcher bootstrap
echo.

set "PYTHON_EXE="
set "NODE_FOUND="

call :find_python
if not defined PYTHON_EXE (
  call :install_with_winget Python.Python.3.11 "Python 3.11"
  call :find_python
)

if not defined PYTHON_EXE (
  echo Python is still not ready.
  echo If it just installed, close this window and run start.bat again.
  echo You can also install Python 3.11+ from https://www.python.org/downloads/
  echo Make sure "Add python.exe to PATH" is checked.
  echo.
  pause
  exit /b 1
)

call :find_node
if not defined NODE_FOUND (
  call :install_with_winget OpenJS.NodeJS.LTS "Node.js LTS"
  call :find_node
)

if not defined NODE_FOUND (
  echo Node.js/npm is still not ready.
  echo The GUI will try again, but if Node just installed, reopen start.bat after this window closes.
  echo.
  timeout /t 4 >nul
)

if not exist "%~dp0backend\.env" (
  if exist "%~dp0backend\.env.example" (
    copy "%~dp0backend\.env.example" "%~dp0backend\.env" >nul
    echo Created backend\.env from .env.example. Edit it to add API keys.
    echo.
  )
)

echo Starting LobbyTrace with:
echo "%PYTHON_EXE%"
start "" "%PYTHON_EXE%" "%~dp0launcher.pyw"
exit /b 0

:find_python
set "PYTHON_EXE="

call :try_python "%LocalAppData%\Programs\Python\Python311\python.exe"
if defined PYTHON_EXE exit /b 0
call :try_python "%ProgramFiles%\Python311\python.exe"
if defined PYTHON_EXE exit /b 0
call :try_python "%ProgramFiles(x86)%\Python311\python.exe"
if defined PYTHON_EXE exit /b 0

for /f "delims=" %%P in ('where python.exe 2^>nul') do (
  echo %%P | findstr /i "\\WindowsApps\\" >nul
  if errorlevel 1 (
    call :try_python "%%P"
    if defined PYTHON_EXE exit /b 0
  )
)

for /f "delims=" %%P in ('where py.exe 2^>nul') do (
  call :try_python_launcher "%%P"
  if defined PYTHON_EXE exit /b 0
)
exit /b 0

:try_python
if not exist "%~1" exit /b 1
"%~1" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 exit /b 1
set "PYTHON_EXE=%~1"
exit /b 0

:try_python_launcher
"%~1" -3.11 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 exit /b 1
for /f "delims=" %%X in ('"%~1" -3.11 -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON_EXE=%%X"
exit /b 0

:find_node
set "NODE_FOUND="
where node.exe >nul 2>nul && where npm.cmd >nul 2>nul && set "NODE_FOUND=1"
if not defined NODE_FOUND if exist "%ProgramFiles%\nodejs\npm.cmd" set "NODE_FOUND=1"
if not defined NODE_FOUND if exist "%ProgramFiles(x86)%\nodejs\npm.cmd" set "NODE_FOUND=1"
exit /b 0

:install_with_winget
where winget >nul 2>nul
if errorlevel 1 (
  echo winget is not available, so %~2 cannot be installed automatically.
  exit /b 1
)
echo Installing %~2 with winget...
winget install --id %~1 -e --accept-source-agreements --accept-package-agreements
exit /b %errorlevel%
