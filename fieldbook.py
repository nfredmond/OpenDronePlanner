"""Capture-scoped control register. Source CSVs and run snapshots stay private."""
import hashlib
from pathlib import Path

from transfer import read_json, save_json
import survey
import checkerboard
import ring_target


class FieldBook:
    def __init__(self, owner):
        self.owner = owner

    def folder(self, c):
        return self.owner.capture_path(c['id']) / 'field'

    def read(self, c):
        meta = c.get('register')
        if not meta:
            return None
        book = read_json(self.folder(c) / (meta['id'] + '.json'))
        basis = {k:v for k,v in book.items() if k not in ('revision','id','marks')}
        if (survey.digest(basis) != meta['id'] or book['id'] != meta['id']
                or survey.digest([book['id'], book['marks']]) != meta['revision']
                or book['revision'] != meta['revision']):
            raise ValueError('Control record mismatch. Restore the original field record before continuing.')
        return book

    def command(self, action, body):
        with self.owner.lock:
            c = self.owner.read(body['id'])
            if action in ('photo','refine'):
                f=survey.lookup(c['files'],body['photo'],'name')
                survey.usable_photo(f)
                region=survey.window_bounds(body,f['width'],f['height'])
                path=self.owner.capture_path(c['id'])/'media'/f['name']
            else:
                return self.edit(c,action,body)
        if action=='refine':
            return checkerboard.photo(f,path,body.get('pixel'),ring_target.selected(body))
        return survey.photo_preview(f,path,region)

    def edit(self, c, action, body):
        if action=='columns':
            return survey.columns(body['csv'],body.get('layout','header'))
        book = self.read(c)
        if action=='revisit':
            from occupations import compare
            survey.require_revision(book,body.get('revision'))
            return compare(book,body,c['files'])
        if action=='read':
            return dict(book=book,summary=c.get('register'))
        if action in ('preview','import'):
            candidate = survey.import_book(body, c['files'])
            if c.get('practice') and any(p['method']!='example' for p in candidate['points']):
                raise ValueError('Create a project capture for field records. This is the synthetic practice site.')
            if action=='preview':
                return candidate
            if candidate['id']!=body.get('preview'):
                raise ValueError('Review the mapped coordinates and roles before saving.')
            if book:
                survey.require_revision(book,body.get('revision'))
            path=self.folder(c)
            path.mkdir(parents=True,exist_ok=True)
            csv_path=path/(candidate['sourceHash']+'.csv')
            if not csv_path.exists():
                csv_path.write_bytes(body['csv'].encode('utf8'))
            if hashlib.sha256(csv_path.read_bytes()).hexdigest()!=candidate['sourceHash']:
                raise ValueError('Stored field CSV changed.')
            # Returning to the same exact register restores its saved photo observations.
            prior=path/(candidate['id']+'.json')
            if prior.exists():
                saved=read_json(prior)
                candidate['marks']=saved['marks']
                candidate['revision']=survey.digest([candidate['id'],candidate['marks']])
                if candidate['revision']!=saved['revision']:
                    raise ValueError('Previous photo observations have changed on disk.')
            book=candidate
        else:
            survey.require_revision(book,body.get('revision'))
            if action=='photos':
                return survey.ranked_photos(book,c['files'],body['point'])
            if action=='export':
                return survey.control_bytes(book,c['files'])
            if action!='mark':
                raise ValueError('Unknown field operation.')
            if body.get('action','place')=='place' and any(
                    o['name']==body.get('photo') for o in c.get('excludedPhotos',[])):
                raise ValueError('This photo is excluded from processing. Include it in Media before marking.')
            book=survey.mark(book,c['files'],body)
        c['register']=survey.book_summary(book,c['files'])
        record=self.folder(c)/(book['id']+'.json')
        previous=record.read_bytes() if record.exists() else None
        save_json(record, book)
        try:
            self.owner.write(c)
        except Exception:
            # The capture names the exact revision. Keep the pair together.
            if previous is None:
                record.unlink(missing_ok=True)
            else:
                record.write_bytes(previous)
            raise
        return dict(book=book,summary=c['register'])

    def prepare(self,c,body,media,options):
        book=self.read(c)
        uploaded=next((f for f in c['files'] if f['name'].casefold()=='gcp_list.txt'),None)
        choice=body.get('controlSource',None if book or uploaded else 'none')
        if choice not in ('uploaded','register','none'):
            raise ValueError('Choose a control source. Select none, the uploaded gcp_list.txt or the register.')
        if choice=='uploaded' and not uploaded:
            raise ValueError('No original gcp_list.txt in this capture.')
        if choice=='register' or book:
            survey.require_revision(book,body.get('revision'))
        if choice!='none' and options.get('use-exif'):
            raise ValueError('The use-exif setting can bypass ground control. Resolve the conflict first.')
        if options.get('gcp'):
            raise ValueError('Choose a control source instead of passing a file path.')
        if choice=='uploaded':
            # The engine recognizes this exact name. The original keeps its own.
            media.append({**uploaded,'name':'gcp_list.txt','stored':uploaded['name']})
        generated=survey.control_bytes(book,media) if choice=='register' else None
        if generated:
            media.append(dict(name='gcp_list.txt',kind='generated',size=len(generated),
                              sha256=hashlib.sha256(generated).hexdigest()))
        inputs=[{k:f[k] for k in ('name','kind','size','sha256')} for f in media]
        metadata=dict(source=choice,revision=book['revision'] if book else None,
                      register=book['id'] if book else None,
                      supplied=sum(p['role']=='control' for p in book['points']) if generated else None,
                      hash=next((f['sha256'] for f in inputs if f['name']=='gcp_list.txt'), None))
        return dict(inputs=inputs,control=metadata),book,generated

    def freeze(self,c,run,book,generated):
        path=self.owner.capture_path(c['id'])/'run-inputs'/run['id']
        path.mkdir(parents=True,exist_ok=False)
        if book:
            save_json(path/'register.json',book)
        if generated:
            (path/'gcp_list.txt').write_bytes(generated)
        save_json(path/'submission.json',{k:run[k] for k in ('created','id','inputs','control','positions','engineImage','options','omittedPhotos','photoWarnings') if k in run})
        return path

    def history(self,c,book,product):
        """Classify declared holdouts, conservatively treating external history as unverified."""
        from math import hypot
        checks=[p for p in book['points'] if p['role']=='check']
        if not checks:
            raise ValueError('No checkpoints in this register.')
        reasons=[]
        source=product['source']
        if source.get('copyOf'):
            raise ValueError('Assess this layer in its original capture with the matching field record.')
        if source['type']=='file':
            reasons.append('External processing history is unverified.')
        for run in c['runs']:
            if run.get('status')=='Upload failed' and 'task' not in run:
                continue  # No engine task ever received these inputs.
            control=run.get('control',{})
            if control.get('source') in (None,'uploaded'):
                reasons.append('A run has unverified or external control history.')
                continue
            if control['source']=='register':
                path=self.owner.capture_path(c['id'])/'run-inputs'/run['id']/'register.json'
                saved=read_json(path)
                basis={k:v for k,v in saved.items() if k not in ('id','marks','revision')}
                if (control['register']!=survey.digest(basis) or
                        control['revision']!=survey.digest([control['register'],saved['marks']])):
                    raise ValueError('Submitted control history changed on disk.')
                same=survey.same_frame(book['frame'],saved['frame'])
                if not same:
                    reasons.append('An earlier project frame differs. Checkpoint independence is unresolved.')
                for p in saved['points']:
                    if p['role']!='control':
                        continue
                    for chk in checks:
                        if (p['id'].casefold()==chk['id'].casefold() or
                            (same and hypot(p['x']-chk['x'],p['y']-chk['y'])*survey.UNITS[book['frame']['unit']]<.01)):
                            raise ValueError(f"{chk['id']} was used as control. It cannot be reported as a withheld checkpoint.")
        if source['type']=='run':
            run=survey.lookup(c['runs'],source['run'])
            if run.get('control',{}).get('register')!=book['id']:
                reasons.append('The current register was not frozen for this run.')
            if run.get('restarts') or run.get('upstreamChanged'):
                reasons.append('The upstream task changed. Use cached products as dated snapshots only.')
        return list(dict.fromkeys(reasons))
