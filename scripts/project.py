"""Optional local index for ppt-studio. Python 3.9+, standard library only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def local(root, name):
    path = Path(name)
    require(name and not path.anchor and ".." not in path.parts, f"需要工程内相对路径：{name}")
    file = (root / path).resolve()
    require(root in file.parents and file.is_file(), f"文件缺失或不在工程内：{name}")
    return file


def digest(file):
    with file.open("rb") as stream:
        sha = hashlib.sha256()
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(part)
    return sha.hexdigest()


def save(index, data):
    with tempfile.NamedTemporaryFile(dir=index.parent, delete=False) as tmp:
        tmp.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    os.replace(tmp.name, index)


def init(root, index):
    root.mkdir(parents=True, exist_ok=True)
    require(not any(root.iterdir()), "请使用新的空目录，已有项目沿用原档案")
    for name in ["原始材料", "视觉", "资源", "页面", "整套"]:
        (root / name).mkdir()
    (root / "项目进度.md").write_text(
        f"# {root.name} · 项目进度\n\n新建项目。按本次需求记录当前页、已定、待定和下一步。\n",
        encoding="utf-8")
    (root / "讨论记录.md").write_text("# 讨论记录\n", encoding="utf-8")
    save(index, {"pages": [], "assets": {}})


def validate(root, data, files=False):
    ids = set()
    for key, asset in data["assets"].items():
        if files:
            require(digest(local(root, asset["file"])) == asset["sha256"],
                    f"{key} 文件内容发生变化，请核对版本")
    for page in data["pages"]:
        pid = page["id"]
        require(re.fullmatch(r"P[0-9]{3,}", pid) and pid not in ids, f"无效或重复页面：{pid}")
        ids.add(pid)
        approved = page.get("approved")
        for key in page["assets"] + (approved["assets"] if approved else []):
            require(key in data["assets"], f"{pid} 引用了未知资源 {key}")
        if files:
            local(root, f"页面/{pid}/页面.md")
            if approved:
                require(digest(local(root, approved["file"])) == approved["sha256"],
                        f"{pid} 定稿内容发生变化，请核对版本")


def snapshot(root, data, version):
    require(re.fullmatch(r"r[0-9]+", version), "整套版本示例：r001")
    folder = root / "整套" / version
    require(root in folder.resolve().parents, "整套目录不在工程内")
    file = folder / "工程清单.json"
    selected, missing, assets = [], [], {}
    for page in data["pages"]:
        approved = page.get("approved")
        if not approved:
            missing.append(page["id"])
            continue
        selected.append({"id": page["id"], "approved": approved})
        for key in approved["assets"]:
            assets[key] = data["assets"][key]
    require(selected, "暂无已验收单页")
    folder.mkdir(parents=True, exist_ok=True)
    with file.open("x", encoding="utf-8") as output:
        json.dump({"pages": selected, "assets": assets, "omitted": missing},
                  output, ensure_ascii=False, indent=2)
    print(file)


def run(args):
    root = Path(args.root).resolve()
    index = root / "工程清单.json"
    cmd = args.cmd
    if cmd == "init":
        init(root, index)
        print(index)
        return
    require(not index.is_symlink(), "请使用工程目录内的清单文件")
    data = json.loads(index.read_text(encoding="utf-8-sig"))
    validate(root, data, cmd in ("check", "snapshot", "pin"))
    pages, assets = data["pages"], data["assets"]
    if cmd == "snapshot":
        snapshot(root, data, args.version)
        return
    if hasattr(args, "page"):
        page = next((p for p in pages if p["id"] == args.page), None)
        require(page is not None, f"找不到页面 {args.page}")
    if cmd in ("order", "check"):
        for pos, p in enumerate(pages, 1):
            approved = p.get("approved")
            print(pos, p["id"], p["title"], approved["file"] if approved else "无定稿")
        if cmd == "check":
            print(f"清单核对完成，共 {len(pages)} 页，{len(assets)} 项资源")
        return
    if cmd == "add":
        pos = len(pages) + 1 if args.at is None else args.at
        require(1 <= pos <= len(pages) + 1, "插入页码超出范围")
        require(args.title.strip(), "标题不能为空")
        folder = (root / "页面").resolve()
        require(root in folder.parents and folder.is_dir(), "页面目录缺失或不在工程内")
        numbers = [int(p["id"][1:]) for p in pages]
        numbers += [int(f.name[1:]) for f in folder.iterdir() if re.fullmatch(r"P[0-9]+", f.name)]
        pid = f"P{max(numbers, default=0) + 1:03d}"
        (folder / pid).mkdir()
        (folder / pid / "页面.md").write_text(
            f"# {pid} · {args.title}\n\n## 内容与依据\n\n## 布局与素材位置\n\n## 版本、阶段和待办\n", encoding="utf-8")
        pages.insert(pos - 1, {"id": pid, "title": args.title, "assets": [], "approved": None})
        print(pid)
    elif cmd == "move":
        require(1 <= args.at <= len(pages), "目标页码超出范围")
        pages.remove(page)
        pages.insert(args.at - 1, page)
    elif cmd == "asset":
        require(args.key.strip() and args.key not in assets, "资源编号为空或已登记，请使用新版本编号")
        file = local(root, args.file)
        assets[args.key] = {"file": file.relative_to(root).as_posix(), "sha256": digest(file)}
    elif cmd in ("use", "refs"):
        require(args.key in assets, f"未登记资源 {args.key}")
        if cmd == "refs":
            for pos, p in enumerate(pages, 1):
                states = []
                if args.key in p["assets"]:
                    states.append("工作稿")
                if args.key in (p.get("approved") or {}).get("assets", []):
                    states.append("定稿")
                if states:
                    print(pos, p["id"], p["title"], "/".join(states))
            return
        links = page["assets"]
        if args.replace:
            require(args.replace in links, "本页未使用待替换资源")
            links.remove(args.replace)
        if args.key not in links:
            links.append(args.key)
    elif cmd == "pin":
        file = local(root, args.file)
        require(file.suffix.lower() == ".pptx" and (root / "页面" / args.page) in file.parents,
                "请指定该页目录内经用户验收的单页 PPTX")
        page["approved"] = {"file": file.relative_to(root).as_posix(),
                            "sha256": digest(file), "assets": list(page["assets"])}
    save(index, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", help="PPT 工程目录")
    commands = parser.add_subparsers(dest="cmd", required=True)
    for cmd in ("init", "order", "check"):
        commands.add_parser(cmd)
    commands.add_parser("snapshot").add_argument("version")
    add = commands.add_parser("add")
    add.add_argument("title")
    add.add_argument("--at", type=int)
    move = commands.add_parser("move")
    move.add_argument("page")
    move.add_argument("at", type=int)
    for cmd, fields in [("asset", ["key", "file"]), ("use", ["page", "key"]),
                        ("refs", ["key"]), ("pin", ["page", "file"])]:
        sub = commands.add_parser(cmd)
        for field in fields:
            sub.add_argument(field)
        if cmd == "use":
            sub.add_argument("--replace")
    try:
        run(parser.parse_args())
    except (ValueError, OSError, KeyError, TypeError) as exc:
        sys.exit(f"工程清单错误：{exc}")


if __name__ == "__main__":
    main()
