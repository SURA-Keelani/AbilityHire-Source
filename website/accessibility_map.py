"""Public city-level job map. No applicant location or personal data is used."""
from urllib.parse import urlencode
import unicodedata

# Approximate city centres, not company addresses. GeoNames:
# https://www.geonames.org/JO/largest-cities-in-jordan.html
# https://www.geonames.org/248370/madaba.html
# https://www.geonames.org/248875/jarash.html
# https://www.geonames.org/250582/al-mafraq.html
CITIES = (
    ("amman", "Amman", "عمّان", 31.955, 35.945, ("عمان", "amman", "'amman")),
    ("irbid", "Irbid", "إربد", 32.556, 35.850, ("اربد", "إربد", "irbid")),
    ("zarqa", "Zarqa", "الزرقاء", 32.073, 36.088, ("zarqa", "az zarqa", "الزرقاء", "زرقاء")),
    ("aqaba", "Aqaba", "العقبة", 29.527, 35.008, ("aqaba", "al aqaba", "العقبة", "عقبة")),
    ("salt", "Salt", "السلط", 32.039, 35.727, ("salt", "as salt", "al salt", "السلط", "سلط")),
    ("ajloun", "Ajloun", "عجلون", 32.333, 35.753, ("ajloun", "ajlun", "عجلون")),
    ("ramtha", "Ramtha", "الرمثا", 32.559, 36.008, ("ramtha", "ar ramtha", "الرمثا", "رمثا")),
    ("russeifa", "Russeifa", "الرصيفة", 32.018, 36.046, ("russeifa", "ruseifa", "الرصيفة", "رصيفة")),
    ("madaba", "Madaba", "مادبا", 31.716, 35.794, ("madaba", "مادبا", "مأدبا")),
    ("jerash", "Jerash", "جرش", 32.281, 35.899, ("jerash", "jarash", "جرش")),
    ("mafraq", "Mafraq", "المفرق", 32.343, 36.208, ("mafraq", "al mafraq", "المفرق", "مفرق")),
)


def normalize(value):
    value = unicodedata.normalize("NFKD", str(value or "")).casefold()
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return " ".join(value.split())


ALIASES = {normalize(alias): city for city in CITIES for alias in (city[0], city[1], city[2], *city[5])}


def map_url(lat, lon):
    """OSM share iframe for one approximate city centre. No user-specific fields."""
    bbox = ",".join(f"{v:.3f}" for v in (lon-.055, lat-.04, lon+.055, lat+.04))
    return "https://www.openstreetmap.org/export/embed.html?" + urlencode({
        "bbox": bbox, "layer": "mapnik", "marker": f"{lat:.3f},{lon:.3f}"
    })


def city_info(raw):
    raw = " ".join(str(raw or "").strip().split())[:255]
    known = ALIASES.get(normalize(raw))
    if known:
        key, en, ar, lat, lon, _ = known
        return dict(key=key, en=en, ar=ar, mapped=True, embed=map_url(lat, lon),
                    external=f"https://www.openstreetmap.org/?mlat={lat:.3f}&mlon={lon:.3f}#map=13/{lat:.3f}/{lon:.3f}")
    # Never guess coordinates or country for ambiguous/unlisted locations.
    name = raw or ""
    return dict(key="other:" + normalize(raw), en=name or "City not specified",
                ar=name or "المدينة غير محددة", mapped=False, embed=None, external=None)


def group_jobs(rows):
    groups = {}
    for row in rows:
        city = city_info(row.get("city"))
        key = city["key"]
        if key not in groups:
            groups[key] = dict(city, jobs=[])
        # Only fields needed by the public map. No publisher profile fields.
        groups[key]["jobs"].append({
            "jobID": row["jobID"], "jobtitle": row.get("jobtitle"),
            "city": row.get("city"), "accommodation_codes": row.get("accommodation_codes"),
        })
    return sorted(groups.values(), key=lambda g: (not g["mapped"], normalize(g["en"])))
