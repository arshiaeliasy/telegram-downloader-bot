"""بررسی ایستا: نامهایی که در هیچ اسکوپی تعریف نشدهاند.

هر تابع یک اسکوپ است و اسکوپ فرزند، اسکوپ والد را ارث میبرد. این ابزار
همان دسته باگی را میگیرد که روی سرور با NameError ظاهر شد
(``settings.cookies_path_for(platform)`` بدون تعریف ``platform``).

اجرا:  python tests/check_undefined_names.py [مسیر ...]
"""
from __future__ import annotations

import ast
import builtins
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILTINS = set(dir(builtins)) | {
    "__file__",
    "__name__",
    "__doc__",
    "__package__",
    "self",
    "cls",
}


def _params(args: ast.arguments) -> set[str]:
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    if args.vararg:
        names.add(args.vararg.arg)
    if args.kwarg:
        names.add(args.kwarg.arg)
    return names


class ScopeCollector:
    """نامهای همین اسکوپ را جمع میکند و وارد اسکوپهای فرزند نمیشود."""

    def __init__(self) -> None:
        self.loads: list[tuple[str, int]] = []
        self.stores: set[str] = set()
        self.children: list[ast.stmt] = []

    # -- پیمایش دستی -----------------------------------------------------
    def walk(self, node: ast.AST) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self.stores.add(node.name)
            self.children.append(node)
            return
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            # لامبدا/کامپرهنشن اسکوپ جداگانه دارند: فوراً پاک میشوند
            self._scan_immediately(node)
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                self.loads.append((node.id, node.lineno))
            else:
                self.stores.add(node.id)
            return
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                self.stores.add((alias.asname or alias.name).split(".")[0])
            return
        if isinstance(node, ast.Global):
            self.stores.update(node.names)
            return
        if isinstance(node, ast.ExceptHandler):
            if node.name:
                self.stores.add(node.name)
            for stmt in node.body:
                self.walk(stmt)
            return
        for child in ast.iter_child_nodes(node):
            self.walk(child)

    def _scan_immediately(self, node: ast.AST) -> None:
        """نامهای لامبدا/کامپرهنشن.

        متغیر حلقه کامپرهنشن در پایتون ۳ اسکوپ مستقل دارد، ولی از نظر
        «تعریفنشده بودن» کافی است در همین اسکوپ ثبت شود.
        """
        if isinstance(node, ast.Lambda):
            self.stores.update(_params(node.args))
            for child in ast.walk(node.body):
                if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
                    self.loads.append((child.id, child.lineno))
            return
        for gen in node.generators:
            for target in ast.walk(gen.target):
                if isinstance(target, ast.Name):
                    self.stores.add(target.id)
            for child in ast.walk(gen.iter):
                if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
                    self.loads.append((child.id, child.lineno))
        for field, value in ast.iter_fields(node):
            if field == "generators":
                continue
            items = value if isinstance(value, list) else [value]
            for item in items:
                if isinstance(item, ast.AST):
                    for child in ast.walk(item):
                        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
                            self.loads.append((child.id, child.lineno))


def check_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    problems: list[str] = []

    def scope(body: list[ast.stmt], outer: set[str], label: str, params: set[str] | None = None) -> None:
        collector = ScopeCollector()
        for stmt in body:
            collector.walk(stmt)
        known = outer | collector.stores | (params or set()) | BUILTINS
        for name, lineno in collector.loads:
            if name not in known:
                problems.append(f"{path.name}:{lineno}: «{name}» در {label}() تعریف نشده")
        for child in collector.children:
            args = getattr(child, "args", None)
            scope(
                getattr(child, "body", []),
                known,
                child.name,
                _params(args) if isinstance(args, ast.arguments) else None,
            )

    scope(tree.body, set(), "<module>")
    return sorted(set(problems))


def main() -> int:
    targets: list[Path] = []
    for arg in sys.argv[1:] or ["bot", "main.py", "check_setup.py", "tests"]:
        p = ROOT / arg
        if p.is_dir():
            targets.extend(sorted(p.rglob("*.py")))
        elif p.exists():
            targets.append(p)

    total = 0
    for target in targets:
        if "venv" in target.parts or "__pycache__" in target.parts:
            continue
        try:
            found = check_file(target)
        except SyntaxError as exc:
            print(f"  [!] {target.name}: خطای سینتکس {exc}")
            total += 1
            continue
        for problem in found:
            print("  [!]", problem)
        total += len(found)

    print(f"\nبررسی شد: {len(targets)} فایل — {total} مورد")
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
