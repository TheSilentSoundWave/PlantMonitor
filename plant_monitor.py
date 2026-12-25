import sqlite3
import sys

from PyQt5.QtCore import QDate
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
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


DB_PATH = "plant_monitor.db"


def get_connection():
    return sqlite3.connect(DB_PATH)


def init_db():
    with get_connection() as conn:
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
                FOREIGN KEY (plant_id) REFERENCES plants (id)
            )
        """)

        # Add fields to an existing growth_data table from earlier versions.
        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(growth_data)")
        }

        new_columns = {
            "pot_size": "TEXT",
            "watered": "INTEGER NOT NULL DEFAULT 0",
            "fertilized": "INTEGER NOT NULL DEFAULT 0",
        }

        for column, definition in new_columns.items():
            if column not in columns:
                conn.execute(
                    f"ALTER TABLE growth_data ADD COLUMN {column} {definition}"
                )


class PlantMonitor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Plant Monitor")
        self.resize(950, 700)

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
        self.plant_combo.currentIndexChanged.connect(self.load_history)
        plant_row.addWidget(self.plant_combo, 1)

        self.add_plant_button = QPushButton("Add Plant")
        self.add_plant_button.clicked.connect(self.add_plant)
        plant_row.addWidget(self.add_plant_button)

        layout.addLayout(plant_row)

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

        self.disease_input = QComboBox()
        self.disease_input.addItems([
            "Healthy",
            "Powdery Mildew",
            "Aphids",
            "Spider Mites",
            "Blight",
            "Edema",
            "Other",
        ])
        form.addRow("Disease / pest / issues:", self.disease_input)

        self.pot_size_input = QLineEdit()
        self.pot_size_input.setPlaceholderText(
            "Leave blank if unchanged (e.g. 10L)"
        )
        form.addRow("Pot size:", self.pot_size_input)

        care_row = QHBoxLayout()
        self.watered_input = QCheckBox("Watered")
        self.fertilized_input = QCheckBox("Fertilized")
        care_row.addWidget(self.watered_input)
        care_row.addWidget(self.fertilized_input)
        care_row.addStretch()

        form.addRow("Care today:", care_row)
        layout.addLayout(form)

        self.save_button = QPushButton("Save Plant Log")
        self.save_button.clicked.connect(self.save_log)
        layout.addWidget(self.save_button)

        layout.addWidget(QLabel("Plant history:"))

        self.history_table = QTableWidget()
        self.history_table.setColumnCount(9)
        self.history_table.setHorizontalHeaderLabels([
            "Date",
            "Leaves",
            "Flowers",
            "Fruits",
            "Disease / Pest / Issue",
            "Pot Size",
            "Watered",
            "Fertilized",
            "Delete",
        ])
        self.history_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Interactive
        )
        self.history_table.horizontalHeader().setStretchLastSection(False)
        layout.addWidget(self.history_table)

    def load_plants(self):
        current_id = self.plant_combo.currentData()

        with get_connection() as conn:
            plants = conn.execute(
                "SELECT id, name FROM plants ORDER BY name"
            ).fetchall()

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

    def add_plant(self):
        from PyQt5.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "Add Plant", "Plant name:")
        if not ok:
            return

        name = name.strip()
        if not name:
            QMessageBox.warning(self, "Missing name", "Enter a plant name.")
            return

        with get_connection() as conn:
            conn.execute(
                "INSERT INTO plants (name) VALUES (?)",
                (name,),
            )

        self.load_plants()
        index = self.plant_combo.findText(name)
        if index >= 0:
            self.plant_combo.setCurrentIndex(index)

    def save_log(self):
        plant_id = self.plant_combo.currentData()
        if plant_id is None:
            QMessageBox.warning(self, "No plant selected", "Add or select a plant first.")
            return

        entry_date = self.date_input.date().toString("yyyy-MM-dd")
        new_pot_size = self.pot_size_input.text().strip()
        watered = int(self.watered_input.isChecked())
        fertilized = int(self.fertilized_input.isChecked())

        with get_connection() as conn:
            current = conn.execute(
                "SELECT pot_size FROM plants WHERE id = ?",
                (plant_id,),
            ).fetchone()

            current_pot_size = current[0] if current else None

            # A blank pot-size field means "unchanged"; save the current size
            # with this log so the history shows the size at that time.
            pot_size_for_log = new_pot_size or current_pot_size

            conn.execute("""
                INSERT INTO growth_data (
                    plant_id, date, leaves, flowers, fruits, disease_status,
                    pot_size, watered, fertilized
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                plant_id,
                entry_date,
                self.leaves_input.value(),
                self.flowers_input.value(),
                self.fruits_input.value(),
                self.disease_input.currentText(),
                pot_size_for_log,
                watered,
                fertilized,
            ))

            # Keep the plant record's pot size and latest care dates up to date.
            if new_pot_size:
                conn.execute(
                    "UPDATE plants SET pot_size = ? WHERE id = ?",
                    (new_pot_size, plant_id),
                )

            if watered:
                conn.execute(
                    "UPDATE plants SET last_watered = ? WHERE id = ?",
                    (entry_date, plant_id),
                )

            if fertilized:
                conn.execute(
                    "UPDATE plants SET last_fertilized = ? WHERE id = ?",
                    (entry_date, plant_id),
                )

        self.pot_size_input.clear()
        self.watered_input.setChecked(False)
        self.fertilized_input.setChecked(False)
        self.load_history()

    def load_history(self):
        plant_id = self.plant_combo.currentData()
        self.history_table.setRowCount(0)

        if plant_id is None:
            return

        with get_connection() as conn:
            rows = conn.execute("""
                SELECT id, date, leaves, flowers, fruits, disease_status,
                       pot_size, watered, fertilized
                FROM growth_data
                WHERE plant_id = ?
                ORDER BY date DESC, id DESC
            """, (plant_id,)).fetchall()

        self.history_table.setRowCount(len(rows))

        for row_index, row in enumerate(rows):
            log_id, date, leaves, flowers, fruits, disease, pot_size, watered, fertilized = row

            values = [
                date or "",
                str(leaves if leaves is not None else ""),
                str(flowers if flowers is not None else ""),
                str(fruits if fruits is not None else ""),
                disease or "",
                pot_size or "",
                "Yes" if watered else "No",
                "Yes" if fertilized else "No",
            ]

            for column, value in enumerate(values):
                self.history_table.setItem(
                    row_index,
                    column,
                    QTableWidgetItem(value),
                )

            delete_button = QPushButton("Delete")
            delete_button.clicked.connect(
                lambda _, entry_id=log_id: self.delete_log(entry_id)
            )
            self.history_table.setCellWidget(row_index, 8, delete_button)

    def delete_log(self, log_id):
        answer = QMessageBox.question(
            self,
            "Delete entry",
            "Delete this plant log?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )

        if answer != QMessageBox.Yes:
            return

        with get_connection() as conn:
            conn.execute("DELETE FROM growth_data WHERE id = ?", (log_id,))

        self.load_history()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PlantMonitor()
    window.show()
    sys.exit(app.exec_())
