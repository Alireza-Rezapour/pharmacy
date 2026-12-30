"""Central configuration for the Pharmacy Management System."""
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent

USE_PERSIAN_DIGITS = False
# Your existing SQLite database. With the current layout this resolves to:
#   E:\MIS PROJECT\database\pharmacy.db
# If you ever move the file, replace the line below with an absolute path, e.g.
#   DB_PATH = Path(r"E:\MIS PROJECT\database\pharmacy.db")
DB_PATH = BASE_DIR / "database" / "pharmacy.db"

ASSETS_DIR = BASE_DIR / "assets"

# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------
APP_TITLE = "سامانه مدیریت داروخانه"
APP_ICON = "💊"
PHASE_LABEL = "فاز ۷"
CURRENCY = "تومان"
PHARMACY_NAME = "داروخانه"   # printed on invoices and PDF reports

# Show digits as Persian (۰۱۲۳) in cards, captions and tables.
# Gregorian dates are always shown with Latin digits so the two calendars
# are easy to tell apart.
USE_PERSIAN_DIGITS = True

# Streamlit tables always put the first column on the left. When this is True,
# columns are reversed so the first column appears on the right (RTL reading).
REVERSE_TABLE_COLUMNS = True

# ---------------------------------------------------------------------------
# Dashboard and inventory rules (shown on screen, so they are transparent)
# ---------------------------------------------------------------------------
LOW_STOCK_THRESHOLD = 10     # a product is "low stock" at or below this many units
NEAR_EXPIRY_DAYS = 90        # a batch is "near expiry" within this many days
RECENT_SALES_LIMIT = 10      # rows in the recent sales table
CACHE_TTL_SECONDS = 60       # how long query results are cached

# ---------------------------------------------------------------------------
# Sales rules
# ---------------------------------------------------------------------------
# How the insurance share of a line is rounded to a whole Toman:
#   "down"    -> always down; the patient pays the rest (patient never pays less)
#   "nearest" -> to the nearest Toman (halves go up)
INSURANCE_SHARE_ROUNDING = "down"

# True  = a prescription-only drug cannot be sold unless "has prescription" is ticked
# False = only a warning is shown
REQUIRE_PRESCRIPTION_FOR_RX_DRUGS = True

# True  = selling a batch below its purchase price is blocked
# False = only a warning is shown
BLOCK_SALE_BELOW_COST = False

# True = invoices can be cancelled (deleted); stock is restored automatically
ALLOW_DELETE_SALE = True

# ---------------------------------------------------------------------------
# PDF report export
# ---------------------------------------------------------------------------
# Font used in PDF files. It must contain Arabic/Persian letters.
# None = automatically use the first font found in C:\Windows\Fonts from the
# list below. To force one, e.g.:  PDF_FONT_PATH = r"C:\Windows\Fonts\tahoma.ttf"
PDF_FONT_PATH = None
PDF_FONT_CANDIDATES = ("tahoma.ttf", "arial.ttf", "segoeui.ttf")

# True  = Persian digits (۰۱۲۳) in PDF files. Only switch on if your font shows
#         them correctly (otherwise you will see empty boxes).
# False = Latin digits (0123) in PDF files.
PDF_PERSIAN_DIGITS = False

# PDF files contain at most this many table rows (Excel files are never cut).
PDF_MAX_ROWS = 1500

# Tables the application expects to find in the database.
# StockAdjustment is created by migrations/001_stock_adjustment.sql.
REQUIRED_TABLES = (
    "Category", "Drug", "Manufacturer", "Product", "Insurance",
    "DrugInsuranceCoverage", "Customer", "Supplier", "Purchase",
    "PurchaseItem", "Batch", "Sale", "SaleItem", "StockAdjustment",
)

# ---------------------------------------------------------------------------
# Navigation (right-side menu)
# ready=False means "future section" – it shows a placeholder page.
# ---------------------------------------------------------------------------
DEFAULT_PAGE = "dashboard"

NAV_ITEMS = [
    {
        "key": "dashboard", "label": "داشبورد",
        "icon": ":material/dashboard:", "ready": True, "planned": [],
    },
    {
        "key": "products", "label": "داروها و محصولات",
        "icon": ":material/medication:", "ready": True, "planned": [],
    },
    {
        "key": "inventory", "label": "موجودی و سری ساخت",
        "icon": ":material/inventory_2:", "ready": True, "planned": [],
    },
    {
        "key": "purchases", "label": "خرید و تأمین‌کنندگان",
        "icon": ":material/local_shipping:", "ready": True, "planned": [],
    },
    {
        "key": "sales", "label": "فروش و فاکتورها",
        "icon": ":material/receipt_long:", "ready": True, "planned": [],
    },
    {
        "key": "customers", "label": "مشتریان و بیمه‌ها",
        "icon": ":material/groups:", "ready": True, "planned": [],
    },
    {
        "key": "master_data", "label": "اطلاعات پایه",
        "icon": ":material/category:", "ready": True, "planned": [],
    },
    {
        "key": "reports", "label": "گزارش‌ها",
        "icon": ":material/assessment:", "ready": True, "planned": [],
    },
]