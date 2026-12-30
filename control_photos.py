"""Read-only inspection of a matched run's original photos, including offline use."""
import hashlib
import os
from pathlib import Path
import stat
import tempfile

import control_fit
from storage import CID, MARGIN, directory, free_bytes, plain


def review_path(folder,run):
    rid=run['id']
    if not isinstance(rid,str) or not CID.fullmatch(rid):
        raise ValueError('Invalid run identifier.')
    return folder/'control-reviews'/(rid+'.geojson')


def revision(folder,run,fit,marks,*,legacy=False):
    """Bind each request to the capture, task attempt, exact inputs and reviewed output."""
    task={k:run.get(k) for k in ('id','project','task','processingTime','restarts','control','inputs')}
    if legacy:
        task.pop('inputs')
    return control_fit.fingerprint([folder.name,task,fit,marks]).hex()


def read_copy(path):
    if not directory(path.parent):
        raise FileNotFoundError
    info=plain(path)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('Invalid control review file.')
    if info.st_size>control_fit.MAX_BYTES:
        return b''
    with path.open('rb') as stream:
        return stream.read(control_fit.MAX_BYTES+1)


def save(folder,run,data,fit,marks):
    """One bounded private copy per run. A full disk must not prevent a fit review."""
    path=review_path(folder,run)
    try:
        try:prior=read_copy(path)
        except FileNotFoundError:prior=None
        if prior!=data:
            if free_bytes(folder)<MARGIN+len(data):
                return None
            path.parent.mkdir(mode=0o700,exist_ok=True)
            if not directory(path.parent):
                return None
            stream=tempfile.NamedTemporaryFile(dir=path.parent,delete=False)
            temp=Path(stream.name)
            try:
                with stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
        return revision(folder,run,fit,marks)
    except (OSError,ValueError):
        return None


def require_review(run,expected):
    fit=run.get('controlFit') or {}
    if (run.get('status')!='Completed' or (run.get('control') or {}).get('source')!='register'
            or fit.get('state')!='matched' or not expected or fit.get('inspection')!=expected):
        raise ValueError('This control review is unavailable or has changed. Reopen Results.')
    return fit


def observations(folder,run,files,point,expected):
    """Recheck the frozen submission and saved engine bytes, never the editable register."""
    fit=require_review(run,expected)
    path=review_path(folder,run)
    try:
        marks=control_fit.submitted(folder/'run-inputs'/run['id']/'gcp_list.txt',files,run)
        summary={k:v for k,v in fit.items() if k!='inspection'}
        # Older offline reviews predate the input list in the revision. The
        # frozen register and the original hashes must still pass submitted().
        if (revision(folder,run,summary,marks)!=expected and
                revision(folder,run,summary,marks,legacy=True)!=expected):
            raise ValueError
        data=read_copy(path)
        if hashlib.sha256(data).hexdigest()!=fit['sha256']:
            raise ValueError
        details=control_fit.summarize(data,marks,detail_point=point)
        if details['state']!='matched':
            raise ValueError
    except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError):
        raise ValueError('The saved photo review could not be verified. Check the submission and refresh the run.') from None
    if not details.get('views'):
        raise ValueError('Choose a submitted control from this run.')
    return details['views']
