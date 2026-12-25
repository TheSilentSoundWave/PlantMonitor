# Plant Monitor

A desktop app for tracking plant growth and care. Add plants, record dated observations, and view each plant's history. The app is built with Python and PyQt5, and stores data locally in SQLite.

## Features

- Add and select plants
- Record observation dates
- Track leaf, flower, and fruit counts
- Record disease or pest status
- Track pot size and note changes
- Mark whether a plant was watered or fertilized
- View and delete past logs
- Store data locally in a SQLite database

## Requirements

- Python 3.8 or newer
- pip, Python's package installer

## Installation

### 1. Clone the repository

Replace `<your-repository-url>` with your GitHub repository URL:

```bash
git clone <your-repository-url>
cd <repository-directory>
```

Replace `<repository-directory>` with the folder name created by `git clone`.

Alternatively, download the repository from GitHub and open its folder in a terminal.

### 2. Create a virtual environment

A virtual environment keeps this project's Python packages separate from other projects.

**Windows PowerShell:**

```powershell
python -m venv .venv
```

**macOS or Linux:**

```bash
python3 -m venv .venv
```

### 3. Activate the virtual environment

**Windows PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use Command Prompt:

```bat
.venv\Scripts\activate.bat
```

**macOS or Linux:**

```bash
source .venv/bin/activate
```

When activated, your terminal prompt will usually show `(.venv)`.

### 4. Install PyQt5

With the virtual environment activated, run:

```bash
python -m pip install PyQt5
```

## Running the App

With the virtual environment activated, run:

```bash
python plant_monitor.py
```

If your Python file has a different name, replace `plant_monitor.py` with that filename.

## How to Use the App

1. Select **Add Plant** and enter a plant name.
2. Select a plant from the **Plant** menu.
3. Choose the date for the observation.
4. Enter the leaf, flower, and fruit counts.
5. Select a disease or pest status.
6. Enter a pot size if it has changed. Leave it blank if it has not changed.
7. Check **Watered** and/or **Fertilized** if those actions happened on the selected date.
8. Select **Save Plant Log**.
9. Review the entry in the plant history table.

To remove a history entry, select **Delete** beside it.

## Data Storage

The app creates a file named `plant_monitor.db` in the directory from which you run it. This SQLite database stores plants and their logs.

The database is stored locally and is not uploaded by the app. Back up `plant_monitor.db` to preserve your records.

The app adds missing columns when opening a database created by an earlier version. To start over, close the app and rename or remove `plant_monitor.db`. Removing it permanently deletes the records stored in that database.

## Project Files

A typical project folder looks like this:

```text
plant-monitor/
├── plant_monitor.py
├── README.md
└── plant_monitor.db    # created when the app runs
```

The `.venv` folder is also created during setup. It normally should not be committed to GitHub.

## Troubleshooting

### `ModuleNotFoundError: No module named 'PyQt5'`

Make sure the virtual environment is activated, then install PyQt5:

```bash
python -m pip install PyQt5
```

### The app does not start

Check that you are in the project folder, the virtual environment is activated, and you are running the correct Python filename:

```bash
python plant_monitor.py
```

### The database is created in the wrong place

The database is created relative to the terminal's current working directory. Run the app from the project folder so `plant_monitor.db` is created there.

## Limitations

- Growth counts and care events are entered manually.
- The app does not identify plants or diagnose disease.
- This version does not include image upload or image analysis.
- Data is stored locally and is not synchronized across devices.

## License

No license is specified yet. Add a `LICENSE` file before distributing the project or accepting contributions. Without a license, other people generally do not have permission to reuse, modify, or distribute the code.
