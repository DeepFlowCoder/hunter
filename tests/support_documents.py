"""Helpers and fixtures of test_documents.py that other test files share; imported from here, never from the test file."""
from pathlib import Path
import pytest
from tooling import applications as a
from tests.support_discover import TODAY
from tests.support_applications import row, saved_row


@pytest.fixture
def prepared(env):
    variants = Path(a.VARIANTS_DIR)
    variants.mkdir(parents=True)
    (variants / "AI-Builder.md").write_text("# Synthetic CV\n\nBuilt synthetic evaluation tools.\n")
    r = row(env)
    result = {"cv_variant": "AI-Builder", "profile": "ai-fde", "lane": "ai-deployment"}
    a.prepare(r, result, TODAY)
    return env, saved_row(env, r), result
