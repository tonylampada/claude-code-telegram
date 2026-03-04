"""Skills management for progressive disclosure commands.

Loads skill markdown files from ~/.claude/skills/ and <project>/.claude/skills/
and provides them as system prompt injections when invoked as slash commands.

Supports two file patterns:
- Direct: skills/refactor.md → /refactor
- Directory: skills/refactor/SKILL.md → /refactor

Project skills override global skills with the same name.
"""

from pathlib import Path
from typing import Dict, Optional

import structlog

logger = structlog.get_logger()


class SkillsManager:
    """Manage skill loading and resolution."""

    def __init__(self) -> None:
        """Initialize skills manager."""
        self._cache: Dict[str, Dict[str, str]] = {}

    def load_skills(self, working_directory: Path) -> Dict[str, str]:
        """Load skills from global and project directories.

        Skills are loaded from:
        1. ~/.claude/skills/ (global, lower priority)
        2. <working_directory>/.claude/skills/ (project, higher priority)

        Project skills override global skills with the same name.

        Args:
            working_directory: Current working directory for project skills

        Returns:
            Dict mapping command name to skill content
        """
        key = str(working_directory)
        if key in self._cache:
            return self._cache[key]

        skills: Dict[str, str] = {}

        # 1. Global skills (lower priority)
        global_dir = Path.home() / ".claude" / "skills"
        if global_dir.exists() and global_dir.is_dir():
            self._load_from_dir(global_dir, skills, "global")

        # 2. Project skills (higher priority, overrides global)
        project_dir = Path(working_directory) / ".claude" / "skills"
        if project_dir.exists() and project_dir.is_dir():
            self._load_from_dir(project_dir, skills, "project")

        self._cache[key] = skills
        logger.info(
            "Loaded skills",
            count=len(skills),
            commands=list(skills.keys()),
            working_directory=str(working_directory),
        )
        return skills

    def _load_from_dir(
        self, skills_dir: Path, skills: Dict[str, str], source: str
    ) -> None:
        """Load skills from a directory.

        Supports two patterns:
        - Direct .md files: skills/refactor.md
        - Directory with SKILL.md: skills/refactor/SKILL.md

        Args:
            skills_dir: Directory to load from
            skills: Dict to populate (mutated in place)
            source: Label for logging (global/project)
        """
        try:
            # Pattern 1: Direct .md files
            for md_file in sorted(skills_dir.glob("*.md")):
                skill_name = md_file.stem
                try:
                    content = md_file.read_text(encoding="utf-8").strip()
                    if content:
                        skills[skill_name] = content
                        logger.debug(
                            "Loaded skill",
                            name=skill_name,
                            source=source,
                            path=str(md_file),
                        )
                except Exception as e:
                    logger.warning(
                        "Failed to load skill",
                        name=skill_name,
                        source=source,
                        error=str(e),
                    )

            # Pattern 2: Subdirectories with SKILL.md
            for subdir in sorted(skills_dir.iterdir()):
                if not subdir.is_dir():
                    continue
                skill_file = subdir / "SKILL.md"
                if skill_file.exists():
                    skill_name = subdir.name
                    try:
                        content = skill_file.read_text(encoding="utf-8").strip()
                        if content:
                            skills[skill_name] = content
                            logger.debug(
                                "Loaded skill",
                                name=skill_name,
                                source=source,
                                path=str(skill_file),
                            )
                    except Exception as e:
                        logger.warning(
                            "Failed to load skill",
                            name=skill_name,
                            source=source,
                            error=str(e),
                        )
        except Exception as e:
            logger.warning(
                "Failed to scan skills directory",
                skills_dir=str(skills_dir),
                source=source,
                error=str(e),
            )

    def get_skill(self, name: str, working_directory: Path) -> Optional[str]:
        """Get skill content by name.

        Args:
            name: Skill command name (without leading slash)
            working_directory: Current working directory

        Returns:
            Skill content or None if not found
        """
        return self.load_skills(working_directory).get(name)

    def list_skills(self, working_directory: Path) -> Dict[str, str]:
        """List all available skills with short descriptions.

        Extracts the first meaningful line of each skill as its description.

        Returns:
            Dict mapping skill name to description string
        """
        result: Dict[str, str] = {}
        for name, content in self.load_skills(working_directory).items():
            desc = ""
            for line in content.splitlines():
                s = line.strip()
                if s.startswith("# "):
                    desc = s[2:].strip()
                    break
                elif s and not s.startswith("#"):
                    desc = s[:100]
                    break
            result[name] = desc or "(no description)"
        return result

    def clear_cache(self) -> None:
        """Clear the skills cache. Called on /new and /repo."""
        self._cache.clear()
