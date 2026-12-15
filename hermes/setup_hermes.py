"""
Connect the real Nous Research Hermes Agent to Trader Pro (run by setup_hermes_agent.bat).

* brain: LongCat 2.5 via LongCat's OpenAI-compatible endpoint (named custom provider)
* tools: the Trader Pro MCP server (hermes/trader_pro_mcp.py) -> specialist subagents + committee
* key:   copies LONGCAT_API_KEY from Trader Pro's .env into Hermes' .env (never printed)
Makes a backup of config.yaml before changing it.
"""

import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def hermes_home() -> Path:
    if os.getenv("HERMES_HOME"):
        return Path(os.environ["HERMES_HOME"])
    local = Path(os.getenv("LOCALAPPDATA", "")) / "hermes"
    if os.name == "nt" and local.exists():
        return local
    return Path.home() / ".hermes"


def read_env(p: Path) -> dict:
    out = {}
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.split("#")[0].strip()
    return out


def main() -> int:
    home = hermes_home()
    home.mkdir(parents=True, exist_ok=True)
    print(f"Hermes home: {home}")

    key = read_env(ROOT / ".env").get("LONGCAT_API_KEY", "")
    if not key:
        print("ERROR: LONGCAT_API_KEY is empty in D:\\trader pro\\.env — add it first.")
        return 1
    henv = home / ".env"
    existing = read_env(henv)
    if existing.get("LONGCAT_API_KEY") != key:
        lines = [l for l in (henv.read_text(encoding="utf-8").splitlines() if henv.exists() else [])
                 if not l.startswith("LONGCAT_API_KEY=")]
        lines.append(f"LONGCAT_API_KEY={key}")
        henv.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"LongCat key copied into {henv}")

    cfg_path = home / "config.yaml"
    cfg = {}
    if cfg_path.exists():
        shutil.copy(cfg_path, cfg_path.with_suffix(f".backup-{datetime.now():%Y%m%d-%H%M%S}.yaml"))
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    providers = [p for p in cfg.get("custom_providers") or [] if p.get("name") != "longcat-api"]
    providers.append({"name": "longcat-api", "base_url": "https://api.longcat.chat/openai/v1",
                      "key_env": "LONGCAT_API_KEY", "api_mode": "chat_completions"})
    cfg["custom_providers"] = providers
    model = cfg.get("model") or {}
    model.update({"provider": "custom:longcat-api", "default": "LongCat-2.5",
                  "base_url": "https://api.longcat.chat/openai/v1", "api_key": "${LONGCAT_API_KEY}",
                  "context_length": 1000000})
    cfg["model"] = model

    py = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    servers = cfg.get("mcp_servers") or {}
    servers["trader-pro"] = {"command": str(py), "args": [str(ROOT / "hermes" / "trader_pro_mcp.py")],
                             "env": {"TRADER_PRO_API": "http://127.0.0.1:8000/api/v1"},
                             "timeout": 900, "enabled": True}
    cfg["mcp_servers"] = servers

    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"Updated {cfg_path}: brain = LongCat-2.5, MCP server 'trader-pro' (18 tools).")

    soul = ROOT / "hermes" / "SOUL.md"
    if soul.exists():
        shutil.copy(soul, home / "SOUL.md")
        print(f"Installed Hermes persona: {home / 'SOUL.md'}")
    print("\nDone. Start the Trader Pro API (start_api.bat), then run start_hermes.bat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
