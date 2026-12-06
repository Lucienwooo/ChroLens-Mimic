import os
from collections import defaultdict


IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".gif")


def normalize_image_reference(image_name):
    """Return the portable, extension-free image name used by script commands."""
    if not image_name:
        return image_name

    normalized_name = os.fspath(image_name).strip().replace("\\", "/")
    base_name = normalized_name.rsplit("/", 1)[-1]
    stem, extension = os.path.splitext(base_name)
    return stem if extension.casefold() in IMAGE_EXTENSIONS else base_name


class ImageReferenceIndex:
    """Read-only image reference index used to diagnose portable script references."""

    def __init__(self, images_dir):
        self.images_dir = os.path.abspath(images_dir) if images_dir else ""
        self.by_reference = {}
        self.by_name = {}

    def refresh(self):
        by_reference = {}
        by_name = defaultdict(list)
        if not self.images_dir or not os.path.isdir(self.images_dir):
            self.by_reference = by_reference
            self.by_name = {}
            return

        for current_root, dirs, filenames in os.walk(self.images_dir):
            dirs[:] = sorted(directory for directory in dirs if not directory.startswith("."))
            for filename in sorted(filenames, key=str.casefold):
                if not filename.casefold().endswith(IMAGE_EXTENSIONS):
                    continue
                full_path = os.path.join(current_root, filename)
                relative_path = os.path.relpath(full_path, self.images_dir).replace("\\", "/")
                reference = normalize_image_reference(relative_path)
                by_reference[relative_path.casefold()] = full_path
                by_name[reference.casefold()].append(relative_path)

        self.by_reference = by_reference
        self.by_name = dict(by_name)

    def diagnose(self, references):
        """Return missing and ambiguous references without changing resolution behavior."""
        self.refresh()
        issues = []
        for reference in sorted({item for item in references if isinstance(item, str) and item.strip()}):
            normalized = reference.replace("\\", "/").strip()
            basename = normalize_image_reference(normalized).casefold()
            matches = self.by_name.get(basename, [])
            if "/" not in normalized and len(matches) > 1:
                issues.append(("ambiguous", reference, tuple(matches)))
            elif not resolve_image_path(normalized, self.images_dir):
                issues.append(("missing", reference, ()))
        return issues


def resolve_image_path(image_name, images_dir):
    """Resolve an image by absolute path, relative path, or name under images_dir."""
    if not image_name:
        return None

    image_name = os.fspath(image_name).strip()
    if os.path.isabs(image_name) and os.path.isfile(image_name):
        return image_name
    if not images_dir or not os.path.isdir(images_dir):
        return None

    root = os.path.abspath(images_dir)
    normalized_name = image_name.replace("\\", "/")
    if "/" in normalized_name and not os.path.isabs(image_name):
        relative_path = os.path.normpath(os.path.join(root, normalized_name))
        try:
            if os.path.commonpath((root, relative_path)) == root and os.path.isfile(relative_path):
                return relative_path
        except ValueError:
            pass

    query = normalized_name.rsplit("/", 1)[-1].casefold()
    has_extension = os.path.splitext(query)[1] in IMAGE_EXTENSIONS
    explicit_path = "/" in normalized_name
    normalized_query = normalized_name.casefold()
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

            relative_stem = os.path.splitext(relative_name)[0]
            if explicit_path and (relative_name == normalized_query or
                                  (not has_extension and relative_stem == normalized_query)):
                priority = 0
            elif filename_lower == query or (not has_extension and stem == query):
                priority = 1
            else:
                continue

            matches.append((priority, full_path))

    if not matches:
        return None
    best_priority = min(priority for priority, _ in matches)
    best_matches = [path for priority, path in matches if priority == best_priority]
    return best_matches[0] if len(best_matches) == 1 else None
