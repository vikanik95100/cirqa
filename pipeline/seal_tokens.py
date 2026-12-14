"""One-time setup on the Mac, after login.py:

    .venv/bin/python -m pipeline.seal_tokens

1. Creates your master key in ~/.cirqa-key (only if it doesn't exist yet).
2. Encrypts the Garmin login tokens into state/garmin.enc for the cloud job.
3. Prints the two things you paste yourself: the GitHub secret, and the
   private link that unlocks the app on your iPhone. They are shown only
   here, in your Terminal.
"""
import os
import sys

from garminconnect import Garmin

from . import crypto
from .run import STATE

if not crypto.KEY_FILE.exists():
    fd = os.open(crypto.KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(crypto.b64e(os.urandom(32)))
    print(f"Створено новий ключ: {crypto.KEY_FILE}")

api = Garmin()
api.login(tokenstore="~/.garminconnect")
STATE.mkdir(exist_ok=True)
(STATE / "garmin.enc").write_text(crypto.seal(crypto.state_key(), api.client.dumps().encode()))
print("Токени Garmin зашифровано: state/garmin.enc")

user = sys.argv[1] if len(sys.argv) > 1 else "<твій-нік>"
print("\n1) Секрет для GitHub (Settings → Secrets and variables → Actions → New secret)")
print("   Name:   CIRQA_KEY")
print(f"   Secret: {crypto.KEY_FILE.read_text().strip()}")
print("\n2) Твоє приватне посилання на апку (відкрий на iPhone у Safari, нікому не пересилай):")
print(f"   https://{user}.github.io/cirqa/#k={crypto.b64e(crypto.data_key())}")
