"""Synthetic acquisition, control, measurement and handoff probes. No engine or USB access."""
from mutation_probe import run_probes

FIELD = 'test_acquisition.FieldTests.'
IMPORT = 'test_survey.SurveyTests.'
MARK = 'test_survey.RegisterTests.'
MAP = 'test_atlas.AtlasTests.'
EXPORT = 'test_client_export.HandoffTests.'
PHOTO = 'test_photo_review.ReviewTests.'
REPEAT = 'test_repeat_maps.RepeatTests.'
CAMERA = 'test_camera_positions.PositionTests.'
VIEWER = 'test_client_viewer.ViewerTests.'
SPACING = 'test_capture_spacing.CameraReview.'
TIMING = 'test_exposure_log.TimingTests.'
ALIGN = 'test_map_alignment.AlignmentTests.'
RASTER = 'test_raster_bytes.VerifiedRasterTests.'
STUDY = 'test_study.StudyTests.'
PREVIEW = 'test_storage.PreviewTests.'
COVERAGE = 'test_site_coverage.CoverageTests.'


def group(file, baseline, cases):
    """An innocuous module docstring change on the same file must pass the selected test."""
    yield file + ' control', file, '"""', '"""Control. ', baseline, True
    for case, original, altered, test in cases:
        yield case, file, original, altered, test, False


