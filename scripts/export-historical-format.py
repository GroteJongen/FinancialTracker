import base64
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = [{"path": str(path.relative_to(root)), "content": path.read_text()} for path in sorted((root / "backend").rglob("*.py")) if ".venv" not in path.parts]
print("HISTORICAL_FORMAT:" + base64.b64encode(json.dumps(files).encode()).decode())
