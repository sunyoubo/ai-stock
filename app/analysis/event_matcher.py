"""Event matcher: find similar historical events."""
from typing import List, Tuple
from datetime import date

from app.models.event import HistoricalEvent


class EventMatcher:
    def find_similar(self, target_event: HistoricalEvent,
                     all_events: List[HistoricalEvent], top_n: int = 3) -> List[Tuple]:
        """
        Find top-N similar events using rule-based matching.
        Returns list of (event, score) tuples.
        """
        scored = []
        for event in all_events:
            score = self._calc_similarity(target_event, event)
            if score > 0:
                scored.append((event, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_n]

    def _calc_similarity(self, target: HistoricalEvent, candidate: HistoricalEvent) -> float:
        """Calculate similarity score between two events (0-1)."""
        # Category match (50% weight)
        category_score = 0.0
        if target.category == candidate.category:
            category_score = 1.0
            if target.sub_category and candidate.sub_category:
                if target.sub_category == candidate.sub_category:
                    category_score = 1.0
                else:
                    category_score = 0.6

        # Keyword overlap - Jaccard similarity (30% weight)
        keyword_score = 0.0
        target_keywords = set(target.keywords.split(",")) if target.keywords else set()
        candidate_keywords = set(candidate.keywords.split(",")) if candidate.keywords else set()
        target_keywords = {k.strip() for k in target_keywords if k.strip()}
        candidate_keywords = {k.strip() for k in candidate_keywords if k.strip()}

        if target_keywords and candidate_keywords:
            intersection = target_keywords & candidate_keywords
            union = target_keywords | candidate_keywords
            keyword_score = len(intersection) / len(union) if union else 0

        # Time decay (20% weight) - more recent events get higher score
        time_score = 0.0
        if target.event_date and candidate.event_date:
            days_diff = abs((target.event_date - candidate.event_date).days)
            time_score = max(0, 1 - days_diff / 3650)  # Decay over 10 years

        total = category_score * 0.5 + keyword_score * 0.3 + time_score * 0.2
        return round(total, 4)
