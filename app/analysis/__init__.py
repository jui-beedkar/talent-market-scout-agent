"""Market analysis package for Joveo Talent Market Scout (Milestone 3).

Provides deterministic analytics, LLM-based skill extraction, confidence
assessment, hiring outlook, and final brief generation. Designed to be
imported and tested independently of the LangGraph workflow.
"""

from app.analysis.analytics import compute_market_analytics
from app.analysis.confidence import assess_confidence
from app.analysis.outlook import assess_outlook
from app.analysis.report import generate_brief, write_brief_files
from app.analysis.skill_extraction import extract_skills_with_llm

__all__ = [
    "compute_market_analytics",
    "assess_confidence",
    "assess_outlook",
    "generate_brief",
    "write_brief_files",
    "extract_skills_with_llm",
]
