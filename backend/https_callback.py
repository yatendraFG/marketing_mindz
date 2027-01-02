"""Only for this PC: brings the browser back from Buffer or Facebook.

They send people back to an HTTPS address only, also on localhost, but the pages
here use http. This listens on https://localhost:8443 and sends the browser on to
FRONTEND_URL. It reads, keeps and logs nothing. Online it is not needed.

Its certificate is made here, for this PC alone, so the browser warns once.
In .env: BUFFER_REDIRECT_URL=https://localhost:8443/api/accounts/buffer/callback
and META_REDIRECT_URL=https://localhost:8443/api/accounts/meta/callback
"""

import ssl
import sys
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app import buffer_login, meta_login
from app.config import PROJECT_ROOT, settings

PORT = 8443
FILE = PROJECT_ROOT / "certs" / "localhost.pem"
DAYS = 365
CALLBACKS = {buffer_login.CALLBACK, meta_login.CALLBACK}


def make_certificate(file: Path) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    names = [x509.DNSName("localhost"), x509.IPAddress(ip_address("127.0.0.1"))]
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=DAYS))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + certificate.public_bytes(serialization.Encoding.PEM)
    )


def is_usable(file: Path) -> bool:
    if not file.is_file():
        return False
    certificate = x509.load_pem_x509_certificate(file.read_bytes())
    return certificate.not_valid_after_utc > datetime.now(UTC) + timedelta(days=1)


class SendOn(BaseHTTPRequestHandler):
    timeout = 10

    def do_GET(self) -> None:
        address = urlsplit(self.path)
        if address.path not in CALLBACKS:
            self.send_error(404)
            return
        self.send_response(303)
        place = f"{settings.frontend_url}{address.path}?{address.query}"
        self.send_header("Location", place)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()

    def log_message(self, *_) -> None:
        """Nothing: the address has the code of the sign-in."""


def make_server(port: int, file: Path) -> ThreadingHTTPServer:
    if not is_usable(file):
        make_certificate(file)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(file)
    server = ThreadingHTTPServer(("127.0.0.1", port), SendOn)
    # The greeting happens in the thread of each visitor, so none blocks the others.
    server.socket = context.wrap_socket(
        server.socket, server_side=True, do_handshake_on_connect=False
    )
    return server


if __name__ == "__main__":
    try:
        running = make_server(PORT, FILE)
    except OSError as problem:
        sys.exit(f"Could not start: {problem}")
    print(f"Ready: https://localhost:{PORT} sends the browser on to MarketMind.")
    try:
        running.serve_forever()
    except KeyboardInterrupt:
        pass
