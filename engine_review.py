"""Summarize selected processing failures without copying private log messages into reports."""
import re

# Codes are portable. File names, local paths and log text stay in WebODM.
MESSAGES = {
    'unreadable': 'The engine could not read some images. Inspect the affected areas for gaps.',
    'noFeatures': 'The engine found no usable features in some photos. Review sharpness and alignment.',
    'cameraShortfall': 'Fewer cameras were reconstructed than photos submitted. Review coverage before measuring.',
    'classification': 'OpenPointClass did not finish. Review point classes and the terrain model before use.',
    'verticalPrior': 'The engine used a vertical prior during alignment. Check the flight geometry and independent heights.',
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


def review(run, read_log):
    """Cache by processing time. The caller also invalidates the record on restart."""
    if run.get('status') != 'Completed':
        run.pop('engineReview', None)
        return
    prior = run.get('engineReview')
    if prior and prior.get('time') == run.get('processingTime'):
        findings = codes(prior.get('codes'))
    else:
        try:
            findings = inspect(read_log())
        except (OSError, ValueError):
            findings = ['logUnknown']
    inputs = run.get('inputs') or []
    photos = sum(item['kind'] == 'photo' for item in inputs)
    count = (run.get('shotRecord') or {}).get('count')
    if count is not None and count < photos and 'cameraShortfall' not in findings:
        findings.append('cameraShortfall')
    ordered = codes(findings)
    run['engineReview'] = dict(time=run.get('processingTime'), codes=ordered, messages=messages(ordered))
