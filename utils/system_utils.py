import os
import re
import subprocess
import json
import glob
import urllib.request
from utils.utils_locales import KeymapName

class SystemDetector:
    @staticmethod
    def detect_efi():
        """Detecta si el sistema arrancó en modo EFI."""
        return os.path.exists("/sys/firmware/efi")

    @staticmethod
    def has_internet(timeout=3):
        """
        Comprueba conectividad HTTP a repositorios de Void Linux.
        """
        for url in ("https://repo-default.voidlinux.org/", "https://repo-fastly.voidlinux.org/"):
            try:
                urllib.request.urlopen(url, timeout=timeout)
                return True
            except Exception:
                continue
        return False

    @staticmethod
    def detect_disks():
        """
        Retorna una lista de discos usando lsblk en formato JSON.
        Filtra loops, rams y discos sin tamaño o modelo válido.
        """
        try:
            cmd = ["lsblk", "-J", "-o", "NAME,SIZE,TYPE,MODEL,FSTYPE,MOUNTPOINT"]
            result = subprocess.run(cmd, capture_output=True, text=True)
            data = json.loads(result.stdout)
            
            disks = []
            for device in data.get("blockdevices", []):
                if device.get("type") != "disk":
                    continue
                model = device.get("model")
                size = device.get("size")
                name = device.get("name", "")
                if not model:
                    model = "Virtual / Generic Disk"
                if name.startswith("zram"):
                    continue
                disks.append({
                    "name": f"/dev/{device['name']}",
                    "model": model,
                    "size": size,
                    "children": device.get("children", [])
                })
            return disks
        except Exception as e:
            print(f"Error detecting disks: {e}")
            return []

    @staticmethod
    def _parse_size_to_bytes(size_str):
        """Parse lsblk size string like '512M', '1G', '100K' to bytes."""
        units = {"K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}
        size_str = size_str.strip()
        if not size_str:
            return 0
        for unit, mult in units.items():
            if size_str.upper().endswith(unit):
                try:
                    return float(size_str[:-1]) * mult
                except ValueError:
                    return 0
        try:
            return int(float(size_str))
        except ValueError:
            return 0

    @staticmethod
    def partition_path(disk, number):
        """Ruta de la partición N de un disco: /dev/sda -> /dev/sda1,
        /dev/nvme0n1 -> /dev/nvme0n1p1 (si el disco acaba en dígito, lleva 'p')."""
        return f"{disk}{'p' if disk[-1:].isdigit() else ''}{number}"

    @staticmethod
    def disk_of_partition(dev):
        """Devuelve el disco al que pertenece una partición (/dev/sda2 -> /dev/sda).

        Se pregunta a lsblk (PKNAME) porque el nombre de la partición no es
        fiable: sdaN, vdaN, nvme0n1pN, mmcblk0pN, loop0pN...
        Si lsblk falla se usa una expresión regular como alternativa.
        """
        try:
            out = subprocess.run(
                ["lsblk", "-no", "PKNAME", dev],
                capture_output=True, text=True, check=True,
            ).stdout.split()
            if out:
                return f"/dev/{out[0]}"
        except Exception:
            pass
        # Alternativa: quitar el sufijo de partición (pN si el disco acaba en
        # dígito: nvme, mmcblk, loop; N en el resto: sda, vda...)
        m = re.match(r"^(/dev/.*\d)p\d+$", dev) or re.match(r"^(/dev/\D+)\d+$", dev)
        return m.group(1) if m else dev

    @staticmethod
    def live_media_disks(mounts=None):
        """Discos que sostienen la sesión live actual (p.ej. el USB de arranque).

        Sigue la cadena: / (overlay/aufs/squashfs) → squashfs montado en un
        loop → archivo de respaldo, que vive en la partición del medio live
        (montada p.ej. en /run/initramfs/live, como hace dracut/dmsquash,
        que es lo que usan el live de Void y de CuerdOS). Como señal
        secundaria se aceptan particiones montadas en las rutas clásicas de
        medio live (/run/initramfs, /lib/live, /run/live, /cdrom, /live).

        Devuelve un set de discos ("/dev/sdb"). En un sistema instalado (o
        si no se puede determinar) devuelve un set vacío: entonces nadie
        debe excluir nada y la autodetección se comporta como hasta ahora.

        `mounts` permite inyectar una tabla de montajes (listas al estilo
        de /proc/mounts) para pruebas; por defecto se lee /proc/mounts.
        """
        if mounts is None:
            try:
                with open("/proc/mounts") as f:
                    mounts = [ln.split() for ln in f if ln.split()]
            except OSError:
                return set()
        mounts = [m for m in mounts if len(m) >= 4]

        root = next((m for m in mounts if m[1] == "/"), None)
        if not root:
            return set()
        # Solo excluimos en sesión live: en un sistema instalado el disco
        # desde el que se ejecuta el instalador puede ser el destino, y no
        # hay razón para apartarlo de la autodetección.
        if root[2] not in ("overlay", "aufs", "unionfs", "union", "squashfs"):
            return set()

        live_devs = set()
        # a) Cadena del squashfs: cada squashfs montado vía loop apunta,
        #    mediante su archivo de respaldo (losetup), a la partición del
        #    medio montada en algún punto del árbol (fuente /dev/..., no loop).
        for m in mounts:
            src, fstype = m[0], m[2]
            if fstype != "squashfs" or not src.startswith("/dev/loop"):
                continue
            try:
                back = subprocess.run(
                    ["losetup", "-n", "-o", "BACK-FILE", src],
                    capture_output=True, text=True, check=True,
                ).stdout.strip()
            except Exception:
                continue
            if not back:
                continue
            candidates = [
                (m2[1], m2[0]) for m2 in mounts
                if m2[0].startswith("/dev/")
                and not m2[0].startswith("/dev/loop")
                and m2[1] and back.startswith(m2[1] + "/")
            ]
            if candidates:
                live_devs.add(max(candidates, key=lambda c: len(c[0]))[1])
        # b) Señal secundaria: particiones montadas en las rutas clásicas de
        #    medio live. Cubre variantes "toram" (loop respaldado en tmpfs,
        #    donde la cadena a) no encuentra la partición del USB).
        live_roots = ("/run/initramfs", "/lib/live", "/run/live", "/cdrom", "/live")
        for m in mounts:
            mp, src = m[1], m[0]
            if src.startswith("/dev/") and not src.startswith("/dev/loop"):
                if any(mp == r or mp.startswith(r + "/") for r in live_roots):
                    live_devs.add(src)

        return {SystemDetector.disk_of_partition(d) for d in live_devs}

    _LAYOUT_COLUMNS = ("NAME,PATH,TYPE,SIZE,START,FSTYPE,PARTTYPE,PARTN,"
                       "PTTYPE,MODEL,LABEL,PARTLABEL")

    @staticmethod
    def lsblk_layout():
        """Estado real de los discos para el editor de particiones.

        Devuelve el JSON de ``lsblk -b`` (tamaños en bytes, inicio en
        sectores de 512 B) o ``{"blockdevices": []}`` si falla. Se pide
        MOUNTPOINTS (util-linux >= 2.37) y, si esa columna no existe, MOUNTPOINT.
        """
        for mcol in ("MOUNTPOINTS", "MOUNTPOINT"):
            try:
                out = subprocess.run(
                    ["lsblk", "-b", "-J", "-o",
                     SystemDetector._LAYOUT_COLUMNS + "," + mcol],
                    capture_output=True, text=True, check=True,
                ).stdout
                return json.loads(out)
            except Exception as e:
                last = e
        print(f"Error reading disk layout: {last}")
        return {"blockdevices": []}

    @staticmethod
    def has_nvidia():
        """¿Hay una GPU NVIDIA? (decide el tamaño de la ESP: ver partition_model.esp_mib)."""
        for dev in glob.glob("/sys/bus/pci/devices/*"):
            try:
                with open(os.path.join(dev, "vendor")) as f:
                    vendor = f.read().strip()
                with open(os.path.join(dev, "class")) as f:
                    cls = f.read().strip()
            except OSError:
                continue
            if vendor == "0x10de" and cls.startswith("0x03"):
                return True
        return False

    @staticmethod
    def get_partitions_detailed():
        """
        Retorna una lista de dicts con info detallada de cada particion:
          { "name": "/dev/sda1",
            "display": "/dev/sda1 (512M)",
            "size_bytes": 536870912,
            "fstype": "vfat" }
        Reutiliza detect_disks() y anade size_bytes + fstype por particion.
        """
        partitions = []
        disks = SystemDetector.detect_disks()
        for disk in disks:
            for part in disk.get("children", []):
                if part.get("type") == "part":
                    name = f"/dev/{part['name']}"
                    size_str = part.get("size", "0")
                    # Punto de montaje actual (p.ej. el USB live o un disco
                    # abierto en el gestor de archivos). "[SWAP]" es swap activa.
                    mountpoint = part.get("mountpoint") or ""
                    display = f"{name} ({size_str})"
                    if mountpoint and mountpoint != "[SWAP]":
                        display += " [montada]"
                    partitions.append({
                        "name": name,
                        "display": display,
                        "size_bytes": SystemDetector._parse_size_to_bytes(size_str),
                        "fstype": (part.get("fstype") or "").lower(),
                        "mountpoint": mountpoint,
                        # Disco padre: la autodetección lo usa para excluir
                        # el medio live sin llamar a lsblk por partición.
                        "disk": disk["name"],
                    })
        return partitions

    @staticmethod
    def detect_timezones():
        """
        Escanea /usr/share/zoneinfo para obtener Regiones y Ciudades.
        Retorna un diccionario {Region: [Ciudades]}.
        """
        base_dir = "/usr/share/zoneinfo"
        zones = {}
        ignore = ["posix", "right", "Etc", "SystemV"]

        if not os.path.exists(base_dir):
            return {"UTC": ["UTC"]}

        for region in os.listdir(base_dir):
            region_path = os.path.join(base_dir, region)
            if os.path.isdir(region_path) and region not in ignore:
                cities = []
                for city in os.listdir(region_path):
                    city_path = os.path.join(region_path, city)
                    if os.path.isfile(city_path):
                        cities.append(city)
                    elif os.path.isdir(city_path):
                        # Zonas anidadas: America/Argentina/Buenos_Aires, etc.
                        cities.extend(f"{city}/{sub}" for sub in os.listdir(city_path)
                                      if os.path.isfile(os.path.join(city_path, sub)))
                if cities:
                    zones[region] = sorted(cities)
        return zones

    @staticmethod
    def detect_keymaps():
        """
        Lista keymaps disponibles y los filtra según nuestra función KeymapName.
        Devuelve la lista filtrada y ordenada.
        """
        search_path = "/usr/share/kbd/keymaps/**/*.map.gz"
        found = []
        for filepath in glob.glob(search_path, recursive=True):
            filename = os.path.basename(filepath).replace(".map.gz", "")
            found.append(filename)

        # Filtrar solo los que KeymapName devuelve distinto del propio código
        filtered = [k for k in found if KeymapName(k) != k]

        return sorted(filtered)

    @staticmethod
    def detect_locales():
        """
        Lee /etc/default/libc-locales y devuelve solo locales UTF-8.

        Busca lineas que contengan ".UTF-8" y las extrae, eliminando
        el prefijo "#" si esta comentada. Esto evita depender de un
        numero fijo de lineas de cabecera.
        """
        locales = []
        target = "/etc/default/libc-locales"
        if os.path.exists(target):
            with open(target, "r") as f:
                for line in f:
                    line = line.strip()
                    if not line or ".UTF-8" not in line:
                        continue
                    cleaned = line.lstrip("#").strip()
                    parts = cleaned.split()
                    if parts and parts[0].endswith("UTF-8"):
                        locales.append(parts[0])

        return sorted(locales)

    @staticmethod
    def detect_display_manager():
        """
        Detecta el gestor de pantalla (display manager) instalado.
        Devuelve el nombre del DM o cadena vacía si no se encuentra.
        Nota: Void Linux usa runit, no systemd.
        """
        # Buscar por servicios runit activos (método principal en Void)
        runit_services = {
            "/var/service/greetd": "greetd",
            "/var/service/sddm": "sddm",
            "/var/service/lightdm": "lightdm",
            "/var/service/gdm": "gdm",
        }
        
        for path, name in runit_services.items():
            if os.path.exists(path):
                return name
        
        # Fallback: buscar binarios
        dm_bins = {
            "/usr/bin/sddm": "sddm",
            "/usr/bin/lightdm": "lightdm",
            "/usr/bin/gdm": "gdm",
            "/usr/bin/gdm3": "gdm",
            "/usr/bin/greetd": "greetd",
        }
        
        for path, name in dm_bins.items():
            if os.path.exists(path):
                return name
        
        return ""
