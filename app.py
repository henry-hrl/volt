"""Startdatei für Hoster, die automatisch "app.py" starten (z. B. fps.ms).

Startet den Mehrspieler-Server (server/multiplayer_server.py). Den Port gibt fps.ms in der
Umgebungsvariable SERVER_PORT vor.

Pakete, die der Hoster mit "pip install --prefix .local" installiert, liegen in
.local/lib/pythonX.Y/site-packages. Damit Python sie sicher findet, wird dieser Ordner hier
vorne in den Suchpfad gesetzt.
"""

import site
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Linux (fps.ms): .local/lib/python3.x/site-packages  -  Windows: .local/Lib/site-packages
LOCAL = ROOT / ".local"
for packages in sorted(LOCAL.glob("lib/python*/site-packages")) + sorted(LOCAL.glob("Lib/site-packages")):
    site.addsitedir(str(packages))
sys.path.insert(0, str(ROOT))

from server.multiplayer_server import main  # noqa: E402

if __name__ == "__main__":
    main()
