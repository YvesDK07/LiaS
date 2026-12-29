@echo off
title Installation de LiaS
cd /d "%~dp0"
if not exist lias\installer.py (
  echo Fais d abord un clic droit sur le zip, puis Extraire tout. Relance ensuite ce fichier depuis le dossier extrait.
  goto fin
)
where py >nul 2>nul && (py -3 lias\installer.py & goto fin)
python --version >nul 2>nul && (python lias\installer.py & goto fin)
echo Python est introuvable. Tape ceci dans PowerShell, puis relance ce fichier :
echo winget install Python.Python.3.13
:fin
pause
