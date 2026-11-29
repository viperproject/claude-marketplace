# /// script
# requires-python = ">=3.10"
# dependencies = ["jinja2>=3", "pyyaml>=6"]
# ///
"""Render the skill templates into each frontend plugin.

For every `frontends/<name>.yaml`, each `templates/**/*.jinja` file is rendered
with that YAML as context and written to `plugins/<name>/skills/`, mirroring the
directory structure of `templates/` and dropping the `.jinja` suffix.

Run from anywhere: `uv run src/skill-templates/generate.py`
"""

import sys
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, UndefinedError

HERE = Path(__file__).resolve().parent
TEMPLATES_DIR = HERE / "templates"
FRONTENDS_DIR = HERE / "frontends"
PLUGINS_DIR = HERE.parent.parent / "plugins"

env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
    undefined=StrictUndefined,  # fail loudly if a frontend config misses a variable
)


def load_context(config_path: Path) -> dict:
    context = yaml.safe_load(config_path.read_text()) or {}

    if not isinstance(context, dict):
        raise ValueError("must contain a YAML mapping")

    return context


def main() -> int:
    templates = sorted(TEMPLATES_DIR.rglob("*.jinja"))
    failed = False

    for config_path in sorted(FRONTENDS_DIR.glob("*.yaml")):
        name = config_path.stem

        try:
            context = load_context(config_path)
        except (yaml.YAMLError, ValueError) as e:
            print(f"SKIP {config_path.name}: invalid config: {e}", file=sys.stderr)
            failed = True
            continue

        out_root = PLUGINS_DIR / name / "skills"

        for template_path in templates:
            rel = template_path.relative_to(TEMPLATES_DIR)
            try:
                rendered = env.get_template(rel.as_posix()).render(**context)
            except UndefinedError as e:
                print(f"SKIP {config_path.name}: {rel}: {e.message}", file=sys.stderr)
                failed = True
                continue  # move on to the next template (same config)

            out_path = out_root / rel.with_suffix("")  # strip ".jinja"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(rendered)
            print(f"{name}: {out_path.relative_to(PLUGINS_DIR.parent)}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
