import csv
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.figure import Figure

from PyQt5.QtCore import QDate, QUrl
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
)

from functools import partial
from matplotlib.patches import Patch
import statistics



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
            "watered": "INTEGER NOT NULL DEFAULT 0",
            "fertilized": "INTEGER NOT NULL DEFAULT 0",
            "harvest_amount": "INTEGER",
            "harvest_weight_g": "REAL",
            "photo_path": "TEXT",
        }
        for column, definition in migrations.items():
            if column not in columns:
                conn.execute(
                    f"ALTER TABLE growth_data ADD COLUMN {column} {definition}"
                )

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


class PlantMonitor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Plant Monitor")
        self.resize(1120, 760)

        self.editing_log_id = None
        self.editing_pot_size = None
        self.editing_photo_path = None
        self.selected_photo_source = None

        init_db()
        self.build_ui()
        self.load_plants()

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
        ):
            button = QPushButton(label)
            button.clicked.connect(slot)
            plant_row.addWidget(button)

        layout.addLayout(plant_row)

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
        form.addRow("Harvest weight (g):", self.harvest_weight_input)


        self.disease_input = QComboBox()
        self.disease_input.addItems([
            "Healthy", "Powdery Mildew", "Aphids", "Spider Mites",
            "Blight", "Edema", "Other",
        ])
        form.addRow("Disease / pest / issue:", self.disease_input)

        self.pot_size_input = QLineEdit()
        self.pot_size_input.setPlaceholderText(
            "Blank means unchanged (for example, 10L)"
        )
        form.addRow("Pot size:", self.pot_size_input)

        care_row = QHBoxLayout()
        self.watered_input = QCheckBox("Watered")
        self.fertilized_input = QCheckBox("Fertilized")
        care_row.addWidget(self.watered_input)
        care_row.addWidget(self.fertilized_input)
        care_row.addStretch()
        form.addRow("Care today:", care_row)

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
        self.history_table.setColumnCount(13)
        self.history_table.setHorizontalHeaderLabels([
            "Date", "Leaves", "Flowers", "Fruits", "Disease / Pest / Issue",
            "Pot Size", "Watered", "Fertilized", "Harvest  amount", "Harvest weight [g]", "Photo" , "Edit", "Delete",
        ])
        self.history_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Interactive
        )
        self.history_table.horizontalHeader().setStretchLastSection(False)
        layout.addWidget(self.history_table)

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
        harvest_amount = self.harvest_amount_input.value()
        harvest_weight_text = self.harvest_weight_input.text().strip()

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

            if editing:
                existing = conn.execute(
                    "SELECT photo_path FROM growth_data WHERE id = ?",
                    (self.editing_log_id,),
                ).fetchone()
                old_photo_path = existing[0] if existing else None
                log_id = self.editing_log_id
            else:
                cursor = conn.execute("""
                    INSERT INTO growth_data (
                        plant_id, date, leaves, flowers, fruits, disease_status,
                        pot_size, watered, fertilized, photo_path,
                        harvest_amount, harvest_weight_g
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                """, (
                    plant_id, entry_date, self.leaves_input.value(),
                    self.flowers_input.value(), self.fruits_input.value(),
                    self.disease_input.currentText(), pot_size_for_log,
                    watered, fertilized, harvest_amount, harvest_weight_g,
                ))
                log_id = cursor.lastrowid


            new_photo_path = self.store_selected_photo(plant_id, log_id)
            values = (
                entry_date,
                self.leaves_input.value(),
                self.flowers_input.value(),
                self.fruits_input.value(),
                self.disease_input.currentText(),
                pot_size_for_log,
                watered,
                fertilized,
                new_photo_path,
                harvest_amount,
                harvest_weight_g,
            )

            if editing:
                conn.execute("""
                    UPDATE growth_data SET
                        date = ?, leaves = ?, flowers = ?, fruits = ?,
                        disease_status = ?, pot_size = ?, watered = ?,
                        fertilized = ?, photo_path = ?,
                        harvest_amount = ?, harvest_weight_g = ?
                    WHERE id = ?
                """, values + (log_id,))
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
        self.load_history()

    def edit_log(self, log_id):
        conn = get_connection()
        try:
            row = conn.execute("""
                SELECT date, leaves, flowers, fruits, disease_status,
                       pot_size, watered, fertilized, harvest_amount, harvest_weight_g, photo_path
                FROM growth_data WHERE id = ?
            """, (log_id,)).fetchone()
        finally:
            conn.close()

        if not row:
            return

        (date_text, leaves, flowers, fruits, disease, pot_size,
         watered, fertilized, harvest_amount, harvest_weight_g, photo_path) = row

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

        index = self.disease_input.findText(disease or "Healthy")
        self.disease_input.setCurrentIndex(max(index, 0))
        self.pot_size_input.clear()
        self.watered_input.setChecked(bool(watered))
        self.fertilized_input.setChecked(bool(fertilized))

        self.harvest_amount_input.setValue(harvest_amount or 0)
        self.harvest_weight_input.setText(
            "" if harvest_weight_g is None else str(harvest_weight_g)
        )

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
        self.disease_input.setCurrentIndex(0)
        self.pot_size_input.clear()
        self.watered_input.setChecked(False)
        self.fertilized_input.setChecked(False)
        self.harvest_amount_input.setValue(0)
        self.harvest_weight_input.clear()

        self.photo_label.setText("No photo selected")

    def load_history(self):
        plant_id = self.plant_combo.currentData()
        self.history_table.setRowCount(0)
        self.update_care_label(plant_id)
        if plant_id is None:
            return

        conn = get_connection()
        try:
            rows = conn.execute("""
                SELECT id, date, leaves, flowers, fruits, disease_status,
                       pot_size, watered, fertilized, harvest_amount, harvest_weight_g, photo_path
                FROM growth_data
                WHERE plant_id = ?
                ORDER BY date DESC, id DESC
            """, (plant_id,)).fetchall()
        finally:
            conn.close()

        self.history_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            (log_id, entry_date, leaves, flowers, fruits, disease,
             pot_size, watered, fertilized, harvest_amount, harvest_weight_g, photo_path) = row

            values = [
                entry_date or "",
                str(leaves if leaves is not None else ""),
                str(flowers if flowers is not None else ""),
                str(fruits if fruits is not None else ""),
                disease or "",
                pot_size or "",
                "Yes" if watered else "No",
                "Yes" if fertilized else "No",
                str(harvest_amount if harvest_amount is not None else ""),
                str(harvest_weight_g if harvest_weight_g is not None else ""),
                Path(photo_path).name if photo_path else "",
            ]
            for column, value in enumerate(values):
                self.history_table.setItem(
                    row_index, column, QTableWidgetItem(value)
                )

            if photo_path:
                button = QPushButton("Open")
                button.clicked.connect(
                    lambda _, p=photo_path: self.open_photo(p)
                )
                self.history_table.setCellWidget(row_index, 10, button)

            edit_button = QPushButton("Edit")
            edit_button.clicked.connect(partial(self.edit_log, log_id))
            self.history_table.setCellWidget(row_index, 11, edit_button)


            delete_button = QPushButton("Delete")
            delete_button.clicked.connect(
                lambda _, entry_id=log_id: self.delete_log(entry_id)
            )
            self.history_table.setCellWidget(row_index, 12, delete_button)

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
        if plant_id is None:
            self.care_label.setText("")
            return

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT pot_size, last_watered, last_fertilized "
                "FROM plants WHERE id = ?", (plant_id,)
            ).fetchone()
        finally:
            conn.close()

        if row:
            pot_size, last_watered, last_fertilized = row
            self.care_label.setText(
                f"Pot size: {pot_size or 'not set'} | "
                f"Last watered: {last_watered or 'never'} | "
                f"Last fertilized: {last_fertilized or 'never'}"
            )

    def export_csv(self):
        plant_id = self.plant_combo.currentData()
        if plant_id is None:
            QMessageBox.warning(self, "No plant selected", "Select a plant first.")
            return

        path, _ = QFileDialog.getSaveFileName(
            self, "Export logs to CSV", "plant_logs.csv", "CSV files (*.csv)"
        )
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"

        conn = get_connection()
        try:
            rows = conn.execute("""
                SELECT p.name, g.date, g.leaves, g.flowers, g.fruits,
                       g.disease_status, g.pot_size, g.watered, g.fertilized,
                       g.photo_path
                FROM growth_data g
                JOIN plants p ON p.id = g.plant_id
                WHERE g.plant_id = ?
                ORDER BY g.date, g.id
            """, (plant_id,)).fetchall()
        finally:
            conn.close()

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow([
                    "Plant", "Date", "Leaves", "Flowers", "Fruits",
                    "Disease / Pest / Issue", "Pot Size", "Watered",
                    "Fertilized", "Photo Path",
                ])
                for row in rows:
                    writer.writerow(row)
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return

        QMessageBox.information(self, "Export complete", f"Exported {len(rows)} logs.")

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
        plant_id = self.plant_combo.currentData()
        if plant_id is None:
            QMessageBox.warning(self, "No plant selected", "Select a plant first.")
            return

        conn = get_connection()
        try:
            rows = conn.execute("""
                SELECT date, leaves, flowers, fruits, disease_status, pot_size
                FROM growth_data
                WHERE plant_id = ?
                ORDER BY date, id
            """, (plant_id,)).fetchall()
        finally:
            conn.close()

        if not rows:
            QMessageBox.information(self, "No data", "Add a log to see the chart.")
            return

        dates = [date.fromisoformat(row[0]) for row in rows]
        leaves = [row[1] or 0 for row in rows]
        flowers = [row[2] or 0 for row in rows]
        fruits = [row[3] or 0 for row in rows]

        # Disease/pest status is shown as 0 for Healthy and 1 for any issue.
        issue_values = [
            0 if (row[4] or "Healthy").lower() == "healthy" else 1
            for row in rows
        ]
        pot_values = [parse_pot_size(row[5]) for row in rows]
        has_pot_data = any(value is not None for value in pot_values)

        dialog = QDialog(self)
        dialog.setWindowTitle(f"Growth chart: {self.plant_combo.currentText()}")
        dialog.resize(900, 560)

        figure = Figure(figsize=(9, 5))
        canvas = FigureCanvasQTAgg(figure)
        ax1 = figure.add_subplot(111)
        ax2 = ax1.twinx()

        ax1.plot(dates, leaves, marker="o", label="Leaves")
        ax1.plot(dates, flowers, marker="o", label="Flowers")
        ax1.plot(dates, fruits, marker="o", label="Fruits")
        ax1.set_ylabel("Count")
        ax1.grid(True, alpha=0.3)

                # Disease/pest status stays on the right axis:
        # 0 = Healthy, 1 = any issue.
        issue_values = [
            0 if (row[4] or "Healthy").lower() == "healthy" else 1
            for row in rows
        ]

        ax2.step(
            dates,
            issue_values,
            where="post",
            marker="s",
            linestyle="--",
            color="tab:red",
            label="Disease/pest (0=Healthy, 1=Issue)",
        )
        ax2.set_ylabel("Disease / pest / issue")
        ax2.set_ylim(-0.1, 1.2)

        # Shade each date range by the pot size recorded for that period.
        # Missing pot sizes inherit the most recently recorded size.
        pot_sizes = []
        last_size = None
        for row in rows:
            if row[5]:
                last_size = row[5].strip()
            pot_sizes.append(last_size)

        palette = [
            "tab:blue", "tab:orange", "tab:green", "tab:purple",
            "tab:brown", "tab:pink", "tab:gray", "tab:olive",
        ]
        size_colors = {}
        for size in pot_sizes:
            if size and size not in size_colors:
                size_colors[size] = palette[len(size_colors) % len(palette)]

        # Make the top axis transparent so the background shading is visible.
        ax2.patch.set_visible(False)

        for index, (entry_date, size) in enumerate(zip(dates, pot_sizes)):
            if not size:
                continue

            if index + 1 < len(dates):
                end_date = dates[index + 1]
            else:
                # Give the final entry a visible span on the chart.
                end_date = entry_date.fromordinal(entry_date.toordinal() + 1)

            ax1.axvspan(
                entry_date,
                end_date,
                color=size_colors[size],
                alpha=0.14,
                zorder=0,
            )

        pot_legend = [
            Patch(facecolor=color, alpha=0.25, label=f"Pot size: {size}")
            for size, color in size_colors.items()
        ]


        ax1.set_title(f"Growth and status over time: {self.plant_combo.currentText()}")
        ax1.set_xlabel("Date")
        locator = AutoDateLocator()
        ax1.xaxis.set_major_locator(locator)
        ax1.xaxis.set_major_formatter(ConciseDateFormatter(locator))

        lines1, labels1 = ax1.get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        ax1.legend(
            lines1 + lines2 + pot_legend,
            labels1 + labels2 + [item.get_label() for item in pot_legend],
            loc="best",
            fontsize="small",
        )

        figure.autofmt_xdate()
        figure.tight_layout()

        layout = QVBoxLayout(dialog)
        layout.addWidget(canvas)
        dialog.exec_()

    def show_harvest_statistics(self):
        plant_id = self.plant_combo.currentData()
        if plant_id is None:
            QMessageBox.warning(self, "No plant selected", "Select a plant first.")
            return

        conn = get_connection()
        try:
            rows = conn.execute("""
                SELECT harvest_amount, harvest_weight_g
                FROM growth_data
                WHERE plant_id = ?
                AND harvest_amount > 0
                AND harvest_weight_g IS NOT NULL
                AND harvest_weight_g >= 0
            """, (plant_id,)).fetchall()
        finally:
            conn.close()

        total_fruits = sum(amount for amount, _ in rows)
        total_weight_g = sum(weight for _, weight in rows)

        # Each entry provides one average weight per fruit for that harvest.
        # Median and standard deviation below are across harvest entries,
        # not across individually weighed fruits.
        entry_weights = [
            weight / amount
            for amount, weight in rows
            if amount and amount > 0
        ]

        if not entry_weights:
            QMessageBox.information(
                self,
                "Harvest Statistics",
                "No complete harvest entries found. Enter both an amount "
                "harvested and a harvest weight for at least one log.",
            )
            return

        average = sum(entry_weights) / len(entry_weights)
        median = statistics.median(entry_weights)
        std_dev = statistics.stdev(entry_weights) if len(entry_weights) >= 2 else None

        std_text = f"{std_dev:.2f} g" if std_dev is not None else "N/A (one harvest entry)"

        QMessageBox.information(
            self,
            "Harvest Statistics",
            f"Total amount harvested: {total_fruits}\n"
            f"Total harvest weight: {total_weight_g:.2f} g\n\n"
            f"Average weight per fruit per harvest entry: {average:.2f} g\n"
            f"Median weight per fruit per harvest entry: {median:.2f} g\n"
            f"Sample standard deviation: {std_text}",
            )




if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PlantMonitor()
    window.show()
    sys.exit(app.exec_())
