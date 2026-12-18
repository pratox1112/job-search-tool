"""Is a job location in the United States? (owner request, 2026-12-18: US jobs only)

is_us_location() returns True (in the US), False (clearly outside it) or None (can't tell: empty, "Remote",
a bare city name). The pipeline drops only False, so a job is never lost because its location is vague.
A multi-location job counts as US if any of its locations is in the US.
"""

from __future__ import annotations

import re

STATES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida",
    "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
    "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas",
    "utah", "vermont", "virginia", "washington", "west virginia", "wisconsin", "wyoming", "district of columbia",
    "puerto rico",
}
# Two-letter codes. "DE" (Germany), "IN" (India) and "CA" (Canada) are also country codes, so they only count
# when nothing foreign is in the same location (see _part).
CODES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY "
            "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR".split())
US_COUNTRY = re.compile(r"united\s+states|\bu\.s\.a?\.?(?![a-z])|\bUSA\b|(?<![A-Za-z])US(?![A-Za-z])|\bamerica\b",
                        re.I)
_STATE_NAME = re.compile(r"\b(?:" + "|".join(sorted(STATES, key=len, reverse=True)) + r")\b", re.I)
_STATE_CODE = re.compile(r"(?:,|\s-|(?<=[a-z])-)\s*([A-Z]{2})\b")

FOREIGN = [
    # countries and regions
    "canada", "germany", "india", "united kingdom", "england", "scotland", "wales", "france", "switzerland",
    "netherlands", "israel", "china", "japan", "singapore", "ireland", "spain", "italy", "poland", "denmark",
    "sweden", "finland", "belgium", "austria", "australia", "brazil", "mexico", "korea", "taiwan", "hungary",
    "czech", "portugal", "romania", "argentina", "costa rica", "philippines", "malaysia", "vietnam", "turkey",
    "türkiye", "emirates", "uae", "saudi", "south africa", "egypt", "norway", "greece", "slovakia", "bulgaria",
    "croatia", "serbia", "ukraine", "colombia", "chile", "peru", "hong kong", "new zealand", "luxembourg",
    "estonia", "lithuania", "latvia", "slovenia", "indonesia", "thailand", "pakistan", "nigeria", "kenya",
    "morocco", "uruguay", "emea", "apac", "latam", "europe", "asia",
    # Canadian provinces
    "ontario", "quebec", "québec", "british columbia", "alberta", "manitoba", "nova scotia",
    # cities that show up on these boards
    "london", "toronto", "montreal", "montréal", "vancouver", "ottawa", "calgary", "mississauga", "bangalore",
    "bengaluru", "hyderabad", "pune", "chennai", "mumbai", "delhi", "gurgaon", "gurugram", "noida", "paris",
    "berlin", "munich", "münchen", "erlangen", "forchheim", "hamburg", "frankfurt", "stuttgart", "mannheim",
    "darmstadt", "heidelberg", "basel", "zurich", "zürich", "geneva", "lausanne", "amsterdam", "eindhoven",
    "leiden", "utrecht", "rotterdam", "tel aviv", "haifa", "jerusalem", "shanghai", "beijing", "shenzhen", "tokyo",
    "dublin", "barcelona", "madrid", "milan", "warsaw", "krakow", "kraków", "copenhagen", "stockholm", "helsinki",
    "espoo", "brussels", "mechelen", "ghent", "antwerp", "vienna", "sydney", "melbourne", "são paulo",
    "sao paulo", "seoul", "taipei", "budapest", "prague", "lisbon", "bucharest", "manila", "kuala lumpur",
    "penang", "oxford", "edinburgh", "manchester", "lyon", "toulouse", "sophia antipolis", "welwyn", "puurs",
    "oslo", "trondheim", "horten", "sant cugat", "gothenburg", "göteborg", "cork", "galway", "zaragoza",
    "porto", "glasgow", "cardiff", "guildford", "stevenage",
]
_FOREIGN = re.compile(r"\b(?:" + "|".join(re.escape(f) for f in sorted(FOREIGN, key=len, reverse=True)) + r")\b",
                      re.I)
_FOREIGN_CODES = re.compile(r"(?:,|\s-)\s*(?:UK|GB|DE|FR|CH|NL|IL|IN|CN|JP|SG|IE|ES|IT|PL|DK|SE|FI|BE|AT|AU|BR|"
                            r"MX|KR|TW|HU|CZ|PT|RO|ON|QC|BC|AB)\s*$")
_SPLIT = re.compile(r"\s*(?:/|;|\||\bor\b|\band\b)\s*")


def _part(loc: str) -> bool | None:
    explicit_us = bool(US_COUNTRY.search(loc))
    foreign = bool(_FOREIGN.search(loc) or _FOREIGN_CODES.search(loc))
    if explicit_us:
        return True
    if foreign:
        # "Toronto, ON, CA": CA is Canada here, not California. "Cambridge, MA" has no foreign word: US.
        return False
    if _STATE_NAME.search(loc):
        return True
    codes = [c for c in _STATE_CODE.findall(loc) if c in CODES]
    return True if codes else None


def is_us_location(location: str | None) -> bool | None:
    loc = (location or "").strip()
    if not loc:
        return None
    verdicts = [_part(p) for p in _SPLIT.split(loc) if p.strip()]
    if any(v is True for v in verdicts):
        return True
    if any(v is False for v in verdicts):
        return False
    return None
