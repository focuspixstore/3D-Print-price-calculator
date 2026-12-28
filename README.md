# PrintQuote 3D — Cross-Platform 3D Print Cost Calculator & Quote Generator

A production-ready, cross-platform **3D Print Cost Calculator and GST Quote Generator** built with **Python 3.11+**, **Flet 1.2.1 (Material 3)**, **SQLite**, and **FPDF2**.

Aligned with industry pricing standards from [3dprintingcostcalculator.com](https://3dprintingcostcalculator.com/) and the [Prusa 3D Printing Price Calculator](https://blog.prusa3d.com/3d-printing-price-calculator_38905/).

---

## Key Features
- **Full Multi-Job Production Cost Engine (`services/pricing_service.py`):**
  1. Material Cost (Part + Support/Purge/Prime Tower weight)
  2. Electricity Consumption (configurable wattage × print time × ₹/kWh)
  3. Machine Depreciation (purchase cost / lifespan hours × print time)
  4. Printer Maintenance Cost/hr
  5. **Software Overhead Cost** (CAD/Slicer subscription ₹/hr × print time + optional flat fee)
  6. Failure Risk Allowance (`(Material + Energy + Depreciation) × Failure %`)
  7. Setup & Slicing Labor Cost
  8. Post-Processing Labor & Consumables (glue, sandpaper, paint)
  9. Packaging & Shipping
  10. Custom Miscellaneous Hardware/Assembly Line Items (heat-set inserts, magnets)
  11. Synchronized **Margin % / Markup % / Multiplier (×)** switcher & slider with live equivalence display
  12. **Percentage (%) & Direct ₹ Discounts** at both per-job and project levels
  13. **Multi-Job Projects:** Add, duplicate, edit, and aggregate multiple 3D print jobs inside a single project quote
  14. **Indian GST Support:** Toggle **GST Exclusive vs. Inclusive**, **CGST + SGST (Intra-State)** vs. **IGST (Inter-State)**, editable GST rate (`0%`, `5%`, `12%`, `18%`, `28%` or custom)
- **Optional Customer Details:** Name, Company, Mobile, E-mail, GSTIN, and separate **Billing & Shipping Addresses** (all optional).
- **Customer-Safe Inline Item Table & Multi-Format Export (`services/pdf_service.py`, `services/export_service.py`):**
  - Switch between **Inline Item Table (Customer)** and **Detailed Breakup (Internal)** on screen and hide internal costs & margins on customer quotes.
  - Export quotes (and bulk quote history) to **PDF** (bundled Apache-2.0 `Roboto` TrueType Unicode fonts for `₹`), **Excel (`.xlsx`)**, and **JSON (`.json`)**.
- **Pre-Populated Local SQLite Database (`database/`):**
  - Persists automatically in the OS-native user app-data directory (`FLET_APP_STORAGE_DATA` on mobile/packaged builds, `platformdirs` on desktop).
  - Pre-seeded on first launch with **Bambu Lab P2S** (100W avg / 1000W peak, editable INR defaults) and 10 filament profiles across **Bambu Lab PLA** (Basic, Matte, Silk, Tough), **Numakers PLA** (PLA+, Matte, Silk), and **Anycubic PLA** (Standard, Matte, High-Speed), plus Overhead/Tax Presets.
  - Atomic online SQLite **Backup & Restore** from the Settings tab.
- **Clean Print-Ready PDF Quotes (`services/pdf_service.py`):**
  - Bundles Apache-2.0 **Roboto** TrueType Unicode fonts so `₹` renders crisply across Windows, macOS, Linux, Android, and iOS.
  - Supports company logo, GSTIN, customer details, toggleable internal cost breakdown (hide internal costs/margin on client-facing quotes), tax summary, Indian Rupees in words, Terms & Conditions, and native OS Export / Share / Print.
- **Adaptive Material 3 UI (`ui/`):**
  - Dark & Light theme toggle, responsive multi-column desktop layout (`NavigationRail`) and single-column mobile layout (`NavigationBar`), and live interactive **Pie / Bar** cost distribution charts (`flet-charts`).

---

## Quick Start

```powershell
# 1. Create virtual environment (Python 3.11–3.13)
uv venv --python 3.13 .venv

# 2. Install pinned dependencies
uv pip install --python .venv\Scripts\python.exe -r requirements.txt

# 3. Run the desktop application
.venv\Scripts\flet.exe run main.py

# 4. Run automated unit & integration tests
.venv\Scripts\pytest.exe -v
```

---

## Packaging & Code Signing
See [DEPLOYMENT.md](DEPLOYMENT.md) for complete build commands, code-signing certificate instructions, and scripts ([scripts/build_windows.ps1](scripts/build_windows.ps1) and [scripts/build_all.sh](scripts/build_all.sh)) targeting Windows (`.exe`/`.msix`), macOS (`.app`/`.dmg`), Linux (`AppImage`/`.deb`), Android (`.apk`/`.aab`), and iOS (`.ipa`).
