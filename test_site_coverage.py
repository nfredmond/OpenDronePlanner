"""Synthetic coverage cases. No aircraft commands, processing jobs or external imagery."""
import base64
import copy
import math
import unittest

import numpy as np
from shapely.geometry import box, LineString, Point

import acquisition
import capture_spacing
import planner
import site_coverage as coverage
from test_capture_spacing import frame


def unpack(result, layer='current'):
    rows, cols = result['grid']['rows'], result['grid']['columns']
    return np.frombuffer(base64.b64decode(result[layer]['counts']), '<u2').reshape(rows, cols)


def xy(x, y):
    return list(acquisition.GEOD.fwd(-121, 39, math.degrees(math.atan2(x, y)), math.hypot(x, y))[:2])


def polygon(x, y, w, h, kind='area'):
    return dict(kind=kind, coords=[xy(x, y), xy(x+w, y), xy(x+w, y+h), xy(x, y+h)])


def mission():
    s = {**planner.DEFAULTS, **acquisition.CAMERAS['mini12'], 'cameraModel':'mini12', 'altitude':20}
    return dict(settings=s, shapes=[polygon(0, 0, 48, 20)], home=xy(0, 0),
                points=[planner.waypoint(xy(i*6, 0), s) for i in range(9)])


class CoverageTests(unittest.TestCase):
    def test_scanlines_match_independent_distance_test(self):
        area = box(0, 0, 320, 200).difference(box(50, 50, 80, 110))
        grid = coverage.Grid(area)
        sample = [(.5, .5, 20., 1), (51.5, 99.5, 9., 2), (20., 200., 52., 3),
                  (-30., 78.5, 4., 4), (151.5, 90.5, 245., 5), (319.5, .5, .1, 6)]
        rng = np.random.default_rng(371)
        for i in range(47):
            sample.append((*rng.uniform([-40,-20,.1], [350,235,80]), i+10))
        counts = grid.counts(sample)
        yy, xx = np.mgrid[199.5:0:-1, .5:320:1]
        expected = sum((xx-x)**2+(yy-y)**2 <= radius**2 for x,y,radius,_ in sample)
        expected[(xx>50)&(xx<80)&(yy>50)&(yy<110)] = coverage.OUTSIDE
        np.testing.assert_array_equal(counts, expected)
        self.assertEqual(grid.total, 320*200 - 30*60)
        # The upper limit must not overflow a byte at densely imaged points.
        many = [(i*.001, 20, 500., i) for i in range(1000)]
        self.assertEqual(grid.counts(many)[3, 10], 1000)
        with self.assertRaisesRegex(ValueError, '10,000'):
            grid.counts(many*11)

    def test_groups_use_edges_and_stay_in_weak_cells(self):
        grid = coverage.Grid(box(0, 0, 320, 160))
        data = np.full(grid.mask.shape, 5, dtype=np.uint16)
        # A hollow square with a diagonal neighbor. Its center is strong.
        data[5:16, 10:21] = 2
        data[6:15, 11:20] = 5
        data[10, 20] = data[16, 21] = 0
        data[0, 0] = data[0, -1] = 1
        data[1, 1] = coverage.OUTSIDE
        n, spots = grid.spots(data, 3)
        self.assertEqual(n, 4)
        self.assertEqual(spots[0], dict(row=10,column=20,views=0,empty=1,samples=40))
        for s in spots:
            self.assertLess(data[s['row'], s['column']], 3)
        data[::2,::2] = 0
        total, limited = grid.spots(data, 1)
        self.assertGreater(total, 40)
        self.assertEqual(len(limited), 40)

    def test_separate_components_exclusions_and_corridors(self):
        m = mission()
        m['shapes'] += [polygon(2, 2, 26, 10), polygon(20, 4, 5, 6, 'exclusion'),
                        dict(kind='corridor',coords=[xy(0,60),xy(40,60)])]
        m['settings']['corridorWidth'] = 6
        generated = planner.generate(m)
        generated['area'] = 1  # An edited project's cached area is irrelevant.
        before = copy.deepcopy(generated)
        result = coverage.plan(dict(mission=generated, minimum=3))
        self.assertEqual(generated, before)
        self.assertAlmostEqual(result['grid']['areaM2'], 48*20-5*6+6*40, delta=.01)
        self.assertEqual(len(result['grid']['outlines']), 3)
        grid, forward = coverage.site(generated)
        array = unpack(result)
        for p, outside in [((8, 5),False),((22,6),True),((15,60),False),((1,40),True)]:
            x,y = forward(*xy(*p))
            self.assertEqual(array[abs(grid.y-y).argmin(), abs(grid.x-x).argmin()]==coverage.OUTSIDE, outside)
        self.assertEqual(int((array<3).sum()), result['current']['below'])
        self.assertEqual(int((array==0).sum()), result['current']['empty'])

    def test_narrow_connected_ground_must_not_disappear(self):
        m = mission()
        m['shapes'] = [polygon(0,0,600,600), dict(kind='corridor',coords=[xy(590,300),xy(1600,300)])]
        m['settings'].update(altitude=100, autoAngle=False, angle=0, corridorWidth=2)
        g = planner.generate(m)
        self.assertEqual(len(g['points']), 540)
        with self.assertRaisesRegex(ValueError, 'too narrow'):
            coverage.plan(dict(mission=g))
        # Same issue in an ordinary polygon, including a thin connection
        # between two fully sampled islands and a diagonal extension.
        left = box(0,0,600,600)
        right = box(1000,0,1600,600)
        with self.assertRaisesRegex(ValueError, 'too narrow'):
            coverage.Grid(left.union(right).union(box(590,299,1010,301)))
        with self.assertRaisesRegex(ValueError, 'too narrow'):
            coverage.Grid(left.union(LineString([(500,502.5),(1599,1601.5)]).buffer(.4)))
        grid = coverage.Grid(left.union(right).union(box(590,289,1010,311)))
        self.assertTrue(grid.mask[:, 160].any())
        with self.assertRaisesRegex(ValueError, 'too small'):
            coverage.Grid(box(0,0,320,1.4))
        # The sample at y=595 is near the top edge but across the exclusion.
        m['shapes'] = [polygon(0,0,3200,600),polygon(1000,596,1000,2,'exclusion')]
        with self.assertRaisesRegex(ValueError, 'too narrow'):
            coverage.site(m)

    def test_crosshatch_rounding_and_position_tolerance(self):
        m = mission()
        m['shapes'] = [polygon(0,0,100,100)]
        m['settings'].update(altitude=20, autoAngle=False, angle=0, frontOverlap=40,
                             sideOverlap=40, crosshatch=True)
        g = planner.generate(m)
        files = [frame(i, gps=[round(p['lon'],8),round(p['lat'],8)]) for i,p in enumerate(g['points'])]
        self.assertEqual(len(files),108)
        result = capture_spacing.review(dict(mission=g,files=files),
                    dict(files=len(files),model=dict(agl=20,diagonal=82.1),site={}))['site']
        for layer in ('baseline','current'):
            self.assertEqual(result[layer]['repeated'],4)
        self.assertEqual((result['lost'],result['gained']),(0,0))
        self.assertEqual(len(planner.review(g)['acquisition']['coverage']),104)
        rows = [(-.001,0,3,1),(.001,0,6,2),(.012,0,3,3),(.021,.009,4,4)]
        self.assertEqual(coverage.positions(rows), rows[1:])
        self.assertEqual(result['mergeM'],.01)

    def test_tilt_reduces_vertical_cone(self):
        shot = frame(0)
        shot['telemetry']['GimbalPitchDegree'] = -88
        params = dict(files=1,model=dict(agl=60,diagonal=82.1),
                      site=dict(minimum=1,outline=polygon(-2.5,-31,5,2)['coords']))
        def review():
            return capture_spacing.review(dict(files=[shot]),params)['site']
        r = review()
        self.assertEqual(r['current']['empty'],r['grid']['samples'])
        self.assertEqual(r['reduced'],1)
        self.assertAlmostEqual(r['current']['views'][0][2],28.73007,places=4)
        shot['telemetry']['GimbalRollDegree'] = -2
        self.assertLess(review()['current']['views'][0][2],28)
        params['model']['diagonal'] = 5
        with self.assertRaisesRegex(ValueError, 'tilt'):
            review()
        files = [shot,frame(1)]
        r = capture_spacing.review(dict(files=files),params|dict(files=2))['site']
        self.assertEqual((r['tiltExcluded'],r['ineligible'],r['reduced']),(1,1,0))
        self.assertEqual(len(r['current']['views']),1)

    def test_repeated_positions_and_unresolved_actions(self):
        m = mission()
        pts = m['points']
        pts[2].update(alt=9)
        pts[3].update(lon=pts[2]['lon'], lat=pts[2]['lat'],alt=30)
        pts[4].update(unsupported=['Synthetic unmodeled action'])
        pts[5].update(gimbalEnd=-64)
        pts[6].update(action='none')
        pts[7].update(gimbal=-45)
        pts[8].update(alt=-1)
        result = coverage.plan(dict(mission=m))
        self.assertEqual(result['omitted'],4)
        self.assertEqual(result['current']['repeated'],1)
        self.assertEqual([p[3] for p in result['current']['views']], [1,2,4])
        self.assertLessEqual(result['current']['peak'],3)
        self.assertAlmostEqual(result['current']['views'][2][2],planner.footprint(m['settings'])['height']*.75)
        m['settings'].update(terrain=True,homeElevation=100)
        pts[0]['ground'] = 110
        result = coverage.plan(dict(mission=m))
        self.assertEqual(len(result['current']['views']),1)
        self.assertAlmostEqual(result['current']['views'][0][2],planner.footprint(m['settings'])['height']/4)
        self.assertEqual(result['omitted'],7)
        for change in (dict(heightMode='aboveSeaLevel'),dict(points=[]),
                       dict(points=[dict(pts[0],action='none')]),dict(points=[dict(pts[0],ground=None)])):
            with self.assertRaisesRegex(ValueError, 'downward'):
                coverage.plan(dict(mission=m|change))

    def test_camera_selection_and_comparison(self):
        m = mission()
        files = [frame(i) for i in range(9)]
        files[0]['inspection'] = dict(state='decoded')
        files[1]['telemetry']['GimbalRollDegree'] = 7
        files[2]['telemetry']['GimbalYawDegree'] = float('nan')
        files[3]['inspection'] = dict(state='changed')
        files[4]['gps'] = None
        files[5]['gps'] = files[0]['gps']
        files[6]['sha256'] = files[0]['sha256']
        files[7]['camera'] = 'Synthetic other'
        c = dict(mission=m, files=files, reviewRevision='A',excludedPhotos=[dict(name=files[8]['name'])])
        body = dict(files=9,reviewRevision='A',model=dict(agl=20,diagonal=82.1),site=dict(minimum=2))
        result = capture_spacing.review(c,body)['site']
        self.assertEqual(result['outline'],'linked')
        self.assertEqual(result['decoded'],1)
        self.assertEqual(result['ineligible'],3)
        self.assertEqual(result['current']['repeated'],1)
        self.assertEqual([p[3] for p in result['current']['views']],['synthetic-0.jpg'])
        self.assertAlmostEqual(result['current']['views'][0][2],planner.footprint(m['settings'])['height']/2)
        self.assertEqual(len(result['baseline']['views']),9)
        planned, now = unpack(result,'baseline'),unpack(result)
        self.assertTrue(result['lost']>0)
        self.assertEqual(result['lost'],int(((now<2)&(planned>=2)).sum()))
        self.assertEqual(result['gained'],0)
        for spot in result['current']['spots']:
            g, forward = coverage.site(m)
            x,y = forward(*spot['location'])
            self.assertTrue(g.area.contains(Point(x,y)))
            self.assertAlmostEqual(x,g.x[spot['column']],places=5)
            self.assertAlmostEqual(y,g.y[spot['row']],places=5)
        for changes in (dict(files=8),dict(reviewRevision='B'),dict(group='bad'),dict(model=None)):
            with self.assertRaises(ValueError):
                capture_spacing.review(c,body|changes)
        result = capture_spacing.review(c,body|dict(site=dict(outline=polygon(0,0,5,5)['coords'])))['site']
        self.assertNotIn('baseline',result)
        self.assertEqual(result['outline'],'temporary')
        self.assertAlmostEqual(result['grid']['areaM2'],25,places=3)
        m['points']=[]
        self.assertNotIn('baseline',capture_spacing.review(c,body)['site'])

    def test_site_rejections(self):
        for shapes in ([],[polygon(0,0,2,3,'exclusion')],[dict(kind='other',coords=[])],
                       [polygon(0,0,50,5),polygon(4000,0,1,2)],[polygon(0,0,2,0)]):
            with self.assertRaises(ValueError):
                coverage.plan(dict(mission=mission()|dict(shapes=shapes)))
        with self.assertRaisesRegex(ValueError,'too far'):
            coverage.recorded(mission(), [frame(1,gps=[-122.5,42])], 20, 20, 20, {})
        for bad in (0,21,False,1.1,'5'):
            with self.assertRaises(ValueError):
                coverage.practice(dict(minimum=bad))
        for fields in (dict(camera='unknown'),dict(height=False),dict(side=96),dict(front=999),
                       dict(missed=3),dict(crosshatch='no')):
            with self.assertRaises(ValueError):
                coverage.practice(fields)

    def test_practice_gap_and_recovery(self):
        practice = coverage.practice({})
        self.assertEqual(practice['model'],'practice')
        self.assertEqual(practice['practice']['skipped'],2)
        self.assertEqual(len(practice['baseline']['views']),108)
        self.assertEqual(len(practice['current']['views']),72)
        self.assertNotIn('location',practice['current']['spots'][0])
        self.assertGreater(practice['current']['empty'],0)
        self.assertGreater(practice['lost'],0)
        self.assertEqual(practice['baseline']['below'],0)
        whole = coverage.practice(dict(missed=0))
        self.assertEqual(whole['current'],practice['baseline'])
        self.assertEqual(whole['lost'],0)
        extra = coverage.practice(dict(crosshatch=True))
        self.assertEqual(extra['current']['empty'],0)
        self.assertLess(extra['current']['below'],practice['current']['below'])
        more = coverage.practice(dict(camera='mini48'))
        self.assertAlmostEqual(more['practice']['gsd']*2,practice['practice']['gsd'])
        self.assertEqual(more['current']['counts'],practice['current']['counts'])
        self.assertLess(more['practice']['speedLimit'],practice['practice']['speedLimit'])
        cross = coverage.practice(dict(camera='mini48',height=100,front=50,side=60,crosshatch=True))
        self.assertEqual(cross['practice']['shortestStepM'],37)
        self.assertAlmostEqual(cross['practice']['speedLimit'],7.4)
        all_missed = coverage.practice(dict(height=100,side=45))
        self.assertEqual(all_missed['practice']['skipped'],1)
        self.assertEqual(all_missed['current']['empty'],all_missed['grid']['samples'])
        self.assertNotIn('image',all_missed['practice'])
