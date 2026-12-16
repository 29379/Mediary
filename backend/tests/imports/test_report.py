from mediary.imports.report import ImportReport


def test_report_collects_counts_and_notes() -> None:
    report = ImportReport(importer="spreadsheet", dry_run=True)
    report.read += 3
    report.created += 2
    report.skipped += 1
    report.warn("row 4: unknown platform")
    report.add_over_cap("Childhood favourites", 12, 10)
    report.add_unmatched("2025!A9", "Some Game", "no exact match")

    result = report.as_result()
    assert result["over_cap"] == [{"list_name": "Childhood favourites", "count": 12, "cap": 10}]
    assert result["unmatched"][0]["row"] == "2025!A9"
    assert ImportReport.model_validate(result) == report
    assert report.summary().startswith("dry run: spreadsheet: read 3, created 2")
