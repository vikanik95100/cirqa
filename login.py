"""One-time Garmin login. Run it yourself in Terminal:

    cd ~/cirqa-app && .venv/bin/python login.py

Your email and password are only sent to Garmin. Nothing is written to disk
except the login tokens Garmin returns, saved in ~/.garminconnect, so the
data script can run later without asking again.
"""
import getpass

from garminconnect import Garmin

TOKENS = "~/.garminconnect"

email = input("Email від Garmin: ").strip()
password = getpass.getpass("Пароль Garmin (символи не показуються): ")

api = Garmin(
    email,
    password,
    prompt_mfa=lambda: input("Код підтвердження від Garmin: ").strip(),
)
api.login(tokenstore=TOKENS)
del password

print(f"\nГотово! Вхід збережено. Акаунт: {api.get_full_name()}")
print("Тепер напиши в чат Claude, що вхід зроблено.")
