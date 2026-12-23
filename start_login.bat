@echo off
cd /d C:\Users\X\uzum-slot-bot
del /q token_out.txt token_err.txt 2>nul
start "uzum-login" /min cmd /c "python bot.py token --wait 3600 > token_out.txt 2> token_err.txt"
