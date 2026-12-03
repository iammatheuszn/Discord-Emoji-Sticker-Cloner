@echo off
setlocal
chcp 65001 >nul
title Clonador de Emojis - Discord
cd /d "%~dp0"

set "PY="
for %%P in (python.exe py.exe) do (
    if not defined PY (
        where %%P >nul 2>nul && set "PY=%%~nP"
    )
)
if not defined PY goto no_python
%PY% --version >nul 2>nul || goto no_python

%PY% "%~dp0cloner.py" --interactive
set "CODE=%ERRORLEVEL%"
goto done

:no_python
echo.
echo Python nao encontrado neste computador.
echo Instale em https://www.python.org/downloads/
echo e marque "Add python.exe to PATH" durante a instalacao.
set "CODE=1"

:done
echo.
if "%CODE%"=="0" echo Concluido. O .zip esta nesta pasta.
if "%CODE%"=="3" echo Concluido, mas alguns itens falharam ^(veja a lista acima^).
if "%CODE%"=="1" echo Nao foi possivel concluir.
echo.
pause
