"""Registered generic DOCX block renderers."""

from .base import BlockRendererRegistry, RenderContext
from . import callout as _callout
from . import code as _code
from . import figure as _figure
from . import figure_group as _figure_group
from . import form as _form
from . import formula as _formula
from . import lists as _lists
from . import page_break as _page_break
from . import table as _table
from . import text as _text

__all__ = ["BlockRendererRegistry", "RenderContext"]
