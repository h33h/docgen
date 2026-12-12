"""Accessing citation and reference logic does not need Word installed."""

__all__ = ["DocumentGenerator"]


def __getattr__(name):
    if name == "DocumentGenerator":
        from .generator import DocumentGenerator
        return DocumentGenerator
    raise AttributeError(name)
