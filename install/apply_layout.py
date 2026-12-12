#!/usr/bin/env python3
"""Aplica el plan de particionado del editor manual (se ejecuta como root).

Uso:  apply_layout.py PLAN.json [--dry-run] [--no-sync]

El plan lo genera utils/partition_model.py (LayoutModel.plan()). Por cada disco:
  1. (nueva tabla)  sgdisk --zap-all + tabla vacía GPT / MBR
     (si no)        borra las particiones marcadas
  2. crea las particiones con número, inicio y tamaño EXPLÍCITOS (MiB)
     → así los nombres /dev/sdaN que ve el usuario son los definitivos
  3. cambia el tipo de las EFI / BIOS boot existentes
  4. relee la tabla, espera a udev y limpia las firmas de las nuevas

GPT usa sgdisk; MBR usa sfdisk (-N permite elegir hueco de la tabla).
Solo biblioteca estándar. --dry-run solo imprime; --no-sync (pruebas con
ficheros imagen) omite montajes, partprobe, udev y wipefs.
"""

import json
import os
import re
import subprocess
import sys
import time

GPT_SGDISK = {"linux": "8300", "swap": "8200", "efi": "ef00", "biosboot": "ef02"}
MBR_TYPE = {"linux": "83", "swap": "82", "efi": "ef"}


def partition_path(disk, number):
    return f"{disk}{'p' if disk[-1:].isdigit() else ''}{number}"


class Runner:
    def __init__(self, dry):
        self.dry = dry

    def run(self, cmd, input_text=None, check=True):
        print("+ " + " ".join(cmd), flush=True)
        if self.dry:
            return
        try:
            r = subprocess.run(cmd, input=input_text, text=True,
                               capture_output=True)
        except FileNotFoundError:
            if check:
                raise SystemExit(f"Error: falta la herramienta {cmd[0]} en el sistema live.")
            return
        if r.stdout.strip():
            print(r.stdout.strip(), flush=True)
        if r.stderr.strip():
            print(r.stderr.strip(), file=sys.stderr, flush=True)
        if check and r.returncode != 0:
            raise SystemExit(f"Error: {' '.join(cmd)} (código {r.returncode})")


def mounted_nodes(disk):
    """Particiones de ``disk`` montadas (la swap activa no cuenta)."""
    r = subprocess.run(["lsblk", "-nro", "NAME,MOUNTPOINT", disk],
                       capture_output=True, text=True)
    out = []
    for line in r.stdout.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[1].strip() and parts[1].strip() != "[SWAP]":
            out.append((parts[0], parts[1].strip()))
    return out


def check_unmounted(entry):
    """No se toca un disco si alguna partición afectada está montada."""
    disk = entry["disk"]
    touched = set(entry.get("delete", [])) | {r["number"] for r in entry.get("retype", [])}
    touched |= {r["number"] for r in entry.get("resize", [])}
    for name, mp in mounted_nodes(disk):
        if entry.get("new_table"):
            raise SystemExit(f"Error: {disk} tiene volúmenes montados ({name} en {mp}). Desmóntalos antes de continuar.")
        for n in touched:
            if name == os.path.basename(partition_path(disk, n)):
                raise SystemExit(f"Error: /dev/{name} está montada en {mp}. Desmóntala antes de continuar.")


def apply_gpt(r, entry):
    disk = entry["disk"]
    if entry.get("new_table"):
        r.run(["sgdisk", "--zap-all", disk], check=False)   # 2.º intento si había MBR
        r.run(["sgdisk", "-o", disk])
    elif entry.get("delete"):
        cmd = ["sgdisk"]
        for n in entry["delete"]:
            cmd += ["-d", str(n)]
        r.run(cmd + [disk])
    for c in entry.get("create", []):
        n, role = c["number"], c["role"]
        r.run(["sgdisk", "-n", f"{n}:{c['start_mib']}M:+{c['size_mib']}M",
               "-t", f"{n}:{GPT_SGDISK[role]}", disk])
    for t in entry.get("retype", []):
        r.run(["sgdisk", "-t", f"{t['number']}:{GPT_SGDISK[t['role']]}", disk])


def apply_mbr(r, entry):
    disk = entry["disk"]
    if entry.get("new_table"):
        r.run(["sgdisk", "--zap-all", disk], check=False)
        r.run(["sfdisk", "--no-reread", "--force", disk], input_text="label: dos\n")
    else:
        for n in entry.get("delete", []):
            r.run(["sfdisk", "--no-reread", "--delete", disk, str(n)])
    for c in entry.get("create", []):
        line = (f"start={c['start_mib']}MiB, size={c['size_mib']}MiB, "
                f"type={MBR_TYPE[c['role']]}\n")
        r.run(["sfdisk", "--no-reread", "--force", "-N", str(c["number"]), disk],
              input_text=line)
    for t in entry.get("retype", []):
        r.run(["sfdisk", "--no-reread", "--part-type", disk, str(t["number"]),
               MBR_TYPE[t["role"]]])


