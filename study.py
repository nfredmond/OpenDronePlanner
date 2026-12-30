"""Opt-in libraries of public examples. Study data never connects to a live engine."""
import json
import os
from pathlib import Path
import re
import stat

from storage import CID, Storage, directory, plain

MARKER = 'study.json'
NOTICE = 'Study library. Only local example maps, original photos and saved reviews are available.'
GET = frozenset(('/api/status','/api/processing/library','/api/processing/capture'))
POST = frozenset('/api/processing/' + op for op in (
    'thumbnail','inspect-photo','spacing','find-targets','control-views','control-photo',
    'maps/read','maps/preview','maps/verify','maps/relief','maps/probe','maps/difference','maps/measure',
    'maps/archive','maps/restore','maps/alignment','maps/refine','maps/references','maps/reference-residuals'
))


class StudyStorage(Storage):
    """Stay inside the selected examples even if a drive is added after launch."""
    def __init__(self, root, sites):
        super().__init__(root)
        self.ids = tuple(site['id'] for site in sites)

    def load(self):
        return dict(active='default', places=[])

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
