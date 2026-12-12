"""Configuration-driven DOCX and PPTX generation."""

__version__ = "1.0.0rc1"
__all__ = ["DocumentGenerator", "PresentationGenerator", "__version__"]


def __getattr__(name):
    if name == "DocumentGenerator":
        from .document import DocumentGenerator
        return DocumentGenerator
    if name == "PresentationGenerator":
        from .presentation import PresentationGenerator
        return PresentationGenerator
    raise AttributeError(name)
