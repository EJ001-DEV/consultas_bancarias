@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual...
    python -m venv .venv || goto error
)

echo Instalando librerias...
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto error

if not exist ".env" copy "env.example" ".env" >nul

".venv\Scripts\python.exe" consultas_banco.py || goto error
pause
exit /b 0

:error
echo.
echo Ocurrio un error. Revise el mensaje anterior y el archivo README.md.
pause
exit /b 1
