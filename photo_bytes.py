"""Provide decoders with the same private bytes that passed the import checksum."""
from contextlib import contextmanager, ExitStack
import hashlib
import io
import os
from pathlib import Path
import tempfile

from storage import free_bytes, MARGIN

MEMORY_LIMIT = 64 * 1024**2
BLOCK = 1024**2


class ChangedPhoto(ValueError):
    def __init__(self):
        super().__init__('The original photo changed. Restore the file that matches the saved checksum.')


class TemporaryPhotoError(ValueError):
    def __init__(self):
        super().__init__('Cannot prepare the temporary photo copy. Check the temporary drive for write access and free space, then try again.')


def snapshot_file(stack,size):
    # A spooled file can silently switch to disk when a TIFF reader calls
    # fileno(). Keep small snapshots in memory regardless of the decoder.
    if size<=MEMORY_LIMIT:
        return stack.enter_context(io.BytesIO())
    try:
        folder=Path(tempfile.gettempdir())
        if size+MARGIN>free_bytes(folder):
            raise TemporaryPhotoError
        return stack.enter_context(tempfile.TemporaryFile(dir=folder))
    except OSError:
        raise TemporaryPhotoError from None


@contextmanager
def verified(path, record):
    """Take one bounded snapshot. Rewinding the original can expose later writes."""
    with ExitStack() as stack:
        with path.open('rb') as source:
            size=os.fstat(source.fileno()).st_size
            if size!=record.get('size',size):
                raise ChangedPhoto
            snapshot=snapshot_file(stack,size)
            digest=hashlib.sha256()
            remaining=size
            while remaining:
                part=source.read(min(remaining,BLOCK))
                if not part:raise ChangedPhoto
                remaining-=len(part)
                digest.update(part)
                try:
                    if snapshot.write(part)!=len(part):
                        raise TemporaryPhotoError
                except OSError:
                    raise TemporaryPhotoError from None
            if source.read(1) or digest.hexdigest()!=record['sha256']:
                raise ChangedPhoto
        try:
            snapshot.flush()
            snapshot.seek(0)
        except OSError:
            raise TemporaryPhotoError from None
        yield snapshot
