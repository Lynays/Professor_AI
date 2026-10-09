"""Preserve historical delivery documents while allowing authorized entry-point edits."""
import hashlib


# README deployment instructions and the QA prompt were explicitly updated by the user.
# Keep historical manifests intact; all other recorded documents stay frozen.
EDITABLE_MARKDOWN = {"README.md", "backend/skills/answer-question/SKILL.md"}


# main commit 7f33feb updated dependency references in these reports.
UPDATED_MARKDOWN_HASHES = {
    "docs/AGENT_SKILLS_DELIVERY.md":
        "8959713613eabcfa59d3d793855c7ae80d0e3104c6bde468a90c7cdb123ca65b",
    "docs/PHASE1_DELIVERY.md":
        "36cbb286008b7ad8de90520c42977779b37eef0aa42b701dffabdbb82706d143",
}


def assert_historical_markdown(root, baseline):
    for name, digest in baseline.items():
        path = root / name
        assert path.is_file(), f"Missing recorded document: {name}"
        if name not in EDITABLE_MARKDOWN:
            expected = UPDATED_MARKDOWN_HASHES.get(name, digest)
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name
