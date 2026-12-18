import pytest

from dinojobs.match import passes, score_text, search_terms_for


@pytest.mark.parametrize("text", ["DINOv3", "dinov3", "DINO v3", "dino-v3", "DINO_v3", "dinov3_vitl16"])
def test_dinov3_variants_are_tier1(text):
    m = score_text(f"We use {text} backbones")
    assert m.tier == 1 and "DINOv3" in m.labels and m.score >= 100


def test_dinov3_does_not_also_count_as_plain_dino():
    assert "DINO" not in score_text("DINO v3 and DINO-v3").labels


def test_dinov2_and_plain_dino():
    assert score_text("DINOv2 features").score == 40
    assert score_text("trained with DINO").score == 40
    assert score_text("DINOv2 and DINO").score == 50  # plain DINO drops to 10 next to DINOv2


def test_plain_dino_is_case_sensitive():
    assert score_text("Dino the dinosaur mascot").tier is None


def test_grounding_dino_and_dino_detr_are_tier3():
    for text in ("Grounding DINO detector", "DINO-DETR head"):
        m = score_text(text)
        assert m.tier == 3 and "DINO" not in m.labels and m.score == 3


def test_supporting_terms_capped_at_30():
    text = ("self-supervised vision foundation model ViT contrastive learning representation learning "
            "computational pathology whole-slide images UNI Virchow CONCH Phikon H-optimus GigaPath")
    m = score_text(text)
    assert m.score == 30 and m.tier == 3


def test_buzzwords_cannot_outrank_dinov2():
    buzz = score_text("self-supervised ViT computational pathology WSI digital pathology")
    assert buzz.score < score_text("DINOv2").score


def test_false_friends_do_not_match():
    m = score_text("university degree, MAE metric, SSL/TLS certificates")
    assert m.tier is None


def test_mae_counts_only_as_autoencoder():
    assert "masked image modeling" in score_text("MAE (masked autoencoder) pretraining").labels


def test_modes():
    v3, v2, buzz = score_text("DINOv3"), score_text("DINOv2"), score_text("self-supervised")
    assert passes("strict", v3) and not passes("strict", v2)
    assert passes("dino", v2) and not passes("dino", buzz)
    assert passes("broad", buzz, 10) and not passes("broad", buzz, 11)
    with pytest.raises(ValueError):
        passes("loose", v3)


@pytest.mark.parametrize("text, label", [
    ("Experience with vision-language models such as CLIP", "vision language model"),
    ("Build VLMs for document understanding", "vision language model"),
    ("Vision and language pretraining", "vision language model"),
    ("Work on medical image segmentation", "image segmentation"),
    ("nuclei segmentation and semantic segmentation", "image segmentation"),
    ("Join our computational pathology team", "computational pathology"),
    ("Models that read whole slide images", "whole-slide images"),
    ("digital pathology platform", "digital pathology"),
])
def test_owner_terms_each_pass_broad_alone(text, label):
    m = score_text(text)
    assert label in m.labels and passes("broad", m, 10)


def test_weak_terms_alone_do_not_pass_broad():
    assert not passes("broad", score_text("We use ViT backbones"), 10)
    assert not passes("broad", score_text("vlm"), 10)  # lowercase "vlm" isn't the acronym


def test_search_terms_for():
    assert search_terms_for("strict") == ["DINOv3"]
    assert search_terms_for("dino") == ["DINOv3", "DINOv2"]
    assert search_terms_for("broad") == ["DINOv3", "vision language model", "computational pathology",
                                         "image segmentation", "whole slide images", "histopathology",
                                         "medical imaging", "foundation model"]


@pytest.mark.parametrize("text, label, alone", [
    ("histopathology image analysis", "histopathology", True),
    ("tile slides with OpenSlide", "OpenSlide", True),
    ("medical imaging research", "medical imaging", True),
    ("pretrain foundation models", "foundation model", True),
    ("CT scans of the head", "CT / DICOM", True),
    ("parse DICOM files", "CT / DICOM", True),
    ("detect intracranial hemorrhage", "CT / DICOM", True),
    ("multiple instance learning for slides", "multiple instance learning", True),
    ("trained with CLAM", "multiple instance learning", True),
    ("linear probing of frozen features", "linear probing", False),
    ("distributed training on multi-GPU clusters", "distributed training", False),
    ("oncology team", "oncology / cancer", False),
])
def test_resume_terms(text, label, alone):
    m = score_text(text)
    assert label in m.labels
    assert passes("broad", m, 10) is alone


@pytest.mark.parametrize("text", [
    "Office in Hartford, CT with hybrid schedule",  # Connecticut, not a CT scan
    "MIL-STD-810 compliance for defense hardware",   # military, not multiple instance learning
    "Clam chowder Fridays",
])
def test_resume_terms_false_friends(text):
    assert score_text(text).tier is None
