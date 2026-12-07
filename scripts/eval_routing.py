"""Measure rule-based routing accuracy on a small labelled set (no LLM needed).
Usage (from backend/):  python ../scripts/eval_routing.py
Extend CASES with your own prompts; the numbers printed are real measurements of THIS set only."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
from app.agents.registry import AgentRegistry
from app.orchestrator.router import rule_scores

CASES = [
    ("Explain how to grow tomatoes", {"agriculture"}),
    ("Create a Python API using FastAPI and explain how to test it", {"coding"}),
    ("Create a 30-day workout and diet plan within my budget", {"fitness", "nutrition", "personal_finance"}),
    ("My dog is limping, what should I do?", {"pet_care"}),
    ("How should I prepare for a job interview?", {"career"}),
    ("Best laptop to buy under 60000", {"shopping"}),
    ("Plan a 5 day trip itinerary to Goa", {"travel"}),
    ("I feel very anxious and can't sleep", {"mental_wellness"}),
]
reg = AgentRegistry()
hits = 0
for msg, expected in CASES:
    s = rule_scores(reg, msg)
    top = set(a for a, h in s.items() if h >= max(s.values(), default=0) - 1 and h > 0)
    ok = expected <= top
    hits += ok
    print(("OK  " if ok else "MISS"), msg, "->", sorted(top))
print(f"\nrule-routing recall on {len(CASES)} cases: {hits}/{len(CASES)}")
