from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QFormLayout, QComboBox,
    QFrame, QSizePolicy, QToolButton
)
from PySide6.QtCore import Qt
from ui import styles
from utils.utils_locales import LanguageName, KeymapName
from ui.title_widget import make_page_title
from ui.worldmap import WorldMap, load_zone_tab
from ui.keytest import KeyboardTestEdit
from ui.combo import SafeComboBox as QComboBox  # popup dentro de la ventana (ver ui/combo.py)


# Idioma principal por país (ISO-3166 -> ISO-639), para cuando la ISO no trae
# ningún locale propio de ese país (p. ej. HN -> es, aunque solo exista es_ES).
_COUNTRY_LANG = {
    **dict.fromkeys("ES MX AR CL CO PE VE EC BO PY UY CR PA GT HN SV NI DO CU PR GQ".split(), "es"),
    **dict.fromkeys("US GB IE AU NZ CA ZA IN SG PH JM TT".split(), "en"),
    **dict.fromkeys("DE AT LI LU CH".split(), "de"),
    **dict.fromkeys("FR BE MC SN CI CM CD MG HT".split(), "fr"),
    "PT": "pt", "BR": "pt", "AO": "pt", "MZ": "pt", "IT": "it", "SM": "it", "VA": "it",
    "JP": "ja", "KR": "ko", "KP": "ko", "RU": "ru", "BY": "ru", "KZ": "ru", "PL": "pl",
    "TR": "tr", "CY": "tr", "NL": "nl", "SE": "sv", "NO": "nb", "DK": "da", "FI": "fi",
    "IS": "is", "CZ": "cs", "SK": "sk", "HU": "hu", "RO": "ro", "BG": "bg", "GR": "el",
    "UA": "uk", "HR": "hr", "RS": "sr", "SI": "sl", "LT": "lt", "LV": "lv", "EE": "et",
    "CN": "zh", "TW": "zh", "HK": "zh", "TH": "th", "VN": "vi", "ID": "id", "MY": "ms",
    "IL": "he", "SA": "ar", "EG": "ar", "AE": "ar", "MA": "ar", "DZ": "ar", "TN": "ar",
    "IR": "fa", "PK": "ur", "BD": "bn",
}

# Distribución de teclado (kbd) por país cuando el ISO en minúscula no coincide.
_LATAM = "MX AR CL CO PE VE EC BO PY UY CR PA GT HN SV NI DO CU PR".split()
_COUNTRY_KEYMAP = {
    **{c: ["la-latin1", "latam"] for c in _LATAM},
    "GB": ["uk"], "IE": ["uk"], "JP": ["jp106", "jp"], "KR": ["kr106", "kr", "ko"],
    "BR": ["br-abnt2", "br-abnt"], "PT": ["pt-latin1", "pt"], "SE": ["sv-latin1"],
    "AT": ["de-latin1-nodeadkeys", "de-latin1", "de"], "DE": ["de-latin1-nodeadkeys", "de-latin1", "de"],
    "CH": ["sg-latin1", "de_CH-latin1", "fr_CH-latin1"], "BE": ["be-latin1", "be2-latin1"],
    "CA": ["cf", "us"], "UA": ["ua-utf", "ua"], "CZ": ["cz-qwertz", "cz"], "SK": ["sk-qwertz"],
    "DK": ["dk-latin1", "dk"], "NO": ["no-latin1", "no"], "FI": ["fi"], "RU": ["ru"],
    "TR": ["trq", "tr_q-latin5", "tr"], "CN": ["us"], "TW": ["us"], "HK": ["us"],
    "AU": ["us"], "NZ": ["us"], "IN": ["us"], "ZA": ["us"], "US": ["us"], "PL": ["pl2", "pl"],
    "IT": ["it"], "FR": ["fr-latin9", "fr"], "ES": ["es"], "GR": ["gr"], "HU": ["hu"],
}


def locale_display_name(locale):
    # Devuelve un nombre legible sin perder el locale real como dato.
    if locale.upper() in {"ES_ES.UTF-8", "ES_ES.UTF8"}:
        return "Español (ES)"

    normalized = locale.replace("-", "_")
    parts = normalized.split("_", 1)
    language_code = parts[0].split(".", 1)[0].split("@", 1)[0]
    if len(parts) == 2:
        region = parts[1].split(".", 1)[0].split("@", 1)[0]
    else:
        region = language_code.upper()
    return f"{LanguageName(language_code)} ({region.upper()})"


