"""Isolate the offline replay before pytest imports backend settings or CrewAI."""
import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--group-a", action="store_true", help="Run the existing Agent Skills suite instead")
    group.add_argument("--part-05", action="store_true", help="Include version routing, evidence and recovery")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(root))
    with TemporaryDirectory(prefix="professor-replay-") as directory:
        base = Path(directory)
        os.environ.update(
            DATABASE_URL=f"sqlite:///{base.as_posix()}/test.db",
            CREWAI_STORAGE_DIR=str(base / "crew"),
            CREWAI_DISABLE_TELEMETRY="true", OTEL_SDK_DISABLED="true",
            CREWAI_TESTING="true", CREWAI_TRACING_ENABLED="false", LITELLM_LOCAL_MODEL_COST_MAP="True",
            OPENAI_API_KEY="", GEMINI_API_KEY="", OPENROUTER_API_KEY="",
            MCP_HTTP_ENABLED="false",
        )
        for name in ("STORAGE", "UPLOAD", "MARKDOWN", "VECTOR", "PROFILE", "LOG"):
            os.environ[f"{name}_DIR"] = str(base / name.lower())

        blocked = []

        def offline(event, args):
            if event == "socket.connect":
                # Windows asyncio creates a local socket pair to wake its event loop.
                address = args[1]
                if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
                    return
            elif event == "sqlite3.connect":
                if args[0] == ":memory:" or Path(args[0]).resolve().is_relative_to(base.resolve()):
                    return
            else:
                return
            blocked.append(event)
            raise RuntimeError(f"Offline replay blocked {event}")

        sys.addaudithook(offline)
        import pytest

        suites = ["test_agent_skills.py"] if args.group_a else ["test_prompt_contracts.py"]
        if args.part_05:
            suites.extend(["test_prompt_versions.py", "test_custom_pdf_evidence.py", "test_agent_skills.py",
                           "test_teaching_templates.py", "test_adaptive_teaching.py", "test_final_review.py"])
        result = pytest.main(["-q", "-rx", "--tb=short", "-p", "no:cacheprovider",
                              "--basetemp", str(base / "pytest"), *(str(root / "tests" / s) for s in suites)])
        if blocked:
            raise RuntimeError(f"Unexpected I/O during replay: {blocked}")
        return result


if __name__ == "__main__":
    sys.exit(main())
