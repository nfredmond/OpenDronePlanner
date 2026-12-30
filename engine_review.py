"""Summarize selected processing failures without copying private log messages into reports."""
import http.client
import hashlib
import json
import re


class TaskChanged(ValueError):
    """An observed change in engine state invalidates the whole transfer."""


# Codes are portable. File names, local paths and log text stay in WebODM.
MESSAGES = {
    'unreadable': 'The engine could not read some images. Inspect the affected areas for gaps.',
    'noFeatures': 'The engine found no usable features in some photos. Review sharpness and alignment.',
    'cameraShortfall': 'Fewer cameras were reconstructed than photos submitted. Review coverage before measuring.',
    'cameraUnknown': 'The camera file could not be verified. Check reconstruction coverage before measuring.',
    'classification': 'OpenPointClass did not finish. Review point classes and the terrain model before use.',
    'verticalPrior': 'The engine used a vertical prior during alignment. Check the flight geometry and independent heights.',
    'controlMismatch': 'Reported ground control differs from the submitted marks. Resolve the discrepancy before relying on this map.',
    'controlUnknown': 'The submitted ground control could not be verified against the engine result. Review the processing record and check independent points.',
    'logUnknown': 'The engine log could not be checked automatically. Review the processing log and quality report.',
}
RULES = (
    ('unreadable', 'corrupted image '),
    ('noFeatures', 'no features found in image '),
    ('classification', 'cannot classify using openpointclass'),
    ('verticalPrior', 'shots and/or gcps are aligned on a single-line. using vertical prior'),
)
ANSI = re.compile(r'\x1b\[[0-9;]*[mK]')
MAX_LOG = 16 * 1024**2
TAIL_LINES = 80
MAX_TAIL = 128 * 1024

# Only fixed labels leave the log reader. These are observations, never a
# substitute for WebODM's task state, completion flag or progress estimate.
STAGES = {
    'dataset': 'Reading the photos',
    'split': 'Preparing image groups',
    'merge': 'Checking image groups',
    'opensfm': 'Aligning photos',
    'openmvs': 'Building the dense point cloud',
    'odm_filterpoints': 'Filtering the point cloud',
    'odm_meshing': 'Building the mesh',
    'mvs_texturing': 'Texturing the mesh',
    'odm_texturing': 'Texturing the mesh',
    'odm_georeferencing': 'Georeferencing the reconstruction',
    'odm_dem': 'Building elevation maps',
    'odm_orthophoto': 'Creating the orthophoto',
    'odm_report': 'Preparing the quality report',
    'odm_postprocess': 'Preparing outputs',
}
SFM = {
    'detect_features': 'Finding image features',
    'match_features': 'Matching photos',
    'create_tracks': 'Linking matches across photos',
    'reconstruct': 'Solving camera positions',
    'bundle': 'Refining camera positions',
    'export_geocoords': 'Exporting map coordinates',
    'undistort': 'Correcting lens distortion',
    'export_openmvs': 'Preparing the dense reconstruction',
}
DEPTH = {
    'Estimated': 'Estimating depth maps',
    'Geometric-consistent estimated': 'Checking depth maps',
    'Filtered': 'Filtering depth maps',
    'Fused': 'Combining depth maps',
}
DEPTH_LINE = re.compile(r'(Estimated|Geometric-consistent estimated|Filtered|Fused) depth-maps '
                        r'([0-9]{1,8}) \([0-9]{1,3}(?:\.[0-9]+)?%, ')