class LanguagePage(QWidget):
    def __init__(self, sys_data):
        super().__init__()
        self.setup_ui(sys_data)
        self.translate_ui()

    def setup_ui(self, sys_data):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*styles.margins(32, 24, 32, 12))
        main_layout.setSpacing(0)

        # Titulo de pagina
        self.titl = QLabel()
        self.titl.setObjectName("title")
        main_layout.addWidget(make_page_title(self.titl, "preferences-desktop-locale"))
        main_layout.addSpacing(20)

        # Card contenedora
        card = QFrame()
        card.setObjectName("formCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 20, 24, 20)
        card_layout.setSpacing(16)

        # Mapamundi: clic en un país → zona horaria más cercana al clic
        zones, country_names = load_zone_tab()
        self.world_map = WorldMap(country_names)
        card_layout.addWidget(self.world_map, 1)

        self.form_layout = QFormLayout()
        self.form_layout.setVerticalSpacing(14)
        self.form_layout.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.form_layout.setFormAlignment(Qt.AlignLeft)

        # Combos regionales
        self.region_combo = QComboBox()
        self.ciudad_combo = QComboBox()
        self.idioma_combo = QComboBox()
        self.teclado_combo = QComboBox()

        self.lbl_timezone = QLabel()
        self.lbl_city = QLabel()
        self.lbl_language = QLabel()
        self.lbl_keyboard = QLabel()
        self.btn_keytest = QToolButton()
        self.btn_keytest.setCheckable(True)
        self.btn_keytest.setAutoRaise(True)
        self.btn_keytest.setArrowType(Qt.RightArrow)
        self.btn_keytest.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.btn_keytest.setCursor(Qt.PointingHandCursor)
        self.btn_keytest.toggled.connect(self._toggle_keytest)
        self.teclado_test = KeyboardTestEdit()
        self.teclado_test.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        if sys_data:
            self.timezones = sys_data["timezones"]
            for region in sorted(self.timezones.keys()):
                self.region_combo.addItem(self._region_display_name(region), region)

            self.region_combo.currentIndexChanged.connect(
                lambda _index: self.actualizar_ciudades(self.region_combo.currentData())
            )
            self.actualizar_ciudades(self.region_combo.currentData())

            locale_entries = list(sys_data.get("locales", []))
            default_locale = "es_ES.UTF-8"
            if default_locale not in locale_entries:
                locale_entries.append(default_locale)
            for l in sorted(set(locale_entries)):
                self.idioma_combo.addItem(locale_display_name(l), l)

            # Usar únicamente los mapas realmente encontrados en la ISO.
            # No se agregan alias, cabeceras regionales ni variantes sintéticas.
            detected_keymaps = sorted(set(sys_data.get("keymaps", [])))
            self._populate_keyboards([(keymap_id, keymap_id) for keymap_id in detected_keymaps])

            # Valores iniciales solicitados para una instalación española.
            self._select_default_regional_values()

        # Tamanos flexibles
        for combo in (self.region_combo, self.ciudad_combo,
                       self.idioma_combo, self.teclado_combo):
            combo.setMinimumWidth(200)
            combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.form_layout.addRow(self.lbl_timezone, self.region_combo)
        self.form_layout.addRow(self.lbl_city, self.ciudad_combo)
        self.form_layout.addRow(self.lbl_language, self.idioma_combo)
        self.form_layout.addRow(self.lbl_keyboard, self.teclado_combo)
        self.form_layout.addRow(self.btn_keytest)
        self.form_layout.addRow(self.teclado_test)
        self.form_layout.setRowVisible(self.teclado_test, False)
        self.teclado_combo.currentIndexChanged.connect(self._on_keymap_changed)
        self._on_keymap_changed()

        card_layout.addLayout(self.form_layout)

        self._init_map(zones, sys_data)

        main_layout.addWidget(card, 1)

    def _init_map(self, zones, sys_data):
        # Solo se usan las zonas que el instalador ofrece en los combos.
        self._pos, self._by_iso = {}, {}
        available = (sys_data or {}).get("timezones", {})
        for tz, (iso, lon, lat) in zones.items():
            region, _, city = tz.partition("/")
            if city in available.get(region, ()):
                self._pos[f"{region}/{city}"] = (iso, lon, lat)
                self._by_iso.setdefault(iso, []).append((region, city, lon, lat))
        if not self._pos:
            self.world_map.hide()
            return
        self.world_map.picked.connect(self._on_map_picked)
        self.world_map.zone_picked.connect(self._on_zone_picked)
        self.world_map.set_points(
            (key, lon, lat, f"{city.replace('_', ' ')} ({region})")
            for key, (iso, lon, lat) in self._pos.items()
            for region, _, city in [key.partition("/")]
        )
        # Cambio manual de región/ciudad en los combos: mismo comportamiento.
        self.region_combo.activated.connect(lambda _i: self._apply_country_defaults(self._current_iso()))
        self.ciudad_combo.activated.connect(lambda _i: self._apply_country_defaults(self._current_iso()))
        self.region_combo.currentIndexChanged.connect(self._sync_map)
        self.ciudad_combo.currentIndexChanged.connect(self._sync_map)
        self._sync_map()

    def _on_map_picked(self, iso, lon, lat):
        best = min(self._by_iso.get(iso, []), default=None,
                   key=lambda z: (z[2] - lon) ** 2 + (z[3] - lat) ** 2)
        if best is None:
            return
        region, city = best[0], best[1]
        self.region_combo.setCurrentIndex(max(0, self.region_combo.findData(region)))
        self.ciudad_combo.setCurrentIndex(max(0, self.ciudad_combo.findText(city)))
        self._apply_country_defaults(iso)

    def _on_zone_picked(self, key):
        info = self._pos.get(key)
        if info is None:
            return
        region, _, city = key.partition("/")
        self.region_combo.setCurrentIndex(max(0, self.region_combo.findData(region)))
        self.ciudad_combo.setCurrentIndex(max(0, self.ciudad_combo.findText(city)))
        self._apply_country_defaults(info[0])

    def _toggle_keytest(self, checked):
        self.btn_keytest.setArrowType(Qt.DownArrow if checked else Qt.RightArrow)
        self.form_layout.setRowVisible(self.teclado_test, checked)
        if checked:
            self.teclado_test.setFocus()

    def _on_keymap_changed(self, *_):
        self.teclado_test.set_keymap(self.teclado_combo.currentData())
        self._update_keytest_placeholder()

    def _update_keytest_placeholder(self):
        self.teclado_test.setPlaceholderText(
            self.tr("Escribe aquí para probar el teclado")
            if self.teclado_test.previewable
            else self.tr("No se puede previsualizar esta distribución")
        )

    def _current_iso(self):
        info = self._pos.get(f"{self.region_combo.currentData()}/{self.ciudad_combo.currentText()}")
        return info[0] if info else ""

    def _apply_country_defaults(self, iso):
        """Al elegir un país, selecciona su idioma y el teclado más cercano
        entre los disponibles; si no hay uno propio, usa el del idioma o,
        en último caso, deja el valor actual."""
        if not iso:
            return
        loc = self._pick_locale(iso)
        if loc is not None:
            self.idioma_combo.setCurrentIndex(loc)
        key = self._pick_keymap(iso)
        if key is not None:
            self.teclado_combo.setCurrentIndex(key)

    def _pick_locale(self, iso):
        items = [(i, self.idioma_combo.itemData(i)) for i in range(self.idioma_combo.count())]

        def parts(l):
            base = l.split(".", 1)[0].split("@", 1)[0]
            lang, _, reg = base.partition("_")
            return lang, reg

        lang = _COUNTRY_LANG.get(iso)
        # 1) locale del propio país, preferiendo el idioma principal
        own = [(i, l) for i, l in items if parts(l)[1] == iso]
        if own:
            own.sort(key=lambda t: (parts(t[1])[0] != lang, t[1]))
            return own[0][0]
        # 2) idioma principal del país (preferir el locale canónico, p. ej. es_ES)
        if lang:
            same = [(i, l) for i, l in items if parts(l)[0] == lang]
            if same:
                same.sort(key=lambda t: (parts(t[1])[1] != lang.upper(), t[1]))
                return same[0][0]
        # 3) inglés como último recurso disponible
        for i, l in items:
            if l.startswith("en_US"):
                return i
        return None

    def _pick_keymap(self, iso):
        ids = {self.teclado_combo.itemData(i): i for i in range(self.teclado_combo.count())}
        for k in _COUNTRY_KEYMAP.get(iso, []):
            if k in ids:
                return ids[k]
        if iso.lower() in ids:
            return ids[iso.lower()]
        lang = _COUNTRY_LANG.get(iso)
        if lang and lang in ids:
            return ids[lang]
        # prefijo (p. ej. "de-latin1" para DE, "fr_CH-latin1" para CH)
        for k, i in sorted(ids.items()):
            if k.lower().startswith(iso.lower()) and len(iso) >= 2:
                return i
        return None

    def _sync_map(self, *_):
        city = self.ciudad_combo.currentText()
        info = self._pos.get(f"{self.region_combo.currentData()}/{city}")
        if info:
            self.world_map.set_selection(*info, city.replace("_", " "))
        else:
            self.world_map.set_selection()

    def _region_display_name(self, region):
        # Zonas horarias pasadas por tr para traducir
        labels = {
            "Africa": self.tr("Africa"),
            "America": self.tr("America"),
            "Antarctica": self.tr("Antarctica"),
            "Arctic": self.tr("Arctic"),
            "Asia": self.tr("Asia"),
            "Atlantic": self.tr("Atlantic"),
            "Australia": self.tr("Australia"),
            "Brazil": self.tr("Brazil"),
            "Canada": self.tr("Canada"),
            "Chile": self.tr("Chile"),
            "Europe": self.tr("Europe"),
            "Indian": self.tr("Indian"),
            "Mexico": self.tr("Mexico"),
            "Pacific": self.tr("Pacific"),
            "US": self.tr("US"),
        }
        return labels.get(region, region)

    def _populate_keyboards(self, keymap_entries):
        # Construye una lista plana con los mapas disponibles en la ISO.
        self.teclado_combo.clear()
        for keymap_id, keymap_value in sorted(
            keymap_entries, key=lambda item: KeymapName(item[0]).lower()
        ):
            self.teclado_combo.addItem(
                f"{KeymapName(keymap_id)} ({keymap_id})", keymap_value
            )

    def _select_default_regional_values(self):
        region_index = self.region_combo.findData("Europe")
        if region_index >= 0:
            self.region_combo.setCurrentIndex(region_index)
        city_index = self.ciudad_combo.findText("Madrid")
        if city_index >= 0:
            self.ciudad_combo.setCurrentIndex(city_index)

        locale_index = self.idioma_combo.findData("es_ES.UTF-8")
        if locale_index >= 0:
            self.idioma_combo.setCurrentIndex(locale_index)

        keyboard_index = self.teclado_combo.findData("es")
        if keyboard_index >= 0:
            self.teclado_combo.setCurrentIndex(keyboard_index)

    def translate_ui(self):
        self.titl.setText(self.tr("Configuración regional"))

        self.lbl_timezone.setText(self.tr("Zona horaria:"))
        self.lbl_city.setText(self.tr("Ciudad:"))
        self.lbl_language.setText(self.tr("Idioma:"))
        self.lbl_keyboard.setText(self.tr("Teclado:"))
        self.btn_keytest.setText(self.tr("Probar teclado:").rstrip(" :："))
        self._update_keytest_placeholder()

        self._retranslate_region_items()

    def _retranslate_region_items(self):
        # Reaplica los nombres traducidos de las regiones ya cargadas en el combo
        if not hasattr(self, "region_combo"):
            return
        self.region_combo.blockSignals(True)
        for index in range(self.region_combo.count()):
            region = self.region_combo.itemData(index)
            if region:
                self.region_combo.setItemText(
                    index, self._region_display_name(region)
                )
        self.region_combo.blockSignals(False)

    def actualizar_ciudades(self, region):
        self.ciudad_combo.clear()
        if hasattr(self, "timezones") and region in self.timezones:
            self.ciudad_combo.addItems(self.timezones[region])
