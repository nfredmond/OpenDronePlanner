"""Docker memory limits for one local reconstruction worker."""
import re

MIB = 1024**2
GIB = 1024*MIB
SWAP_MIB = 512


def docker_memory(raw):
    """Docker reports total Linux memory in bytes. Never substitute host RAM."""
    value = raw.strip()
    if not re.fullmatch('[0-9]{1,18}', value):
        return None
    # Docker's minimum container limit is 6 MiB. A smaller reported total
    # cannot supply even that in automatic mode.
    total = int(value)//MIB
    return total if total >= 12 else None


def choose(total, requested):
    """Return a limit in MiB. Automatic mode reserves half the Docker memory."""
    if requested is None:
        return min(16384, total//2) if total is not None else 8192
    if type(requested) is not int or not 1 <= requested <= (2**63-1-SWAP_MIB*MIB)//GIB:
        raise ValueError('Enter a whole number of GiB for the worker or leave it blank for automatic sizing.')
    if total is not None and requested*1024 >= total:
        raise ValueError(f'Docker reports {total/1024:.2f} GiB in total. Choose a smaller worker limit '
                         'and leave room for the other services.')
    return requested*1024


def configured_mib(value):
    """Read byte counts and the m/g formats written by current and earlier releases."""
    match = re.fullmatch(r'([0-9]{1,18})([gm]?)b?', str(value), re.IGNORECASE)
    if not match:
        return None
    size = int(match[1])*{'': 1, 'm': MIB, 'g': GIB}[match[2].lower()]
    return size//MIB or None


def describe(total, requested, node=None):
    """The active Compose file takes precedence over settings for the next start."""
    limit = configured_mib(node.get('mem_limit')) if node else None
    combined = configured_mib(node.get('memswap_limit')) if node else None
    swap = combined-limit if limit and combined and combined>=limit else None
    return dict(totalMiB=total, requestedGiB=requested, limitMiB=limit, swapMiB=swap)
