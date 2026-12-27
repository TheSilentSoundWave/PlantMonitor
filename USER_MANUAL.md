# Plant Monitor: User Manual

This short guide describes the current PyQt5 desktop application. For installation, see [README.md](README.md).

## 1. Main window and plant selection

1. Use **Add Plant** to create a plant profile, then select it from the **Plant** dropdown.
2. The information line shows pot size, last watering/fertilization dates, cumulative harvested fruit count, cumulative harvest weight (g) and recorded water volume (L).
3. Use **Delete Plant** carefully. Back up your data before removing records.
4. Set **Entry date** to the date of the observation or care activity, not necessarily today.

The **Plant history** table lists saved logs. Use **Edit** to load a log into the form, **Delete** to remove it, and **Open** to view an attached photo. Saving while editing updates that log.

## 2. Growth, health and soil measurements

| Input | Meaning | Notes |
|---|---|---|
| Leaves / Flowers / Fruits | Counts currently observed | Fruits are growing fruits, not harvested fruits. |
| Health / pest / issue | Healthy or observed issues | The chart represents issue status as 0/1. |
| Pot size | Pot size at the time | Use consistent units such as `5L` or `10L`; blank generally keeps the existing size. |
| Potting mix | Growing medium | Choose a saved name or type a new one. |
| Soil pH | Acidity/alkalinity | Optional number from 0 to 14. |
| Soil EC | Electrical conductivity | Optional nonnegative number in mS/cm; use a consistent measurement method. |
| Soil moisture | Subjective moisture level | Very dry, Dry, Normal, Wet, Very wet; or Not measured. |

Hover over an input or history header to see a tooltip. The **Help** button opens a non-blocking reference window. Some fields also have an **i** button.

## 3. Watering and fertilizer

- Check **Watered** if you watered the plant, then enter the water volume in **liters**.
- Check **Fertilized** to enable fertilizer type, amount, unit and product.
- The **Fertilizer product** dropdown is disabled and cleared when Fertilized is unchecked; an unchecked log does not save a fertilizer product.
- Record only what happened on the selected entry date. A log may contain observations without a watering or fertilizing event.

## 4. Harvests

**Total-entry method:** enter **Amount harvested** (number of fruits) and **Harvest weight (g)** (combined weight).

**Individual-weight method:** check **Enter individual fruit weights** and enter weights in grams, one per line or separated by commas/semicolons, for example:

```text
12.5
14.2
11.8
13.6
```

The app calculates **4 fruits** and **52.1 g** total. Individual measurements are saved with the log and restored for editing.

### Understanding Harvest Statistics

- **Total harvested count/weight:** sums qualifying harvest records.
- **Overall mean per fruit:** total harvest weight divided by total number of harvested fruits. This weights larger harvests more heavily.
- **Per-harvest mean/median/sample standard deviation:** calculated from each harvest entry's average weight per fruit. Each harvest entry contributes one value, regardless of fruit count.
- **Individual-fruit median/sample standard deviation:** calculated only from fruits whose individual weights were recorded. These cannot be reconstructed from aggregate harvest totals.

**Harvest Statistics** opens a non-blocking window. The title shows the plant. Select another plant in the main window and click **Update data** to recalculate the statistics.

## 5. Growth chart

1. Select a plant and click **Growth Chart**.
2. Set **From** and **To** dates; both dates are included.
3. Tick the measurements to plot, including growth counts, harvest metrics, watering/fertilization events, soil pH and EC, and issue status.
4. The grouped bars represent log entries. Different measurement units use separate vertical axes. Pot-size background colors show recorded pot-size periods.
5. Missing numeric measurements are omitted rather than treated as zero.
6. Click **Update data** after selecting a different plant or editing its logs. The chart reloads that plant's records and updates its date range.
7. Use **Export plotted data (CSV)** to save the selected series and pot size, or **Export plot** for PNG, SVG or PDF.

The chart is non-blocking, so you can use the main window while it is open. Maximize or resize it using the normal title-bar controls. Use **Chart help** for a short explanation.

**Interpretation:** a count of 10, pH of 7 and EC of 1 mS/cm are on different scales; the chart does not imply these values are directly comparable. Watered/Fertilized use 1 for Yes and 0 for No.

## 6. Material catalogs

- **Manage Materials:** switch between Potting mixes and Fertilizer products; add, rename or delete dropdown entries.
- When renaming, if the old name appears in saved logs, choose whether to update those historical entries. The default is to preserve history.
- **Export Materials:** save both catalogs in a JSON file.
- **Import Materials:** merge a compatible JSON file into the existing catalogs; duplicate names are ignored and existing entries are preserved.

Removing a name from a catalog does not automatically delete historical plant logs.

## 7. CSV export and backups

### Export logs

1. Click **Export CSV**.
2. Check one or more plants (all are initially selected).
3. Choose the **From** and **To** dates, inclusive.
4. Click **Export selected logs to CSV** and choose a filename.

The resulting CSV contains a **Plant** column and the recorded log fields, including soil and harvest data. It uses UTF-8 with a BOM for spreadsheet compatibility.

### Back up and restore

- Click **Backup Database** to create a SQLite `.db` copy.
- Also copy the `photos/` folder if you want to preserve attached images.
- To restore, close the app and restore the matching database and photos into the application folder. Back up the current files first.
- Never publish your real `.db` or photos to a public GitHub repository.

## 8. Common problems

| Symptom | Suggested check |
|---|---|
| Fertilizer product cannot be selected | Check **Fertilized** first. |
| Chart shows old measurements | Select the plant and click **Update data**. |
| No harvest statistics | A qualifying entry needs a positive harvest count and a recorded total weight. |
| Missing attached photos | Restore the matching `photos/` directory, not only the database. |
| Soil measurement rejected | pH must be 0–14; EC must be nonnegative. Leave blank if not measured. |
| Python import error | Activate the environment and install PyQt5 and Matplotlib. |

## 9. Privacy and scope

Plant Monitor stores records locally and does not automatically synchronize them. It is a record-keeping tool, not a plant-health diagnostic system. Keep separate backups and avoid uploading personal logs or photos to GitHub.
