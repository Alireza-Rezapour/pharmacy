# Pharmacy Management System (Phase 1)

A Persian, right-to-left pharmacy management dashboard built with
**Python, Streamlit, SQLite and Plotly**.

Phase 1 contains: project structure, right-side navigation, and a read-only
dashboard that uses the existing database. The other sections are placeholders.

## Project layout

| Path                     | Purpose                                                           |
| ------------------------ | ----------------------------------------------------------------- |
| `app.py`                 | Entry point. Page setup, database check, navigation + screen.     |
| `config.py`              | Settings: database path, thresholds, navigation items.            |
| `requirements.txt`       | Python packages to install.                                       |
| `.streamlit/config.toml` | Streamlit theme and options.                                      |
| `assets/style.css`       | RTL layout, font, colors, cards, navigation styling.              |
| `core/db.py`             | Read-only SQLite connection and error handling.                   |
| `core/queries.py`        | All SQL queries (SELECT only).                                    |
| `core/formatting.py`     | Persian digits, Toman amounts, Gregorian/Shamsi dates.            |
| `ui/`                    | Reusable UI parts: navigation, cards, tables, charts, CSS loader. |
| `views/dashboard.py`     | The dashboard screen.                                             |
| `views/coming_soon.py`   | Placeholder for future sections.                                  |
| `database/pharmacy.db`   | Your existing database (never modified).                          |

## Setup on Windows (VS Code)

1. Install Python 3.10 or newer from https://www.python.org/downloads/
   (tick **Add python.exe to PATH** during installation).
2. In VS Code: **File > Open Folder** and choose `E:\MIS PROJECT`.
3. Open a terminal: **Terminal > New Terminal**.
4. Create a virtual environment (once):

   ```powershell
   python -m venv .venv
   ```

5. Activate it (every time you open a new terminal):

   ```powershell
   .venv\Scripts\Activate.ps1
   ```

   The prompt should start with `(.venv)`.

6. Install the packages (once):

   ```powershell
   pip install -r requirements.txt
   ```

7. Run the app:

   ```powershell
   streamlit run app.py
   ```

   The browser opens at http://localhost:8501. Stop with `Ctrl + C`.

## Database path

The default is `database/pharmacy.db` inside the project folder. To change it,
edit `DB_PATH` in `config.py`. The app opens the file read-only and never
creates, changes or resets anything.

## Settings you can change (config.py)

- `LOW_STOCK_THRESHOLD` – units at or below which a product is "low stock".
- `NEAR_EXPIRY_DAYS` – how many days ahead counts as "near expiry".
- `USE_PERSIAN_DIGITS` – Persian or Latin digits in the interface.
- `REVERSE_TABLE_COLUMNS` – put the first table column on the right.

## How the numbers are defined

- **Drug** = a row in `Drug`. **Product** = drug + manufacturer + brand + dosage + form.
  **Batch** = one received lot with its own stock, expiry and sale price.
- **Sellable stock** = stock of batches that are not expired.
- **Inventory value** = sellable stock x batch sale price (an approximation of retail value).
- **Today's sales** use the computer's current date.
- The sales chart range ends at the **last day that has a sale**, so older test
  data still shows up.

## Streamlit RTL limitations

- Streamlit has no built-in RTL mode, so direction is set with CSS.
- The built-in sidebar can only be on the left, so navigation is a custom panel
  placed in the first column of an RTL layout (which sits on the right).
- On narrow screens the navigation stacks above the content.
- Tables and charts are drawn by their own engines (left-to-right). Table columns
  are reversed to read right-to-left, and text inside table cells stays left-aligned.
- The Vazirmatn font is loaded from Google Fonts; offline, Tahoma is used.

## Troubleshooting

| Problem                                                     | Fix                                                                                                                              |
| ----------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `python` is not recognized                                  | Reinstall Python and tick "Add python.exe to PATH", or try `py --version`.                                                       |
| `Activate.ps1 cannot be loaded` (script execution disabled) | Run `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, or use Command Prompt: `.venv\Scripts\activate.bat`. |
| `streamlit` is not recognized                               | The virtual environment is not active. Activate it, or run `python -m streamlit run app.py`.                                     |
| `ModuleNotFoundError`                                       | Run `pip install -r requirements.txt` with `(.venv)` active, and run Streamlit from the project root.                            |
| Red message "فایل پایگاه‌داده پیدا نشد"                     | Check that `database\pharmacy.db` exists, or fix `DB_PATH` in `config.py`.                                                       |
| Red message about missing tables                            | The file is not the expected pharmacy database.                                                                                  |
| Port 8501 is busy                                           | `streamlit run app.py --server.port 8502`                                                                                        |
| Charts or tables are empty                                  | Check the date range, and note "today" cards only count sales dated today.                                                       |
| Changed code but nothing changes                            | Click "Rerun" in the browser, or press `R` in the page.                                                                          |
| Data looks stale                                            | Click the "به‌روزرسانی" button (results are cached for 60 seconds).                                                              |
