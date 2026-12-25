@echo off
rem L'environnement Python vit dans %USERPROFILE%\.seydam-ai\venv (chemin court : certaines DLL refusent les chemins > 260 caractères)
set "SEYDAM_PY=%USERPROFILE%\.seydam-ai\venv\Scripts\python.exe"
if not exist "%SEYDAM_PY%" set "SEYDAM_PY=%~dp0.venv\Scripts\python.exe"
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
"%SEYDAM_PY%" -m seydam %* & exit /b
