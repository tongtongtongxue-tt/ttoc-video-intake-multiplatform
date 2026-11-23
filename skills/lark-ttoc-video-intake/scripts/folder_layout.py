"""Bounded, explicit folder layouts; never guess which level denotes a customer."""
from pathlib import Path
import os
import stat
import local_intake as intake

DEFAULT_LAYOUT = "{customer}/{date}"
PRESETS = (DEFAULT_LAYOUT, "{date}/{customer}", "{customer}/{country}/{date}",
           "{customer}/{date}/成片", "{date}/{customer}/成片")


def validate_layout(value):
    parts = value.replace("\\", "/").split("/")
    if not 2 <= len(parts) <= 6 or parts.count("{customer}") != 1 or parts.count("{date}") != 1:
        raise ValueError("目录模板须有且仅有一个 {customer} 和 {date}，共 2–6 层。")
    for part in parts:
        if part in ("{customer}", "{date}", "{country}"):
            continue
        if not part or part in (".", "..") or any(c in part for c in '*?[]{}:<>|"'):
            raise ValueError("只允许客户、日期、国家占位符或固定目录名；不允许通配符和 ..。")
    return parts


def is_link(path):
    attrs = getattr(path.lstat(), "st_file_attributes", 0)
    return path.is_symlink() or bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def safe_children(parent, root):
    # An inaccessible directory is an error, never silently treated as empty.
    children = []
    for child in parent.iterdir():
        if "素材" in child.name or intake.is_hidden(child) or child.name.startswith("~$") or is_link(child):
            continue
        if child.is_dir():
            child.resolve().relative_to(root)
            children.append(child)
    return sorted(children, key=lambda p: intake.natural_key(p.name))


def discover(root, date_hint, ready_marker, layout=DEFAULT_LAYOUT):
    parts = validate_layout(layout)
    root = root.resolve(strict=True)
    if any("素材" in part for part in root.parts):
        raise ValueError("成片根目录不能位于含‘素材’名称的文件夹中。")
    jobs, issues = [], []
    examined = 0

    def walk(parent, level, customer=None):
        nonlocal examined
        if level == len(parts):
            if ready_marker and not (parent / ready_marker).is_file():
                issues.append({"type": "not_ready", "folder": str(parent), "customer_folder": customer})
                return
            videos = [p for p in parent.iterdir() if p.is_file() and not is_link(p)
                      and p.suffix.lower() in intake.VIDEO_EXTENSIONS and not intake.is_hidden(p)
                      and not p.name.startswith("~$")]
            if videos:
                jobs.append({"customer_folder": customer, "folder": parent,
                             "video_count": len(videos)})
            return
        children = safe_children(parent, root)
        examined += len(children)
        if examined > 10000:
            raise ValueError("候选目录超过 10000 个，请缩小根目录；未继续扫描。")
        token = parts[level]
        if token == "{date}":
            children = [p for p in children if intake.date_matches(p.name, date_hint)]
            if len(children) > 1:
                issues.append({"type": "ambiguous_date_folder", "customer_folder": customer,
                               "folders": [str(p) for p in children]})
                return
        elif token not in ("{customer}", "{country}"):
            children = [p for p in children if p.name == token]
        for child in children:
            walk(child, level + 1, child.name if token == "{customer}" else customer)
    walk(root, 0)
    return jobs, issues


def explicit_folder(root, folder, customer):
    if not customer or not customer.strip():
        raise ValueError("指定成片文件夹时必须同时提供 --customer 客户名、合同号或本机代号。")
    supplied = Path(folder).expanduser()
    if not supplied.is_absolute():
        raise ValueError("--folder 必须是绝对路径。")
    root = root.resolve(strict=True)
    resolved = supplied.resolve(strict=True)
    if any("素材" in part for part in supplied.parts + resolved.parts):
        raise ValueError("含‘素材’名称的文件夹属于拍摄素材，不参与成片审查或上传。")
    resolved.relative_to(root)
    if not resolved.is_dir():
        raise ValueError("--folder 不是文件夹。")
    current = supplied
    while current != root and current != current.parent:
        if is_link(current):
            raise ValueError("不自动遍历链接或目录联接。")
        current = current.parent
    return [{"customer_folder": customer.strip(), "folder": resolved}], []
