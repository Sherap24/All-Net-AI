@echo off
REM Publishes this repo to GitHub. Needs git, and either GitHub CLI (gh) or an empty repo URL.
cd /d "%~dp0"
where gh >nul 2>nul
if %errorlevel%==0 (
    gh auth status >nul 2>nul || gh auth login
    gh repo create basketball-all-net-ai --public --source=. --remote=origin --push
    goto done
)
echo GitHub CLI not found. Create an EMPTY repo at https://github.com/new first.
set /p URL=Paste the repo URL (https://github.com/you/repo.git): 
git remote remove origin 2>nul
git remote add origin %URL%
git push -u origin main
:done
pause
