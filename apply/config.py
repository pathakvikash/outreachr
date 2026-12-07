"""Apply config: loaded from a JSON file kept outside the repo (see apply_config.example.json)."""
import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class ApplyConfig:
    contact: str = ""
    allowed_locations: List[str] = field(default_factory=list)
    max_minimum_years: int = 2
    skip_companies: List[str] = field(default_factory=list)
    answers: Dict[str, str] = field(default_factory=dict)
    extra_banned_words: List[str] = field(default_factory=list)


def load_config(path: Optional[str]) -> ApplyConfig:
    if not path:
        return ApplyConfig()
    base = os.path.dirname(os.path.abspath(path))
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    skip: List[str] = [str(c).strip() for c in data.get("skip_companies", []) if str(c).strip()]
    skip_path = data.get("skip_companies_path")
    if skip_path:
        full = os.path.join(base, skip_path)
        if os.path.exists(full):
            with open(full, encoding="utf-8") as f:
                skip += [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    return ApplyConfig(
        contact=data.get("contact", ""),
        allowed_locations=data.get("allowed_locations", []),
        max_minimum_years=int(data.get("max_minimum_years", 2)),
        skip_companies=skip,
        answers=data.get("answers", {}),
        extra_banned_words=data.get("extra_banned_words", []),
    )
