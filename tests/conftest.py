import os
import socket
import sys
import tempfile
import threading

import pytest

# Isolated data and upload directories, set before the package is imported.
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="labelprint-test-")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="labelprint-uploads-")
for var in ("PRINTER_HOST", "API_TOKEN", "LABEL_SIZES", "SHIP_SIZE", "DARKNESS", "SPEED"):
    os.environ.pop(var, None)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from labelprint import config  # noqa: E402

ZEBRA_STATUS = (b"\x02030,0,0,1218,000,0,0,0,000,0,0,0\x03\r\n"
                b"\x02000,0,0,0,0,2,6,0,00000000,1,000\x03\r\n\x021234,0\x03\r\n")


@pytest.fixture(autouse=True)
def fresh_data():
    """Every test starts without settings or profiles."""
    for path in (config.SETTINGS_FILE, config.PROFILE_FILE):
        if os.path.exists(path):
            os.remove(path)
    yield


class FakeZebra:
    """Minimal raw-port printer: answers ~HS and records everything else it receives."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.received = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            conn.settimeout(1)
            data = b""
            try:
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                    if data.strip() == b"~HS":
                        conn.sendall(ZEBRA_STATUS)
                        break
            except OSError:
                pass
            conn.close()
            if data.strip() != b"~HS":
                self.received.append(data.decode("utf-8", "replace"))

    def close(self):
        self.sock.close()


@pytest.fixture
def zebra():
    z = FakeZebra()
    yield z
    z.close()


def make_pdf(text="DHL Paket 0034 1234", landscape=False) -> bytes:
    import fitz
    doc = fitz.open()
    page = doc.new_page(width=842 if landscape else 595, height=595 if landscape else 842)
    page.insert_text((40, 60), text, fontsize=14)
    page.draw_rect(fitz.Rect(40, 80, 250, 160), fill=(0, 0, 0))
    page.insert_text((40, 500), "Invoice - not part of the label", fontsize=12)
    return doc.tobytes()
