"""Synthetic API payloads shaped like each provider's documented response.

These are NOT captured from live APIs. When a live response disagrees, save a trimmed real
response as a JSON fixture next to these and add a test for it (see roadmap Phase 0, step 5).
"""

GREENHOUSE = {
    "jobs": [
        {
            "id": 101,
            "title": "Machine Learning Engineer, Vision",
            "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/101",
            "company_name": "Acme Robotics",
            "location": {"name": "Boston, MA"},
            "first_published": "2026-12-01T10:00:00-05:00",
            "updated_at": "2026-12-05T10:00:00-05:00",
            # Greenhouse sends entity-escaped HTML.
            "content": ("&lt;p&gt;We pretrain &lt;strong&gt;DINOv3&lt;/strong&gt; backbones.&lt;/p&gt;"
                        "&lt;h3&gt;Requirements&lt;/h3&gt;&lt;ul&gt;&lt;li&gt;MS in CS or related field&lt;/li&gt;"
                        "&lt;li&gt;2+ years of experience with PyTorch&lt;/li&gt;&lt;/ul&gt;"
                        "&lt;p&gt;We&amp;#39;re in Boston &amp;amp; remote.&lt;/p&gt;"),
        },
        {
            "id": 102,
            "title": "Senior Perception Engineer",
            "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/102",
            "location": {"name": "Remote"},
            "updated_at": "2026-11-20T10:00:00Z",
            "content": "&lt;p&gt;DINOv2 features. 6+ years of experience.&lt;/p&gt;",
        },
    ],
    "meta": {"total": 2},
}

LEVER = [
    {
        "id": "a1",
        "text": "Computer Vision Scientist",
        "hostedUrl": "https://jobs.lever.co/zoox/a1",
        "descriptionPlain": "Join the perception team working on self-supervised learning with DINOv3.",
        "lists": [
            {"text": "Qualifications",
             "content": "<li>MS or PhD with 6+ years of experience (PhD with 3+)</li><li>Python</li>"},
        ],
        "additionalPlain": "Equal opportunity employer.",
        "categories": {"location": "Foster City, CA", "allLocations": ["Foster City, CA", "Boston, MA"],
                       "team": "Perception", "commitment": "Full-time"},
        "createdAt": 1764547200000,  # 2025-12-01T00:00:00Z
        "workplaceType": "onsite",
    },
    {
        "id": "a2",
        "text": "Research Intern",
        "hostedUrl": "https://jobs.lever.co/zoox/a2",
        "descriptionPlain": "Summer internship.",
        "lists": [],
        "categories": {"location": "Remote"},
        "createdAt": 1764547200000,
        "workplaceType": "remote",
    },
]

ASHBY = {
    "apiVersion": "1",
    "jobs": [
        {
            "title": "Founding ML Engineer",
            "jobUrl": "https://jobs.ashbyhq.com/pano-ai/xyz",
            "location": "San Francisco, CA",
            "secondaryLocations": [{"location": "Remote - US"}, {"locationName": "Boulder, CO"}],
            "isRemote": False,
            "isListed": True,
            "publishedAt": "2026-12-10T12:00:00.000+00:00",
            "descriptionPlain": "Fine-tune DINOv3 for wildfire detection. 1-3 years of experience.",
            "descriptionHtml": "<p>ignored when plain text exists</p>",
        },
        {
            "title": "Hidden role",
            "jobUrl": "https://jobs.ashbyhq.com/pano-ai/hidden",
            "location": "SF",
            "isListed": False,
            "descriptionPlain": "DINOv3",
        },
        {
            "title": "Data Engineer",
            "jobUrl": "https://jobs.ashbyhq.com/pano-ai/de",
            "location": "Remote",
            "isRemote": True,
            "isListed": True,
            "descriptionHtml": "<p>Build pipelines.</p>",
        },
    ],
}

HN_SEARCH = {
    "hits": [
        {"objectID": "46100000", "title": "Ask HN: Who is hiring? (December 2026)"},
        {"objectID": "46099999", "title": "Ask HN: Who wants to be hired? (December 2026)"},
        {"objectID": "45800000", "title": "Ask HN: Who is hiring? (November 2026)"},
    ]
}

HN_ITEM = {
    "id": 46100000,
    "children": [
        {"id": 1, "author": "founder1", "created_at": "2026-12-01T16:00:00.000Z",
         "text": ("Lumen Bio | ML Research Engineer | Boston, MA or REMOTE | Full-time"
                  "<p>We pretrain DINOv3 on whole-slide images. 0-2 years of experience is fine.</p>")},
        {"id": 2, "author": None, "created_at": "2026-12-01T16:05:00.000Z", "text": None},
        {"id": 3, "author": "cto2", "created_at": "2026-12-01T17:00:00.000Z",
         "text": "We are hiring backend engineers, email me."},
    ],
}

SERP_DISCOVER = {
    "organic_results": [
        {"title": "ML Engineer - PhysicsX", "link": "https://job-boards.greenhouse.io/physicsx/jobs/123"},
        {"title": "Perception - Zoox", "link": "https://jobs.lever.co/zoox/abc-123"},
        {"title": "Blog post", "link": "https://example.com/dinov3"},
        {"title": "Another PhysicsX role", "link": "https://boards.greenhouse.io/physicsx/jobs/456"},
    ],
    "serpapi_pagination": {"current": 1},
}

SERP_GOOGLE_JOBS = {
    "jobs_results": [
        {
            "title": "Computer Vision Engineer",
            "company_name": "Orbital Eye",
            "location": "Anywhere",
            "via": "via LinkedIn",
            "description": "Use DINOv3 features for satellite imagery. 2 years of experience required.",
            "detected_extensions": {"posted_at": "3 days ago", "work_from_home": True},
            "apply_options": [{"title": "LinkedIn", "link": "https://www.linkedin.com/jobs/view/1"}],
            "share_link": "https://www.google.com/search?ibp=htl;jobs#1",
        },
        {
            "title": "ML Engineer",
            "company_name": "Acme Robotics",
            "location": "Boston, MA",
            "description": "DINOv3.",
            "detected_extensions": {},
            "share_link": "https://www.google.com/search?ibp=htl;jobs#2",
        },
    ],
    "serpapi_pagination": {"next_page_token": "TOKEN2"},
}

JSEARCH = {
    "status": "OK",
    "data": [
        {
            "job_title": "Applied Scientist, Vision",
            "employer_name": "Pixel Labs",
            "job_publisher": "Indeed",
            "job_apply_link": "https://www.indeed.com/viewjob?jk=1",
            "job_description": "DINOv3 and DINOv2 experience. Bachelor's with 5 years of experience, "
                               "or Master's with 3 years of experience.",
            "job_city": "Seattle", "job_state": "WA", "job_country": "US",
            "job_is_remote": False,
            "job_posted_at_datetime_utc": "2026-12-08T00:00:00.000Z",
        }
    ],
}

JOBSPY_ROWS = [
    {"site": "linkedin", "title": "Computer Vision Engineer", "company": "Orbital Eye",
     "location": "Remote, US", "job_url": "https://www.linkedin.com/jobs/view/1",
     "job_url_direct": float("nan"), "description": "DINOv3 based models.",
     "date_posted": "2026-12-12", "is_remote": True},
    {"site": "indeed", "title": float("nan"), "company": "Broken Row"},
]
