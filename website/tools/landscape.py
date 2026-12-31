"""Render the original, fictional relief comparison. No coordinates or terrain inputs."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

DEST = Path(__file__).resolve().parents[1] / 'public'
SIZE = 1800


def landscape(size=SIZE):
    rng = np.random.default_rng(81218)
    y, x = np.mgrid[:size, :size].astype('float32') / (size - 1)

    def noise(n):
        a = rng.normal(0, 1, (n, n)).astype('float32')
        return np.asarray(Image.fromarray(a).resize((size, size), Image.Resampling.BICUBIC))

    def sat(t):
        return np.clip(t, 0., 1.)

    def mix(a, b, t):
        return a + (b - a) * sat(t)[:, :, None]

    def color(r, g, b):
        return np.array([r, g, b], dtype='float32')

    # Shaped watershed, branching ridges and several scales of erosion.
    a, b, c, d, e = (noise(k) for k in (8, 18, 46, 105, 354))
    bend = (.515 + .123 * np.sin(8*y - 1.4) + .047 * np.sin(17*y)
            + .014*np.cos(32*y - 1) + .002*c)
    reach = np.abs(x - bend) / (1 + .19*np.cos(8*y - 1.4)**2)
    stream = .034 + .011*np.cos(17*y + .2) + .005*np.sin(31*y + .8) + .0017*d
    bank = reach - stream
    rugged = .022*a + .009*b + .004*c + .0015*d + .00055*e
    ridge = .068*np.exp(-((x-.17)**2/.024 + (y-.23)**2/.071))
    ridge += .13*np.exp(-((x-.77)**2/.046 + (y-.21)**2/.047))
    ridge += .062*np.exp(-((x-.12)**2/.038 + (y-.79)**2/.057))
    ridge += .024*np.sin(11*y + 7*x + .7*a) + .017 * np.abs(b+.24*c)
    flank = sat((bank - .022 + .019*a + .007*b)*4.1)
    height = np.maximum(0, .01 + .048*bank + flank * (.052 + ridge + rugged)
                        + .006*a + .002*b + .001*c + .0005*d)
    height *= sat(bank * 63)
    wet = bank <= 0
    trees = sat((.54 + .21*b + .13*c + .095*d - .24*a
                 + .23*np.sin(28*x+6*y) - 3.9 * np.maximum(height-.105, 0))*2)
    trees *= sat((bank - .019)*52)
    # A gravel track follows a bench on one side of the water.
    route = (.382 + .112*np.sin(8*y - 1.4) + .037*np.sin(17*y)
             + .009*np.cos(32*y - 1))
    track = np.abs(x - route)
    trees *= sat((track - .005) * 155)
    sand = color(222, 205, 164)
    grass = color(155, 162, 99)
    land = mix(grass, color(194, 180, 123), .5-a*.16+c*.21+d*.04)
    land = mix(land, color(160, 146, 127), (height-.092)*18 + .17*b)
    land = mix(land, color(200, 190, 164), (height-.13)*16 + .15*c)
    land = mix(land, sand, sat((.023 - bank+.009*b+.002*d)*103))
    land = mix(land, color(68, 99, 65), trees*.86)
    land[track < .0026] = color(223, 205, 166)
    land[track < .0015] = color(234, 222, 195)
    grain = noise(size)
    land += (8*b + 6*c + 4*d + 4*e + 6*grain)[:, :, None]
    # Conifer stands are tiny hemispheres with individual illumination.
    crowns = Image.new('L', (size, size))
    draw = ImageDraw.Draw(crowns)
    for xx, yy in rng.integers(0, size, (114000, 2)):
        if rng.random() < trees[yy, xx]:
            r = int(rng.integers(2, 8))
            draw.ellipse((xx-r, yy-r, xx+r, yy+r), int(rng.integers(95, 215)))
            draw.ellipse((xx-r//2, yy-r//2, xx+r//2, yy+r//2), 245)
    canopy = np.asarray(crowns, dtype='float32')/255
    land = mix(land, color(39, 81, 60) + (6*c + 5*e + 7*grain)[:, :, None], canopy)
    water = mix(color(26, 99, 107), color(94, 184, 165),
                .36 + bank*11 - .11*a + .08*b + .05*c + .025*e)
    water = mix(water, color(175, 211, 180), (bank+.015)*53)
    water += (1.8*grain)[:, :, None]
    land[wet] = water[wet]

    def shade(z):
        north, east = np.gradient(z * size)
        light = (.72 - .56*east - .53*north) / np.sqrt(1 + east**2 + north**2)
        return .39 + .9*np.clip(light, -.18, 1)

    def illuminate(albedo, factor):
        return np.clip(albedo*factor[:, :, None], 0, 255).astype('uint8')

    forest = height + canopy*.0023
    aerial = illuminate(land, .66*shade(forest) + .34*shade(height))
    aerial = mix(aerial, color(181, 207, 219), (1-y)*.083).astype('uint8')
    # A second surface of the same ground, tinted and contoured.
    names = [(.0, (26, 129, 145)), (.015, (38, 161, 141)), (.047, (139, 193, 133)),
             (.08, (234, 213, 122)), (.12, (237, 159, 89)), (.16, (201, 104, 65)),
             (.21, (159, 77, 74)), (.27, (235, 191, 160))]
    tint = np.stack([np.interp(height, [h for h, _ in names],
                              [c[i] for _, c in names]) for i in range(3)], axis=-1)
    t = height * 122
    line = sat(1 - abs(t - np.round(t))*13)
    tint = mix(tint, color(61, 56, 38), line * .43)
    tint[wet] = color(24, 97, 132)
    relief = illuminate(tint, shade(height))
    return height, aerial, relief


def project(height, *maps):
    """Orthographic view with a cut face that follows the land surface."""
    n = height.shape[0]
    w, h = 2048, 1640
    theta = np.deg2rad(-27)
    c, s = np.cos(theta), np.sin(theta)
    extent = (abs(c)+abs(s)) / 2
    scale = (w-8) / (extent*2)
    cols = (np.arange(w) + .5 - .5*w)/scale
    output = [np.zeros((h, w, 4), dtype='uint8') for _ in maps]
    top = np.full(w, h)
    bottom = np.full(w, -1)
    front = np.zeros(w, dtype=int)
    bed = np.zeros(w, dtype=int)
    # Sample the land from the back edge to the near corner.
    for row in np.linspace(-extent, extent, 2*n):
        u = c*cols + s*row + .5
        v = -s*cols + c*row + .5
        ix, = np.where((u >= 0) & (u <= 1) & (v >= 0) & (v <= 1))
        if not ix.size:
            continue
        i, j = np.rint(u[ix]*(n-1)).astype(int), np.rint(v[ix]*(n-1)).astype(int)
        y = (.54*h + row*.57*scale - height[j, i]*scale*.99).astype(int)
        y = np.clip(y, 0, h-1)
        # Fill vertical gaps on slopes and overwrite any obscured samples.
        first = np.where(bottom[ix] < 0, y, np.minimum(y, bottom[ix]+1))
        for k in range(int((y-first).max())+1):
            keep = first+k <= y
            for layer, rendered in zip(maps, output):
                rendered[first[keep]+k, ix[keep], :3] = layer[j[keep], i[keep]]
        top[ix] = np.minimum(top[ix], y)
        bottom[ix] = y
        front[ix] = j
        bed[ix] = int(.54*h + row*.57*scale) + 79
    for x in np.flatnonzero(bottom >= 0):
        edge = bottom[x]+1
        last = min(h, bed[x]+1)
        t = np.arange(edge, last)
        side = 1 if front[x] > n-4 else .78
        depth = last - t
        strata = np.sin(depth*.19 + 1.8*np.sin(x/45) + 3*np.sin(x/136))
        grain = np.sin(t*.973+x*.671) * np.sin(x*t*4564.871)
        factor = side * (.85+.09*strata+.04*np.cos(depth*.59+x*.012)+.16*grain)
        basalt = factor[:, None] * np.array([117, 109, 91])
        basalt[depth < 68] *= [.65, .76, .86]
        basalt[depth < 26] *= [.69, .76, .82]
        for rendered in output:
            rendered[top[x]:last, x, 3] = 255
            rendered[edge:last, x, :3] = basalt.astype('uint8')
    return [Image.fromarray(img) for img in output]


if __name__ == '__main__':
    DEST.mkdir(exist_ok=True)
    photos = project(*landscape())
    crop = photos[0].getbbox()
    for photo, name in zip(photos, ['river', 'relief']):
        photo = photo.crop(crop)
        photo.thumbnail((1600, 1350), Image.Resampling.LANCZOS)
        photo.save(DEST / f'{name}.webp', quality=89, method=6, exact=True)
        print(name, photo.size)
