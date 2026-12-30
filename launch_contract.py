"""Required native evidence, shared by the desktop, package test and release collector."""
import base64
import hashlib
import html
import json
import re
import struct


REQUIRED_UI = ('plan', 'guide', 'phone', 'rehearsal', 'mission', 'coverage', 'process',
               'analyze', 'measure', 'reopen', 'viewer', 'export')


def complete(ui):
    return (all(ui.get(k) is True for k in REQUIRED_UI)
            and isinstance(ui.get('webgl2'), bool))


def screenshots(ui):
    return {'phone', 'rehearsal', 'mission', 'coverage', 'process', 'map', 'profile', 'handoff'} | (
        {'terrain'} if ui.get('webgl2') else set())


def verify_viewer(packet, data):
    """Check the real synthetic two-date handoff, including the offline script and imagery."""
    current = packet['product']
    earlier = packet.get('viewer', {}).get('comparison', {})
    if (current['date'] != '2026-04-18' or earlier.get('date') != '2026-03-16'
            or current['kind'] != 'ortho' or earlier['kind'] != 'ortho'
            or earlier['sha256'] == current['sha256'] or not packet['training']):
        return False
    source = data.decode('utf8')
    scripts = re.findall(r'<script>(.*?)</script>', source, re.S)
    if len(scripts) != 1 or not scripts[0].strip():
        return False
    fingerprint = base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
    policy = (f"default-src 'none'; script-src 'sha256-{fingerprint}'; style-src 'unsafe-inline'; "
              "img-src data:; base-uri 'none'; form-action 'none'")
    if (f'http-equiv="Content-Security-Policy" content="{policy}"' not in source
            or 'SYNTHETIC PRACTICE' not in source or 'id="swipe"' not in source):
        return False
    record = re.search(r'<div hidden id="record">(.*?)</div>', source, re.S)
    if not record:
        return False
    model = json.loads(html.unescape(record[1]))
    size = current['width'], current['height']
    if (model.get('comparison') != [[0, 0], list(size)] or (model['w'], model['h']) != size
            or len(model['features']) != len(packet['measurements'])):
        return False
    images = re.findall(r'<img hidden id="(current|earlier)" alt="" src="data:image/png;base64,([^"]+)">', source)
    if [key for key, _ in images] != ['current', 'earlier'] or images[0][1] == images[1][1]:
        return False
    for _, encoded in images:
        png = base64.b64decode(encoded, validate=True)
        if (not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png) < 1024
                or struct.unpack('>II', png[16:24]) != size or png[-8:-4] != b'IEND'):
            return False
    return True
