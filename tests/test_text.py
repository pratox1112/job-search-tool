from dinojobs.text import html_to_text, norm_key


def test_html_to_text_unescapes_greenhouse_content():
    raw = "&lt;p&gt;We&amp;#39;re hiring&lt;/p&gt;&lt;ul&gt;&lt;li&gt;DINOv3&lt;/li&gt;&lt;li&gt;PyTorch&lt;/li&gt;&lt;/ul&gt;"
    assert html_to_text(raw) == "We're hiring\n\n• DINOv3\n\n• PyTorch"


def test_html_to_text_drops_scripts_and_collapses_space():
    raw = "<div>A&nbsp;&nbsp; B<script>alert(1)</script></div><p></p><p></p><p>C</p>"
    assert html_to_text(raw) == "A B\n\nC"


def test_html_to_text_empty():
    assert html_to_text(None) == "" and html_to_text("") == ""


def test_norm_key():
    assert norm_key("Acme Robotics, Inc.") == "acme robotics inc"
    assert norm_key("Café & Co") == "cafe and co"
    assert norm_key("ML Engineer – Vision") == norm_key("ml engineer vision")
