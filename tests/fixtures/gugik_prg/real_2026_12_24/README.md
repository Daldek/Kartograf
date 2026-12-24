# The counties of the whole of Poland from the PRG WFS (2026-12-24)

Recorded on 2026-12-24 with `curl` from the public service
`https://mapy.geoportal.gov.pl/wss/service/PZGIK/PRG/WFS/AdministrativeBoundaries` (WFS 2.0.0, MapServer);
the body is unedited.

| File | Request | Answer |
|---|---|---|
| `all_counties.xml` | `SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=ms:A02_Granice_powiatow&PROPERTYNAME=JPT_KOD_JE&COUNT=1000&BBOX=125000,165000,910000,870000,urn:ogc:def:crs:EPSG::2180` | 200, 55,911 B, `numberMatched="380" numberReturned="380"`, no `next` |

The envelope of the answer is N 133223-775019, E 171698-861896 (EPSG:2180). BDOT10k has a county package for
each of the 380 codes.
