from pathlib import Path

import matplotlib.pyplot as plt
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
import pytest

from docgen.config.document import TableResource
from docgen.presentation.slides import SlideFactory
from docgen.config.presentation_style import PresentationStyleProfile


def slide_text(slide):
    return "\n".join(
        shape.text for shape in slide.shapes if hasattr(shape, "text") and shape.text
    )


def test_slide_factory_renders_all_generic_layouts(tmp_path: Path):
    image = tmp_path / "figure.png"
    figure, axes = plt.subplots(figsize=(1, 1))
    axes.plot([0, 1], [0, 1])
    figure.savefig(image)
    plt.close(figure)

    presentation = Presentation()
    factory = SlideFactory(presentation, PresentationStyleProfile(kind="presentation_style"))
    factory.add_title_slide("Title", "Subtitle", "Author", ["Line"])
    factory.add_contents_slide("Contents", ["One", "Two"])
    factory.add_text_slide("Text", "Body", "Subtitle")
    factory.add_bullets_slide("Bullets", ["One", "Two"])
    factory.add_two_column_slide("Compare", ["Left"], ["Right"], "L", "R")
    factory.add_table_slide(
        "Table",
        TableResource(id="table", headers=["A"], rows=[["1"]]),
    )
    factory.add_figure_slide("Figure", image, "Caption")
    factory.add_sources_slide("Sources", ["Source"])
    factory.add_thanks_slide("Thank you", "Questions")

    assert len(presentation.slides) == 9
    assert "Title" in slide_text(presentation.slides[0])
    assert "Author" in slide_text(presentation.slides[0])
    assert "Body" in slide_text(presentation.slides[2])
    assert "Left" in slide_text(presentation.slides[4])
    assert len(presentation.slides[5].shapes) >= 2
    assert any(shape.shape_type == 13 for shape in presentation.slides[6].shapes)


@pytest.mark.parametrize("size", [(100, 100), (100, 400), (500, 100)])
def test_figure_slide_preserves_aspect_ratio_and_centers_image(tmp_path: Path, size):
    image_path = tmp_path / "image.png"
    Image.new("RGB", size).save(image_path)
    presentation = Presentation()
    profile = PresentationStyleProfile.model_validate({
        "kind": "presentation_style", "slide_width_inches": 10,
        "layout": {"content": {"x": 0.1, "y": 0.2, "width": 0.8, "height": 0.6}},
    })
    SlideFactory(presentation, profile).add_figure_slide("Figure", image_path)
    output = tmp_path / "result.pptx"
    presentation.save(output)
    slide = Presentation(output).slides[0]
    picture = next(shape for shape in slide.shapes if shape.shape_type == 13)
    assert picture.width / picture.height == pytest.approx(size[0] / size[1], rel=1e-5)
    assert picture.width <= Inches(8)
    assert picture.height <= Inches(4.5)
    assert picture.left >= Inches(1)
    assert picture.top >= Inches(1.5)
    assert picture.left + picture.width <= Inches(9)
    assert picture.top + picture.height <= Inches(6)
    assert abs(2 * picture.left + picture.width - Inches(10)) <= 2
    assert abs(2 * picture.top + picture.height - Inches(7.5)) <= 2
    assert picture.width == Inches(8) or picture.height == Inches(4.5)
