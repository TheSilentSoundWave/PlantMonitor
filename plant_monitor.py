import csv
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.figure import Figure

from PyQt5.QtCore import QDate, QUrl, Qt
from PyQt5.QtGui import QDesktopServices, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QDoubleSpinBox,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QPlainTextEdit,
)

from functools import partial
from matplotlib.patches import Patch
import statistics
import json
import math



BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "plant_monitor.db"
PHOTOS_DIR = BASE_DIR / "photos"

# A previous version may have created this misspelled column.
OLD_FLOWERS_COLUMN = "\ufb02owers"


def get_connection():
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    PHOTOS_DIR.mkdir(parents=True, exist_ok=True)

    conn = get_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS plants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                pot_size TEXT,
                last_watered DATE,
                last_fertilized DATE,
                notes TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS growth_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plant_id INTEGER NOT NULL,
                date DATE NOT NULL,
                leaves INTEGER,
                flowers INTEGER,
                fruits INTEGER,
                disease_status TEXT,
                pot_size TEXT,
                watered INTEGER NOT NULL DEFAULT 0,
                fertilized INTEGER NOT NULL DEFAULT 0,
                photo_path TEXT,
                FOREIGN KEY (plant_id) REFERENCES plants(id)
            )
        """)

        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(growth_data)")
        }

        if OLD_FLOWERS_COLUMN in columns and "flowers" not in columns:
            conn.execute(
                f'ALTER TABLE growth_data RENAME COLUMN '
                f'"{OLD_FLOWERS_COLUMN}" TO flowers'
            )
            columns.remove(OLD_FLOWERS_COLUMN)
            columns.add("flowers")

        migrations = {
            "flowers": "INTEGER",
            "fruits": "INTEGER",
            "disease_status": "TEXT",
            "pot_size": "TEXT",
            "potting_mix": "TEXT",
            "soil_ph": "REAL",
            "soil_ec": "REAL",
            "soil_moisture": "TEXT",
            "watered": "INTEGER NOT NULL DEFAULT 0",
            "water_liters": "REAL",
            "fertilized": "INTEGER NOT NULL DEFAULT 0",     
            "fertilizer_product": "TEXT",
            "fertilizer_type": "TEXT",
            "fertilizer_amount": "REAL",
            "fertilizer_unit": "TEXT",
            "harvest_amount": "INTEGER",
            "harvest_weight_g": "REAL",
            "individual_fruit_weights": "TEXT",
            "photo_path": "TEXT",
        }
        for column, definition in migrations.items():
            if column not in columns:
                conn.execute(
                    f"ALTER TABLE growth_data ADD COLUMN {column} {definition}"
                )

        conn.execute("""
            CREATE TABLE IF NOT EXISTS potting_mix_catalog (
                name TEXT NOT NULL COLLATE NOCASE UNIQUE
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS fertilizer_product_catalog (
                name TEXT NOT NULL COLLATE NOCASE UNIQUE
            )
        """)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def refresh_care_dates(conn, plant_id):
    conn.execute("""
        UPDATE plants SET
            last_watered = (
                SELECT MAX(date) FROM growth_data
                WHERE plant_id = ? AND watered = 1
            ),
            last_fertilized = (
                SELECT MAX(date) FROM growth_data
                WHERE plant_id = ? AND fertilized = 1
            )
        WHERE id = ?
    """, (plant_id, plant_id, plant_id))


def remove_photo(relative_path):
    """Remove a stored photo, but never delete a path outside the photos folder."""
    if not relative_path:
        return
    try:
        photos_root = PHOTOS_DIR.resolve()
        photo = (BASE_DIR / relative_path).resolve()
        if photo.is_relative_to(photos_root) and photo.is_file():
            photo.unlink()
    except (OSError, ValueError):
        pass


def parse_pot_size(value):
    """Extract a numeric value from entries such as '10L' or '10.5 L'."""
    if not value:
        return None
    text = value.strip().lower().replace(",", ".")
    number = []
    decimal_seen = False
    for char in text:
        if char.isdigit():
            number.append(char)
        elif char == "." and not decimal_seen:
            number.append(char)
            decimal_seen = True
        elif number:
            break
    try:
        return float("".join(number)) if number else None
    except ValueError:
        return None


# Central field contract for plant log persistence and history presentation.
# SQL identifiers below are fixed constants, never user-provided strings.
LOG_FIELDS = (
    "date", "leaves", "flowers", "fruits", "disease_status",
    "pot_size", "potting_mix", "soil_ph", "soil_ec", "soil_moisture", "watered", "water_liters",
    "fertilized", "fertilizer_product", "fertilizer_type",
    "fertilizer_amount", "fertilizer_unit", "harvest_amount",
    "harvest_weight_g", "individual_fruit_weights", "photo_path",
)
HISTORY_COLUMNS = (
    ("date", "Date"),
    ("disease_status", "Disease / Pest / Issue"),
    ("leaves", "Leaves"), ("flowers", "Flowers"),
    ("fruits", "Fruits"),
    ("harvest_amount", "Harvest amount"),
    ("harvest_weight_g", "Harvest weight [g]"),
    ("individual_fruit_weights", "Individual fruit weights [g]"),
    ("pot_size", "Pot Size"), ("potting_mix", "Potting mix"),
    ("soil_ph", "Soil pH"), ("soil_ec", "Soil EC (mS/cm)"),
    ("soil_moisture", "Soil moisture"),
    ("watered", "Watered"), ("water_liters", "Water (L)"),
    ("fertilized", "Fertilized"),
    ("fertilizer_product", "Fertilizer product"),
    ("fertilizer_type", "Fertilizer Type"),
    ("fertilizer_amount", "Fertilizer Amount"),
    ("fertilizer_unit", "Fertilizer Unit"),
    ("photo_path", "Photo"),
)
# Help text is kept independent of widget construction and database ordering.
FIELD_HELP = {
    "date": ("Entry date", "Date on which the observations or care activities occurred."),
    "leaves": ("Leaves", "Number of leaves observed on the plant at this entry."),
    "flowers": ("Flowers", "Number of flowers currently observed."),
    "fruits": ("Fruits", "Number of fruits currently growing on the plant; not the harvested count."),
    "harvest_amount": ("Harvest amount", "Number of fruits harvested in this entry."),
    "harvest_weight_g": ("Harvest weight", "Total harvested weight in grams. Individual fruit weights can calculate this automatically."),
    "individual_fruit_weights": ("Individual fruit weights", "Enter one fruit weight in grams per line, or separate weights with commas. The count and total are calculated automatically."),
    "disease_status": ("Health / pest / issue", "Mark Healthy or select observed problems. The chart shows 0 for healthy and 1 for an issue."),
    "pot_size": ("Pot size", "Enter a pot size such as 10L. Leaving it blank keeps the previously recorded size."),
    "potting_mix": ("Potting mix", "Growing medium used. You can type a new name or choose a saved catalog entry."),
    "soil_ph": ("Soil pH", "Soil acidity or alkalinity on the 0 to 14 pH scale. Leave blank if not measured."),
    "soil_ec": ("Soil EC", "Electrical conductivity associated with dissolved salts. Enter a measured value in mS/cm; readings depend on the measurement method."),
    "soil_moisture": ("Soil moisture", "Subjective moisture assessment: Very dry, Dry, Normal, Wet, or Very wet. Not measured leaves the value empty."),
    "watered": ("Watered", "Check when the plant was watered on the entry date."),
    "water_liters": ("Water volume", "Amount of water applied in liters, when Watered is checked."),
    "fertilized": ("Fertilized", "Check when fertilizer was applied on the entry date."),
    "fertilizer_product": ("Fertilizer product", "Choose or type the product name. This is available only when Fertilized is checked."),
    "fertilizer_type": ("Fertilizer type", "Select liquid or solid fertilizer when fertilizing."),
    "fertilizer_amount": ("Fertilizer amount", "Quantity applied; use the unit shown next to the input."),
    "fertilizer_unit": ("Fertilizer unit", "Measurement unit for fertilizer quantity, usually ml or g."),
    "photo_path": ("Log photo", "Optional photo attached to this observation. Photos are copied into the app's photos folder."),
}

HELP_SECTIONS = {
    "Getting started": "Add a plant, select it, enter observations and click Save Plant Log. Select an existing history row's Edit button to update it. Entries are dated independently of the current day.",
    "Plant measurements": "Leaves, flowers and fruits describe what is currently growing. Harvest amount and harvest weight describe what was collected during this log.",
    "Soil measurements": "Soil pH uses the 0-14 scale. Soil EC is entered in mS/cm; interpretation depends on how it was measured. Soil moisture is a subjective five-level assessment. All soil measurements are optional.",
    "Watering and fertilizer": "Check Watered to enter water volume in liters. Check Fertilized to enter fertilizer type, amount, unit and product. A fertilizer product cannot be saved for an unfertilized entry.",
    "Harvest and statistics": "You can enter a total harvest or individual fruit weights. Individual entries automatically determine the count and total weight. The overall mean weight per fruit is total weight divided by total fruit count. Per-harvest statistics treat each harvest's average as one observation. Individual-fruit median and standard deviation use only individually weighed fruits.",
    "Growth charts": "Select parameters and an inclusive date range. Bars show recorded values; missing measurements are omitted. Parameters with different units use separate axes. Pot-size background colors show recorded pot sizes. Update data reloads the plant selected in the main window. Export plotted data to CSV or the chart to PNG, SVG or PDF.",
    "Material catalogs": "Manage Materials lets you add, rename and remove potting mixes and fertilizer products. Renaming can optionally update historical entries. Import Materials merges a JSON catalog without removing existing names; Export Materials creates a JSON catalog file.",
    "Export and backup": "Export CSV lets you choose plants and a date range; dates are inclusive. Backup Database saves a SQLite copy. Keep backups before replacing the application or making substantial changes.",
}

SOIL_MOISTURE_LEVELS = ("Very dry", "Dry", "Normal", "Wet", "Very wet")
HISTORY_ACTIONS = ("Edit", "Delete")
LOG_SELECT = ", ".join(LOG_FIELDS)
LOG_INSERT_FIELDS = ("plant_id",) + LOG_FIELDS
LOG_INSERT_SQL = (
    "INSERT INTO growth_data (" + ", ".join(LOG_INSERT_FIELDS) + ") "
    "VALUES (" + ", ".join("?" for _ in LOG_INSERT_FIELDS) + ")"
)
LOG_UPDATE_SQL = (
    "UPDATE growth_data SET "
    + ", ".join(f"{field} = ?" for field in LOG_FIELDS)
    + " WHERE id = ?"
)


def log_record(row):
    """Convert a positional database result into a named record."""
    if len(row) != len(LOG_FIELDS):
        raise ValueError("Unexpected plant log column count")
    return dict(zip(LOG_FIELDS, row))


def log_parameters(record):
    """Return values in the one canonical SQL field order."""
    return tuple(record[field] for field in LOG_FIELDS)


GROWTH_METRICS = (
    ("leaves", "Leaves"), ("flowers", "Flowers"),
    ("fruits", "Fruits"), ("harvest_amount", "Harvest amount"),
    ("harvest_weight_g", "Harvest weight (g)"),
    ("water_liters", "Water (L)"),
    ("watered", "Watered (0/1)"),
    ("fertilized", "Fertilized (0/1)"),
    ("disease_status", "Issue (0/1)"),
    ("soil_ph", "Soil pH"),
    ("soil_ec", "Soil EC (mS/cm)"),
)


def parse_optional_soil_value(text, label, maximum=None):
    """Validate an optional nonnegative measurement; pH is limited to 0-14."""
    text = text.strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"{label} must be a number.")
    if not math.isfinite(value) or value < 0 or (maximum is not None and value > maximum):
        bound = f" between 0 and {maximum:g}" if maximum is not None else " non-negative"
        raise ValueError(f"{label} must be a finite number{bound}.")
    return value


def parse_fruit_weights(text):
    """Parse comma/semicolon/newline-separated nonnegative fruit weights in grams."""
    import math
    tokens = text.replace(";", ",").replace("\n", ",").split(",")
    tokens = [token.strip() for token in tokens if token.strip()]
    if len(tokens) > 100000:
        raise ValueError("Too many fruit weights")
    result = []
    for token in tokens:
        try:
            value = float(token)
        except ValueError:
            raise ValueError(f"Invalid fruit weight: {token}")
        if not math.isfinite(value) or value < 0:
            raise ValueError("Fruit weights must be finite and non-negative")
        result.append(value)
    return result


def harvest_summary(rows):
    """Statistics of harvest-entry means and the fruit-weighted overall mean.

    Individual-fruit median/variance cannot be recovered from aggregate logs.
    """
    valid = [(int(n), float(w)) for n, w in rows
             if n is not None and w is not None and n > 0 and w >= 0]
    if not valid:
        return None
    per_harvest = [w / n for n, w in valid]
    total_n = sum(n for n, _ in valid)
    total_w = sum(w for _, w in valid)
    return {
        "harvests": len(valid), "fruits": total_n, "weight_g": total_w,
        "per_fruit_mean_g": total_w / total_n,
        "per_harvest_mean_g": statistics.mean(per_harvest),
        "per_harvest_median_g": statistics.median(per_harvest),
        "per_harvest_stdev_g": (
            statistics.stdev(per_harvest) if len(per_harvest) > 1 else None
        ),
    }


def issue_indicator(value):
    """Return 1 for a recorded issue, otherwise 0 (including legacy values)."""
    if not value or value == "Healthy":
        return 0
    try:
        parsed = json.loads(value)
        return int(bool(parsed))
    except (ValueError, TypeError):
        return 1


def growth_export_rows(records, fields):
    """Return chart data with selected metrics and pot size, preserving blanks."""
    return [[record["date"], *[
        issue_indicator(record.get(field)) if field == "disease_status"
        else int(bool(record.get(field))) if field in ("watered", "fertilized")
        else record.get(field) for field in fields
    ], record.get("_effective_pot_size") or record.get("pot_size") or ""]
            for record in records]


class MaterialCatalogDialog(QDialog):
    """Manage dropdown catalog names without changing historical log values."""

    CATALOGS = {
        "Potting mixes": "potting_mix_catalog",
        "Fertilizer products": "fertilizer_product_catalog",
    }

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Manage Materials")
        self.resize(530, 420)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Changes affect dropdown choices only. Existing plant history is unchanged."
        ))
        self.catalog_combo = QComboBox()
        self.catalog_combo.addItems(self.CATALOGS)
        layout.addWidget(self.catalog_combo)
        self.table = QTableWidget(0, 1)
        self.table.setHorizontalHeaderLabels(["Material name"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.table)
        buttons = QHBoxLayout()
        for label, handler in (
            ("Add", self.add_material),
            ("Rename", self.rename_material),
            ("Delete", self.delete_material),
            ("Close", self.accept),
        ):
            button = QPushButton(label)
            button.clicked.connect(handler)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.catalog_combo.currentIndexChanged.connect(self.refresh_table)
        self.refresh_table()

    def catalog_table(self):
        # Only fixed internal table names are used in SQL identifiers.
        return self.CATALOGS[self.catalog_combo.currentText()]

    def selected_name(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        if item is None:
            QMessageBox.information(self, "Select material", "Select a material first.")
            return None
        return item.text()

    def refresh_table(self):
        conn = get_connection()
        try:
            names = [row[0] for row in conn.execute(
                f"SELECT name FROM {self.catalog_table()} ORDER BY name COLLATE NOCASE"
            )]
        finally:
            conn.close()
        self.table.setRowCount(len(names))
        for row, name in enumerate(names):
            self.table.setItem(row, 0, QTableWidgetItem(name))

    def notify_changed(self):
        parent = self.parent()
        mix = parent.potting_mix_input.currentText()
        product = parent.fertilizer_product_input.currentText()
        parent.load_saved_materials()
        parent.potting_mix_input.setCurrentText(mix)
        parent.fertilizer_product_input.setCurrentText(product)
        self.refresh_table()

    def ask_name(self, title, default=""):
        name, ok = QInputDialog.getText(self, title, "Material name:", text=default)
        if not ok:
            return None
        name = name.strip()
        if not name or len(name) > 200:
            QMessageBox.warning(self, "Invalid name", "Enter a name of 1 to 200 characters.")
            return None
        return name

    def add_material(self):
        name = self.ask_name("Add material")
        if name is None:
            return
        conn = get_connection()
        try:
            cursor = conn.execute(
                f"INSERT OR IGNORE INTO {self.catalog_table()} (name) VALUES (?)",
                (name,),
            )
            conn.commit()
            added = cursor.rowcount
        except sqlite3.Error as exc:
            conn.rollback()
            QMessageBox.critical(self, "Add failed", str(exc))
            return
        finally:
            conn.close()
        if not added:
            QMessageBox.information(self, "Already exists", "This material already exists.")
        self.notify_changed()

    def rename_material(self):
        old = self.selected_name()
        if old is None:
            return
        new = self.ask_name("Rename material", old)
        if new is None or new == old:
            return

        catalog = self.catalog_table()
        history_column = (
            "potting_mix" if catalog == "potting_mix_catalog"
            else "fertilizer_product"
        )
        conn = get_connection()
        try:
            # Count matching saved logs before asking whether to change history.
            count = conn.execute(
                f"SELECT COUNT(*) FROM growth_data WHERE {history_column} = ?",
                (old,),
            ).fetchone()[0]
            update_history = False
            if count:
                answer = QMessageBox.question(
                    self, "Update historical entries?",
                    f"'{old}' appears in {count} saved plant log(s).\n\n"
                    f"Also rename these historical entries to '{new}'?\n\n"
                    "Yes: update the catalog and history.\n"
                    "No: update the catalog only.\n"
                    "Cancel: do not rename anything.",
                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                    QMessageBox.No,
                )
                if answer == QMessageBox.Cancel:
                    return
                update_history = answer == QMessageBox.Yes

            # Both updates share a transaction: either all changes succeed or none do.
            conn.execute(
                f"UPDATE {catalog} SET name = ? WHERE name = ?",
                (new, old),
            )
            if update_history:
                conn.execute(
                    f"UPDATE growth_data SET {history_column} = ? "
                    f"WHERE {history_column} = ?",
                    (new, old),
                )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback()
            QMessageBox.warning(
                self, "Rename failed", "A material with that name already exists."
            )
            return
        except sqlite3.Error as exc:
            conn.rollback()
            QMessageBox.critical(self, "Rename failed", str(exc))
            return
        finally:
            conn.close()

        self.notify_changed()
        if update_history:
            self.parent().load_history()
        QMessageBox.information(
            self, "Rename complete",
            f"Catalog entry renamed. Historical entries updated: "
            f"{count if update_history else 0}."
        )

    def delete_material(self):
        name = self.selected_name()
        if name is None:
            return
        answer = QMessageBox.question(
            self, "Delete material",
            f"Remove '{name}' from the dropdown catalog?\n"
            "Historical plant logs will not be changed.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        conn = get_connection()
        try:
            conn.execute(
                f"DELETE FROM {self.catalog_table()} WHERE name = ?", (name,)
            )
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            QMessageBox.critical(self, "Delete failed", str(exc))
            return
        finally:
            conn.close()
        self.notify_changed()


class PlantMonitor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Plant Monitor")
        self.resize(1120, 760)

        self.open_windows = []
        self.editing_log_id = None
        self.editing_pot_size = None
        self.editing_photo_path = None
        self.selected_photo_source = None

        init_db()
        self.build_ui()
        self.load_plants()

    def help_field_row(self, widget, field):
        """Add an accessible info button without changing the input widget."""
        row = QHBoxLayout()
        row.addWidget(widget, 1)
        info = QPushButton("i")
        info.setFixedWidth(28)
        info.setAccessibleName(f"Help for {FIELD_HELP[field][0]}")
        info.setToolTip(FIELD_HELP[field][1])
        info.clicked.connect(lambda _=False, key=field: self.show_help(key))
        row.addWidget(info)
        return row

    def show_help(self, topic=None):
        """Open a modeless help browser; topic can be a field key or section."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Plant Monitor Help")
        dialog.resize(740, 540)
        layout = QVBoxLayout(dialog)
        section = QComboBox()
        section.addItems(list(HELP_SECTIONS) + ["Field reference"])
        layout.addWidget(section)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(False)
        layout.addWidget(browser, 1)

        def render_help():
            from html import escape
            name = section.currentText()
            if name == "Field reference":
                entries = "".join(
                    f"<h3>{escape(title)}</h3><p>{escape(description)}</p>"
                    for title, description in FIELD_HELP.values()
                )
                browser.setHtml("<h2>Field reference</h2>" + entries)
            else:
                browser.setHtml(
                    f"<h2>{escape(name)}</h2><p>{escape(HELP_SECTIONS[name])}</p>"
                )
        section.currentIndexChanged.connect(render_help)
        if topic in FIELD_HELP:
            section.setCurrentText("Field reference")
        elif topic in HELP_SECTIONS:
            section.setCurrentText(topic)
        render_help()
        self.show_modeless_window(dialog)
        if topic in FIELD_HELP:
            # Place the requested field near the top of the reference.
            browser.find(FIELD_HELP[topic][0])

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        plant_row = QHBoxLayout()
        plant_row.addWidget(QLabel("Plant:"))

        self.plant_combo = QComboBox()
        self.plant_combo.currentIndexChanged.connect(self.on_plant_changed)
        plant_row.addWidget(self.plant_combo, 1)

        for label, slot in (
            ("Add Plant", self.add_plant),
            ("Delete Plant", self.delete_plant),
            ("Growth Chart", self.show_growth_chart),
            ("Harvest Statistics", self.show_harvest_statistics),
            ("Export CSV", self.export_csv),
            ("Backup Database", self.backup_database),
            ("Help", self.show_help),
        ):
            button = QPushButton(label)
            button.clicked.connect(slot)
            plant_row.addWidget(button)

        layout.addLayout(plant_row)

        materials_row = QHBoxLayout()
        for label, slot in (
            ("Export Materials", self.export_materials),
            ("Import Materials", self.import_materials),
            ("Manage Materials", self.manage_materials),
        ):
            button = QPushButton(label)
            button.clicked.connect(slot)
            materials_row.addWidget(button)
        materials_row.addStretch(1)
        layout.addLayout(materials_row)

        self.care_label = QLabel()
        layout.addWidget(self.care_label)

        form = QFormLayout()

        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDate(QDate.currentDate())
        form.addRow("Entry date:", self.date_input)

        self.leaves_input = QSpinBox()
        self.leaves_input.setRange(0, 1_000_000)
        form.addRow("Leaves:", self.leaves_input)

        self.flowers_input = QSpinBox()
        self.flowers_input.setRange(0, 1_000_000)
        form.addRow("Flowers:", self.flowers_input)

        self.fruits_input = QSpinBox()
        self.fruits_input.setRange(0, 1_000_000)
        form.addRow("Fruits:", self.fruits_input)

        self.harvest_amount_input = QSpinBox()
        self.harvest_amount_input.setRange(0, 1_000_000)
        form.addRow("Amount harvested:", self.harvest_amount_input)

        self.harvest_weight_input = QLineEdit()
        self.harvest_weight_input.setPlaceholderText("Weight in grams")
        form.addRow("Harvest weight (g):", self.help_field_row(self.harvest_weight_input, "harvest_weight_g"))
        self.individual_weights_enabled = QCheckBox("Enter individual fruit weights")
        form.addRow("Harvest input mode:", self.individual_weights_enabled)
        self.individual_weights_input = QPlainTextEdit()
        self.individual_weights_input.setPlaceholderText(
            "One weight per fruit, in grams (one per line or separated by commas)"
        )
        self.individual_weights_input.setMaximumHeight(85)
        form.addRow("Individual weights (g):", self.help_field_row(self.individual_weights_input, "individual_fruit_weights"))
        self.individual_weights_enabled.toggled.connect(self.on_individual_mode_changed)
        self.individual_weights_input.textChanged.connect(self.update_individual_totals)
        self.individual_weights_input.setEnabled(False)


        self.healthy_input = QCheckBox("Healthy")
        self.issue_inputs = {}

        issue_names = [
            "Powdery Mildew", "Aphids", "Spider Mites",
            "Blight", "Edema", "Other",
        ]

        issue_row = QHBoxLayout()
        issue_row.addWidget(self.healthy_input)

        for name in issue_names:
            checkbox = QCheckBox(name)
            self.issue_inputs[name] = checkbox
            issue_row.addWidget(checkbox)

        form.addRow("Health / pest / issue:", issue_row)

        self.healthy_input.toggled.connect(self.on_healthy_toggled)

        for checkbox in self.issue_inputs.values():
            checkbox.toggled.connect(self.on_issue_toggled)


        self.pot_size_input = QLineEdit()
        self.pot_size_input.setPlaceholderText(
            "Blank means unchanged (for example, 10L)"
        )
        form.addRow("Pot size:", self.pot_size_input)

        self.potting_mix_input = QComboBox()
        self.potting_mix_input.setEditable(True)
        self.potting_mix_input.setInsertPolicy(QComboBox.NoInsert)
        form.addRow("Potting mix:", self.help_field_row(self.potting_mix_input, "potting_mix"))


        self.soil_ph_input = QLineEdit()
        self.soil_ph_input.setPlaceholderText("0-14; blank if not measured")
        form.addRow("Soil pH:", self.soil_ph_input)
        self.soil_ec_input = QLineEdit()
        self.soil_ec_input.setPlaceholderText("mS/cm; blank if not measured")
        form.addRow("Soil EC (mS/cm):", self.help_field_row(self.soil_ec_input, "soil_ec"))
        self.soil_moisture_input = QComboBox()
        self.soil_moisture_input.addItems(["Not measured"] + list(SOIL_MOISTURE_LEVELS))
        form.addRow("Soil moisture:", self.soil_moisture_input)
        care_row = QHBoxLayout()

        self.watered_input = QCheckBox("Watered")
        self.water_amount_input = QDoubleSpinBox()
        self.water_amount_input.setRange(0, 100000)
        self.water_amount_input.setDecimals(2)
        self.water_amount_input.setSuffix(" L")
        self.water_amount_input.setEnabled(False)

        care_row.addWidget(self.watered_input)
        care_row.addWidget(QLabel("Amount:"))
        care_row.addWidget(self.water_amount_input)

        form.addRow("Water:", care_row)


        fertilizer_row = QHBoxLayout()

        self.fertilized_input = QCheckBox("Fertilized")


        self.fertilizer_type_input = QComboBox()
        self.fertilizer_type_input.addItems(["Liquid", "Solid"])
        self.fertilizer_type_input.setEnabled(False)

        self.fertilizer_amount_input = QDoubleSpinBox()
        self.fertilizer_amount_input.setRange(0, 100000)
        self.fertilizer_amount_input.setDecimals(2)
        self.fertilizer_amount_input.setEnabled(False)

        self.fertilizer_unit_input = QComboBox()
        self.fertilizer_unit_input.addItems(["ml", "g"])
        self.fertilizer_unit_input.setEnabled(False)

        fertilizer_row.addWidget(self.fertilized_input)
        fertilizer_row.addWidget(QLabel("Type:"))
        fertilizer_row.addWidget(self.fertilizer_type_input)
        fertilizer_row.addWidget(QLabel("Amount:"))
        fertilizer_row.addWidget(self.fertilizer_amount_input)
        fertilizer_row.addWidget(self.fertilizer_unit_input)

        form.addRow("Fertilizer:", fertilizer_row)

        
        self.fertilizer_product_input = QComboBox()
        self.fertilizer_product_input.setEditable(True)
        self.fertilizer_product_input.setInsertPolicy(QComboBox.NoInsert)
        form.addRow("Fertilizer product:", self.fertilizer_product_input)
        self.fertilizer_product_input.setEnabled(False)

        self.watered_input.toggled.connect(self.water_amount_input.setEnabled)
        self.fertilized_input.toggled.connect(
            self.set_fertilizer_controls_enabled
        )
        self.fertilizer_type_input.currentTextChanged.connect(
            self.set_fertilizer_default_unit
        )


        photo_row = QHBoxLayout()
        self.photo_label = QLabel("No photo selected")
        self.photo_label.setMinimumWidth(220)
        self.choose_photo_button = QPushButton("Choose Photo")
        self.choose_photo_button.clicked.connect(self.choose_photo)
        self.clear_photo_button = QPushButton("Clear Photo")
        self.clear_photo_button.clicked.connect(self.clear_photo)
        photo_row.addWidget(self.photo_label, 1)
        photo_row.addWidget(self.choose_photo_button)
        photo_row.addWidget(self.clear_photo_button)
        form.addRow("Log photo:", photo_row)

        self.load_saved_materials()


        field_widgets = {
            "date": self.date_input, "leaves": self.leaves_input,
            "flowers": self.flowers_input, "fruits": self.fruits_input,
            "harvest_amount": self.harvest_amount_input,
            "harvest_weight_g": self.harvest_weight_input,
            "individual_fruit_weights": self.individual_weights_input,
            "disease_status": self.healthy_input,
            "pot_size": self.pot_size_input, "potting_mix": self.potting_mix_input,
            "soil_ph": self.soil_ph_input, "soil_ec": self.soil_ec_input,
            "soil_moisture": self.soil_moisture_input,
            "watered": self.watered_input, "water_liters": self.water_amount_input,
            "fertilized": self.fertilized_input,
            "fertilizer_product": self.fertilizer_product_input,
            "fertilizer_type": self.fertilizer_type_input,
            "fertilizer_amount": self.fertilizer_amount_input,
            "fertilizer_unit": self.fertilizer_unit_input,
            "photo_path": self.choose_photo_button,
        }
        for field, widget in field_widgets.items():
            widget.setToolTip(FIELD_HELP[field][1])
        layout.addLayout(form)

        buttons = QHBoxLayout()
        self.save_button = QPushButton("Save Plant Log")
        self.save_button.clicked.connect(self.save_log)
        buttons.addWidget(self.save_button, 1)

        self.cancel_edit_button = QPushButton("Cancel Edit")
        self.cancel_edit_button.clicked.connect(self.cancel_edit)
        self.cancel_edit_button.setVisible(False)
        buttons.addWidget(self.cancel_edit_button)
        layout.addLayout(buttons)

        layout.addWidget(QLabel("Plant history:"))
        self.history_table = QTableWidget()
        self.history_table.setColumnCount(len(HISTORY_COLUMNS) + len(HISTORY_ACTIONS))
        self.history_table.setHorizontalHeaderLabels(
            [label for _, label in HISTORY_COLUMNS] + list(HISTORY_ACTIONS)
        )
        for index, (field, _label) in enumerate(HISTORY_COLUMNS):
            item = self.history_table.horizontalHeaderItem(index)
            if item and field in FIELD_HELP:
                item.setToolTip(FIELD_HELP[field][1])
        self.history_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Interactive
        )
        self.history_table.horizontalHeader().setStretchLastSection(False)
        layout.addWidget(self.history_table)


    def load_saved_materials(self):
        conn = sqlite3.connect(DB_PATH)
        try:
            mixes = conn.execute(
                "SELECT name FROM potting_mix_catalog ORDER BY name"
            ).fetchall()

            products = conn.execute(
                "SELECT name FROM fertilizer_product_catalog ORDER BY name"
            ).fetchall()
        finally:
            conn.close()

        self.potting_mix_input.clear()
        self.potting_mix_input.addItems([row[0] for row in mixes])

        self.fertilizer_product_input.clear()
        self.fertilizer_product_input.addItems([row[0] for row in products])


    def show_modeless_window(self, dialog):
        """Keep independent windows alive without blocking the main window."""
        dialog.setWindowModality(Qt.NonModal)
        dialog.setWindowFlag(Qt.Window, True)
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        # Native title-bar maximize/restore control (Windows/Linux window manager).
        dialog.setWindowFlag(Qt.WindowMinMaxButtonsHint, True)
        self.open_windows.append(dialog)
        dialog.destroyed.connect(
            lambda _=None, window=dialog: self.open_windows.remove(window)
            if window in self.open_windows else None
        )
        dialog.show()

    def manage_materials(self):
        dialog = MaterialCatalogDialog(self)
        self.show_modeless_window(dialog)

    def export_materials(self):
        """Export both dropdown catalogs without exporting plant records."""
        path, _ = QFileDialog.getSaveFileName(
            self, "Export material catalogs", "plant_materials.json",
            "JSON files (*.json)",
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"

        conn = get_connection()
        try:
            data = {
                "format": "plant-monitor-materials",
                "version": 1,
                "potting_mixes": [row[0] for row in conn.execute(
                    "SELECT name FROM potting_mix_catalog ORDER BY name"
                )],
                "fertilizer_products": [row[0] for row in conn.execute(
                    "SELECT name FROM fertilizer_product_catalog ORDER BY name"
                )],
            }
        except sqlite3.Error as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        finally:
            conn.close()

        try:
            with open(path, "w", encoding="utf-8") as file:
                json.dump(data, file, ensure_ascii=False, indent=2)
                file.write("\n")
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        QMessageBox.information(
            self, "Export complete",
            f"Exported {len(data['potting_mixes'])} potting mixes and "
            f"{len(data['fertilizer_products'])} fertilizer products."
        )

    def import_materials(self):
        """Merge validated catalogs into SQLite; leave existing names intact."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Import material catalogs", "", "JSON files (*.json)"
        )
        if not path:
            return
        try:
            # Prevent accidental loading of extremely large or unrelated files.
            if Path(path).stat().st_size > 2_000_000:
                raise ValueError("The catalog file is too large (maximum 2 MB).")
            with open(path, "r", encoding="utf-8-sig") as file:
                data = json.load(file)
            if not isinstance(data, dict) or data.get("format") != "plant-monitor-materials" or data.get("version") != 1:
                raise ValueError("This is not a supported Plant Monitor materials file.")
            catalogs = []
            for key in ("potting_mixes", "fertilizer_products"):
                names = data.get(key)
                if not isinstance(names, list) or len(names) > 10000:
                    raise ValueError(f"Invalid or missing catalog: {key}.")
                cleaned = []
                for name in names:
                    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 200:
                        raise ValueError(f"Invalid entry in {key}: names must be 1-200 characters.")
                    cleaned.append(name.strip())
                catalogs.append(cleaned)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            QMessageBox.warning(self, "Import failed", str(exc))
            return

        # Preserve any text currently being edited in the dropdowns.
        current_mix = self.potting_mix_input.currentText()
        current_product = self.fertilizer_product_input.currentText()
        conn = get_connection()
        try:
            before = conn.total_changes
            conn.executemany(
                "INSERT OR IGNORE INTO potting_mix_catalog (name) VALUES (?)",
                [(name,) for name in catalogs[0]],
            )
            mix_added = conn.total_changes - before
            before = conn.total_changes
            conn.executemany(
                "INSERT OR IGNORE INTO fertilizer_product_catalog (name) VALUES (?)",
                [(name,) for name in catalogs[1]],
            )
            product_added = conn.total_changes - before
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            QMessageBox.critical(self, "Import failed", str(exc))
            return
        finally:
            conn.close()

        self.load_saved_materials()
        self.potting_mix_input.setCurrentText(current_mix)
        self.fertilizer_product_input.setCurrentText(current_product)
        QMessageBox.information(
            self, "Import complete",
            f"Added {mix_added} potting mixes and {product_added} fertilizer "
            "products. Existing entries were preserved."
        )

    def on_healthy_toggled(self, checked):
        for checkbox in self.issue_inputs.values():
            if checked:
                checkbox.setChecked(False)
            checkbox.setEnabled(not checked)


    def on_issue_toggled(self, checked):
        if checked:
            self.healthy_input.setChecked(False)


    def get_issue_value(self):
        if self.healthy_input.isChecked():
            return json.dumps([])

        selected = [
            name
            for name, checkbox in self.issue_inputs.items()
            if checkbox.isChecked()
        ]
        return json.dumps(selected)


    def set_issue_value(self, value):
        for checkbox in self.issue_inputs.values():
            checkbox.setChecked(False)

        self.healthy_input.setChecked(False)

        if not value or value == "Healthy":
            return

        try:
            decoded = json.loads(value)
            issues = decoded if isinstance(decoded, list) else [str(decoded)]
        except (json.JSONDecodeError, TypeError):
            # Handle old records that stored one plain-text dropdown value.
            issues = [str(value)]

        for issue in issues:
            if issue in self.issue_inputs:
                self.issue_inputs[issue].setChecked(True)


    def set_fertilizer_controls_enabled(self, enabled):
        self.fertilizer_type_input.setEnabled(enabled)
        self.fertilizer_amount_input.setEnabled(enabled)
        self.fertilizer_unit_input.setEnabled(enabled)
        self.fertilizer_product_input.setEnabled(enabled)
        if not enabled:
            self.fertilizer_product_input.setCurrentText("")


    def set_fertilizer_default_unit(self, fertilizer_type):
        unit = "ml" if fertilizer_type == "Liquid" else "g"
        self.fertilizer_unit_input.setCurrentText(unit)


    def get_care_values(self):
        water_liters = None
        if self.watered_input.isChecked() and self.water_amount_input.value() > 0:
            water_liters = self.water_amount_input.value()

        fertilizer_type = None
        fertilizer_amount = None
        fertilizer_unit = None

        if (
            self.fertilized_input.isChecked()
            and self.fertilizer_amount_input.value() > 0
        ):
            fertilizer_type = self.fertilizer_type_input.currentText()
            fertilizer_amount = self.fertilizer_amount_input.value()
            fertilizer_unit = self.fertilizer_unit_input.currentText()

        return (
            water_liters,
            fertilizer_type,
            fertilizer_amount,
            fertilizer_unit,
        )



    def set_care_values(
        self,
        water_liters,
        fertilizer_type,
        fertilizer_amount,
        fertilizer_unit,
        watered=False,
        fertilized=False,
    ):
        self.watered_input.setChecked(bool(watered))
        self.water_amount_input.setEnabled(bool(watered))
        self.water_amount_input.setValue(
            float(water_liters) if water_liters is not None else 0
        )

        self.fertilized_input.setChecked(bool(fertilized))
        self.set_fertilizer_controls_enabled(bool(fertilized))

        if fertilizer_type is not None:
            self.fertilizer_type_input.setCurrentText(fertilizer_type)

        self.fertilizer_amount_input.setValue(
            float(fertilizer_amount) if fertilizer_amount is not None else 0
        )

        if fertilizer_unit is not None:
            self.fertilizer_unit_input.setCurrentText(fertilizer_unit)





    def load_plants(self):
        current_id = self.plant_combo.currentData()
        conn = get_connection()
        try:
            plants = conn.execute(
                "SELECT id, name FROM plants ORDER BY name"
            ).fetchall()
        finally:
            conn.close()

        self.plant_combo.blockSignals(True)
        self.plant_combo.clear()
        for plant_id, name in plants:
            self.plant_combo.addItem(name, plant_id)

        if current_id is not None:
            index = self.plant_combo.findData(current_id)
            if index >= 0:
                self.plant_combo.setCurrentIndex(index)

        self.plant_combo.blockSignals(False)
        self.load_history()

    def on_plant_changed(self):
        self.cancel_edit()
        self.load_history()

    def add_plant(self):
        name, ok = QInputDialog.getText(self, "Add Plant", "Plant name:")
        if not ok:
            return
        name = name.strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Enter a plant name.")
            return

        conn = get_connection()
        try:
            conn.execute("INSERT INTO plants (name) VALUES (?)", (name,))
            conn.commit()
        finally:
            conn.close()

        self.load_plants()
        index = self.plant_combo.findText(name)
        if index >= 0:
            self.plant_combo.setCurrentIndex(index)

    def delete_plant(self):
        plant_id = self.plant_combo.currentData()
        if plant_id is None:
            QMessageBox.warning(self, "No plant selected", "Select a plant first.")
            return

        answer = QMessageBox.question(
            self,
            "Delete plant",
            "Delete this plant and all its logs and photos? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        conn = get_connection()
        try:
            paths = conn.execute(
                "SELECT photo_path FROM growth_data WHERE plant_id = ?",
                (plant_id,),
            ).fetchall()
            conn.execute("DELETE FROM growth_data WHERE plant_id = ?", (plant_id,))
            conn.execute("DELETE FROM plants WHERE id = ?", (plant_id,))
            conn.commit()
        finally:
            conn.close()

        for (path,) in paths:
            remove_photo(path)

        self.cancel_edit()
        self.load_plants()

    def choose_photo(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose log photo",
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)",
        )
        if path:
            self.selected_photo_source = Path(path)
            self.photo_label.setText(self.selected_photo_source.name)

    def clear_photo(self):
        self.selected_photo_source = None
        self.editing_photo_path = None
        self.photo_label.setText("No photo selected")

    def store_selected_photo(self, plant_id, log_id):
        if self.selected_photo_source is None:
            return self.editing_photo_path

        if not self.selected_photo_source.is_file():
            raise FileNotFoundError("The selected photo could not be found.")

        plant_dir = PHOTOS_DIR / str(plant_id)
        plant_dir.mkdir(parents=True, exist_ok=True)
        suffix = self.selected_photo_source.suffix.lower() or ".img"
        destination = plant_dir / f"log_{log_id}{suffix}"
        shutil.copy2(self.selected_photo_source, destination)

        self.selected_photo_source = None
        return destination.relative_to(BASE_DIR).as_posix()

    def on_individual_mode_changed(self, enabled):
        self.individual_weights_input.setEnabled(enabled)
        self.harvest_amount_input.setReadOnly(enabled)
        self.harvest_weight_input.setReadOnly(enabled)
        if enabled:
            self.update_individual_totals()

    def update_individual_totals(self):
        if not self.individual_weights_enabled.isChecked():
            return
        try:
            weights = parse_fruit_weights(self.individual_weights_input.toPlainText())
        except ValueError:
            self.harvest_amount_input.setValue(0)
            self.harvest_weight_input.setText("")
            return
        self.harvest_amount_input.setValue(len(weights))
        self.harvest_weight_input.setText(str(sum(weights)) if weights else "")

    def save_log(self):
        plant_id = self.plant_combo.currentData()
        if plant_id is None:
            QMessageBox.warning(
                self, "No plant selected", "Add or select a plant first."
            )
            return

        entry_date = self.date_input.date().toString("yyyy-MM-dd")
        new_pot_size = self.pot_size_input.text().strip()
        watered = int(self.watered_input.isChecked())
        fertilized = int(self.fertilized_input.isChecked())
        disease_status = self.get_issue_value()
        (
            water_liters,
            fertilizer_type,
            fertilizer_amount,
            fertilizer_unit,
        ) = self.get_care_values()

        harvest_amount = self.harvest_amount_input.value()
        harvest_weight_text = self.harvest_weight_input.text().strip()
        individual_fruit_weights = None
        if self.individual_weights_enabled.isChecked():
            try:
                weights = parse_fruit_weights(self.individual_weights_input.toPlainText())
                if not weights:
                    raise ValueError("Enter at least one individual fruit weight.")
                individual_fruit_weights = json.dumps(weights)
                harvest_amount = len(weights)
                harvest_weight_text = str(sum(weights))
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid individual weights", str(exc))
                return

        potting_mix = self.potting_mix_input.currentText().strip() or None
        fertilizer_product = (
            self.fertilizer_product_input.currentText().strip() or None
        ) if fertilized else None


        try:
            harvest_weight_g = float(harvest_weight_text) if harvest_weight_text else None
            if harvest_weight_g is not None and harvest_weight_g < 0:
                raise ValueError
        except ValueError:
            QMessageBox.warning(
                self,
                "Invalid harvest weight",
                "Enter a non-negative weight in grams.",
            )
            return


        try:
            soil_ph = parse_optional_soil_value(
                self.soil_ph_input.text(), "Soil pH", 14.0
            )
            soil_ec = parse_optional_soil_value(
                self.soil_ec_input.text(), "Soil EC"
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid soil measurement", str(exc))
            return
        soil_moisture = self.soil_moisture_input.currentText()
        if soil_moisture == "Not measured":
            soil_moisture = None

        editing = self.editing_log_id is not None

        conn = get_connection()
        old_photo_path = None
        try:
            current = conn.execute(
                "SELECT pot_size FROM plants WHERE id = ?", (plant_id,)
            ).fetchone()
            current_pot_size = current[0] if current else None
            pot_size_for_log = (
                new_pot_size or self.editing_pot_size
                if editing
                else new_pot_size or current_pot_size
            )

            if potting_mix:
                conn.execute(
                    "INSERT OR IGNORE INTO potting_mix_catalog (name) VALUES (?)",
                    (potting_mix,),
                )

            if fertilizer_product:
                conn.execute(
                    "INSERT OR IGNORE INTO fertilizer_product_catalog (name) VALUES (?)",
                    (fertilizer_product,),
                )

            record = {
                "date": entry_date,
                "leaves": self.leaves_input.value(),
                "flowers": self.flowers_input.value(),
                "fruits": self.fruits_input.value(),
                "disease_status": disease_status,
                "pot_size": pot_size_for_log,
                "potting_mix": potting_mix,
                "soil_ph": soil_ph,
                "soil_ec": soil_ec,
                "soil_moisture": soil_moisture,
                "watered": watered,
                "water_liters": water_liters,
                "fertilized": fertilized,
                "fertilizer_product": fertilizer_product,
                "fertilizer_type": fertilizer_type,
                "fertilizer_amount": fertilizer_amount,
                "fertilizer_unit": fertilizer_unit,
                "harvest_amount": harvest_amount,
                "harvest_weight_g": harvest_weight_g,
                "individual_fruit_weights": individual_fruit_weights,
                "photo_path": None,
            }

            if editing:
                existing = conn.execute(
                    "SELECT photo_path FROM growth_data WHERE id = ?",
                    (self.editing_log_id,),
                ).fetchone()
                old_photo_path = existing[0] if existing else None
                log_id = self.editing_log_id
            else:
                # The photo path is filled after the new log receives its ID.
                cursor = conn.execute(
                    LOG_INSERT_SQL,
                    (plant_id,) + log_parameters(record),
                )
                log_id = cursor.lastrowid


            new_photo_path = self.store_selected_photo(plant_id, log_id)
            record["photo_path"] = new_photo_path

            if editing:
                conn.execute(
                    LOG_UPDATE_SQL, log_parameters(record) + (log_id,)
                )
            else:
                conn.execute(
                    "UPDATE growth_data SET photo_path = ? WHERE id = ?",
                    (new_photo_path, log_id),
                )


            if new_pot_size:
                conn.execute(
                    "UPDATE plants SET pot_size = ? WHERE id = ?",
                    (new_pot_size, plant_id),
                )

            refresh_care_dates(conn, plant_id)
            conn.commit()
        except Exception as exc:
            conn.rollback()
            QMessageBox.critical(self, "Save failed", str(exc))
            return
        finally:
            conn.close()

        if old_photo_path and old_photo_path != new_photo_path:
            remove_photo(old_photo_path)
            

        self.cancel_edit()
        self.load_saved_materials()
        self.potting_mix_input.setCurrentText("")
        self.fertilizer_product_input.setCurrentText("")
        self.load_history()

    def edit_log(self, log_id):
        conn = get_connection()
        try:
            row = conn.execute(
                f"SELECT {LOG_SELECT} FROM growth_data WHERE id = ?",
                (log_id,),
            ).fetchone()
        finally:
            conn.close()

        if not row:
            return

        record = log_record(row)
        date_text = record["date"]
        leaves = record["leaves"]
        flowers = record["flowers"]
        fruits = record["fruits"]
        disease = record["disease_status"]
        pot_size = record["pot_size"]
        watered = record["watered"]
        fertilized = record["fertilized"]
        water_liters = record["water_liters"]
        fertilizer_type = record["fertilizer_type"]
        fertilizer_amount = record["fertilizer_amount"]
        fertilizer_unit = record["fertilizer_unit"]
        potting_mix = record["potting_mix"]
        self.soil_ph_input.setText(
            "" if record["soil_ph"] is None else str(record["soil_ph"])
        )
        self.soil_ec_input.setText(
            "" if record["soil_ec"] is None else str(record["soil_ec"])
        )
        self.soil_moisture_input.setCurrentText(
            record["soil_moisture"] or "Not measured"
        )
        fertilizer_product = record["fertilizer_product"]
        harvest_amount = record["harvest_amount"]
        harvest_weight_g = record["harvest_weight_g"]
        photo_path = record["photo_path"]
        individual_fruit_weights = record["individual_fruit_weights"]
        self.editing_log_id = log_id
        self.editing_pot_size = pot_size
        self.editing_photo_path = photo_path
        self.selected_photo_source = None

        self.date_input.setDate(
            QDate.fromString(date_text or "", "yyyy-MM-dd")
            if date_text else QDate.currentDate()
        )
        self.leaves_input.setValue(leaves or 0)
        self.flowers_input.setValue(flowers or 0)
        self.fruits_input.setValue(fruits or 0)

        self.set_issue_value(disease)
        self.set_care_values(
            water_liters,
            fertilizer_type,
            fertilizer_amount,
            fertilizer_unit,
            watered,
            fertilized,
        )

        self.potting_mix_input.setCurrentText(potting_mix or "")
        self.fertilizer_product_input.setCurrentText(
            (fertilizer_product or "") if fertilized else ""
        )


        self.pot_size_input.clear()

        self.individual_weights_enabled.setChecked(False)
        self.individual_weights_input.setPlainText("")
        self.harvest_amount_input.setValue(harvest_amount or 0)
        self.harvest_weight_input.setText(
            "" if harvest_weight_g is None else str(harvest_weight_g)
        )

        if individual_fruit_weights:
            weights = json.loads(individual_fruit_weights)
            self.individual_weights_input.setPlainText("\n".join(map(str, weights)))
            self.individual_weights_enabled.setChecked(True)
        self.photo_label.setText(
            Path(photo_path).name if photo_path else "No photo selected"
        )

        self.save_button.setText("Update Plant Log")
        self.cancel_edit_button.setVisible(True)

    def cancel_edit(self):
        self.editing_log_id = None
        self.editing_pot_size = None
        self.editing_photo_path = None
        self.selected_photo_source = None
        self.save_button.setText("Save Plant Log")
        self.cancel_edit_button.setVisible(False)

        self.date_input.setDate(QDate.currentDate())
        self.leaves_input.setValue(0)
        self.flowers_input.setValue(0)
        self.fruits_input.setValue(0)
        self.set_issue_value(None)
        self.pot_size_input.clear()
        self.soil_ph_input.clear()
        self.soil_ec_input.clear()
        self.soil_moisture_input.setCurrentText("Not measured")
        self.watered_input.setChecked(False)
        self.fertilized_input.setChecked(False)
        self.water_amount_input.setValue(0)
        self.water_amount_input.setEnabled(False)

        self.fertilizer_amount_input.setValue(0)
        self.fertilizer_type_input.setCurrentText("Liquid")
        self.fertilizer_unit_input.setCurrentText("ml")
        self.set_fertilizer_controls_enabled(False)

        self.individual_weights_enabled.setChecked(False)
        self.individual_weights_input.clear()
        self.harvest_amount_input.setValue(0)
        self.harvest_weight_input.clear()

        self.potting_mix_input.setCurrentText("")
        self.fertilizer_product_input.setCurrentText("")


        self.photo_label.setText("No photo selected")

    def load_history(self):
        plant_id = self.plant_combo.currentData()
        self.history_table.setRowCount(0)
        self.update_care_label(plant_id)
        if plant_id is None:
            return

        conn = get_connection()
        try:
            rows = conn.execute(
                f"SELECT id, {LOG_SELECT} FROM growth_data "
                "WHERE plant_id = ? ORDER BY date DESC, id DESC",
                (plant_id,),
            ).fetchall()
        finally:
            conn.close()

        self.history_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            log_id = row[0]
            record = log_record(row[1:])
            photo_path = record["photo_path"]
            values = []
            for field, _label in HISTORY_COLUMNS:
                value = record[field]
                if field == "disease_status":
                    text = self.display_issue_value(value)
                elif field in ("watered", "fertilized"):
                    text = "Yes" if value else "No"
                elif field == "photo_path":
                    text = Path(value).name if value else ""
                else:
                    text = "" if value is None else str(value)
                values.append(text)

            for column, value in enumerate(values):
                self.history_table.setItem(
                    row_index, column, QTableWidgetItem(value)
                )

            if photo_path:
                button = QPushButton("Open")
                button.clicked.connect(
                    lambda _, p=photo_path: self.open_photo(p)
                )
                self.history_table.setCellWidget(row_index, len(HISTORY_COLUMNS) - 1, button)

            edit_button = QPushButton("Edit")
            edit_button.clicked.connect(partial(self.edit_log, log_id))
            self.history_table.setCellWidget(row_index, len(HISTORY_COLUMNS), edit_button)


            delete_button = QPushButton("Delete")
            delete_button.clicked.connect(
                lambda _, entry_id=log_id: self.delete_log(entry_id)
            )
            self.history_table.setCellWidget(row_index, len(HISTORY_COLUMNS) + 1, delete_button)


    def display_issue_value(self, value):
        if not value or value == "Healthy":
            return "Healthy"

        try:
            issues = json.loads(value)
            if isinstance(issues, list):
                return ", ".join(issues) if issues else "Healthy"
        except (json.JSONDecodeError, TypeError):
            pass

        return str(value)


    def open_photo(self, relative_path):
        path = (BASE_DIR / relative_path).resolve()
        try:
            if path.is_file() and path.is_relative_to(PHOTOS_DIR.resolve()):
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            else:
                QMessageBox.warning(self, "Photo unavailable", "Photo file not found.")
        except (OSError, ValueError):
            QMessageBox.warning(self, "Photo unavailable", "Photo file not found.")

    def delete_log(self, log_id):
        answer = QMessageBox.question(
            self, "Delete entry", "Delete this plant log and its photo?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT plant_id, photo_path FROM growth_data WHERE id = ?",
                (log_id,),
            ).fetchone()
            if not row:
                return
            plant_id, photo_path = row
            conn.execute("DELETE FROM growth_data WHERE id = ?", (log_id,))
            refresh_care_dates(conn, plant_id)
            conn.commit()
        finally:
            conn.close()

        remove_photo(photo_path)
        if self.editing_log_id == log_id:
            self.cancel_edit()
        self.load_history()

    def update_care_label(self, plant_id):
        """Show current care state and cumulative recorded plant activity."""
        if plant_id is None:
            self.care_label.setText("")
            return

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT pot_size, last_watered, last_fertilized "
                "FROM plants WHERE id = ?", (plant_id,)
            ).fetchone()
            totals = conn.execute("""
                SELECT COALESCE(SUM(CASE WHEN harvest_amount > 0
                           THEN harvest_amount ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN harvest_weight_g >= 0
                           THEN harvest_weight_g ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN watered = 1 AND water_liters > 0
                           THEN water_liters ELSE 0 END), 0)
                FROM growth_data WHERE plant_id = ?
            """, (plant_id,)).fetchone()
        finally:
            conn.close()

        if row:
            pot_size, last_watered, last_fertilized = row
            fruit_count, harvest_weight, water_used = totals
            self.care_label.setText(
                f"Pot size: {pot_size or 'not set'} | "
                f"Last watered: {last_watered or 'never'} | "
                f"Last fertilized: {last_fertilized or 'never'} | "
                f"Total harvest amount: {fruit_count} | "
                f"Total harvest weight: {harvest_weight:.2f} g | "
                f"Total water used: {water_used:.2f} L"
            )

    def export_csv(self):
        """Choose plants and an inclusive date range for a multi-plant CSV."""
        conn = get_connection()
        try:
            plants = conn.execute(
                "SELECT id, name FROM plants ORDER BY name, id"
            ).fetchall()
            bounds = conn.execute(
                "SELECT MIN(date), MAX(date) FROM growth_data"
            ).fetchone()
        finally:
            conn.close()
        if not plants:
            QMessageBox.information(self, "No plants", "Add a plant first.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Export plant logs")
        dialog.resize(480, 440)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Select plants to export:"))
        plant_checks = {}
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        panel_layout = QVBoxLayout(panel)
        for plant_id, name in plants:
            checkbox = QCheckBox(f"{name} (ID {plant_id})")
            checkbox.setChecked(True)
            plant_checks[plant_id] = checkbox
            panel_layout.addWidget(checkbox)
        panel_layout.addStretch()
        scroll.setWidget(panel)
        layout.addWidget(scroll)
        date_row = QHBoxLayout()
        start_edit = QDateEdit()
        end_edit = QDateEdit()
        start_text, end_text = bounds
        start_date = QDate.fromString(start_text, "yyyy-MM-dd") if start_text else QDate.currentDate()
        end_date = QDate.fromString(end_text, "yyyy-MM-dd") if end_text else QDate.currentDate()
        for widget, value in ((start_edit, start_date), (end_edit, end_date)):
            widget.setCalendarPopup(True)
            widget.setDisplayFormat("yyyy-MM-dd")
            widget.setDate(value)
        date_row.addWidget(QLabel("From:"))
        date_row.addWidget(start_edit)
        date_row.addWidget(QLabel("To:"))
        date_row.addWidget(end_edit)
        layout.addLayout(date_row)
        export_button = QPushButton("Export selected logs to CSV")
        layout.addWidget(export_button)

        def export_selected():
            ids = [pid for pid, checkbox in plant_checks.items()
                   if checkbox.isChecked()]
            start = start_edit.date().toString("yyyy-MM-dd")
            end = end_edit.date().toString("yyyy-MM-dd")
            if not ids or start > end:
                QMessageBox.warning(dialog, "Invalid selection",
                    "Select at least one plant and a valid date range.")
                return
            path, _ = QFileDialog.getSaveFileName(
                dialog, "Export logs to CSV", "plant_logs.csv", "CSV files (*.csv)"
            )
            if not path:
                return
            if not path.lower().endswith(".csv"):
                path += ".csv"
            placeholders = ", ".join("?" for _ in ids)
            conn = get_connection()
            try:
                rows = conn.execute(
                    f"SELECT p.name, {', '.join('g.' + f for f in LOG_FIELDS)} "
                    "FROM growth_data g JOIN plants p ON p.id = g.plant_id "
                    f"WHERE g.plant_id IN ({placeholders}) "
                    "AND g.date BETWEEN ? AND ? "
                    "ORDER BY p.name, g.date, g.id",
                    tuple(ids) + (start, end),
                ).fetchall()
            except sqlite3.Error as exc:
                QMessageBox.critical(dialog, "Export failed", str(exc))
                return
            finally:
                conn.close()
            try:
                with open(path, "w", newline="", encoding="utf-8-sig") as file:
                    writer = csv.writer(file)
                    writer.writerow(["Plant"] + [label for _, label in HISTORY_COLUMNS])
                    for name, *values in rows:
                        record = log_record(values)
                        record["disease_status"] = self.display_issue_value(
                            record["disease_status"]
                        )
                        writer.writerow([name] + [record[field] for field, _ in HISTORY_COLUMNS])
            except OSError as exc:
                QMessageBox.critical(dialog, "Export failed", str(exc))
                return
            QMessageBox.information(dialog, "Export complete",
                                    f"Exported {len(rows)} logs.")

        export_button.clicked.connect(export_selected)
        self.show_modeless_window(dialog)

    def backup_database(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save database backup", "plant_monitor_backup.db",
            "SQLite database (*.db)",
        )
        if not path:
            return
        if not path.lower().endswith(".db"):
            path += ".db"

        source = get_connection()
        destination = None
        try:
            destination = sqlite3.connect(path)
            source.backup(destination)
            destination.commit()
        except sqlite3.Error as exc:
            QMessageBox.critical(self, "Backup failed", str(exc))
            return
        finally:
            if destination is not None:
                destination.close()
            source.close()

        QMessageBox.information(self, "Backup complete", f"Database saved to:\n{path}")

    def show_growth_chart(self):
        """Interactive grouped bar chart with date/metric selection and exports."""
        plant_id = self.plant_combo.currentData()
        if plant_id is None:
            QMessageBox.warning(self, "No plant selected", "Select a plant first.")
            return
        conn = get_connection()
        try:
            rows = conn.execute(
                f"SELECT {LOG_SELECT} FROM growth_data WHERE plant_id = ? "
                "ORDER BY date, id", (plant_id,)
            ).fetchall()
        finally:
            conn.close()
        if not rows:
            QMessageBox.information(self, "No data", "Add a log to see the chart.")
            return
        records = [log_record(row) for row in rows]
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Growth chart: {self.plant_combo.currentText()}")
        dialog.resize(1050, 680)
        layout = QVBoxLayout(dialog)
        date_row = QHBoxLayout()
        dates = [date.fromisoformat(record["date"]) for record in records]
        start_edit, end_edit = QDateEdit(), QDateEdit()
        for widget, value in ((start_edit, min(dates)), (end_edit, max(dates))):
            widget.setCalendarPopup(True)
            widget.setDisplayFormat("yyyy-MM-dd")
            widget.setDate(QDate(value.year, value.month, value.day))
        date_row.addWidget(QLabel("From:"))
        date_row.addWidget(start_edit)
        date_row.addWidget(QLabel("To:"))
        date_row.addWidget(end_edit)
        date_row.addStretch()
        layout.addLayout(date_row)
        metric_row = QHBoxLayout()
        metric_row.addWidget(QLabel("Plot:"))
        checks = {}
        soil_metric_row = QHBoxLayout()
        soil_metric_row.addWidget(QLabel("Soil:"))
        for field, label in GROWTH_METRICS:
            check = QCheckBox(label)
            check.setChecked(field in ("leaves", "flowers", "fruits"))
            checks[field] = check
            if field in ("soil_ph", "soil_ec"):
                soil_metric_row.addWidget(check)
            else:
                metric_row.addWidget(check)
        soil_metric_row.addStretch()
        layout.addLayout(metric_row)
        layout.addLayout(soil_metric_row)
        figure = Figure(figsize=(10, 5))
        canvas = FigureCanvasQTAgg(figure)
        canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        canvas.setMinimumHeight(260)
        layout.addWidget(canvas, 1)
        status = QLabel("")
        layout.addWidget(status)
        buttons = QHBoxLayout()
        refresh_button = QPushButton("Update data")
        buttons.addWidget(refresh_button)
        chart_help = QPushButton("Chart help")
        chart_help.clicked.connect(lambda: self.show_help("Growth charts"))
        buttons.addWidget(chart_help)
        data_button = QPushButton("Export plotted data (CSV)")
        image_button = QPushButton("Export plot (PNG/SVG/PDF)")
        buttons.addWidget(data_button)
        buttons.addWidget(image_button)
        buttons.addStretch()
        layout.addLayout(buttons)
        state = {"records": [], "fields": [], "axis_count": 1}

        def update_plot():
            first = start_edit.date().toPyDate()
            last = end_edit.date().toPyDate()
            selected = [key for key, _ in GROWTH_METRICS
                        if checks[key].isChecked()]
            filtered = [r for r in records
                        if first <= date.fromisoformat(r["date"]) <= last]
            state["records"] = filtered
            state["fields"] = selected
            figure.clear()
            ax = figure.add_subplot(111)
            if first > last:
                status.setText("Start date must not be after end date.")
            elif not selected:
                status.setText("Select at least one parameter to plot.")
            elif not filtered:
                status.setText("No entries for the selected plant and date range.")
            else:
                status.setText(
                    f"Showing {len(filtered)} log entries. Mixed units share one axis; "
                    "missing values are omitted."
                )
                from matplotlib.dates import date2num
                xdates = [date.fromisoformat(r["date"]) for r in filtered]
                # Same-date logs receive separate groups to avoid overlap.
                day_counts = {}
                day_totals = {}
                for d in xdates:
                    day_totals[d] = day_totals.get(d, 0) + 1
                positions = []
                for d in xdates:
                    index = day_counts.get(d, 0)
                    day_counts[d] = index + 1
                    positions.append(date2num(d) +
                                     (index - (day_totals[d] - 1) / 2) * 0.75)
                width = min(0.65 / len(selected), 0.35)
                unit_for = {
                    "leaves": "Count", "flowers": "Count", "fruits": "Count",
                    "harvest_amount": "Count", "harvest_weight_g": "Weight (g)",
                    "water_liters": "Water (L)", "disease_status": "Issue (0/1)",
                    "soil_ph": "Soil pH", "soil_ec": "Soil EC (mS/cm)",
                    "watered": "Care event (0/1)",
                    "fertilized": "Care event (0/1)",
                }
                units = list(dict.fromkeys(unit_for[f] for f in selected))
                axes = {units[0]: ax}
                for axis_index, unit in enumerate(units[1:], start=1):
                    secondary = ax.twinx()
                    if axis_index > 1:
                        secondary.spines["right"].set_position(
                            ("outward", 52 * (axis_index - 1))
                        )
                    secondary.patch.set_visible(False)
                    axes[unit] = secondary
                for unit, axis in axes.items():
                    axis.set_ylabel(unit)
                    if unit in ("Issue (0/1)", "Care event (0/1)"):
                        axis.set_ylim(0, 1.2)
                for j, field in enumerate(selected):
                    heights = [
                        issue_indicator(r[field]) if field == "disease_status"
                        else int(bool(r[field])) if field in ("watered", "fertilized")
                        else float(r[field]) if r[field] is not None else float("nan")
                        for r in filtered
                    ]
                    offsets = [x + (j - (len(selected)-1)/2) * width
                               for x in positions]
                    label = dict(GROWTH_METRICS)[field]
                    axes[unit_for[field]].bar(
                        offsets, heights, width=width, label=label,
                        color=f"C{j % 10}", zorder=2
                    )
                # Preserve pot-size shading, including the state at the
                # beginning of a filtered interval.
                last_size = None
                for r in records:
                    if date.fromisoformat(r["date"]) > last:
                        break
                    if r["pot_size"]:
                        last_size = r["pot_size"]
                    if first <= date.fromisoformat(r["date"]) <= last:
                        r["_effective_pot_size"] = last_size
                palette = ["tab:blue", "tab:orange", "tab:green",
                           "tab:purple", "tab:brown", "tab:gray"]
                colors = {}
                for i, r in enumerate(filtered):
                    size = r.get("_effective_pot_size")
                    if not size:
                        continue
                    if size not in colors:
                        colors[size] = palette[len(colors) % len(palette)]
                    left = positions[i] - 0.37
                    right = (positions[i + 1] - 0.37 if i + 1 < len(positions)
                             else positions[i] + 0.38)
                    if right <= left:
                        right = left + 0.75
                    ax.axvspan(left, right, color=colors[size], alpha=0.12,
                               zorder=0)
                handles, labels = [], []
                for axis in axes.values():
                    axis_handles, axis_labels = axis.get_legend_handles_labels()
                    handles.extend(axis_handles)
                    labels.extend(axis_labels)
                handles.extend(Patch(facecolor=c, alpha=0.2,
                                     label=f"Pot size: {size}")
                               for size, c in colors.items())
                labels.extend(f"Pot size: {size}" for size in colors)
                ax.legend(handles, labels, fontsize="small")
                ax.xaxis_date()
                locator = AutoDateLocator()
                ax.xaxis.set_major_locator(locator)
                ax.xaxis.set_major_formatter(ConciseDateFormatter(locator))

                ax.set_xlabel("Date")
                ax.set_title("Growth, harvest and soil measurements")
                ax.grid(axis="y", alpha=0.25)
            figure.autofmt_xdate()
            # Reserve just enough room for extra right-hand axes, in pixels.
            # A fixed fractional margin wastes space on maximized windows.
            axis_count = len(axes) if first <= last and selected and filtered else 1
            state["axis_count"] = axis_count
            canvas_width = max(canvas.width(), 600)
            right_margin_px = 55 + 76 * max(0, axis_count - 2)
            right_fraction = max(0.53, min(0.96,
                1.0 - right_margin_px / canvas_width))
            figure.subplots_adjust(left=0.065, right=right_fraction,
                                   bottom=0.13, top=0.94)
            canvas.draw_idle()
            data_button.setEnabled(bool(filtered and selected and first <= last))
            image_button.setEnabled(bool(filtered and selected and first <= last))

        def export_data():
            path, _ = QFileDialog.getSaveFileName(
                dialog, "Export plotted data", "growth_plot_data.csv",
                "CSV files (*.csv)")
            if not path:
                return
            if not path.lower().endswith(".csv"):
                path += ".csv"
            try:
                with open(path, "w", newline="", encoding="utf-8-sig") as file:
                    writer = csv.writer(file)
                    writer.writerow(["Date"] + [dict(GROWTH_METRICS)[f]
                                                 for f in state["fields"]]
                                    + ["Pot Size"])
                    writer.writerows(growth_export_rows(state["records"],
                                                        state["fields"]))
            except OSError as exc:
                QMessageBox.critical(dialog, "Export failed", str(exc))

        def export_plot():
            path, _ = QFileDialog.getSaveFileName(
                dialog, "Export plot", "growth_chart.png",
                "PNG image (*.png);;SVG vector (*.svg);;PDF document (*.pdf)")
            if not path:
                return
            suffix = Path(path).suffix.lower()
            if suffix not in (".png", ".svg", ".pdf"):
                path += ".png"
            try:
                figure.savefig(path, dpi=200, bbox_inches="tight")
            except (OSError, ValueError) as exc:
                QMessageBox.critical(dialog, "Export failed", str(exc))

        def refresh_from_selected_plant():
            """Reload current plant's saved logs without closing the chart."""
            nonlocal records
            selected_id = self.plant_combo.currentData()
            if selected_id is None:
                QMessageBox.warning(dialog, "No plant selected", "Select a plant first.")
                return
            conn = get_connection()
            try:
                fresh_rows = conn.execute(
                    f"SELECT {LOG_SELECT} FROM growth_data WHERE plant_id = ? "
                    "ORDER BY date, id", (selected_id,)
                ).fetchall()
            except sqlite3.Error as exc:
                QMessageBox.critical(dialog, "Refresh failed", str(exc))
                return
            finally:
                conn.close()
            records = [log_record(row) for row in fresh_rows]
            dialog.setWindowTitle(
                f"Growth chart: {self.plant_combo.currentText()}"
            )
            if records:
                dates = [date.fromisoformat(r["date"]) for r in records]
                start_edit.blockSignals(True)
                end_edit.blockSignals(True)
                first, last = min(dates), max(dates)
                start_edit.setDate(QDate(first.year, first.month, first.day))
                end_edit.setDate(QDate(last.year, last.month, last.day))
                start_edit.blockSignals(False)
                end_edit.blockSignals(False)
            update_plot()

        refresh_button.clicked.connect(refresh_from_selected_plant)
        def on_canvas_resize(_event):
            """Reclaim horizontal plotting space after maximize or manual resize."""
            count = state["axis_count"]
            width = max(canvas.width(), 600)
            margin = 55 + 76 * max(0, count - 2)
            right = max(0.53, min(0.96, 1.0 - margin / width))
            figure.subplots_adjust(left=0.065, right=right,
                                   bottom=0.13, top=0.94)
            canvas.draw_idle()

        canvas.mpl_connect("resize_event", on_canvas_resize)
        start_edit.dateChanged.connect(update_plot)
        end_edit.dateChanged.connect(update_plot)
        for check in checks.values():
            check.toggled.connect(update_plot)
        data_button.clicked.connect(export_data)
        image_button.clicked.connect(export_plot)
        update_plot()
        self.show_modeless_window(dialog)

    def harvest_statistics_text(self, plant_id):
        """Calculate the display text for the selected plant from saved logs."""
        conn = get_connection()
        try:
            rows = conn.execute("""
                SELECT harvest_amount, harvest_weight_g, individual_fruit_weights FROM growth_data
                WHERE plant_id = ? AND harvest_amount > 0
                AND harvest_weight_g IS NOT NULL AND harvest_weight_g >= 0
            """, (plant_id,)).fetchall()
        finally:
            conn.close()
        summary = harvest_summary([(n, w) for n, w, _ in rows])
        if summary is None:
            return ("No complete harvest entries found. Enter both an amount "
                    "harvested and a harvest weight for at least one log.")
        individual = []
        for _, _, raw in rows:
            if raw:
                individual.extend(json.loads(raw))
        individual_text = (
            f"Individually weighed fruits: {len(individual)}\n"
            f"Median: {statistics.median(individual):.2f} g\n"
            f"Sample standard deviation: "
            f"{statistics.stdev(individual):.2f} g\n"
            if len(individual) > 1 else
            (f"Individually weighed fruits: {len(individual)}\n"
             f"Median: {individual[0]:.2f} g\n"
             "Sample standard deviation: N/A\n" if individual else
             "No individual fruit weights recorded.\n")
        )
        sd = summary["per_harvest_stdev_g"]
        std_text = f"{sd:.2f} g" if sd is not None else "N/A (one harvest entry)"
        message = (
            f"Complete harvest entries: {summary['harvests']}\n"
            f"Total fruits harvested: {summary['fruits']}\n"
            f"Total harvest weight: {summary['weight_g']:.2f} g\n\n"
            "Per fruit (weighted across all harvested fruits):\n"
            f"Mean weight: {summary['per_fruit_mean_g']:.2f} g\n"
            "Individual-fruit statistics (recorded weights only):\n"
            f"{individual_text}\n"
            "Per harvest (each harvest contributes one mean weight):\n"
            f"Mean: {summary['per_harvest_mean_g']:.2f} g/fruit\n"
            f"Median: {summary['per_harvest_median_g']:.2f} g/fruit\n"
            f"Sample standard deviation: {std_text}"
        )
        return message

    def show_harvest_statistics(self):
        plant_id = self.plant_combo.currentData()
        if plant_id is None:
            QMessageBox.warning(self, "No plant selected", "Select a plant first.")
            return
        dialog = QDialog(self)
        dialog.resize(520, 360)
        layout = QVBoxLayout(dialog)
        label = QLabel()
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        layout.addWidget(label, 1)
        refresh_button = QPushButton("Update data")
        layout.addWidget(refresh_button)

        def refresh_statistics():
            selected_id = self.plant_combo.currentData()
            if selected_id is None:
                QMessageBox.warning(dialog, "No plant selected", "Select a plant first.")
                return
            try:
                message = self.harvest_statistics_text(selected_id)
            except (sqlite3.Error, ValueError, TypeError, json.JSONDecodeError) as exc:
                QMessageBox.critical(dialog, "Refresh failed", str(exc))
                return
            dialog.setWindowTitle(
                f"Harvest Statistics: {self.plant_combo.currentText()}"
            )
            label.setText(message)

        refresh_button.clicked.connect(refresh_statistics)
        refresh_statistics()
        self.show_modeless_window(dialog)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PlantMonitor()
    window.show()
    sys.exit(app.exec_())
