"""Date et position d'une photo."""
import re
from datetime import datetime, timedelta
from pathlib import Path

_DATE = re.compile(
    r"(?<!\d)((?:19|20)\d\d)([-_. ]?)(0[1-9]|1[0-2])\2(0[1-9]|[12]\d|3[01])"
    r"(?:(?:[-_. T]|\s?(?:at|à)\s)*([01]\d|2[0-3])[-_.:h]?([0-5]\d)[-_.:m]?([0-5]\d))?(?!\d{5})")
_EPOCH_MS = re.compile(r"(?<!\d)(1\d{12})(?!\d)")


def _valid(d):
    return d if datetime(1900, 1, 1) < d < datetime.now() + timedelta(days=2) else None


def date_from_name(path) -> datetime | None:
    stem = Path(path).stem
    for m in _DATE.finditer(stem):
        y, _, mo, d, h, mi, s = m.groups()
        try:
            found = _valid(datetime(int(y), int(mo), int(d), int(h or 12), int(mi or 0), int(s or 0)))
        except ValueError:
            continue
        if found:
            return found
    m = _EPOCH_MS.search(stem)
    return _valid(datetime.fromtimestamp(int(m[1]) / 1000)) if m else None


def _parse_exif_date(value):
    try:
        return _valid(datetime.strptime(str(value).strip("\0 ")[:19].replace("-", ":"), "%Y:%m:%d %H:%M:%S"))
    except ValueError:
        return None


def _degrees(values, ref, negative):
    d, m, s = (float(v) for v in values)
    result = d + m / 60 + s / 3600
    return -result if str(ref).strip("\0 ").upper() == negative else result


def read_exif(image):
    """Retourne (date, latitude, longitude) ; chaque valeur peut être None."""
    try:
        exif = image.getexif()
        sub, gps = exif.get_ifd(0x8769), exif.get_ifd(0x8825)
    except Exception:  # EXIF abîmé : la photo reste utilisable
        return None, None, None
    taken = next((d for v in (sub.get(36867), sub.get(36868), exif.get(306)) if v
                  and (d := _parse_exif_date(v))), None)
    lat = lon = None
    try:
        lat, lon = _degrees(gps[2], gps.get(1), "S"), _degrees(gps[4], gps.get(3), "W")
        if not (abs(lat) <= 90 and abs(lon) <= 180) or (abs(lat) < 1e-6 and abs(lon) < 1e-6):
            lat = lon = None
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        lat = lon = None
    return taken, lat, lon
