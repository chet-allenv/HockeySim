"""Dependency-free Python syntax check; does not verify imports or runtime behavior."""
import ast
from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = sorted((root / "backend").rglob("*.py")) + [Path(__file__).resolve()]
for path in files:
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
print(f"Python syntax passed: {len(files)} files (runtime dependencies not checked)")
