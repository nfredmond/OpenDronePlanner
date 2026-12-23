"""Synthetic acquisition, control, measurement and handoff probes. No engine or USB access."""
from mutation_probe import run_probes

FIELD = 'test_acquisition.FieldTests.'
IMPORT = 'test_survey.SurveyTests.'
MARK = 'test_survey.RegisterTests.'
MAP = 'test_atlas.AtlasTests.'
EXPORT = 'test_client_export.HandoffTests.'
PHOTO = 'test_photo_review.ReviewTests.'
REPEAT = 'test_repeat_maps.RepeatTests.'


def group(file, baseline, cases):
    """An innocuous module docstring change on the same file must pass the selected test."""
    yield file + ' control', file, '"""', '"""Control. ', baseline, True
    for case, original, altered, test in cases:
        yield case, file, original, altered, test, False


if __name__ == '__main__':
    run_probes([
        *group('acquisition.py', 'test_acquisition', [
            ('camera trigger limit', "interval = max(interval, CAMERAS[s['cameraModel']]['interval'])",
             'interval = interval', FIELD+'test_camera_geometry_timing_and_nadir_visibility'),
            ('mistake scatter for accuracy', 'accuracy=None', 'accuracy=distances[-1]', FIELD+'test_phone_bias_and_wrap'),
        ]),
        *group('survey.py', 'test_survey', [
            ('missing RTK solution', "if role!='reference' and method in ('rtk','ppk')",
             "if False and method in ('rtk','ppk')", IMPORT+'test_import_and_resolution'),
            ('count repeated photo', "len({m['sha256'] for m in items})<3", 'len(items)<3',
             MARK+'test_missing_z_and_distinct_images'),
            ('control height units', "height=p['z']*UNITS[frame['zUnit']]", "height=p['z']",
             MARK+'test_missing_z_and_distinct_images'),
            ('count omitted check as zero', 'for r in h)/len(h))\n        out[\'maxH\']',
             'for r in h)/len(rows))\n        out[\'maxH\']', IMPORT+'test_residuals_missing_height'),
        ]),
        *group('photo_review.py', 'test_photo_review', [
            ('ignore incomplete photo review', "body.get('acceptReadWarnings') is not True",
             "False", PHOTO+'test_readable_header_is_not_a_full_image_check'),
            ('skip original identity', "if hashlib.file_digest(stream,'sha256').hexdigest()!=record['sha256']:",
             'if False:', PHOTO+'test_readable_header_is_not_a_full_image_check'),
        ]),
        *group('rasters.py', MAP+'test_visual_relief_window_units_mask_and_bound', [
            ('invent missing terrain', ' | ~np.isfinite(raw)] = np.nan', ' | ~np.isfinite(raw)] = 0',
             MAP+'test_visual_relief_window_units_mask_and_bound'),
        ]),
        *group('measurements.py', 'test_atlas', [
            ('reverse cut and fill', 'netM3=(positive-negative)', 'netM3=(negative-positive)',
             MAP+'test_volume_distribution_nodata_and_sensitivity'),
            ('count uncovered cells', 'coveragePct=100*valid/total', 'coveragePct=100',
             MAP+'test_shifted_grid_and_partial_intersection'),
            ('ignore stable ground RMS', "if stable['result']['deltaRmsM']>limit:", 'if False:',
             MAP+'test_fitted_plane_and_change_guardrails'),
            ('reverse north errors', "dy=(y-p['y'])*f", "dy=(p['y']-y)*f", MAP+'test_checkpoints_omissions_and_signs'),
            ('permit fitted checks', "if body.get('withheld') is not True:", 'if False:',
             MAP+'test_checkpoints_omissions_and_signs'),
        ]),
        *group('repeat_maps.py', 'test_repeat_maps', [
            ('skip other client review', "if not row['sameClient'] and body.get('otherClient') is not True:",
             'if False:', REPEAT+'test_client_change_duplicate_and_explicit_review'),
        ]),
        *group('client_export.py', 'test_client_export', [
            ('export after edit', "if packet['review']!=body.get('review'):", 'if False:',
             EXPORT+'test_contents_bound_to_specific_product_and_review'),
            ('wrong packet checksum', "checksum[name]=hashlib.sha256(data).hexdigest()", "checksum[name]='0'*64",
             EXPORT+'test_allowlist_preview_checksums_and_vector_geometry'),
        ]),
    ])
