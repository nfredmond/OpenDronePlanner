"""Feed only verified GeoTIFF bytes to GDAL without buffering an entire survey in RAM."""
from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from functools import lru_cache
import hashlib
import io
import os
import threading
import uuid

BLOCK = 1024 * 1024
CHANGED = 'The saved map is missing or has changed. Restore the original GeoTIFF before continuing.'
# Only digests survive a request. At the 64 GiB import limit each index takes 2 MiB.
_indexes = OrderedDict()
_lock = threading.Lock()


def index(path, product, *, refresh=False):
    """Derive block hashes from the exact stream that matches the frozen whole-file hash."""
    key = product['size'], product['sha256']
    if type(key[0]) is not int or not 0 < key[0] <= 64 * 1024**3:
        raise ValueError(CHANGED)
    with _lock:
        if not refresh and key in _indexes:
            _indexes.move_to_end(key)
            return _indexes[key]
    digest = hashlib.sha256()
    checks = bytearray()
    remaining = product['size']
    with path.open('rb') as stream:
        while remaining:
            n = min(BLOCK,remaining)
            data = stream.read(n)
            if len(data) != n:
                raise ValueError(CHANGED)
            digest.update(data)
            checks.extend(hashlib.sha256(data).digest())
            remaining -= n
        if stream.read(1) or digest.hexdigest() != product['sha256']:
            raise ValueError(CHANGED)
    result = bytes(checks)
    with _lock:
        _indexes[key] = result
        _indexes.move_to_end(key)
        while len(_indexes) > 8:
            _indexes.popitem(last=False)
    return result


class Reader(io.BufferedIOBase):
    """A seekable view with no direct file descriptor for a decoder to bypass."""
    def __init__(self, source):
        self.source = source
        self.pos = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, offset, whence=os.SEEK_SET):
        pos = (0, self.pos, self.source.size)[whence] + offset
        if pos < 0:
            raise OSError('Invalid raster position.')
        self.pos = pos
        return pos

    def tell(self):
        return self.pos

    def read(self, size=-1):
        source = self.source
        end = source.size if size < 0 else min(self.pos + size, source.size)
        parts = []
        while self.pos < end:
            block, offset = divmod(self.pos, BLOCK)
            data = source.read_block(block)
            if not data:
                # Some GDAL reads recover from a short read. The enclosing
                # context must reject the whole result even if GDAL succeeds.
                return b''
            chunk = data[offset:offset + end - self.pos]
            self.pos += len(chunk)
            parts.append(chunk)
        return b''.join(parts)


class Source:
    def __init__(self, file, size, checks):
        self.file = file
        self.size = size
        self.checks = checks
        self.failed = False
        self.name = uuid.uuid4().hex + '.tif'
        self.read_block = lru_cache(maxsize=4)(self._block)

    def __call__(self, name, mode='r'):
        if name != self.name or mode not in ('r','rb'):
            raise FileNotFoundError
        return Reader(self)

    def _block(self, block):
        start = block * BLOCK
        digest = self.checks[32*block:32*(block+1)]
        try:
            self.file.seek(start)
            data = self.file.read(min(BLOCK, self.size-start))
            if hashlib.sha256(data).digest() == digest:
                return data
        except OSError:
            pass
        self.failed = True
        return b''


@contextmanager
def verified(path, product):
    """Pin one file handle and check every consumed block before exposing any of its pixels."""
    with ExitStack() as stack:
        try:
            file = stack.enter_context(path.open('rb'))
            size = os.fstat(file.fileno()).st_size
            # The public rendering record has the digest but omits the byte count.
            if size != product.get('size',size):
                raise ValueError(CHANGED)
            checks = index(path,dict(size=size,sha256=product['sha256']))
        except OSError as error:
            raise ValueError('Cannot read the saved map. Check the GeoTIFF and its drive.') from error
        source = Source(file,size,checks)
        try:
            if not source.read_block(0):
                raise ValueError(CHANGED)
            yield source
        finally:
            source.read_block.cache_clear()
            if source.failed:
                raise ValueError(CHANGED)
