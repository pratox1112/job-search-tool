import pytest

from dinojobs.boards import append_company, parse_board, read_companies


@pytest.mark.parametrize("text, spec", [
    ("greenhouse:physicsx", "greenhouse:physicsx"),
    ("Lever: zoox", "lever:zoox"),
    ("lever-eu:acme", "lever_eu:acme"),
    ("https://boards.greenhouse.io/physicsx", "greenhouse:physicsx"),
    ("https://job-boards.greenhouse.io/physicsx/jobs/4567", "greenhouse:physicsx"),
    ("https://job-boards.eu.greenhouse.io/physicsx/jobs/4941922101", "greenhouse:physicsx"),
    ("https://boards.greenhouse.io/embed/job_board?for=detect94", "greenhouse:detect94"),
    ("https://job-boards.greenhouse.io/embed/job_app?for=darkwolf&token=1", "greenhouse:darkwolf"),
    ("https://boards-api.greenhouse.io/v1/boards/physicsx/jobs", "greenhouse:physicsx"),
    ("jobs.lever.co/zoox/1234-abcd", "lever:zoox"),
    ("https://jobs.eu.lever.co/acme/", "lever_eu:acme"),
    ("https://api.lever.co/v0/postings/artera?mode=json", "lever:artera"),
    ("https://jobs.ashbyhq.com/pano-ai/abc-123/application", "ashby:pano-ai"),
    ("https://api.ashbyhq.com/posting-api/job-board/boon", "ashby:boon"),
])
def test_parse_board(text, spec):
    assert parse_board(text).spec == spec


@pytest.mark.parametrize("text", ["https://zoox.com/careers", "workday:acme", "greenhouse:bad slug", ""])
def test_parse_board_rejects(text):
    with pytest.raises(ValueError):
        parse_board(text)


def test_read_companies_labels_dupes_and_bad_lines(tmp_path):
    f = tmp_path / "companies.txt"
    f.write_text("# comment\n\ngreenhouse:physicsx  # PhysicsX\nGREENHOUSE:physicsx\n"
                 "nonsense line\nashby:pano-ai\n", encoding="utf-8")
    boards, problems = read_companies(f)
    assert [b.spec for b in boards] == ["greenhouse:physicsx", "ashby:pano-ai"]
    assert boards[0].name == "PhysicsX" and boards[1].name == "Pano Ai"
    assert len(problems) == 1 and "line 5" in problems[0]


def test_append_company(tmp_path):
    f = tmp_path / "companies.txt"
    f.write_text("lever:zoox  # Zoox", encoding="utf-8")  # no trailing newline
    assert append_company(f, parse_board("https://jobs.ashbyhq.com/boon", "Boon")) is True
    assert append_company(f, parse_board("ashby:boon")) is False
    boards, problems = read_companies(f)
    assert [b.spec for b in boards] == ["lever:zoox", "ashby:boon"] and not problems
    assert boards[1].name == "Boon"


def test_append_company_creates_file(tmp_path):
    f = tmp_path / "new.txt"
    assert append_company(f, parse_board("lever:artera"))
    assert read_companies(f)[0][0].spec == "lever:artera"
