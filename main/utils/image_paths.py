import os


IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".gif")


def resolve_image_path(image_name, images_dir):
    """Resolve an image by absolute path, relative path, or name under images_dir."""
    if not image_name:
        return None

    image_name = os.fspath(image_name).strip()
    if os.path.isfile(image_name):
        return image_name
    if not images_dir or not os.path.isdir(images_dir):
        return None

    root = os.path.abspath(images_dir)
    normalized_name = image_name.replace("\\", "/")
    if not os.path.isabs(image_name):
        relative_path = os.path.normpath(os.path.join(root, normalized_name))
        try:
            if os.path.commonpath((root, relative_path)) == root and os.path.isfile(relative_path):
                return relative_path
        except ValueError:
            pass

    query = normalized_name.rsplit("/", 1)[-1].casefold()
    query_stem = os.path.splitext(query)[0]
    matches = []
    for current_root, dirs, filenames in os.walk(root):
        dirs[:] = sorted(directory for directory in dirs if not directory.startswith("."))
        for filename in filenames:
            if not filename.casefold().endswith(IMAGE_EXTENSIONS):
                continue

            full_path = os.path.join(current_root, filename)
            relative_path = os.path.relpath(full_path, root).replace("\\", "/")
            relative_name = relative_path.casefold()
            filename_lower = filename.casefold()
            stem = os.path.splitext(filename_lower)[0]

            if relative_name == normalized_name.casefold():
                priority = 0
            elif filename_lower == query or stem == query_stem:
                priority = 1
            elif filename_lower.startswith(query) or stem.startswith(query_stem):
                priority = 2
            elif query in filename_lower or query_stem in stem:
                priority = 3
            else:
                continue

            depth = relative_path.count("/")
            matches.append((priority, depth, relative_name, full_path))

    if not matches:
        return None
    matches.sort(key=lambda match: match[:3])
    return matches[0][3]