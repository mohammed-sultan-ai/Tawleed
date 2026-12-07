"""صفحات مساحة عمل توليد."""

from ui.pages.export import render_export_page
from ui.pages.generation import render_generation_page
from ui.pages.results import render_results_page
from ui.pages.review import render_review_page
from ui.pages.source import render_source_page

__all__ = [
    "render_source_page",
    "render_review_page",
    "render_generation_page",
    "render_results_page",
    "render_export_page",
]
