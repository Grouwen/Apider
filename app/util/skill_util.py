import re
from pathlib import Path
from typing import Dict, List, Optional

from app.common.constants import SKILLS_DIR_PATH

# skills/ 下的一级目录是一个技能，入口文件固定为 SKILL.md（agent-skill 约定：frontmatter 只写 name / description）
SKILL_ENTRY_FILE = "SKILL.md"

_FRONT_NAME = re.compile(r"^name:\s*(.+?)\s*$")
_FRONT_DESC = re.compile(r"^description:\s*(.+?)\s*$")


def _parse_frontmatter(skill_file: Path) -> Optional[Dict[str, str]]:
    """解析 SKILL.md 头部的 frontmatter（--- 包围的 name / description），格式不对返回 None"""
    try:
        text = skill_file.read_text(encoding="utf-8")
    except OSError:
        return None
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end < 0:
        return None

    meta: Dict[str, str] = {}
    for line in text[3:end].split("\n"):
        line = line.strip()
        name_match = _FRONT_NAME.match(line)
        if name_match:
            meta["name"] = name_match.group(1)
            continue
        desc_match = _FRONT_DESC.match(line)
        if desc_match:
            meta["description"] = desc_match.group(1)

    if not meta.get("name"):
        return None
    meta.setdefault("description", "")
    return meta


def list_skills(space_dir: Path = SKILLS_DIR_PATH) -> List[Dict[str, str]]:
    """扫描 skills/ 下的技能目录，返回各技能的 name / description / dir（相对目录名）"""
    skills = []
    if not space_dir.is_dir():
        return skills
    for skill_dir in sorted(p for p in space_dir.iterdir() if p.is_dir()):
        meta = _parse_frontmatter(skill_dir / SKILL_ENTRY_FILE)
        if meta:
            meta["dir"] = skill_dir.name
            skills.append(meta)
    return skills


def build_skill_index_text(space_dir: Path = SKILLS_DIR_PATH) -> str:
    """生成注入系统提示词的技能索引（Agent 据此决定何时用 read_skill 读哪个文件）"""
    skills = list_skills(space_dir)
    if not skills:
        return "（skills/ 目录下暂无技能）"
    lines = []
    for idx, skill in enumerate(skills, start=1):
        lines.append(f'{idx}. **{skill["name"]}**：{skill["description"]}')
        lines.append(f'   入口：`read_skill("{skill["dir"]}/{SKILL_ENTRY_FILE}")`')
    return "\n".join(lines)


def resolve_skill_file(file_path: str, space_dir: Path = SKILLS_DIR_PATH) -> Path:
    """把传入路径解析为 skills/ 目录内的 .md 文件；越界、非 .md、不存在都直接拒绝"""
    if not file_path or not file_path.strip():
        raise ValueError("path 不能为空")

    base_dir = space_dir.resolve()
    raw_path = Path(file_path.strip())
    candidate = raw_path.resolve() if raw_path.is_absolute() else (base_dir / raw_path).resolve()

    try:
        candidate.relative_to(base_dir)
    except ValueError as exc:
        raise ValueError(f"只允许读取 skills 目录下的文件: {file_path}") from exc

    if candidate.suffix.lower() != ".md":
        raise ValueError(f"只允许读取 .md 文件（其他格式一律拒绝）: {file_path}")

    if not candidate.is_file():
        raise FileNotFoundError(f"未找到技能文件: {file_path}")

    return candidate
