import pytest

from dinojobs.experience import find_mentions, is_senior_title, required_years


@pytest.mark.parametrize("text, degree, expected", [
    # ranges use the minimum; word numbers work
    ("3-5 years of experience in computer vision", "ms", 3),
    ("3 to 5 years of experience", "ms", 3),
    ("Two (2) years of relevant experience in ML", "ms", 2),
    ("Experience: at least three years in computer vision", "ms", 3),
    ("5 or more years of experience", "ms", 5),
    ("0-2 years of industry experience", "ms", 0),
    # degree-specific numbers for a degree not held are skipped
    ("MS or PhD with 6+ years of experience (PhD with 3+)", "ms", 6),
    ("MS or PhD with 6+ years of experience (PhD with 3+)", "phd", 3),
    ("M.S. or Ph.D. in CS with 6+ years of industry experience (3+ with a Ph.D.)", "ms", 6),
    ("PhD with 3+ years of experience", "ms", None),
    # degree alternatives take the easiest qualifying path
    ("BS + 5 years of experience, or MS + 3 years", "ms", 3),
    ("BS + 5 years of experience, or MS + 3 years", "bs", 5),
    ("Bachelor's degree in Computer Science or a related field with 5+ years of experience, "
     "or a Master's degree with 3+ years", "ms", 3),
    ("Master's degree in CS, EE or related field and 2+ years of experience", "ms", 2),
    # requirements without a degree stack
    ("2+ years experience with Python, 4+ years experience in ML", "ms", 4),
    ("3+ years of experience with C++. 5+ years of experience in robotics.", "ms", 5),
])
def test_required_years(text, degree, expected):
    assert required_years(text, degree) == expected


def test_numbers_far_from_experience_word_do_not_count():
    text = "Our company has grown for 12 years. " + "x" * 120 + " You have experience with PyTorch."
    assert required_years(text) is None


def test_founded_years_ago_is_not_experience():
    assert required_years("Acme was founded 10 years ago. We have experience shipping robots.") is None


def test_ms_latency_is_not_a_masters():
    # "ms" lowercase must not be read as a Master's, which would hide this from a BS holder.
    assert required_years("2+ years of experience building pipelines with 10 ms latency", "bs") == 2


def test_preferred_section_only_counts_without_required():
    text = ("Requirements:\n- 2+ years of experience\n"
            "Preferred Qualifications:\n- 5+ years of experience in pathology")
    assert required_years(text) == 2


def test_preferred_section_used_when_nothing_required():
    assert required_years("Nice to have:\n- 5+ years of experience") == 5


def test_heading_switches_back_to_required():
    text = ("Bonus points:\n- 1+ years of experience with JAX\n"
            "Requirements:\n- 4+ years of experience with PyTorch")
    assert required_years(text) == 4


def test_is_a_plus_counts_as_preferred():
    text = "3+ years of experience with PyTorch is a plus. 1+ years of experience in computer vision."
    assert required_years(text) == 1


def test_inline_preferred_label():
    text = "- 1+ years of experience in CV\n- Preferred: 6+ years of experience in robotics"
    assert required_years(text) == 1


def test_no_numbers_returns_none():
    assert required_years("Experience with DINOv3 and self-supervised learning.") is None


def test_unknown_degree_rejected():
    with pytest.raises(ValueError):
        required_years("3 years of experience", "mba")


def test_find_mentions_reports_context():
    mentions = find_mentions("MS or PhD with 6+ years of experience (PhD with 3+)")
    assert [m.years for m in mentions] == [6, 3]
    assert mentions[0].degrees == ("ms", "phd")
    assert mentions[1].degrees == ("phd",)
    assert "6+ years" in mentions[0].snippet


def test_find_mentions_range_upper():
    (m,) = find_mentions("3-5 years of experience")
    assert (m.years, m.upper, m.preferred) == (3, 5, False)


@pytest.mark.parametrize("title, senior", [
    ("Senior Machine Learning Engineer", True),
    ("Sr. Computer Vision Engineer", True),
    ("Staff Research Scientist", True),
    ("Principal Engineer, Perception", True),
    ("Tech Lead, ML", True),
    ("ML Engineering Manager", True),
    ("Machine Learning Engineer", False),
    ("Research Scientist II", False),
    ("Computer Vision Intern", False),
])
def test_is_senior_title(title, senior):
    assert is_senior_title(title) is senior


# Owner (2026-12-17): drop internships and PhD-only roles. Titles from a real run that got through.
from dinojobs.experience import student_or_phd_title  # noqa: E402


@pytest.mark.parametrize("title, kind", [
    ("AI Research & Engineering Intern-1", "internship"),
    ("Research Intern – Self-evolving Multimodal Foundation Models", "internship"),
    ("Time-Series Foundation Models Intern", "internship"),
    ("Mayo Clinic Computational Pathology and AI Internship-PAID", "internship"),
    ("Machine Learning Co-op (Spring 2027)", "internship"),
    ("Student Researcher (AI Foundation Model Infrastructure - Seed) - 2027 Start (PhD)", "internship"),
    ("Contract Student Worker - Data Scientist (20 hrs wk)", "internship"),
    ("Postdoctoral Fellow - Radiation Physics - Research", "postdoc"),
    ("JPL Postdoctoral: Edge Vision Language Models and Foundation Models", "postdoc"),
    ("Post-doc in Computational Pathology", "postdoc"),
    ("Research Scientist Graduate (Seed AI Foundation Model Infrastructure) - 2027 Start (PhD)", "PhD"),
    ("Ph.D. Research Scientist, Vision", "PhD"),
])
def test_student_or_phd_titles_are_caught(title, kind):
    assert kind in student_or_phd_title(title, "ms")


@pytest.mark.parametrize("title", [
    "Machine Learning Engineer (MS/PhD)",
    "Research Scientist - Masters or PhD",
    "Internal Tools ML Engineer",
    "International Imaging Scientist",
    "Computer Vision Engineer, New Grad",
])
def test_regular_titles_pass(title):
    assert student_or_phd_title(title, "ms") is None


def test_phd_title_is_fine_for_a_phd():
    assert student_or_phd_title("Ph.D. Research Scientist, Vision", "phd") is None
    assert student_or_phd_title("Research Intern", "phd") is not None


@pytest.mark.parametrize("title", ["Faculty Position: Early Cancer Detection and Interception",
                                   "Assistant Professor of Radiology", "Faculty Career Scientist Position in ENT AI"])
def test_faculty_titles_are_dropped(title):
    assert "faculty" in student_or_phd_title(title, "ms")
