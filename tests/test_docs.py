"""Keep the README honest: every tool it names must exist, and the count must match."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "src" / "material_studio_mcp_server" / "tools"
README = ROOT / "README.md"
README_ZH = ROOT / "README.zh-CN.md"

MODULE_NAME = "material_studio_mcp_server"


def tool_names():
    text = "\n".join(p.read_text(encoding="utf-8") for p in TOOLS_DIR.glob("*.py"))
    declared = re.findall(r'@mcp\.tool\(name="(material_studio_[a-z0-9_]+)"\)', text)
    return sorted(set(declared))


def test_every_tool_is_declared_once():
    text = "\n".join(p.read_text(encoding="utf-8") for p in TOOLS_DIR.glob("*.py"))
    declared = re.findall(r'@mcp\.tool\(name="(material_studio_[a-z0-9_]+)"\)', text)
    assert len(declared) == len(set(declared)) == 24


def test_readme_names_only_existing_tools():
    readme = README.read_text(encoding="utf-8")
    mentioned = set(re.findall(r"material_studio_[a-z0-9_]+", readme)) - {MODULE_NAME}
    assert not (mentioned - set(tool_names()))


def test_readme_tool_count_matches_source():
    readme = README.read_text(encoding="utf-8")
    n = len(tool_names())
    assert f"## Tools ({n})" in readme, f"README should say '## Tools ({n})'"


def test_tool_names_fit_the_64_char_client_limit():
    budget = 64 - len("mcp__") - len("materials-studio-pro") - len("__")
    too_long = [n for n in tool_names() if len(n) > budget]
    assert not too_long, f"tool names too long: {too_long}"


def test_chinese_readme_mirrors_the_tool_list():
    """The translation must not invent tools or fall behind the count."""
    text = README_ZH.read_text(encoding="utf-8")
    mentioned = set(re.findall(r"material_studio_[a-z0-9_]+", text)) - {MODULE_NAME}
    assert not (mentioned - set(tool_names()))
    assert f"## 工具（{len(tool_names())} 个）" in text


def test_both_readmes_link_to_each_other():
    assert "[简体中文](README.zh-CN.md)" in README.read_text(encoding="utf-8")
    assert "[English](README.md)" in README_ZH.read_text(encoding="utf-8")
