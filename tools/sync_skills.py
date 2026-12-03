#!/usr/bin/env python3
"""Maintain portable skills in three vendor discovery paths."""
from pathlib import Path
import shutil
root = Path(__file__).resolve().parents[1]
src = root / '.agents/skills'
for dest in (root / '.claude/skills', root / '.ai/skills'):
    for skill in src.iterdir():
        if not skill.is_dir():
            continue
        d = dest / skill.name
        d.mkdir(parents=True, exist_ok=True)
        for p in skill.glob('*'):
            if p.is_file():
                shutil.copy2(p, d / p.name)
print('Mirrored portable skills to .claude/skills and .ai/skills')
