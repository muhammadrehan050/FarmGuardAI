from pathlib import Path
import sys


# ---------------------------------------------------------
# Resolve project paths for both:
# 1. Local Windows execution
# 2. Docker execution
# ---------------------------------------------------------

THIS_FILE = Path(__file__).resolve()

# Local structure:
# project/
#   backend/
#     app/
#     tests/
#   frontend/
#
# Docker structure:
# /app
# /frontend

LOCAL_BACKEND = THIS_FILE.parents[1]
LOCAL_PROJECT = LOCAL_BACKEND.parent

DOCKER_BACKEND = Path("/app")
DOCKER_FRONTEND = Path("/frontend")


if (DOCKER_BACKEND / "app" / "routes.py").exists():
    ROOT = DOCKER_BACKEND
else:
    ROOT = LOCAL_BACKEND


if (DOCKER_FRONTEND / "src" / "App.tsx").exists():
    FRONTEND = DOCKER_FRONTEND
else:
    FRONTEND = LOCAL_PROJECT / "frontend"


# Make backend/app importable when running locally
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from app.report_pdf import build_farmer_report_pdf


def check(name, condition, detail=""):
    if not condition:
        raise AssertionError(
            f"FAIL  {name}" + (f" - {detail}" if detail else "")
        )

    print(
        f"PASS  {name}" + (f" - {detail}" if detail else "")
    )


def read_utf8(path: Path) -> str:
    """
    Read project source files safely using UTF-8.
    Raises a clear error if the expected file does not exist.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"Required validation file not found: {path}"
        )

    return path.read_text(
        encoding="utf-8",
        errors="strict",
    )


def main():
    print("FarmGuardAI — PDF report validation")
    print(f"Backend root: {ROOT}")
    print(f"Frontend root: {FRONTEND}")
    print()

    sample = {
        "generated_at": "2026-09-20T17:30:00+00:00",

        "farmer": {
            "name": "Validation Farmer",
            "email": "validation@test.local",
        },

        "summary": {
            "total_animals": 1,
            "total_predictions": 1,
            "total_alerts": 1,
            "total_cases": 1,
        },

        "prediction_distribution": [
            {
                "label": "Healthy",
                "count": 1,
            }
        ],

        "alert_severity": [
            {
                "label": "LOW",
                "count": 1,
            }
        ],

        "animals": [
            {
                "name": "Validation Cow",
                "tag_number": "PDF-001",
                "species": "Cattle",
                "breed": "Sahiwal",
                "gender": "Female",
                "status": "Active",
            }
        ],

        "recent_predictions": [
            {
                "created_at": "2026-09-20T17:00:00",
                "animal_name": "Validation Cow",
                "type": "health_screening",
                "prediction": "Healthy",
                "risk_level": "LOW",
                "confidence": 0.95,
            }
        ],

        "recent_alerts": [
            {
                "created_at": "2026-09-20T17:01:00",
                "severity": "LOW",
                "title": "Validation alert",
                "status": "Resolved",
            }
        ],

        "recent_cases": [
            {
                "created_at": "2026-09-20T17:02:00",
                "animal_name": "Validation Cow",
                "suspected_label": "Review Required",
                "severity": "LOW",
                "status": "Resolved",
            }
        ],
    }

    # -----------------------------------------------------
    # Actual PDF generation
    # -----------------------------------------------------

    pdf = build_farmer_report_pdf(sample)

    check(
        "PDF generator returns PDF bytes",
        isinstance(pdf, (bytes, bytearray))
        and pdf.startswith(b"%PDF-"),
        f"{len(pdf)} bytes",
    )

    check(
        "Generated PDF has useful size",
        len(pdf) > 2000,
        f"{len(pdf)} bytes",
    )

    # -----------------------------------------------------
    # Read source files
    # -----------------------------------------------------

    routes_path = ROOT / "app" / "routes.py"
    requirements_path = ROOT / "requirements.txt"
    report_pdf_path = ROOT / "app" / "report_pdf.py"

    frontend_app_path = FRONTEND / "src" / "App.tsx"
    frontend_api_path = FRONTEND / "src" / "api.ts"

    routes = read_utf8(routes_path)
    requirements = read_utf8(requirements_path)
    frontend = read_utf8(frontend_app_path)
    api = read_utf8(frontend_api_path)
    report_pdf_source = read_utf8(report_pdf_path)

    # -----------------------------------------------------
    # Backend validation
    # -----------------------------------------------------

    check(
        "Farmer PDF endpoint exists",
        "@api.get('/reports/pdf')" in routes,
    )

    check(
        "PDF endpoint is farmer-protected",
        "@role_required('farmer')" in routes
        and "def report_pdf" in routes,
    )

    check(
        "ReportLab dependency installed",
        "reportlab==" in requirements.lower(),
    )

    # -----------------------------------------------------
    # Frontend validation
    # -----------------------------------------------------

    check(
        "Frontend Generate & save PDF action exists",
        "Generate & save PDF" in frontend,
    )

    check(
        "Frontend downloads authenticated API files",
        "downloadApiFile" in api
        and "Authorization" in api,
    )

    # -----------------------------------------------------
    # Privacy validation
    # -----------------------------------------------------

    check(
        "PDF omits precise coordinates by design",
        "Exact private coordinates are intentionally excluded"
        in report_pdf_source,
    )

    print()
    print("ALL PDF REPORT VALIDATION CHECKS PASSED")


if __name__ == "__main__":
    main()