FarmGuardAI - PDF Report Patch

Adds:
- Farmer Reports page button: Generate & save PDF
- Authenticated backend endpoint: GET /api/reports/pdf
- PDF sections: farmer details, summary, prediction distribution, alert severity, animals, recent AI results, recent alerts, veterinary cases
- Safety disclaimer and privacy-safe output (precise coordinates excluded)
- ReportLab PDF generation
- Automated PDF report validation integrated into verify_phase123.cmd

After extracting over the current FarmGuardAI-PHASE123-OSM folder:
  docker compose -p farmguard-ai up -d --build
  docker compose -p farmguard-ai exec -T -e PYTHONPATH=/app backend python tests/run_pdf_report_validation.py
  scripts\verify_phase123.cmd
