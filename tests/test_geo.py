"""US-only location filter (owner request, 2026-12-18). Locations are real shapes seen from each source."""

import pytest

from dinojobs.geo import is_us_location
from dinojobs.models import Job
from dinojobs.pipeline import Options, evaluate


@pytest.mark.parametrize("loc", [
    "Redmond, WA, US",                                   # Eightfold
    "Chicago / Redwood City / Remote - USA / New York City",  # Workday, several locations
    "Redwood City, CA, United States",                   # Oracle
    "Philadelphia, Pennsylvania, United States",         # BambooHR
    "Somerville, Massachusetts, United States",          # Recruitee
    "Boston, MA", "San Francisco, CA", "Remote-US", "US-Remote", "New York, NY or London, UK",
    "Rochester, Minnesota", "Cambridge, MA", "Washington, DC",
])
def test_us_locations(loc):
    assert is_us_location(loc) is True


@pytest.mark.parametrize("loc", [
    "Erlangen, Germany", "London, UK", "Toronto, ON, Canada", "Toronto, ON, CA", "Bengaluru, India",
    "Remote - Canada", "Tel Aviv, Israel", "Paris", "Basel, Switzerland", "Best, Netherlands",
    "Munich, DE", "Mississauga, Ontario", "EMEA - Remote", "Shanghai, China", "Cambridge, United Kingdom",
])
def test_non_us_locations(loc):
    assert is_us_location(loc) is False


@pytest.mark.parametrize("loc", ["", "Remote", "Chicago", "Hybrid", "4 Locations", "Multiple locations"])
def test_unknown_locations(loc):
    assert is_us_location(loc) is None


def test_pipeline_drops_only_clearly_foreign_jobs():
    desc = "We use DINOv3. 1+ years of experience."
    foreign = Job("greenhouse", "ML Engineer", "A", "u1", desc, location="Erlangen, Germany")
    assert evaluate(foreign, Options()).startswith("outside the US")
    for loc in ("Boston, MA", "", "Remote"):
        assert evaluate(Job("greenhouse", "ML Engineer", "A", "u", desc, location=loc), Options()) is None
    assert evaluate(Job("greenhouse", "ML Engineer", "A", "u1", desc, location="Erlangen, Germany"),
                    Options(us_only=False)) is None


@pytest.mark.parametrize("loc, expected", [
    ("Boston-MA", True), ("Somerville-MA", True),
    ("Welwyn", False), ("Puurs", False), ("Oslo / Trondheim / Horten", False), ("Sant Cugat del Vallès", False),
    ("HEL AA (Finland)", False), ("KNV A (United States of America)", True),
])
def test_more_real_locations(loc, expected):
    assert is_us_location(loc) is expected


def test_workday_adds_country_to_location():
    from dinojobs.sources import careers
    data = {"jobPostingInfo": {"title": "ML Engineer", "location": "HEL AA", "jobPostingId": "x",
                               "country": {"descriptor": "Finland"}}}
    j = careers.parse_workday_detail(data, "Novartis", "https://n.wd3.myworkdayjobs.com", "S")
    assert j.location == "HEL AA (Finland)" and is_us_location(j.location) is False
