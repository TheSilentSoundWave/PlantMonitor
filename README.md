# Plant Monitor

A local desktop application for recording plant growth, soil conditions, watering, fertilization, photos and harvests. Built with **Python**, **PyQt5**, **Matplotlib** and **SQLite**. No account or cloud service is required.

## Features

- Manage plant profiles and dated observation logs; edit or delete historical entries.
- Record leaves, flowers, growing fruits, health/pest issues and pot size.
- Track potting mix, soil pH, soil EC (mS/cm), and qualitative moisture (Very dry to Very wet).
- Record watering (liters) and fertilizer type, amount, unit and product. Fertilizer-product entry is enabled only when **Fertilized** is checked.
- Record harvest counts and total weights, or enter **individual fruit weights** to calculate both automatically.
- Review cumulative harvest counts, harvested weight and recorded water volume per plant.
- View harvest statistics: weighted mean per fruit, statistics across harvest-entry means, and individual-fruit median/standard deviation when individual measurements exist.
- Use interactive grouped-bar growth charts with selectable measurements, date ranges, separate axes for different units, and pot-size background shading. Refresh from the currently selected plant without closing the chart.
- Export plotted data to CSV and charts to PNG, SVG or PDF.
- Export logs from **selected plants and an inclusive date range** to CSV.
- Manage potting-mix and fertilizer-product catalogs; import/export catalog JSON and optionally update historical names when renaming.
- Attach photos, create SQLite database backups, and use contextual tooltips and the non-blocking Help window.

## Requirements

- **Python 3.9 or newer** (the code uses `Path.is_relative_to`, introduced in Python 3.9).
- **PyQt5** and **Matplotlib** with a Qt-compatible backend.
- SQLite is included with standard Python distributions.


## Installation

1. Clone your own GitHub repository, or download its files.

   ```bash
   git clone https://github.com/TheSilentSoundWave/PlantMonitor.git
   cd PlantMonitor
   ```

2. Create and activate a virtual environment:

   **Windows PowerShell**
   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   **macOS/Linux**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Install dependencies:

   ```bash
   python -m pip install PyQt5 matplotlib
   ```

4. Run:

   ```bash
   python plant_monitor.py
   ```


## Quick start

1. Click **Add Plant**, then select it from the Plant dropdown.
2. Set the entry date and record the measurements you have available.
3. Check **Watered** or **Fertilized** to enable the associated care inputs.
4. For harvests, enter the count and total weight, or enable individual fruit weights and enter one weight per fruit.
5. Optionally attach a photo and click **Save Plant Log**.
6. Use the history table to **Edit**, **Delete**, or open a photo.
7. Use **Growth Chart**, **Harvest Statistics**, **Export CSV**, or **Help** as needed.

See [USER_MANUAL.md](USER_MANUAL.md) for detailed instructions, data definitions, export behavior and troubleshooting.

## Local data and backups

The application creates the following next to `plant_monitor.py`:

```text
plant-monitor/
├── plant_monitor.py
├── README.md
├── USER_MANUAL.md
├── plant_monitor.db       # created on first run; private data
└── photos/                # created on first run; private attachments
```

- `plant_monitor.db` contains plant profiles, logs, material catalogs and individual fruit weights (stored as JSON text in SQLite).
- Photos are stored separately under `photos/`; the database references their paths.
- **Backup Database** saves a copy of the SQLite database, **not** the photo files. Back up `photos/` separately.
- The app adds missing columns when opening an older database. **Back up your existing database and photos before upgrading.**
- Data stays local; there is no automatic device synchronization.


## Troubleshooting

- **Missing PyQt5/Matplotlib:** activate the virtual environment and rerun `python -m pip install PyQt5 matplotlib`.
- **No GUI appears:** check that Python is running in a desktop environment with Qt support.
- **Missing photos after restoring a backup:** restore the matching `photos/` directory too.
- **Old database:** back it up first; schema changes are applied at startup.
- **Charts appear outdated:** choose the desired plant in the main window and click **Update data** in the chart.

## Limitations

Measurements are manually entered. The app does not diagnose disease or infer ideal pH/EC values. Soil EC interpretation depends on measurement method. Multi-axis plots use independent scales and should not be read as directly comparable magnitudes. Individual-fruit median and standard deviation are based only on individually recorded fruit weights; aggregate harvest entries cannot recover individual variation.

## License

MIT. See the `LICENSE` file.