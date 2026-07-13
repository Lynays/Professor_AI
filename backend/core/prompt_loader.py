from pathlib import Path


PROMPT_DIR = Path(__file__).parent.parent / "prompts"


class PromptLoader:

    @staticmethod
    def load(filename: str) -> str:

        file = PROMPT_DIR / filename

        if not file.exists():
            raise FileNotFoundError(file)

        return file.read_text(
            encoding="utf-8"
        )