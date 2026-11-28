import base64
import json
from pathlib import Path

root = Path.cwd()
files = [{"path": "backend/" + str(path.relative_to(root)), "content": path.read_text()} for path in sorted(root.rglob("*.py")) if ".venv" not in path.parts]
print("VALUES_FORMAT:" + base64.b64encode(json.dumps(files).encode()).decode())
