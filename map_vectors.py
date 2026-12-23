"""Small OGC GeoPackage feature export in the original projected grid, with no GIS service."""
import sqlite3
import struct

from pyproj import CRS
from shapely.geometry import LineString, Point, Polygon


def spatial_ref(conn, code):
    crs=CRS.from_epsg(code)
    conn.execute('INSERT INTO gpkg_spatial_ref_sys VALUES (?,?,?,?,?,?)',
                 (crs.name, code, 'EPSG', code, crs.to_wkt(version='WKT1_GDAL'), None))


def schema(conn, code):
    conn.executescript("""
        PRAGMA application_id = 1196444487;
        PRAGMA user_version = 10300;
        CREATE TABLE gpkg_spatial_ref_sys (
            srs_name TEXT NOT NULL, srs_id INTEGER PRIMARY KEY NOT NULL,
            organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL,
            definition TEXT NOT NULL, description TEXT);
        CREATE TABLE gpkg_contents (
            table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL, identifier TEXT UNIQUE,
            description TEXT DEFAULT '', last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE,
            srs_id INTEGER REFERENCES gpkg_spatial_ref_sys(srs_id));
        CREATE TABLE gpkg_geometry_columns (
            table_name TEXT NOT NULL REFERENCES gpkg_contents(table_name), column_name TEXT NOT NULL,
            geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL REFERENCES gpkg_spatial_ref_sys(srs_id),
            z TINYINT NOT NULL, m TINYINT NOT NULL,
            PRIMARY KEY (table_name, column_name), UNIQUE (table_name));
        INSERT INTO gpkg_spatial_ref_sys VALUES
            ('Undefined Cartesian', -1, 'NONE', -1, 'undefined', NULL),
            ('Undefined Geographic', 0, 'NONE', 0, 'undefined', NULL);
    """)
    spatial_ref(conn,4326)
    spatial_ref(conn,code)


def geometry(row):
    coords=row['coordinates']
    if row['kind']=='point':
        return Point(coords[0])
    if row['kind']=='line':
        return LineString(coords)
    return Polygon(coords)


def write_layer(conn,code,name,kind,rows):
    pairs=[(r,geometry(r)) for r in rows]
    if not pairs:
        return
    bounds=list(zip(*(g.bounds for _,g in pairs)))
    extent=(min(bounds[0]),min(bounds[1]),max(bounds[2]),max(bounds[3]))
    conn.execute("""INSERT INTO gpkg_contents
        (table_name,data_type,identifier,description,min_x,min_y,max_x,max_y,srs_id)
        VALUES (?,'features',?,'Map measurements in the native grid. Consult the report for limits.',?,?,?,?,?)""",
        (name,name,*extent,code))
    conn.execute("INSERT INTO gpkg_geometry_columns VALUES (?,'geom',?,?,0,0)",(name,kind,code))
    # Names and types are fixed constants. Coordinates are stored as little-endian GeoPackageBinary.
    conn.execute(f"""CREATE TABLE {name} (
        fid INTEGER PRIMARY KEY AUTOINCREMENT, geom {kind} NOT NULL,
        item INTEGER, title TEXT, notes TEXT, method TEXT, priority TEXT, source_sha256 TEXT,
        length_m REAL, area_m2 REAL, sample_m2 REAL, cover_pct REAL, above_m3 REAL, below_m3 REAL,
        net_m3 REAL, height_m REAL, surface_sha256 TEXT, baseline_sha256 TEXT)""")
    head=struct.pack('<2sBBi',b'GP',0,1,code)
    for row,g in pairs:
        values=row['result']
        conn.execute(f'INSERT INTO {name} VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                     (head+g.wkb,row['number'],row['title'],row['description'],row['kind'],row['severity'],
                      row['product']['sha256'],*(values.get(k) for k in ('lengthM','areaM2','sampledAreaM2',
                      'coveragePct','aboveM3','belowM3','netM3','elevationM')),
                      row.get('surface',{}).get('sha256'),row.get('baseline',{}).get('sha256')))


def package(path,code,rows):
    conn=sqlite3.connect(path)
    try:
        schema(conn,code)
        write_layer(conn,code,'notes','POINT',[r for r in rows if r['kind']=='point'])
        write_layer(conn,code,'lines','LINESTRING',[r for r in rows if r['kind']=='line'])
        write_layer(conn,code,'areas','POLYGON',[r for r in rows if r['kind'] not in ('point','line')])
        conn.commit()
        if conn.execute('PRAGMA integrity_check').fetchone()!=('ok',) or conn.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('The vector file failed its integrity checks.')
    finally:
        conn.close()
    return path.read_bytes()
