"""Load selected skill instructions and their allowlisted read-only resources."""
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
PROMPTS = ROOT.parent / "prompts"
NAMES = frozenset({
    "understand-request", "analyze-material", "analyze-dependencies", "build-outline",
    "check-outline", "repair-outline", "write-lecture", "answer-question",
    "generate-practice", "evaluate-answers", "update-learning-profile",
    "review-lecture",
    "plan-teaching-course", "review-teaching-course",
})


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    agent: str
    role: str
    max_iterations: int
    instructions: str
    resources: tuple[str, ...]

    def render(self, inputs: dict) -> str:
        if self.name == "answer-question":
            inputs = {"visual_context": "null", **inputs}

        def substitute(match):
            key = match.group(1)
            if key not in inputs:
                raise ValueError(f"Missing skill input: {key}")
            return str(inputs[key])
        # Literal JSON examples are not format-string placeholders.
        return re.sub(r"\{([a-z_]+)\}", substitute, self.instructions)


class SkillRegistry:
    @staticmethod
    @lru_cache(maxsize=len(NAMES))
    def load(name: str) -> Skill:
        if name not in NAMES:
            raise ValueError("Unknown teaching skill")
        directory = ROOT / name
        text = (directory / "SKILL.md").read_text(encoding="utf-8")
        _, frontmatter, body = text.split("---", 2)
        metadata = yaml.safe_load(frontmatter)
        if metadata["name"] != name or not metadata["description"]:
            raise ValueError("Invalid teaching skill metadata")
        resources = []
        for reference in re.findall(r"^- `([^`]+\.md)`$", body, flags=re.MULTILINE):
            path = (directory / reference).resolve()
            if not path.is_relative_to(PROMPTS.resolve()):
                raise ValueError("Skill resources must be existing teaching prompts")
            resources.append(path.read_text(encoding="utf-8"))
        options = metadata["metadata"]
        return Skill(name, metadata["description"], options["agent"], options["role"],
                     int(options["max-iterations"]), body.strip(), tuple(resources))