def output(cmd, input_text=None, ok=(0,)):
    print("+ " + " ".join(cmd), file=sys.stderr, flush=True)
    try:
        r = subprocess.run(cmd, input=input_text, text=True, capture_output=True,
                           env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:
        raise SystemExit(f"Error: falta la herramienta {cmd[0]} en el sistema live.")
    if r.returncode not in ok:
        raise SystemExit(f"Error: {' '.join(cmd)}\n{(r.stderr or r.stdout).strip()}")
    return r.stdout


def probe(dev, fstype):
    """Tamaño mínimo (MiB) al que se puede reducir el sistema de archivos."""
    if fstype == "ntfs":
        m = re.search(r"resize at (\d+) bytes", output(["ntfsresize", "--info", dev]))
        if m:
            return int(m.group(1)) // 1048576 + 1
    elif fstype == "ext4":
        output(["e2fsck", "-f", "-p", dev], ok=(0, 1))
        m = re.search(r"minimum size of the filesystem: (\d+)", output(["resize2fs", "-P", dev]))
        b = re.search(r"Block size:\s+(\d+)", output(["dumpe2fs", "-h", dev]))
        if m and b:
            return int(m.group(1)) * int(b.group(1)) // 1048576 + 1
    raise SystemExit(f"Error: no se pudo calcular el tamaño mínimo de {dev}.")


def apply_resize(r, disk, item):
    """Reduce primero el sistema de archivos y después la partición."""
    dev, size = partition_path(disk, item["number"]), item["size_mib"]
    if item["fstype"] == "ntfs":
        cmd = ["ntfsresize", "--size", str((size - 1) * 1048576), dev]
        r.run(cmd[:1] + ["--no-action"] + cmd[1:])   # ensayo: no escribe
        r.run(cmd, input_text="y\n")                 # sin --force: rechaza volúmenes sucios
    elif item["fstype"] == "ext4":
        if not r.dry:
            output(["e2fsck", "-f", "-p", dev], ok=(0, 1))
        r.run(["resize2fs", dev, f"{size}M"])
    else:
        raise SystemExit(f"Error: no se puede reducir {item['fstype']}.")
    r.run(["sfdisk", "--no-reread", "--force", "-N", str(item["number"]), disk],
          input_text=f", {size}MiB\n")


def wait_for_nodes(disk, numbers, timeout=15):
    deadline = time.time() + timeout
    missing = list(numbers)
    while time.time() < deadline:
        missing = [n for n in numbers if not os.path.exists(partition_path(disk, n))]
        if not missing:
            return
        try:
            subprocess.run(["udevadm", "settle", "--timeout=3"], capture_output=True)
        except FileNotFoundError:
            pass
        time.sleep(0.5)
    raise SystemExit("Error: el kernel no creó " + ", ".join(
        partition_path(disk, n) for n in missing))


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    flags = {a for a in argv[1:] if a.startswith("--")}
    if "--probe" in flags and len(args) == 2:
        if mounted_nodes(args[0]):
            raise SystemExit(f"Error: {args[0]} está montada.")
        print(probe(*args))
        return 0
    if len(args) != 1:
        print(__doc__)
        return 2
    plan_path = args[0]
    dry, no_sync = "--dry-run" in flags, "--no-sync" in flags
    try:
        with open(plan_path) as f:
            plan = json.load(f)
    finally:
        # el plan no contiene secretos, pero no hay motivo para dejarlo
        if not dry and not no_sync:
            try:
                os.unlink(plan_path)
            except OSError:
                pass
    if plan.get("version") != 1:
        raise SystemExit("Error: plan de particionado no soportado")

    r = Runner(dry)
    for entry in plan.get("disks", []):
        disk = entry["disk"]
        if not no_sync and not dry:
            if not os.path.exists(disk):
                raise SystemExit(f"Error: {disk} no existe.")
            check_unmounted(entry)
        print(f"Particionando {disk} ({entry['table']})...", flush=True)
        for item in entry.get("resize", []):
            apply_resize(r, disk, item)
        (apply_gpt if entry["table"] == "gpt" else apply_mbr)(r, entry)

        if no_sync or dry:
            continue
        r.run(["partprobe", disk], check=False)
        r.run(["udevadm", "settle"], check=False)
        created = [c["number"] for c in entry.get("create", [])]
        wait_for_nodes(disk, created)
        # Firmas antiguas (btrfs, LUKS, swap...) que pudieran quedar en el hueco
        for n in created:
            r.run(["wipefs", "-a", partition_path(disk, n)], check=False)
        r.run(["udevadm", "settle"], check=False)
    print("Particionado aplicado.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
