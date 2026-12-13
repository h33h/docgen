"""Validate image bytes and format support before an office renderer runs."""

from pathlib import Path
from struct import error as StructError

from PIL import Image


def validate_image(path: Path, kind: str) -> None:
    if path.suffix.lower() == ".svg":
        from .svg import validate_svg

        try:
            validate_svg(path)
        except ValueError as error:
            raise ValueError(f"invalid SVG image for {kind}: {path}: {error}") from error
        return
    exceptions: tuple[type[BaseException], ...] = (
        OSError,
        ValueError,
        SyntaxError,
        StructError,
        ArithmeticError,
        Image.DecompressionBombError,
    )
    DocumentImage = None
    PresentationImage = None
    if kind == "document":
        try:
            from docx.image import exceptions as errors
            from docx.image.image import Image as DocumentImage
        except ModuleNotFoundError:
            DocumentImage = None
        else:
            exceptions += (
                errors.InvalidImageStreamError,
                errors.UnexpectedEndOfFileError,
                errors.UnrecognizedImageError,
            )
    elif kind == "presentation":
        try:
            from pptx.parts.image import Image as PresentationImage
        except ModuleNotFoundError:
            PresentationImage = None
    try:
        with Image.open(path) as pil_image:
            pil_image.verify()
        with Image.open(path) as pil_image:
            pil_image.load()
        if DocumentImage is not None:
            document_image = DocumentImage.from_file(str(path))
            if document_image.horz_dpi <= 0 or document_image.vert_dpi <= 0:
                raise ValueError("image DPI must be positive")
            _ = document_image.width, document_image.height
        elif PresentationImage is not None:
            presentation_image = PresentationImage.from_file(str(path))
            # These properties trigger the same format/metadata checks as embedding.
            _ = presentation_image.ext, presentation_image.size, presentation_image.dpi
    except exceptions as error:
        raise ValueError(
            f"invalid or unsupported image for {kind}: {path}: {type(error).__name__}: {error}"
        ) from error
