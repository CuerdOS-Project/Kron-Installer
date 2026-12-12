"""Modo «Equilibrado»: instalar junto a otro sistema reduciendo una partición.

Nunca toca la ESP existente: en el espacio liberado crea una ESP propia y la
raíz. Solo UEFI + GPT, sobre particiones NTFS o ext4.
"""
from utils.partition_model import partition_path, MAX_GPT

ESP_MIB = 1024
ROOT_MIN_MIB = 12 * 1024
SYSTEMS = {"ntfs": "Windows", "ext4": "Linux"}


def candidates(model):
    """[(disk, part)] particiones que se pueden intentar reducir."""
    if not model.efi:
        return []
    return [(d, p) for d in model.disks.values() if d.table == "gpt"
            for p in d.parts
            if p.orig_fs in SYSTEMS and not p.mounted
            and p.size_mib > ROOT_MIN_MIB + ESP_MIB + 2048]


def minimum_with_margin(used_min_mib):
    return used_min_mib + max(2048, used_min_mib * 15 // 100)


def build(disk, part, keep_mib, fs):
    """Devuelve (PARTITIONS, LAYOUT, CHANGES) dejando ``keep_mib`` al otro sistema."""
    start = part.start + keep_mib + 1          # 1 MiB de separación
    end = part.end - 1
    root_mib = end - start - ESP_MIB
    if keep_mib < 1 or root_mib < ROOT_MIN_MIB:
        raise ValueError("no_space")
    used = {p.number for p in disk.parts}
    free = (n for n in range(1, MAX_GPT + 1) if n not in used)
    esp_n, root_n = next(free), next(free)
    esp = partition_path(disk.path, esp_n)
    root = partition_path(disk.path, root_n)
    target = partition_path(disk.path, part.number)
    partitions = [
        {"dev": root, "point": "/", "fs": fs, "format": "1"},
        {"dev": esp, "point": "/boot/efi", "fs": "vfat", "format": "1"},
    ]
    layout = {"version": 1, "disks": [{
        "disk": disk.path, "table": "gpt", "new_table": False,
        "delete": [], "retype": [],
        "resize": [{"number": part.number, "fstype": part.orig_fs, "size_mib": keep_mib}],
        "create": [
            {"number": esp_n, "start_mib": start, "size_mib": ESP_MIB, "role": "efi"},
            {"number": root_n, "start_mib": start + ESP_MIB, "size_mib": root_mib,
             "role": "linux"},
        ],
    }]}
    changes = [
        {"op": "resize", "dev": target, "old_mib": part.size_mib, "size_mib": keep_mib},
        {"op": "create", "dev": esp, "size_mib": ESP_MIB, "use": "efi", "mount": "/boot/efi"},
        {"op": "create", "dev": root, "size_mib": root_mib, "use": fs, "mount": "/"},
    ]
    return partitions, layout, changes
