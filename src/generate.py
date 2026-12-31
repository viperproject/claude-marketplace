# /// script
# requires-python = ">=3.10"
# dependencies = ["jinja2>=3", "pyyaml>=6"]
# ///
"""Build every plugin under `plugins/` from the sources in `src/`.

For every `frontends/<name>.yaml`, `plugins/<name>/` is rebuilt from scratch:
- each `templates/**/*.jinja` file is rendered with that YAML as context and
  written to the same relative path, dropping the `.jinja` suffix;
- each file under `files/<name>/` is copied verbatim to the same relative path.

Both trees mirror the plugin root (e.g. `templates/skills/x/SKILL.md.jinja`
becomes `plugins/<name>/skills/x/SKILL.md`).

Run from anywhere: `uv run src/generate.py`
"""

import shutil
import sys
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, UndefinedError

HERE = Path(__file__).resolve().parent
TEMPLATES_DIR = HERE / "templates"
FILES_DIR = HERE / "files"
FRONTENDS_DIR = HERE / "frontends"
PLUGINS_DIR = HERE.parent / "plugins"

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

        out_root = PLUGINS_DIR / name
        shutil.rmtree(out_root, ignore_errors=True)  # plugins/ is fully generated
        rendered_paths = set()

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
            rendered_paths.add(out_path)
            print(f"{name}: {out_path.relative_to(PLUGINS_DIR.parent)}")

        files_root = FILES_DIR / name
        for src_path in sorted(files_root.rglob("*")):
            if not src_path.is_file():
                continue

            out_path = out_root / src_path.relative_to(files_root)
            if out_path in rendered_paths:
                print(f"ERROR {name}: {out_path.relative_to(out_root)} is both a "
                      f"template and a file; the file wins", file=sys.stderr)
                failed = True

            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, out_path)
            print(f"{name}: {out_path.relative_to(PLUGINS_DIR.parent)}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
