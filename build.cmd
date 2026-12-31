@echo off
rem Builds win2glpi.iso on Windows. Needs Docker Desktop, running, with Linux containers.
cd /d "%~dp0"
docker version >nul 2>&1 || (echo Docker is not running. Start Docker Desktop and try again. & pause & exit /b 1)
docker run --rm --privileged -v "%cd%:/src" debian:trixie bash -c "sed 's/\r$//' /src/build.sh > /tmp/build.sh && SRC_DIR=/src bash /tmp/build.sh"
pause
