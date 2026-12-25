@echo off
rem starts the page on this pc. it needs python 3.10 or newer and nothing else, and gets one for itself when there is none
rem everything below stands in one pair of brackets, because cmd reads that as a whole before it begins: an update may then put another
rem file in this one's place while it runs. how an update goes is written in pc_helper/updater.py, .update is its folder
setlocal
title bss helper
cd /d "%~dp0"
setlocal enabledelayedexpansion
(
  rem an update that was cut off left half of its files: the version before comes back. another window may still be at it, then this waits
  for /l %%n in (1,1,30) do if exist ".update\swapping" (
    2>nul (>>".update\lock" (call )) && (
      xcopy ".update\old" "." /e /y /q /h /r >nul 2>nul && del ".update\swapping" >nul 2>nul
    )
    if exist ".update\swapping" ping -n 2 127.0.0.1 >nul
  )
  rem "python" can be missing, too old, or only windows' own link to its store: each one is tried first
  set "PY="
  set "OLD="
  set "NEXT="
  set "NEW="
  set "CODE=1"
  for %%p in ("python" "py -3" "python3") do if not defined PY %%~p -c "import sys; sys.exit(sys.version_info[:2] < (3, 10))" >nul 2>nul && set "PY=%%~p"
  rem one that is there but too old is told apart from none at all
  if not defined PY for %%p in ("python" "py -3" "python3") do if not defined OLD %%~p -c "import sys" >nul 2>nul && (
    for /f "delims=" %%v in ('%%~p -c "import sys; print(sys.version.split()[0])" 2^>nul') do set "OLD=%%v"
  )
  rem none: it gets the small one from python.org, once. it lies with the helper's settings, needs no rights and changes nothing else on this pc.
  rem the names stay relative in there, tar and certutil don't take every letter of a windows name
  set "OWN=!LOCALAPPDATA!\bss-android\python-3.14.11"
  if defined BSS_HELPER_DIR set "OWN=!BSS_HELPER_DIR!\python-3.14.11"
  if not defined PY if exist "!OWN!\python.exe" "!OWN!\python.exe" -c "import ssl" >nul 2>nul && set PY="!OWN!\python.exe"
  if not defined PY if exist "pc_helper\server.py" if /i not "%PROCESSOR_ARCHITECTURE%%PROCESSOR_ARCHITEW6432%"=="x86" (
    echo.
    echo   this pc has no python that the helper can use. it gets one from python.org now: 12 mb, for the helper alone.
    echo   nothing else on your pc changes.
    echo.
    set "GET=!OWN!.!RANDOM!!RANDOM!"
    md "!GET!" >nul 2>nul
    pushd "!GET!" 2>nul && (
      "%SystemRoot%\System32\curl.exe" -fL --progress-bar --ssl-no-revoke --connect-timeout 20 --retry 2 -o python.zip "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip" && (
        rem the sum that python.org shows for this file. another file isn't unpacked
        "%SystemRoot%\System32\certutil.exe" -hashfile python.zip SHA256 >sum.txt 2>nul
        "%SystemRoot%\System32\find.exe" /i "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964" sum.txt >nul && "%SystemRoot%\System32\tar.exe" -xf python.zip && (
          rem with this file python would look for programs nowhere but in its own folder
          del /q *._pth python.zip sum.txt >nul 2>nul
          .\python.exe -c "import ssl" >nul 2>nul && set "NEW=1"
        )
      )
      popd
      if defined NEW move "!GET!" "!OWN!" >nul 2>nul
      rem two windows at once: the other one was first
      if exist "!GET!\" rd /s /q "!GET!" >nul 2>nul
    )
    if exist "!OWN!\python.exe" "!OWN!\python.exe" -c "import ssl" >nul 2>nul && set PY="!OWN!\python.exe"
    if defined PY (
      echo   python is there.
    ) else (
      echo   that didn't work. is the internet there?
    )
    echo.
  )
  if not exist "pc_helper\server.py" (
    echo.
    echo   the other files of the helper aren't here. if you opened this inside the zip: close it, right click the zip,
    echo   choose "extract all", and start run_pc_helper in the new folder.
    echo.
  ) else if not defined PY (
    echo.
    if defined OLD (
      echo   this needs python 3.10 or newer, and the one on this pc is !OLD!. it can stay, a newer one goes beside it.
    ) else (
      echo   this needs python 3.10 or newer, and there is none on this pc. it is a free program that the helper is written for.
    )
    echo   start run_pc_helper again to try once more. or get it from https://www.python.org/downloads/ yourself and open the file you got:
    echo   tick "add python to path" in its first window, press install, and start run_pc_helper again when it is through.
    echo.
  ) else (
    set "BSS_HELPER_BAT=1"
    !PY! -m pc_helper.server %*
    set "CODE=!errorlevel!"
    rem 75: another version is in place, or the page asked for a restart
    if "!CODE!"=="75" (
      set "NEXT=1"
    ) else if not "!CODE!"=="0" if exist ".update\untried" (
      echo.
      echo   the new version doesn't run on this pc. the one before it comes back.
      echo.
      move /y ".update\untried" ".update\swapping" >nul
      set "NEXT=1"
    ) else (
      echo.
      echo   the helper has stopped, and what stands above says why. close this window and start run_pc_helper once more.
      echo   it stops again? get the zip anew and unpack it over this folder, your settings stay.
      echo.
    )
  )
  if defined NEXT (
    set "BSS_HELPER_AGAIN=1"
    ".\%~nx0" %*
    exit /b
  )
  pause
  exit /b !CODE!
)
