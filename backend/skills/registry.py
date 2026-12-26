"""Load allowlisted teaching resources by release.

For each manifest entry SKILL.md owns role, description (Agent goal), and the
default task. Attachments are background only. Callers own evidence and the
Pydantic output type. AgentRuntime projects them and appends the Schema or
interactive guide. The per-capability evidence/format matrix is exercised in
tests/test_prompt_contracts.py.
"""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
PROMPTS = ROOT.parent / "prompts"


@dataclass(frozen=True)
class Resources:
    legacy: tuple[str, ...] = ()
    background: tuple[str, ...] = ()
    task: str = "SKILL.md"
    evidence_task: str = ""


def _pair(folder):
    return (f"{folder}/goal.md", f"{folder}/backstory.md")


# v1 keeps the declared attachments. In v2 the goal is the Skill description,
# never a second task in the background. Unchanged task bodies share their source.
MANIFEST = {
    "understand-request": Resources(_pair("request"), ("request/backstory.md",), "v2.md", "evidence-v2.md"),
    "analyze-material": Resources(evidence_task="evidence-v2.md"),
    "plan-teaching-course": Resources(evidence_task="evidence-v2.md"),
    "analyze-dependencies": Resources(_pair("dependency"), task="v2.md"),
    "build-outline": Resources(_pair("outline"), ("outline/backstory.md",), "v2.md"),
    "check-outline": Resources(_pair("checker"), ("checker/backstory.md",), "v2.md"),
    "repair-outline": Resources(_pair("repair"), ("repair/backstory.md",), "v2.md"),
    "write-lecture": Resources((*_pair("lecturer"), "lecture.md"), ("lecturer/backstory.md",)),
    "review-lecture": Resources(),
    "review-teaching-course": Resources(),
    "answer-question": Resources(_pair("qa"), task="v2.md"),
    "generate-practice": Resources(task="v2.md"),
    "evaluate-answers": Resources(task="v2.md"),
    "update-learning-profile": Resources(_pair("stu"), ("stu/backstory.md",), task="v2.md"),
}
NAMES = frozenset(MANIFEST)
VERSIONS = ("v1", "v2")
CURRENT_VERSION = "v2"


def _read(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Skill resource outside its directory")
    return path.read_text(encoding="utf-8")


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    agent: str
    role: str
    max_iterations: int
    instructions: str
    resources: tuple[str, ...]
    version: str
    evidence_instructions: str = ""

    def render(self, inputs: dict) -> str:
        if self.name == "answer-question":
            inputs = {"visual_context": "null", "visual_rules": "", **inputs}

        def substitute(match):
            key = match.group(1)
            if key not in inputs:
                raise ValueError(f"Missing skill input: {key}")
            return str(inputs[key])
        # Literal JSON examples are not format-string placeholders.
        instructions = self.instructions
        # The journal still pins the assembler. Within v2, use the evidence
        # contract only for newly admitted specs, never upgrade a frozen v1 spec.
        spec = inputs.get("teaching_spec") or {}
        if self.evidence_instructions and hasattr(spec, "model_dump"):
            spec = spec.model_dump()
        if self.evidence_instructions and spec.get("version") == 2 and spec.get("id") in (
            "universal-teaching", "custom"
        ):
            instructions = self.evidence_instructions
        return re.sub(r"\{([a-z_]+)\}", substitute, instructions)


class SkillRegistry:
    @staticmethod
    @lru_cache(maxsize=len(NAMES) * len(VERSIONS))
    def load(name: str, version: str = "v1") -> Skill:
        """Unversioned readers (including MCP) retain the original public resources."""
        if name not in NAMES or version not in VERSIONS:
            raise ValueError("Unknown teaching skill or prompt version")
        entry = MANIFEST[name]
        text = _read(ROOT, f"{name}/SKILL.md")
        _, frontmatter, body = text.split("---", 2)
        metadata = yaml.safe_load(frontmatter)
        if metadata["name"] != name or not metadata["description"]:
            raise ValueError("Invalid teaching skill metadata")
        references = re.findall(r"^- `([^`]+\.md)`$", body, flags=re.MULTILINE)
        if references != [f"../../prompts/{path}" for path in entry.legacy]:
            raise ValueError("Unregistered teaching resource")
        paths = entry.legacy
        evidence = ""
        if version == "v2":
            if entry.evidence_task:
                evidence = _read(ROOT, f"{name}/{entry.evidence_task}").strip()
            paths = (*entry.background, "v2/boundaries.md")
            if entry.task != "SKILL.md":
                body = _read(ROOT, f"{name}/{entry.task}")
            body = body.partition("## Read-only teaching resources")[0]
            # Only discard an example section consisting entirely of a JSON object.
            task, _, contract = body.partition("## Output contract")
            if contract.strip().startswith("{"):
                try:
                    json.loads(contract)
                except ValueError:
                    pass  # Keep any accompanying instructions.
                else:
                    body = task
        resources = tuple(_read(PROMPTS, path) for path in paths)
        options = metadata["metadata"]
        return Skill(name, metadata["description"], options["agent"], options["role"],
                     int(options["max-iterations"]), body.strip(), resources, version, evidence)
