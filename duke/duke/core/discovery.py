# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Repository discovery (Part VI 6.1).

Inspects authorized repositories: languages, frameworks, build systems,
entry points, dependencies, service boundaries, public interfaces, tests,
security-sensitive components, configuration, deployment assumptions.
Read-only. Distinguishes observed facts only (inference lives in
architecture.py with confidence levels).
"""
from __future__ import annotations

import json
import os
import subprocess

LANG_BY_EXT = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".java": "Java", ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP",
    ".c": "C", ".h": "C", ".cpp": "C++", ".cs": "C#", ".sh": "Shell",
    ".sql": "SQL", ".html": "HTML", ".css": "CSS",
}
BUILD_FILES = {
    "pom.xml": "Maven", "build.gradle": "Gradle", "build.gradle.kts": "Gradle",
    "package.json": "npm", "Cargo.toml": "Cargo", "go.mod": "Go modules",
    "requirements.txt": "pip", "pyproject.toml": "Python (pyproject)",
    "setup.py": "Python (setuptools)", "Makefile": "Make", "Dockerfile": "Docker",
    "docker-compose.yml": "Docker Compose", "docker-compose.yaml": "Docker Compose",
}
FRAMEWORK_HINTS = {
    "fastapi": "FastAPI", "flask": "Flask", "django": "Django",
    "express": "Express", "react": "React", "next": "Next.js",
    "spring-boot": "Spring Boot", "junit": "JUnit", "pytest": "pytest",
}
SENSITIVE_NAMES = {"secret", "credential", "password", "token", "private_key",
                   ".env", "id_rsa", "key.pem"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist",
             "build", "target", ".next", ".duke"}


def _walk(root: str, max_files: int = 20000):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            yield p
            max_files -= 1
            if max_files <= 0:
                return


def discover(root: str) -> dict:
    root = os.path.realpath(root)
    if not os.path.isdir(root):
        raise ValueError(f"not a directory: {root}")
    languages: dict[str, int] = {}
    build_systems: list[str] = []
    entry_points: list[str] = []
    dependencies: list[str] = []
    test_files: list[str] = []
    sensitive: list[str] = []
    config_files: list[str] = []
    deploy_files: list[str] = []
    api_specs: list[str] = []
    total_files = 0
    total_bytes = 0

    for path in _walk(root):
        rel = os.path.relpath(path, root)
        total_files += 1
        try:
            total_bytes += os.path.getsize(path)
        except OSError:
            pass
        ext = os.path.splitext(path)[1].lower()
        if ext in LANG_BY_EXT:
            languages[LANG_BY_EXT[ext]] = languages.get(LANG_BY_EXT[ext], 0) + 1
        base = os.path.basename(path)
        if base in BUILD_FILES and BUILD_FILES[base] not in build_systems:
            build_systems.append(BUILD_FILES[base])
        if base in ("main.py", "__main__.py", "index.js", "index.ts", "main.go",
                    "main.rs", "app.py", "server.py", "manage.py"):
            entry_points.append(rel)
        low = base.lower()
        if any(s in low for s in SENSITIVE_NAMES):
            sensitive.append(rel)
        if low.startswith("test_") or low.endswith("_test.py") or ".test." in low \
                or low.endswith("_test.go") or "/tests/" in ("/" + rel.replace(os.sep, "/")):
            test_files.append(rel)
        if ext in (".yml", ".yaml", ".toml", ".ini", ".cfg") or low.startswith(".env"):
            config_files.append(rel)
        if base.startswith("Dockerfile") or base in ("docker-compose.yml",
                                                     "docker-compose.yaml") \
                or rel.startswith("k8s") or "kubernetes" in rel:
            deploy_files.append(rel)
        if low in ("openapi.json", "openapi.yaml", "openapi.yml", "swagger.json",
                   "swagger.yaml") or low.endswith(".proto") or low.endswith(".graphql"):
            api_specs.append(rel)
        # dependency extraction from common manifests (observed facts)
        if base == "requirements.txt":
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#"):
                            dependencies.append(line.split("=")[0].split(">")[0]
                                                .split("<")[0].strip())
            except OSError:
                pass
        if base == "package.json":
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    data = json.load(f)
                for section in ("dependencies", "devDependencies"):
                    for name in (data.get(section) or {}):
                        dependencies.append(f"npm:{name}")
            except Exception:
                pass

    frameworks = sorted({fw for dep in dependencies
                         for key, fw in FRAMEWORK_HINTS.items()
                         if key in dep.lower()})
    git = {"is_repo": os.path.isdir(os.path.join(root, ".git"))}
    if git["is_repo"]:
        try:
            out = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"],
                                 capture_output=True, text=True, timeout=10)
            if out.returncode == 0:
                git["head"] = out.stdout.strip()
            out = subprocess.run(["git", "-C", root, "status", "--porcelain"],
                                 capture_output=True, text=True, timeout=10)
            if out.returncode == 0:
                git["dirty_files"] = len([l for l in out.stdout.splitlines() if l.strip()])
        except Exception:
            pass

    return {
        "root": root, "total_files": total_files, "total_bytes": total_bytes,
        "languages": languages, "build_systems": build_systems,
        "frameworks": frameworks, "entry_points": sorted(entry_points),
        "dependencies": sorted(set(dependencies)),
        "test_files": sorted(test_files), "test_file_count": len(test_files),
        "security_sensitive_files": sorted(sensitive),
        "config_files": sorted(config_files)[:100],
        "deployment_files": sorted(deploy_files),
        "api_specs": sorted(api_specs), "git": git,
        "observed_only": True,
    }
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
