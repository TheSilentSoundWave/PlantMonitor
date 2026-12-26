# Plant Monitor

A desktop app for tracking plant growth, care, photos, and harvests. Built with Python, PyQt5, Matplotlib, and SQLite. Data is stored locally alongside the application.

## Features

- Add, select, and delete plant profiles
- Record dated plant logs with leaf, flower, and fruit counts
- Record disease, pest, or other issue status
- Track pot-size changes
- Mark watering and fertilizing events
- Attach a photo to each log entry
- View, edit, and delete log entries
- View a growth chart with:
  - Leaves, flowers, and fruits on the left axis
  - Disease/pest/issue status on the right axis
  - Background color bands indicating pot size
- Record harvest amount and weight in grams
- Calculate total harvested amount and weight, plus average, median, and sample standard deviation of weight per fruit by harvest entry
- Export a plant's logs to CSV
- Create a database backup using SQLite's backup API

## Requirements

- Python 3.8 or newer
- PyQt5
- Matplotlib

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/your-username/plant-monitor.git
cd plant-monitor
```

Alternatively, download the repository from GitHub and open its folder in a terminal.

### 2. Create and activate a virtual environment

**Windows PowerShell:**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use Command Prompt:

```bat
.venv\Scripts\activate.bat
```

**macOS or Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

When activated, your terminal prompt will usually show `(.venv)`.

### 3. Install dependencies

```bash
python -m pip install PyQt5 matplotlib
```

## Run the App

From the project folder, with the virtual environment activated:

```bash
python plant_monitor.py
```

## How to Use

1. Select **Add Plant** and enter a plant name.
2. Select a plant from the **Plant** menu.
3. Choose a date and enter the observation details.
4. Enter a pot size when it changes; leave the field blank when it has not changed.
5. Mark **Watered** or **Fertilized** if either happened on that date.
6. To record a harvest, enter the amount harvested and the harvest weight in grams.
7. Optionally choose a photo for the log entry.
8. Select **Save Plant Log**.

Use the history table to open a photo, edit an entry, or delete it. **Growth Chart** displays growth counts, issue status, and pot-size periods. **Harvest Statistics** summarizes harvest records. **Export CSV** exports the selected plant's logs, and **Backup Database** saves a snapshot of the SQLite database.

Harvest statistics use logs that have both a positive harvest amount and a recorded weight. The per-fruit average, median, and sample standard deviation are calculated from each qualifying log's harvest weight ÷ amount harvested. They describe variation across logged harvest entries, not measurements of individually weighed fruits.

## Data and Backups

The app creates `plant_monitor.db` and a `photos/` folder in the same directory as `plant_monitor.py`. The database stores plant profiles and logs. Photos are copied into subfolders under `photos/`, and their relative paths are saved with the corresponding logs.

The database backup feature saves a snapshot of `plant_monitor.db`; it does not include the photos folder. To preserve attached photos too, back up the `photos/` folder separately.

The app adds missing database columns when opened with a database from an earlier version. To start over, close the app and rename or remove `plant_monitor.db`. This permanently removes the records in that database. Remove or back up `photos/` separately if you also want to clear or preserve the images.

## Project Files

```text
plant-monitor/
├── plant_monitor.py
├── README.md
├── plant_monitor.db    # created when the app runs
└── photos/             # created when the app runs; contains attached photos
```

A `.venv/` folder is also created during setup and normally should not be committed to GitHub.

## Troubleshooting

### `ModuleNotFoundError: No module named 'PyQt5'` or `No module named 'matplotlib'`

Activate the virtual environment, then install the dependencies:

```bash
python -m pip install PyQt5 matplotlib
```

### The app does not start

Check that you are in the project folder, the virtual environment is activated, and you are using the correct Python filename:

```bash
python plant_monitor.py
```

### A photo is missing

The database stores photo paths, while the image files are stored separately in `photos/`. If you moved or restored the database, also restore the matching `photos/` folder.

## Limitations

- Observations, care events, and harvest information are entered manually.
- The app does not identify plants or diagnose disease.
- Pot-size color bands represent the recorded pot-size periods; pot-size entries should use consistent units to make comparisons meaningful.
- Harvest weight is entered in grams.
- Data is stored locally; the app does not synchronize it across devices.

## License

MIT. See the `LICENSE` file.