def activity(output):
    """Summarize a bounded WebODM JSON tail without returning raw text."""
    if not isinstance(output, dict):
        raise ValueError('Missing log information.')
    count, lines = output.get('count'), output.get('lines')
    if (type(count) is not int or count < 0 or not isinstance(lines, list)
            or len(lines) != min(count, TAIL_LINES) or not all(isinstance(v, str) for v in lines)):
        raise ValueError('Incomplete log information.')
    if count == 1 and not lines[0].strip():
        count = 0  # WebODM represents the empty string as one empty line.
    stage = None
    for line in reversed(lines):
        text = ANSI.sub('', line).strip()
        # OpenMVS reports per-pass progress without an INFO prefix. Multiple
        # passes may repeat. Never treat the local percentage as run progress.
        depth = DEPTH_LINE.match(text)
        if depth:
            return dict(lines=count,stage=DEPTH[depth[1]],depthMaps=int(depth[2]))
        if not text.startswith('[INFO]'):
            continue
        detail = text[6:].strip()
        if detail=='Estimating depthmaps':
            stage=DEPTH['Estimated']
            break
        marker = re.fullmatch(r'Running (\S+) stage', detail)
        if marker:
            stage = STAGES.get(marker[1])
            break
        command = re.match(r'running "[^"]*/bin/opensfm" (\w+)\b', detail)
        if command:
            stage = SFM.get(command[1])
            break
        if re.match(r'Found [0-9]+ features for ', detail):
            stage = SFM['detect_features']
            break
        if detail.startswith('Undistorting image '):
            stage = SFM['undistort']
            break
        if (re.fullmatch(r'Matching [0-9]+ image pairs', detail) or
                detail.startswith('Matching ') and ' <=> ' in detail and re.search(r': [0-9]+ ',detail)):
            stage = SFM['match_features']
            break
        if detail == 'Re-triangulating' or re.fullmatch(r'.+ resection inliers: [0-9]+ / [0-9]+', detail):
            stage = SFM['reconstruct']
            break
    return dict(lines=count, stage=stage)


def inspect(output):
    if isinstance(output, str):
        output = [output]
    if not isinstance(output, list) or not output or not all(isinstance(v, str) for v in output):
        return ['logUnknown']
    found = set()
    readable = False
    for chunk in output:
        for line in chunk.splitlines():
            text = ANSI.sub('', line).strip().lower()
            if text.startswith(('[info]', '[warning]', '[error]')):
                readable = True
            if text.startswith('[warning]'):
                detail = text[len('[warning]'):].lstrip()
                for code, prefix in RULES:
                    if detail.startswith(prefix):
                        found.add(code)
    if not readable:
        found.add('logUnknown')
    return [code for code in MESSAGES if code in found]


def codes(values):
    if not isinstance(values, list):
        return []
    return [code for code in MESSAGES if code in values]


def messages(values):
    return [MESSAGES[code] for code in codes(values)]


def output_revision(run):
    """Compare private evidence within a transfer. Never add this digest to a saved map."""
    keys=('id','project','task','status','processingTime','restarts','upstreamChanged',
          'engineRemoved','shotRecord','controlFit','engineReview','control','inputs','positions','statistics','imagesCount')
    snapshot={key:run.get(key) for key in keys}
    if snapshot['controlFit']:
        # Availability of an optional local preview is independent of the engine evidence.
        snapshot['controlFit']={k:v for k,v in snapshot['controlFit'].items() if k!='inspection'}
    return hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).digest()


def review(run, read_log, *, poll=False):
    """Only automatic polls can reuse a review. Replacement logs can have the same duration."""
    if run.get('status') != 'Completed':
        run.pop('engineReview', None)
        return
    prior = run.get('engineReview')
    if poll and prior and prior.get('time') == run.get('processingTime'):
        findings = codes(prior.get('codes'))
    else:
        try:
            findings = inspect(read_log())
        except (OSError, ValueError, http.client.HTTPException):
            findings = ['logUnknown']
    inputs = run.get('inputs') or []
    photos = sum(item['kind'] == 'photo' for item in inputs)
    count = (run.get('shotRecord') or {}).get('count')
    # Only the log findings are reusable. An explicit read can change either file.
    findings = [v for v in findings if v not in ('cameraShortfall','cameraUnknown','controlMismatch','controlUnknown')]
    if count is not None and count < photos:
        findings.append('cameraShortfall')
    if count is None and 'shots.geojson' in (run.get('assets') or []):
        findings.append('cameraUnknown')
    if (run.get('control') or {}).get('source')=='register':
        state = (run.get('controlFit') or {}).get('state')
        if state!='matched':
            findings.append('controlMismatch' if state=='mismatch' else 'controlUnknown')
    ordered = codes(findings)
    run['engineReview'] = dict(time=run.get('processingTime'), codes=ordered, messages=messages(ordered))
