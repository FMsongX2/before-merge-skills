_USAGE = "One unpacked skill directory or one Markdown file for a text-only review."


def _evaluate(args):
    if args.demo or args.fixed:
        name = "fixed.txt" if args.fixed else "after.txt"
        yield from inspect_text("SKILL.md", _read(_EXAMPLES / name))
        return
    if len(args.inputs) != 1:
        raise ValueError(_USAGE)
    root = args.inputs[0]
    mode = root.lstat().st_mode
    if _stat.S_ISREG(mode):
        if root.suffix.lower() not in (".md", ".txt"):
            raise ValueError("Expected a Markdown or text document.")
        yield from inspect_text(root.name, _read(root))
        return
    if not _stat.S_ISDIR(mode):
        raise ValueError("Review a real directory or regular file, not a symlink or device.")
    if not _stat.S_ISREG((root / "SKILL.md").lstat().st_mode):
        raise ValueError("Expected a regular SKILL.md in the requested directory.")
    pending = [root]
    remaining = 256
    budget = 8 * 1024 * 1024
    while pending:
        directory = pending.pop()
        if not _stat.S_ISDIR(directory.lstat().st_mode):
            raise ValueError("Directory changed during review. Use a stable copy.")
        entries = []
        with _os.scandir(directory) as listing:
            for entry in listing:
                remaining -= 1
                if remaining < 0:
                    raise ValueError("Review limit exceeded: 256 directory entries.")
                entries.append(_Path(entry.path))
        for path in sorted(entries):
            relative = path.relative_to(root)
            label = relative.as_posix()
            info = path.lstat()
            if path.name.startswith("."):
                yield "hidden-entry", label, "Hidden entry not opened. Review its purpose separately."
            elif _stat.S_ISDIR(info.st_mode):
                if len(relative.parts) > 8:
                    raise ValueError("Review limit exceeded: eight directory levels.")
                pending.append(path)
            elif not _stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                yield "linked-or-special", label, "Link, device or other non-ordinary file not opened."
            elif info.st_size > _LIMIT:
                yield "large-file", label, "File exceeds 2 MiB and was not opened."
            else:
                budget -= info.st_size
                if budget < 0:
                    raise ValueError("Review limit exceeded: 8 MiB of regular files.")
                if info.st_mode & 0o111:
                    yield "executable", label, "File has executable permissions. Inspect it before use."
                try:
                    text = _read(path)
                except (UnicodeError, ValueError):
                    yield "unreadable-content", label, "Not ordinary UTF-8 text. Review outside the agent."
                    continue
                yield from inspect_text(label, text)


if __name__ == "__main__":
    raise SystemExit(_main())
