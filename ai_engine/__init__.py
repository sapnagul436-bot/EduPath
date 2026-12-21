"""EduPath AI engine: independent rule-based opportunity recommender."""
from .engine import RecommendationEngine, recommend
from .exceptions import ConfigError, EngineError, ValidationError
from .scoring import ScoringConfig

__all__ = ["RecommendationEngine", "ScoringConfig", "recommend", "ValidationError", "ConfigError", "EngineError"]
