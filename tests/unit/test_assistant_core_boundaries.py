from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_assistant_core_does_not_import_the_gemini_sdk() -> None:
    assistant_source = "\n".join(
        source.read_text(encoding="utf-8")
        for source in (PROJECT_ROOT / "app" / "assistant").glob("*.py")
    )

    assert "google.genai" not in assistant_source
    assert "app.llm.gemini" not in assistant_source
    assert "telegram" not in assistant_source.casefold()