if __name__ == '__main__':
    run_probes([
        *group('site_coverage.py', 'test_site_coverage', [
            ('invert coverage rows', 'np.abs(self.y-y) <= radius', 'np.abs(self.y+y) <= radius',
             COVERAGE+'test_scanlines_match_independent_distance_test'),
            ('exclude tangencies', "x+half, side='right'", "x+half, side='left'",
             COVERAGE+'test_scanlines_match_independent_distance_test'),
            ('count excluded locations', 'result[~self.mask] = OUTSIDE', 'result[~self.mask] = 0',
             COVERAGE+'test_scanlines_match_independent_distance_test'),
            ('double-count repeated positions', 'return acquisition.distinct_centers(frames)', 'return list(frames)',
             COVERAGE+'test_repeated_positions_and_unresolved_actions'),
            ('drop narrow connected corridors', 'if not adjacent[row, col].any(axis=(1, 2)).all():', 'if False:',
             COVERAGE+'test_narrow_connected_ground_must_not_disappear'),
            ('ignore camera tilt', 'math.tan(half_angle - tilt)', 'math.tan(half_angle)',
             COVERAGE+'test_tilt_reduces_vertical_cone'),
            ('inflate recorded footprint', 'min(width, depth) / 2', 'max(width, depth) / 2',
             COVERAGE+'test_camera_selection_and_comparison'),
            ('accept a missing component', 'if inside.sum() < 16 or abs(inside.sum()*self.cell**2 - part.area) > .05*part.area:',
             'if False:', COVERAGE+'test_narrow_connected_ground_must_not_disappear'),
            ('swap lost and gained coverage', 'lost=int(((original >= threshold) & (counts < threshold)).sum())',
             'lost=int(((original < threshold) & (counts >= threshold)).sum())', COVERAGE+'test_camera_selection_and_comparison'),
            ('remove missed pass simulation', 'if not missing:', 'if True:', COVERAGE+'test_practice_gap_and_recovery'),
        ]),
        *group('study.py', 'test_storage.PreviewTests', [
            ('skip checking the existing preview library', 'tree_size(root)', 'pass',
             PREVIEW+'test_redirected_capture_folder_precedes_startup_writes'),
            ('skip checking capture folders after launch', 'self.default.parent,self.default):', 'self.default.parent):',
             PREVIEW+'test_redirected_capture_folder_after_startup'),
        ]),
        *group('study.py', 'test_study', [
            ('ignore a missing portable library', "not marker.is_symlink() and os.environ.get('ODP_STUDY') != '1'",
             "not marker.is_symlink()", STUDY+'test_invalid_manifest_and_settings'),
            ('admit live engine settings', "'settings.json','storage.json','compose.json'",
             "'storage.json','compose.json'", STUDY+'test_invalid_manifest_and_settings'),
            ('show an unrelated capture', 'if cid not in self.ids:', 'if False:', STUDY+'test_only_manifest_captures'),
            ('replace run omissions with editable selection', 'excludedPhotos=excluded', "excludedPhotos=capture['excludedPhotos']",
             STUDY+'test_selected_map_uses_its_frozen_inputs_and_fit'),
            ('show every fit for a single map', 'runs=[run]', "runs=capture['runs']",
             STUDY+'test_selected_map_uses_its_frozen_inputs_and_fit'),
            ('ignore a changed submitted image size', "f['size']!=originals[f['name']]['size']", 'False',
             STUDY+'test_reject_mismatched_frozen_inputs'),
            ('allow original selection changes', "'thumbnail','inspect-photo'", "'photo-review','thumbnail','inspect-photo'",
             STUDY+'test_denied_routes_precede_actions'),
        ]),
        *group('server.py', STUDY+'test_isolated_without_launcher', [
            ('allow controller access in preview', 'bool(self.study) or self.preview; self.jobs', 'bool(self.study); self.jobs',
             STUDY+'test_planner_preview'),
            ('enable the preview transfer route', "'/api/controller','/api/transfer','/api/restore'", "'/api/controller','/api/restore'",
             STUDY+'test_planner_preview'),
            ('allow preview engine requests', "'/api/processing/start','/api/processing/stop','/api/processing/open'", "'/api/processing/stop','/api/processing/open'",
             STUDY+'test_planner_preview'),
            ('browse storage from preview', "self.server.preview and body.get('op') not in", "False and body.get('op') not in",
             STUDY+'test_planner_preview'),
            ('allow controller access on direct launch', 'self.offline=offline or bool(self.study)', 'self.offline=offline',
             STUDY+'test_isolated_without_launcher'),
            ('read a planner draft from study mode', 'path not in study.GET:', "path not in study.GET and path!='/api/draft':",
             STUDY+'test_denied_routes_precede_actions'),
            ('submit a live processing request in study mode', 'urlsplit(self.path).path not in study.POST:',
             "urlsplit(self.path).path not in study.POST and self.path!='/api/processing/start':",
             STUDY+'test_denied_routes_precede_actions'),
        ]),
        *group('processing.py', STUDY+'test_planner_preview', [
            ('enable engine in preview', 'self.engine_disabled=self.study_mode or self.preview',
             'self.engine_disabled=self.study_mode', STUDY+'test_planner_preview'),
            ('read connected drives in preview', 'elif self.preview:self.storage=LocalStorage(self.root)',
             'elif self.preview:self.storage=Storage(self.root)', STUDY+'test_planner_preview'),
        ]),
        *group('capture_index.py', 'test_capture_index', [
            ('include original records in switcher', 'fileCount=len(files)', 'files=files,fileCount=len(files)',
             'test_capture_index.IndexTests.test_metadata_only_for_many_photos_and_client_changes'),
            ('rely on stale map counts', 'current[0] != stamp', 'False',
             'test_capture_index.IndexTests.test_maps_and_damaged_records_stay_separate'),
        ]),
        *group('acquisition.py', 'test_acquisition', [
            ('treat rounded repeats as new positions', 'CENTER_TOLERANCE_M = .01', 'CENTER_TOLERANCE_M = 1e-12',
             COVERAGE+'test_crosshatch_rounding_and_position_tolerance'),
            ('overstate pin support', 'for _, _, radius, number in distinct_centers(frames):',
             'for _, _, radius, number in frames:', FIELD+'test_repeated_shots_do_not_suppress_target_warning'),
            ('camera trigger limit', "interval = max(interval, CAMERAS[s['cameraModel']]['interval'])",
             'interval = interval', FIELD+'test_camera_geometry_timing_and_nadir_visibility'),
            ('mistake scatter for accuracy', 'accuracy=None', 'accuracy=distances[-1]', FIELD+'test_phone_bias_and_wrap'),
        ]),
        *group('capture_spacing.py', 'test_capture_spacing', [
            ('count paired RAW twice', "elif f['name'] in raw:", 'elif False:',
             SPACING+'test_exclusions_camera_groups_and_omissions'),
            ('rotate a footprint with the aircraft', "yaw = f['telemetry']['GimbalYawDegree']",
             "yaw = f['telemetry'].get('FlightYawDegree', 0)",
             SPACING+'test_footprint_orientation_map_counts_and_explicit_height'),
            ('assume relative altitude is AGL', 'scale = 2 * agl *', "scale = 2 * usable[0]['telemetry']['RelativeAltitude'] *",
             SPACING+'test_footprint_orientation_map_counts_and_explicit_height'),
            ('invent order for tied exposures', 'if len(shots) != 1:', 'if False:',
             SPACING+'test_ties_and_clock_boundaries_do_not_invent_order'),
            ('count transit waypoints as photos', "p.get('action') == 'takePhoto'", 'True',
             SPACING+'test_plan_locations_are_nearest_not_assigned_exposures'),
            ('compare outside the selected camera group', "plan_comparison(c.get('mission'), frames)",
             "plan_comparison(c.get('mission'), c['files'])",
             SPACING+'test_plan_locations_are_nearest_not_assigned_exposures'),
            ('hide repeated nearest photos', "row['uses'] = uses[row['name']]", "row['uses'] = 1",
             SPACING+'test_plan_locations_are_nearest_not_assigned_exposures'),
            ('bridge over transit legs in planned spacing', "if j == i + 1]", "if j > i]",
             SPACING+'test_repeated_fixes_and_transit_breaks'),
        ]),
        *group('exposure_log.py', 'test_exposure_log', [
            ('ignore changed timestamp log', "hashlib.sha256(data).hexdigest()!=entry['sha256']", 'False',
             'test_exposure_log.LogAPI.test_review_requires_current_selection_and_unchanged_sidecar'),
            ('bridge omitted exposure', 'if b != a + 1:', 'if False:',
             TIMING+'test_gap_does_not_bridge_an_excluded_or_missing_image'),
            ('use camera time as precise event time', 'seconds=typical,cameraSeconds', 'seconds=median(camera),cameraSeconds',
             TIMING+'test_whole_seconds_and_event_intervals_remain_distinct'),
            ('accept the wrong flight', 'GEOD.inv(*xy,row.lon,row.lat)[2] > .05', 'False',
             TIMING+'test_wrong_camera_flight_or_record_fails_closed'),
            ('ignore event clock drift', 'max(shifts)-min(shifts) > 1.1', 'False',
             TIMING+'test_wrong_camera_flight_or_record_fails_closed'),
            ('ignore declared camera timezone', '(120 if offset else 15*3600)', '(15*3600)',
             TIMING+'test_declared_zone_must_agree_and_photo_clock_cannot_run_backwards'),
        ]),
        *group('survey.py', 'test_survey', [
            ('ignore the projected grid', "HORIZONTAL = ('epsg','unit','realization','epoch')",
             "HORIZONTAL = ('unit','realization','epoch')", IMPORT+'test_reference_conflicts_never_convert_a_grid_or_guess_heights'),
            ('accept two unknown heights', "or (k=='vertical' and a[k]=='unknown')", '',
             IMPORT+'test_reference_conflicts_never_convert_a_grid_or_guess_heights'),
            ('lose first headerless point', "header = ['Point name',*axes,'Elevation','Code'][:width]",
             "header = ['Point name',*axes,'Elevation','Code'][:width]; next(rows)",
             'test_occupations.GridFormats.test_no_header_order_missing_value_and_hash'),
            ('missing RTK solution', "if role!='reference' and method in ('rtk','ppk')",
             "if False and method in ('rtk','ppk')", IMPORT+'test_import_and_resolution'),
            ('count repeated photo', "len({m['sha256'] for m in items})<3", 'len(items)<3',
             MARK+'test_missing_z_and_distinct_images'),
            ('control height units', "height=p['z']*UNITS[frame['zUnit']]", "height=p['z']",
             MARK+'test_missing_z_and_distinct_images'),
            ('count omitted check as zero', 'for r in h)/len(h))\n        out[\'maxH\']',
             'for r in h)/len(rows))\n        out[\'maxH\']', IMPORT+'test_residuals_missing_height'),
        ]),
        *group('occupations.py', 'test_occupations', [
            ('count float observation as fixed', 'elif not usable(first) or not usable(second):', 'elif False:',
             'test_occupations.VisitTests.test_signs_exact_matches_limits_and_read_only'),
            ('skip vertical unit conversion', "second['z']*survey.UNITS[b['zUnit']]", "second['z']",
             'test_occupations.VisitTests.test_frame_identity_and_individual_unit_conversion'),
        ]),
        *group('photo_review.py', 'test_photo_review', [
            ('ignore incomplete photo review', "body.get('acceptReadWarnings') is not True",
             "False", PHOTO+'test_readable_header_is_not_a_full_image_check'),
            ('blame an original for a temporary storage failure','except photo_bytes.TemporaryPhotoError:',
             'except EOFError:', 'test_control_photos.PhotoTests.test_temporary_space_errors_preserve_scan_and_do_not_request_restoration'),
        ]),
        *group('photo_bytes.py', 'test_control_photos.PhotoTests', [
            ('skip original identity', "digest.hexdigest()!=record['sha256']", 'False',
             'test_control_photos.PhotoTests.test_pixels_are_decoded_from_the_verified_bytes_for_overview_and_window'),
            ('decode a second copy', 'yield snapshot', "with path.open('rb') as fresh:yield fresh",
             'test_control_photos.PhotoTests.test_pixels_are_decoded_from_the_verified_bytes_for_overview_and_window'),
            ('skip temporary storage reserve', 'if size+MARGIN>free_bytes(folder):',
             'if False:', 'test_control_photos.PhotoTests.test_private_spool_closes_and_rejects_insufficient_space'),
        ]),
        *group('camera_positions.py', 'test_camera_positions', [
            ('halve horizontal camera uncertainty', "h = 2 * max(", "h = max(",
             CAMERA+'test_autel_adapter_double_weights_and_corroboration'),
            ('accept changed camera solution', "selection.get('review')!=record['review']", 'False',
             CAMERA+'test_csv_import_and_live_review'),
            ('ignore inconsistent camera position', 'GEOD.inv(x,y,x2,y2)[2]>.05', 'False',
             CAMERA+'test_autel_adapter_double_weights_and_corroboration'),
            ('treat an ambiguous MPO as one photo', "if image.format == 'JPEG':", "if image.format in ('JPEG','MPO'):",
             CAMERA+'test_autel_primary_with_thumbnail_is_one_position'),
        ]),
        *group('target_print.py','test_target_print', [
            ('incorrect physical print scale', 'POINTS=72/25.4', 'POINTS=72/24.5',
             'test_target_print.TargetTests.test_physical_layout_xref_and_ink_saver'),
        ]),
        *group('quantities.py','test_quantities', [
            ('price per cubic yard', "('usdPerM3', 1 / YARD3", "('usdPerM3', YARD3",
             'test_quantities.UnitTests.test_unit_options_bound_to_review_and_cost_invariant'),
        ]),
        *group('target_search.py','test_target_search', [
            ('lose search origin', 'dict(center=[x,y]', 'dict(center=[x-20,y]',
             'test_target_search.SearchTests.test_search_never_reads_reference_and_cannot_edit_a_pick'),
            ('present textured sectors as clean', 'clear >= 2, float(scores[i])', 'True, float(scores[i])',
             'test_target_search.SearchTests.test_clean_sector_pairs_are_shown_first'),
        ]),
        *group('checkerboard.py','test_checkerboard', [
            ('use transparent sectors to refine a target', 'if not valid.all():', 'if False:',
             RASTER+'test_transparent_checkerboards_rings_and_initial_clicks'),
            ('half pixel map error', 'return result(gray,x,y,box,.5,ring)', 'return result(gray,x,y,box,0,ring)',
             'test_checkerboard.CheckerTests.test_no_reference_input_and_distinct_pixel_conventions'),
            ('mislabel a ring as a crossing', "label='ring-assisted'", "label='checkerboard-assisted'",
             'test_ring_target.RingTests.test_mark_restore_and_handoff_preserve_provenance'),
        ]),
        *group('ring_target.py','test_ring_target', [
            ('drift from an image pick', 'math.hypot(x-cx,y-cy)>6', 'False',
             'test_ring_target.RingTests.test_subpixel_centers_and_six_pixel_bound'),
            ('ignore ring centroid disagreement', 'math.hypot(rx-cx,ry-cy)>.75', 'False',
             'test_ring_target.RingTests.test_reject_offsets_arcs_edges_low_contrast_and_missing_cells'),
            ('allow multi-pixel eccentricity on a large ring', 'math.hypot(rx-cx,ry-cy)>.75',
             'math.hypot(rx-cx,ry-cy)>max(.75,.075*radius)',
             'test_ring_target.RingTests.test_large_eccentric_target_does_not_move_a_correct_mark'),
            ('omit ring preview half pixel', '(x+.5-center)*half/center', '(x-center)*half/center',
             'test_ring_target.RingTests.test_search_only_navigates_and_refinement_respects_pixel_conventions'),
        ]),
        *group('raster_bytes.py','test_raster_bytes', [
            ('trust a different file with unchanged timestamps', 'if hashlib.sha256(data).digest() == digest:', 'if True:',
             RASTER+'test_unchanged_stamp_does_not_authorize_replacement'),
            ('replace the expected whole-file identity', "or digest.hexdigest() != product['sha256']", "or False",
             RASTER+'test_unchanged_stamp_does_not_authorize_replacement'),
        ]),
        *group('atlas.py', ALIGN+'test_private_save_receipts_are_single_use', [
            ('accept duplicate alignment receipts', 'if request_id and any(', 'if False and any(',
             ALIGN+'test_private_save_receipts_are_single_use'),
            ('skip post-observation map validation', 'for layer in (a,b):', 'for layer in ():',
             RASTER+'test_change_outside_the_read_window_stops_save'),
        ]),
        *group('rasters.py', MAP+'test_visual_relief_window_units_mask_and_bound', [
            ('accept a hidden initial click', "method.get('initialPixel',pixel)", 'pixel',
             RASTER+'test_transparent_checkerboards_rings_and_initial_clicks'),
            ('copy reference details across datums', "str(frame['epsg'])!=str(code)",'False',
             MAP+'test_reference_copy_requires_embedded_epsg'),
            ('invent missing terrain', ' | ~np.isfinite(raw)] = np.nan', ' | ~np.isfinite(raw)] = 0',
             MAP+'test_visual_relief_window_units_mask_and_bound'),
        ]),
        *group('map_alignment.py', 'test_map_alignment', [
            ('reverse the map offsets', '(x-y)*factor', '(y-x)*factor',
             ALIGN+'test_signed_offsets_native_cells_and_lengths'),
            ('divide a span change by map A', '100 * (a-b) / b', '100 * (a-b) / a',
             ALIGN+'test_signed_offsets_native_cells_and_lengths'),
            ('treat US survey feet as international feet', "factor = survey.UNITS[a['frame']['unit']]",
             "factor = .3048", ALIGN+'test_us_feet_unknown_frame_and_even_median'),
            ('report a fictitious span for one point', 'median(pct) if pct else None', 'median(pct) if pct else 0',
             ALIGN+'test_translation_and_one_mark'),
            ('accept invisible map picks', 'if not rasters.visible_mark(ds,product,pixel,method):', 'if False:',
             ALIGN+'test_missing_or_invisible_points'),
            ('compare matching map bytes', "or a['sha256'] == b['sha256']", "or False",
             ALIGN+'test_distinct_compatible_originals_only'),
            ('reuse the same mapped corner', 'if math.dist(pos, pixel) < 1:', 'if False:',
             ALIGN+'test_bad_pairs_and_revisions_do_not_write'),
        ]),
        *group('measurements.py', 'test_atlas', [
            ('reuse shape outside extent', 'if not (-1e-7<=u<=product', 'if False and not (-1e-7<=u<=product',
             'test_shape_reuse.ShapeTests.test_reject_wrong_epoch_outside_extent_or_changed_original'),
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
        *group('client_export.py', 'test_client_viewer', [
            ('share reference as checkpoint', "if record.get('kind')=='reference':", 'if False:',
             'test_references.ReferenceTests.test_private_record_misfiled_in_check_list_still_blocked'),
            ('export after edit', "if packet['review']!=body.get('review'):", 'if False:',
             VIEWER+'test_edited_or_missing_review_blocks_all_formats'),
            ('wrong packet checksum', "checksum[name]=hashlib.sha256(data).hexdigest()", "checksum[name]='0'*64",
             EXPORT+'test_allowlist_preview_checksums_and_vector_geometry'),
            ('share prior imagery without review', "if body.get('comparisonReviewed') is not True:", "if False:",
             VIEWER+'test_reviewed_comparison_is_clipped_and_digest_bound'),
        ]),
        *group('client_viewer.py','test_client_viewer', [
            ('share pixels outside review extent', 'encoded_image(earlier_path,earlier,box)',
             'encoded_image(earlier_path,earlier)', VIEWER+'test_reviewed_comparison_is_clipped_and_digest_bound'),
            ('weaken offline viewer policy', "default-src 'none'", "default-src *",
             VIEWER+'test_viewer_is_optional_and_uses_only_selected_content'),
        ]),
    ])
