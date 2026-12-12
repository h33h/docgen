"""Text previews and diagnostics can run without the PowerPoint runtime."""

__all__ = ["PresentationGenerator"]


def __getattr__(name):
    if name == "PresentationGenerator":
        from .generator import PresentationGenerator

        return PresentationGenerator
    raise AttributeError(name)
