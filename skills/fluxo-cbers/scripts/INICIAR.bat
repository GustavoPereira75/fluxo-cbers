@echo off
setlocal
chcp 65001 >nul
if defined CBERS_PYTHON (
  call "%CBERS_PYTHON%" "%~dp0fluxo.py" %*
  goto finish
)
set "CBERS_RUNTIME="
for /f "delims=" %%D in ('dir /b /ad /o-n "%ProgramFiles%\QGIS*" 2^>nul') do (
  if not defined CBERS_RUNTIME if exist "%ProgramFiles%\%%D\bin\python-qgis.bat" set "CBERS_RUNTIME=%ProgramFiles%\%%D\bin\python-qgis.bat"
)
if defined CBERS_RUNTIME (
  call "%CBERS_RUNTIME%" "%~dp0fluxo.py" %*
) else (
  echo QGIS nao encontrado automaticamente.
  echo Execute fluxo.py pelo python-qgis.bat de sua instalacao.
  echo Veja LEIA_PRIMEIRO.txt. Voce tambem pode definir CBERS_PYTHON.
  exit /b 1
)
:finish
set "CBERS_RESULT=%errorlevel%"
if "%~1"=="" pause
exit /b %CBERS_RESULT%
