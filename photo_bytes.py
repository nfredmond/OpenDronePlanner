"""Provide decoders with the same private bytes that passed the import checksum."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import tempfile

from storage import free_bytes, MARGIN

MEMORY_LIMIT = 64 * 1024**2
BLOCK = 1024**2


class ChangedPhoto(ValueError):
    def __init__(self):
        super().__init__('The original photo changed. Restore the file that matches the saved checksum.')


@contextmanager
def verified(path, record):
    """Take one bounded snapshot. Rewinding the original can expose later writes."""
    with tempfile.SpooledTemporaryFile(max_size=MEMORY_LIMIT) as snapshot:
        with path.open('rb') as source:
            size=os.fstat(source.fileno()).st_size
            if size!=record.get('size',size):
                raise ChangedPhoto
            if size>MEMORY_LIMIT:
                if size+MARGIN>free_bytes(Path(tempfile.gettempdir())):
                    raise ValueError('Free space on the temporary drive before inspecting this photo.')
                snapshot.rollover()
            digest=hashlib.sha256()
            remaining=size
            while remaining:
                part=source.read(min(remaining,BLOCK))
                if not part:raise ChangedPhoto
                remaining-=len(part)
                digest.update(part)
                snapshot.write(part)
            if source.read(1) or digest.hexdigest()!=record['sha256']:
                raise ChangedPhoto
        snapshot.seek(0)
        yield snapshot
