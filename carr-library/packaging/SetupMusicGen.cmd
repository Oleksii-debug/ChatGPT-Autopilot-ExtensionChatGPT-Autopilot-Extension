@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
if not exist "%~dp0runtime\python.exe" (
  echo Не знайдено Python цього комплекту. Розпакуйте весь комплект в одну папку.
  echo The kit Python is missing. Extract the complete kit into one directory.
  exit /b 1
)
if "%~1"=="" (
  "%~dp0runtime\python.exe" -I -B -S -X utf8 "%~dp0tools\setup_musicgen.py" --kit "%~dp0." --interactive --ui-language uk
) else (
  "%~dp0runtime\python.exe" -I -B -S -X utf8 "%~dp0tools\setup_musicgen.py" --kit "%~dp0." %*
)
set "musicgen_setup_exit=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %musicgen_setup_exit%
