"""Data-driven registry of project-generated directories.

The registry deliberately describes *evidence* required before a directory is
considered reclaimable.  A new ecosystem should normally be one
``TargetSpec`` row plus an existing marker kind, rather than a new scanner
branch.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .platform_utils import is_symlink_or_reparse

# Risk tiers describe the cost of removing a target, not whether DevSweep is
# allowed to remove it.  Every tier still needs marker evidence.
RISK_SAFE = "safe"            # disposable cache, rebuilt automatically
RISK_REVIEW = "review"        # build output; rebuilt by the project's build
RISK_EXPENSIVE = "expensive"  # dependencies; needs a reinstall/download
RISK_TIERS = (RISK_SAFE, RISK_REVIEW, RISK_EXPENSIVE)


@dataclass(frozen=True)
class TargetSpec:
    """A directory name, the marker evidence it needs, and what removal costs."""

    type: str
    directory: str
    marker: str
    description: str
    ecosystem: str
    risk: str
    regenerate: str


# Human-readable description of what each marker rule checked.
MARKER_EVIDENCE: dict[str, tuple[str, ...]] = {
    "package_json_parent": ("package.json next to the directory",),
    "package_json_gitignored": ("package.json next to the directory", "directory is ignored by the project's .gitignore"),
    "pyvenv_cfg": ("pyvenv.cfg inside the directory",),
    "python_project": ("Python project marker (pyproject.toml, setup.py, requirements.txt or .py files) nearby",),
    "cargo_manifest": ("Cargo.toml next to the directory",),
    "maven_manifest": ("pom.xml next to the directory",),
    "gradle_manifest": ("Gradle build script next to the directory",),
    "composer_gitignored": ("composer.json next to the directory", "directory is ignored by the project's .gitignore"),
    "go_vendor_gitignored": ("go.mod next to the directory", "vendor/modules.txt inside", "directory is ignored by the project's .gitignore"),
    "terraform_files": (".tf files next to the directory",),
    "dotnet_gitignored": (".csproj or .sln next to the directory", "directory is ignored by the project's .gitignore"),
    "dart_manifest": ("pubspec.yaml next to the directory",),
}


def _spec(type_: str, directory: str, marker: str, description: str, ecosystem: str, risk: str, regenerate: str) -> TargetSpec:
    if risk not in RISK_TIERS:
        raise ValueError(f"unknown risk tier: {risk}")
    if marker not in MARKER_EVIDENCE:
        raise ValueError(f"marker has no evidence description: {marker}")
    return TargetSpec(type_, directory, marker, description, ecosystem, risk, regenerate)


# Keep this table ordered from specific ecosystems to generic names.  The
# scanner never descends into a detected target, so a nested target cannot
# replace its already-detected parent.
TARGET_REGISTRY: tuple[TargetSpec, ...] = (
    _spec("node_modules", "node_modules", "package_json_parent", "Node dependencies", "javascript", RISK_EXPENSIVE, "npm/pnpm/yarn install"),
    _spec("next", ".next", "package_json_parent", "Next.js build output", "javascript", RISK_SAFE, "next build / next dev"),
    _spec("nuxt", ".nuxt", "package_json_parent", "Nuxt build output", "javascript", RISK_SAFE, "nuxt build / nuxt dev"),
    _spec("svelte-kit", ".svelte-kit", "package_json_parent", "SvelteKit build output", "javascript", RISK_SAFE, "vite build / vite dev"),
    _spec("dist", "dist", "package_json_gitignored", "JavaScript distribution output", "javascript", RISK_REVIEW, "the project's build script"),
    _spec("venv", "venv", "pyvenv_cfg", "Python virtual environment", "python", RISK_EXPENSIVE, "recreate the venv and reinstall dependencies"),
    _spec("venv", ".venv", "pyvenv_cfg", "Python virtual environment", "python", RISK_EXPENSIVE, "recreate the venv and reinstall dependencies"),
    _spec("venv", "env", "pyvenv_cfg", "Python virtual environment", "python", RISK_EXPENSIVE, "recreate the venv and reinstall dependencies"),
    _spec("python-cache", "__pycache__", "python_project", "Python bytecode cache", "python", RISK_SAFE, "recreated automatically on import"),
    _spec("python-cache", ".pytest_cache", "python_project", "pytest cache", "python", RISK_SAFE, "recreated by the next pytest run"),
    _spec("python-cache", ".mypy_cache", "python_project", "mypy cache", "python", RISK_SAFE, "recreated by the next mypy run"),
    _spec("python-cache", ".ruff_cache", "python_project", "Ruff cache", "python", RISK_SAFE, "recreated by the next ruff run"),
    _spec("python-cache", ".tox", "python_project", "tox environment", "python", RISK_REVIEW, "recreated by the next tox run"),
    _spec("cargo-target", "target", "cargo_manifest", "Cargo build output", "rust", RISK_REVIEW, "cargo build"),
    _spec("maven-target", "target", "maven_manifest", "Maven build output", "java", RISK_REVIEW, "mvn package"),
    _spec("gradle-build", "build", "gradle_manifest", "Gradle build output", "java", RISK_REVIEW, "gradle build"),
    _spec("gradle-cache", ".gradle", "gradle_manifest", "Project Gradle cache", "java", RISK_SAFE, "recreated by the next Gradle run"),
    _spec("composer-vendor", "vendor", "composer_gitignored", "Composer dependencies", "php", RISK_EXPENSIVE, "composer install"),
    _spec("go-vendor", "vendor", "go_vendor_gitignored", "Go vendored dependencies", "go", RISK_EXPENSIVE, "go mod vendor"),
    _spec("terraform", ".terraform", "terraform_files", "Terraform working data", "terraform", RISK_REVIEW, "terraform init"),
    _spec("dotnet-bin", "bin", "dotnet_gitignored", ".NET build output", "dotnet", RISK_REVIEW, "dotnet build"),
    _spec("dotnet-obj", "obj", "dotnet_gitignored", ".NET intermediate output", "dotnet", RISK_REVIEW, "dotnet restore / dotnet build"),
    _spec("dart-tool", ".dart_tool", "dart_manifest", "Dart tool data", "dart", RISK_SAFE, "dart pub get"),
    _spec("dart-build", "build", "dart_manifest", "Dart build output", "dart", RISK_REVIEW, "flutter build / dart compile"),
)


def evidence_for(spec: TargetSpec) -> tuple[str, ...]:
    """Return the checks that matched for *spec*, for display in reports."""

    return MARKER_EVIDENCE[spec.marker]


def specs_for_directory(name: str) -> tuple[TargetSpec, ...]:
    """Return registry entries that can apply to *name*.

    Uses case-insensitive comparison on Windows to match the scanner's
    ``_name_equal`` behavior.
    """
    if os.name == "nt":
        folded = name.casefold()
        return tuple(spec for spec in TARGET_REGISTRY if spec.directory.casefold() == folded)
    return tuple(spec for spec in TARGET_REGISTRY if spec.directory == name)


def _has_any(path: Path, names: Iterable[str]) -> bool:
    return any(_is_regular_file(path / name) for name in names)


def _has_python_marker(project: Path) -> bool:
    if _has_any(project, ("pyproject.toml", "setup.py", "requirements.txt")):
        return True
    try:
        return any(
            _is_regular_file(entry) and entry.suffix.lower() == ".py"
            for entry in project.iterdir()
        )
    except (OSError, PermissionError):
        return False


def _nearby_python_marker(project: Path) -> bool:
    current = project
    for _ in range(4):
        if _has_python_marker(current):
            return True
        if current.parent == current:
            break
        current = current.parent
    return False


def marker_matches(spec: TargetSpec, target: Path, project: Path) -> bool:
    """Check the conservative marker rule for one registry entry."""

    marker = spec.marker
    if marker == "package_json_parent":
        return _is_regular_file(project / "package.json")
    if marker == "package_json_gitignored":
        return _is_regular_file(project / "package.json") and _gitignored(project, target)
    if marker == "pyvenv_cfg":
        return _is_regular_file(target / "pyvenv.cfg")
    if marker == "python_project":
        return _nearby_python_marker(project)
    if marker == "cargo_manifest":
        return _is_regular_file(project / "Cargo.toml")
    if marker == "maven_manifest":
        return _is_regular_file(project / "pom.xml")
    if marker == "gradle_manifest":
        return _has_any(project, ("build.gradle", "build.gradle.kts", "settings.gradle"))
    if marker == "composer_gitignored":
        return _is_regular_file(project / "composer.json") and _gitignored(project, target)
    if marker == "go_vendor_gitignored":
        return _is_regular_file(project / "go.mod") and _is_regular_file(target / "modules.txt") and _gitignored(project, target)
    if marker == "terraform_files":
        return _has_extension(project, ".tf")
    if marker == "dotnet_gitignored":
        return _has_extension(project, ".csproj", ".sln") and _gitignored(project, target)
    if marker == "dart_manifest":
        return _is_regular_file(project / "pubspec.yaml")
    return False


def _has_extension(project: Path, *suffixes: str) -> bool:
    try:
        return any(_is_regular_file(entry) and entry.suffix.lower() in suffixes for entry in project.iterdir())
    except (OSError, PermissionError):
        return False


def _is_regular_file(path: Path) -> bool:
    try:
        return path.is_file() and not is_symlink_or_reparse(path)
    except OSError:
        return False


def _gitignored(project: Path, target: Path) -> bool:
    # Imported lazily to keep the registry usable by itself and to avoid an
    # import cycle when ignore.py uses the registry's directory names.
    try:
        from .ignore import is_ignored

        return is_ignored(target, project)
    except (OSError, PermissionError):
        return False
