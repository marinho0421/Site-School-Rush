@echo off
chcp 65001 >nul
echo Iniciando o site School Rush...
python app.py
if errorlevel 1 py app.py
pause
