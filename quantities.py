"""US customary equivalents for measurements. Never transform a projected grid or its coordinates."""

FOOT = 0.3048
YARD3 = (3 * FOOT) ** 3
ACRE = 43560 * FOOT ** 2
SHORT_TON_KG = 2000 * 0.45359237

# Each factor is the number of metric units in one customary unit.
# A unit price is per volume, so it scales inversely to a volume.
FIELDS = {
    'lengthFt': ('lengthM', FOOT, 'Grid distance', 'ft', 2),
    'elevationFt': ('elevationM', FOOT, 'Cell elevation', 'ft', 3),
    'baseFt': ('baseM', FOOT, 'Base elevation', 'ft', 3),
    'riseFt': ('riseM', FOOT, 'Rise', 'ft', 3),
    'tapeFt': ('tapeM', FOOT, 'Taped span', 'ft', 3),
    'scaleDifferenceFt': ('scaleDifferenceM', FOOT, 'Grid minus tape', 'ft', 3),
    'areaFt2': ('areaM2', FOOT ** 2, 'Plan area', 'ft²', 2),
    'areaAcres': ('areaM2', ACRE, 'Plan area', 'ac', 4),
    'perimeterFt': ('perimeterM', FOOT, 'Perimeter', 'ft', 2),
    'sampledAreaFt2': ('sampledAreaM2', FOOT ** 2, 'Sampled area', 'ft²', 2),
    'aboveYd3': ('aboveM3', YARD3, 'Above base', 'yd³', 2),
    'belowYd3': ('belowM3', YARD3, 'Below base', 'yd³', 2),
    'netYd3': ('netM3', YARD3, 'Signed net', 'yd³', 2),
    'biasFt': ('biasM', FOOT, 'Tested height error', 'ft', 3),
    'sensitivityYd3': ('sensitivityM3', YARD3, 'Volume shift', 'yd³', 2),
    'thresholdFt': ('thresholdM', FOOT, 'Detection threshold', 'ft', 4),
    'deltaRmsFt': ('deltaRmsM', FOOT, 'RMS difference', 'ft', 3),
    'densityShortTonsPerYd3': ('densityKgM3', SHORT_TON_KG / YARD3, 'Assumed density', 'short tons/yd³', 3),
    'aboveShortTons': ('aboveMassTonnes', SHORT_TON_KG / 1000, 'Mass above', 'short tons', 2),
    'usdPerYd3': ('usdPerM3', 1 / YARD3, 'Assumed price', 'USD/yd³', 2),
}
NOTE = ('US equivalents use the international foot (0.3048 m), 43,560 ft² per acre and 2,000 lb per short ton. '
        'Grid coordinates keep the units of their source CRS.')


def equivalents(result):
    return {key: None if result[source] is None else result[source] / scale
            for key, (source, scale, *_) in FIELDS.items() if source in result}


def labels(kind, values):
    for key, number in values.items():
        _, _, label, unit, digits = FIELDS[key]
        if kind == 'volume' and key in ('thresholdFt', 'deltaRmsFt'):
            continue
        if kind == 'change':
            label = {'aboveYd3': 'Gain', 'belowYd3': 'Loss', 'aboveShortTons': 'Mass gained'}.get(key, label)
        yield label, number, unit, digits


def schema():
    return dict(fields=FIELDS, note=NOTE)
