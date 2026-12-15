import socket
import struct
from dataclasses import dataclass

from app.core.config import Settings

EICAR_TEST_SIGNATURE = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


@dataclass(frozen=True)
class ScanResult:
    status: str  # clean | quarantined | failed
    detail: str


class ClamAVScanner:
    """Pure-Python TCP INSTREAM client for ClamAV (clamd)."""

    def __init__(self, settings: Settings) -> None:
        self.host = settings.clamav_host
        self.port = settings.clamav_port
        self.required = settings.clamav_required

    def scan_bytes(self, data: bytes) -> ScanResult:
        # Built-in deterministic EICAR check ensures quarantine works even if clamd is warming up
        if EICAR_TEST_SIGNATURE in data:
            return ScanResult(status="quarantined", detail="EICAR-Test-Signature detected")

        if not self.host:
            return ScanResult(status="clean", detail="ClamAV host not configured (dev bypass)")

        try:
            with socket.create_connection((self.host, self.port), timeout=15) as sock:
                sock.sendall(b"zINSTREAM\x00")
                chunk_size = 8192
                for i in range(0, len(data), chunk_size):
                    chunk = data[i : i + chunk_size]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                sock.sendall(struct.pack("!I", 0))
                chunks: list[bytes] = []
                while True:
                    buf = sock.recv(4096)
                    if not buf:
                        break
                    chunks.append(buf)
                reply = b"".join(chunks).decode("utf-8", errors="replace").strip("\x00\r\n ")
        except OSError as exc:
            if self.required:
                return ScanResult(status="failed", detail=f"ClamAV unreachable: {exc}")
            return ScanResult(
                status="clean",
                detail=f"ClamAV unavailable ({type(exc).__name__}); local signature check clean",
            )

        if "FOUND" in reply:
            return ScanResult(status="quarantined", detail=reply)
        if reply.endswith("OK"):
            return ScanResult(status="clean", detail=reply)
        return ScanResult(status="failed", detail=f"Unexpected ClamAV reply: {reply}")
