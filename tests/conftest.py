import os
import sys
import tempfile
from pathlib import Path

# Isola os testes: nenhuma chamada real a APIs, dados em pasta temporária.
for var in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GOOGLE_FACTCHECK_API_KEY"):
    os.environ[var] = ""
os.environ["TTS_ENABLED"] = "0"
os.environ["DEMO_MODE"] = "0"
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="confere-test-")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
