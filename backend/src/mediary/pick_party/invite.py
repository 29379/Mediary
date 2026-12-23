"""The PICK PARTY invite as a QR code (`segno`, approved 23/12/2026, README §4)."""

import io

import segno


def invite_svg(url: str) -> bytes:
    """An SVG QR code of the guest URL: black on white (scanners need the contrast whatever
    the theme), medium error correction, a 4-module quiet zone."""
    buffer = io.BytesIO()
    segno.make(url, error="m").save(
        buffer, kind="svg", scale=8, border=4, dark="#000000", light="#ffffff", xmldecl=False
    )
    return buffer.getvalue()
