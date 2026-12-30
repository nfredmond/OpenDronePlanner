"""Opt-in libraries of public examples. Study data never connects to a live engine."""
import json
import os
from pathlib import Path
import re
import stat

from storage import CID, Storage, directory, plain, tree_size
import survey
from transfer import read_json

MARKER = 'study.json'
NOTICE = 'Study library. Only local example maps, original photos and saved reviews are available.'
GET = frozenset(('/api/status','/api/processing/library','/api/processing/capture'))
POST = frozenset('/api/processing/' + op for op in (
    'thumbnail','inspect-photo','spacing','find-targets','control-views','control-photo',
    'maps/read','maps/preview','maps/verify','maps/relief','maps/probe','maps/difference','maps/measure',
    'maps/archive','maps/restore','maps/alignment','maps/refine','maps/references','maps/reference-residuals'
))


def check_preview_folder(root, *, lock_only=False):
    """Check before taking the desktop lock, then check all existing files before writes."""
    try:
        info = plain(root)
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError('Preview data must be a folder next to the application.')
    if lock_only:
        try:
            plain(root/'desktop.lock')
        except FileNotFoundError:
            pass
    else:
        # The storage walker checks links before descending, including browser data.
        tree_size(root)


class LocalStorage(Storage):
    """An isolated copy must never open folders connected in the ordinary planner."""
    def load(self):
        # A drive or directory may have been replaced since the window opened.
        for folder in (self.default.parent.parent,self.default.parent,self.default):
            if not directory(folder):
                break
        return dict(active='default', places=[])

    def command(self, body):
        raise ValueError('Use the installed app to connect storage folders.')

    def records(self):
        for folder in self.folders():
            if not directory(folder):
                continue
            for capture in folder.iterdir():
                if not CID.fullmatch(capture.name) or not directory(capture):
                    continue
                record = capture/'capture.json'
                try:
                    info = plain(record)
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    yield record

    def path(self, cid):
        path = super().path(cid)
        if not directory(path):
            raise ValueError('The local capture is no longer available.')
        return path


class StudyStorage(LocalStorage):
    """Stay inside the selected examples even if a drive is added after launch."""
    def __init__(self, root, sites):
        super().__init__(root)
        self.ids = tuple(site['id'] for site in sites)

    def records(self):
        for cid in self.ids:
            yield self.default/cid/'capture.json'

    def path(self, cid):
        if cid not in self.ids:
            raise ValueError(NOTICE)
        path = self.default/cid
        if not directory(self.default.parent) or not directory(self.default) or not directory(path):
            raise ValueError('This example is missing. Restore the complete study folder.')
        return path


def for_product(atlas, cid, product):
    """Identify the submitted photos for this layer, independent of the editable capture selection."""
    with atlas.lock, atlas.owner.lock:
        capture = atlas.owner.read(cid)
        layers = atlas.read(cid)['products']
        layer = survey.lookup(layers,product)
        source = layer['source']
        rid = source.get('run')
        if (source.get('type') != 'run' or source.get('copyOf') or source.get('changed')
                or not isinstance(rid,str) or not CID.fullmatch(rid)):
            raise ValueError('This layer has no original study submission.')
        run = survey.lookup(capture['runs'],rid)
        path = atlas.owner.capture_path(cid)/'run-inputs'/rid/'submission.json'
        frozen = read_json(path)
        if (run['status'] != 'Completed' or source.get('control') != run['control']['source']
                or source.get('time') != run.get('processingTime')
                or source.get('engineImage') != run.get('engineImage')
                or source.get('restarts',0) != len(run.get('restarts',[])) or run.get('upstreamChanged')
                or any(frozen.get(k) != run.get(k) for k in ('id','control','inputs','omittedPhotos'))):
            raise ValueError('The selected layer and its saved submission disagree.')
        photos = [f for f in capture['files'] if f['kind']=='photo']
        originals = {f['name']:f for f in photos}
        inputs = [f for f in frozen['inputs'] if f['kind']=='photo']
        submitted = {f['name'] for f in inputs}
        omitted = frozen.get('omittedPhotos',[])
        reasons = {f['name']:f for f in omitted}
        if (not inputs or len(originals)!=len(photos) or len(submitted)!=len(inputs)
                or len(reasons)!=len(omitted) or submitted.intersection(reasons)
                or any(f['name'] not in originals or originals[f['name']]['sha256']!=f['sha256']
                       for f in inputs+omitted)
                or any(f['size']!=originals[f['name']]['size'] for f in inputs)):
            raise ValueError('Cannot match these originals to the selected submission.')
        excluded = [reasons.get(f['name'],dict(name=f['name'],sha256=f['sha256'],
                            reason='This photo is absent from the saved submission.'))
                    for f in photos if f['name'] not in submitted]
        choices = [dict(id=p['id'],name=p['name']) for p in layers
                   if p['source'].get('type')=='run' and not p['source'].get('copyOf')]
        return dict(capture,runs=[run],studyProduct=product,studyLayers=choices,excludedPhotos=excluded,
                    reviewRevision=survey.digest([product,rid,inputs,excluded]))


def valid_step(step):
    if not isinstance(step,dict) or not all(isinstance(step.get(k),str) and step[k].strip()
                                            for k in ('title','detail')):
        return False
    view = step.get('view')
    if view not in ('alignment','reference','relief','photos','fit','map'):
        return False
    fields = ('product','record') if view in ('alignment','reference') else ('product',)
    return all(isinstance(step.get(k),str) and CID.fullmatch(step[k]) for k in fields)


def load(data):
    """A copied library stays isolated even when reopened without the original launcher."""
    root = Path(data)
    marker = root / MARKER
    if not marker.exists() and not marker.is_symlink() and os.environ.get('ODP_STUDY') != '1':
        return None
    if not marker.is_file() or not stat.S_ISREG(plain(marker).st_mode) or marker.stat().st_size > 128*1024:
        raise ValueError('Study library unavailable. Restore the complete example folder.')
    if any((root/'processing'/name).exists() for name in ('settings.json','storage.json','compose.json')):
        raise ValueError('Use a separate study folder without processing settings or connected drives.')
    manifest = json.loads(marker.read_text(encoding='utf-8'))
    if not isinstance(manifest,dict):
        raise ValueError('Invalid study library format.')
    sites = manifest.get('sites')
    if (manifest.get('format') != 'odp-study-1' or not isinstance(sites,list)
            or not 1 <= len(sites) <= 24):
        raise ValueError('Invalid study library format.')
    for site in sites:
        if (not isinstance(site,dict)
                or not all(isinstance(site.get(k),str) and CID.fullmatch(site[k]) for k in ('id','product'))
                or ('surface' in site and (not isinstance(site['surface'],str) or not CID.fullmatch(site['surface'])))
                or not all(isinstance(site.get(k),str) and site[k].strip() for k in
                           ('title','camera','description','credit','date','location','note','doi'))
                or not re.fullmatch(r'10[.]\d{4,9}/[\w./-]+',site['doi'])
                or type(site.get('photos')) is not int or site['photos'] < 1
                or not isinstance(site.get('crop'),list) or len(site['crop']) != 4
                or not all(type(v) is int and v >= 0 for v in site['crop'])
                or any(site['crop'][i] >= site['crop'][i+2] for i in (0,1))
                or not isinstance(site.get('steps'),list) or not 1 <= len(site['steps']) <= 12
                or not all(valid_step(step) for step in site['steps'])):
            raise ValueError('Check the study sources, map identities and instructions.')
    if len({s['id'] for s in sites}) != len(sites):
        raise ValueError('Repeated study site.')
    return dict(sites=sites)
