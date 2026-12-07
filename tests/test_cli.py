"""Tests end-to-end para el CLI (`python -m buscador`)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from openpyxl import load_workbook

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_PATH = PROJECT_ROOT / "tests" / "fixtures" / "sample_run_heladeras.json"


def _run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    src_path = str(PROJECT_ROOT / "src")
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_path}{os.pathsep}{existing_pp}" if existing_pp else src_path
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-m", "buscador", *args],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_cli_list_stores_and_filters() -> None:
    res_all = _run_cli(["list-stores"])
    assert res_all.returncode == 0, res_all.stderr
    assert "Frávega" in res_all.stdout
    assert "Tienda Galicia" in res_all.stdout

    res_filtered = _run_cli(["list-stores", "--category", "tiendas_bancarias", "--batch", "6"])
    assert res_filtered.returncode == 0, res_filtered.stderr
    assert "tienda_galicia" in res_filtered.stdout
    assert "tienda_santander" in res_filtered.stdout
    assert "fravega" not in res_filtered.stdout


def test_cli_process_run_and_show_history_end_to_end(tmp_path: Path) -> None:
    db_path = tmp_path / "history.db"
    out_dir = tmp_path / "reports_out"

    res = _run_cli(
        [
            "process-run",
            str(FIXTURE_PATH),
            "--db",
            str(db_path),
            "--out",
            str(out_dir),
        ]
    )
    assert res.returncode == 0, res.stderr
    assert "Top 5 ofertas válidas" in res.stdout
    assert db_path.exists()

    xlsx_path = out_dir / "reporte_heladeras_2026-12-07.xlsx"
    csv_path = out_dir / "reporte_heladeras_2026-12-07.csv"
    md_path = out_dir / "reporte_heladeras_2026-12-07.md"
    html_path = out_dir / "reporte_heladeras_2026-12-07.html"
    assert xlsx_path.exists()
    assert csv_path.exists()
    assert md_path.exists()
    assert html_path.exists()

    wb = load_workbook(xlsx_path)
    # 8 ofertas totales: 7 válidas (incluyendo Hisense fuera del Top 6) y 1 Drean no-Inverter descartada
    assert wb["Ranking_VP"].max_row == 8  # 1 header + 7 válidas
    assert wb["Comparativa_Modelos"].max_row == 6  # 5 SKUs distintos (Samsung x2, LG x2, Electrolux, Whirlpool, Hisense)
    assert wb["Revision_Manual_y_Descartados"].max_row == 3  # 1 tienda_galicia + 1 Drean no-Inverter

    # show-history sin --sku
    hist_all = _run_cli(["show-history", "--db", str(db_path)])
    assert hist_all.returncode == 0, hist_all.stderr
    assert "SAMSUNG RT32K5930SL" in hist_all.stdout
    assert "LG GT32BPP" in hist_all.stdout

    # show-history con --sku específico
    hist_sku = _run_cli(["show-history", "--sku", "SAMSUNG RT32K5930SL", "--db", str(db_path)])
    assert hist_sku.returncode == 0, hist_sku.stderr
    assert "Frávega" in hist_sku.stdout
    assert "Cetrogar" in hist_sku.stdout


def test_cli_process_run_rate_override_and_error_handling(tmp_path: Path) -> None:
    db_path = tmp_path / "rate.db"
    out_dir = tmp_path / "rate_out"

    res_rate = _run_cli(
        [
            "process-run",
            str(FIXTURE_PATH),
            "--rate",
            "0.04",
            "--db",
            str(db_path),
            "--out",
            str(out_dir),
        ]
    )
    assert res_rate.returncode == 0, res_rate.stderr
    assert "4.00%/mes" in res_rate.stdout

    res_missing = _run_cli(["process-run", str(tmp_path / "no_existe.json")])
    assert res_missing.returncode != 0
    assert "no encontrado" in res_missing.stderr.lower()

    res_missing_db = _run_cli(["show-history", "--db", str(tmp_path / "missing.db")])
    assert res_missing_db.returncode == 0
    assert "no existe base histórica" in res_missing_db.stdout.lower()


def test_cli_hardened_error_handling_and_input_validation(tmp_path: Path) -> None:
    # 1. JSON malformado -> código de salida 1 con error claro en stderr
    malformed_json = tmp_path / "malformed.json"
    malformed_json.write_text("{not valid json", encoding="utf-8")
    res_malformed = _run_cli(["process-run", str(malformed_json)])
    assert res_malformed.returncode == 1
    assert "error" in res_malformed.stderr.lower()

    # 2. JSON inválido contra esquema -> código de salida 1
    invalid_schema_json = tmp_path / "invalid_schema.json"
    invalid_schema_json.write_text('{"run_id": ""}', encoding="utf-8")
    res_schema = _run_cli(["process-run", str(invalid_schema_json)])
    assert res_schema.returncode == 1
    assert "error" in res_schema.stderr.lower()

    # 3. --rate NaN / negativo -> código de salida 1
    res_nan = _run_cli(["process-run", str(FIXTURE_PATH), "--rate", "nan"])
    assert res_nan.returncode == 1
    assert "--rate" in res_nan.stderr.lower()

    res_neg = _run_cli(["process-run", str(FIXTURE_PATH), "--rate", "-0.01"])
    assert res_neg.returncode == 1
    assert "--rate" in res_neg.stderr.lower()

    # 4. run_id con path traversal cuando no se pasa --out -> código de salida 1
    traversal_json = tmp_path / "traversal.json"
    traversal_json.write_text(
        '{"run_id": "../escape", "timestamp_iso": "2026-12-07T14:00:00Z", "category": "heladeras"}',
        encoding="utf-8",
    )
    res_traversal = _run_cli(["process-run", str(traversal_json), "--db", str(tmp_path / "t.db")])
    assert res_traversal.returncode == 1
    assert "run_id" in res_traversal.stderr.lower()

    # 5. list-stores con YAML inexistente o inválido -> código de salida 1
    res_missing_stores = _run_cli(["list-stores", "--stores", str(tmp_path / "missing_stores.yaml")])
    assert res_missing_stores.returncode == 1
    assert "error" in res_missing_stores.stderr.lower()

    bad_yaml = tmp_path / "bad_stores.yaml"
    bad_yaml.write_text("stores: [unclosed", encoding="utf-8")
    res_bad_yaml = _run_cli(["list-stores", "--stores", str(bad_yaml)])
    assert res_bad_yaml.returncode == 1
    assert "error" in res_bad_yaml.stderr.lower()

    # 6. show-history con SQLite corrupto -> código de salida 1
    corrupt_db = tmp_path / "corrupt.db"
    corrupt_db.write_bytes(b"not a sqlite file")
    res_corrupt_db = _run_cli(["show-history", "--db", str(corrupt_db)])
    assert res_corrupt_db.returncode == 1
    assert "error" in res_corrupt_db.stderr.lower()


def test_cli_missing_energy_and_set_energy_workflow(tmp_path: Path) -> None:
    energy_yaml = tmp_path / "energy_specs.yaml"
    db_path = tmp_path / "energy.db"
    out_dir = tmp_path / "energy_out"

    # 1. Con catálogo inexistente, missing-energy detecta los 5 SKUs válidos del fixture
    res_missing = _run_cli(
        ["missing-energy", str(FIXTURE_PATH), "--energy", str(energy_yaml)]
    )
    assert res_missing.returncode == 0, res_missing.stderr
    assert "SAMSUNG RT32K5930SL" in res_missing.stdout
    assert "LG GT32BPP" in res_missing.stdout
    assert "DREAN" not in res_missing.stdout  # Drean del fixture es no-Inverter (descartada)

    # 2. Registrar algunos SKUs con set-energy
    res_set_1 = _run_cli(
        [
            "set-energy",
            "SAMSUNG RT32K5930SL",
            "--kwh",
            "260",
            "--unit",
            "kWh/año",
            "--energy-class",
            "C",
            "--status",
            "verified",
            "--source",
            "samsung.com",
            "--notes",
            "Ficha oficial",
            "--energy",
            str(energy_yaml),
        ]
    )
    assert res_set_1.returncode == 0, res_set_1.stderr
    assert "SAMSUNG RT32K5930SL" in res_set_1.stdout

    res_set_2 = _run_cli(
        [
            "set-energy",
            "WHIRLPOOL WRE32K2",
            "--energy-class",
            "C",
            "--status",
            "not_published",
            "--source",
            "whirlpool.com.ar",
            "--energy",
            str(energy_yaml),
        ]
    )
    assert res_set_2.returncode == 0, res_set_2.stderr

    # 3. Validaciones de set-energy ante kWh inválido
    res_bad_kwh = _run_cli(
        ["set-energy", "LG GT32BPP", "--kwh", "-10", "--energy", str(energy_yaml)]
    )
    assert res_bad_kwh.returncode == 1
    assert "--kwh" in res_bad_kwh.stderr.lower()

    res_nan_kwh = _run_cli(
        ["set-energy", "LG GT32BPP", "--kwh", "nan", "--energy", str(energy_yaml)]
    )
    assert res_nan_kwh.returncode == 1
    assert "--kwh" in res_nan_kwh.stderr.lower()

    # 4. missing-energy ya no lista los SKUs verified o not_published
    res_missing_after = _run_cli(
        ["missing-energy", str(FIXTURE_PATH), "--energy", str(energy_yaml)]
    )
    assert res_missing_after.returncode == 0, res_missing_after.stderr
    assert "SAMSUNG RT32K5930SL" not in res_missing_after.stdout
    assert "WHIRLPOOL WRE32K2" not in res_missing_after.stdout
    assert "LG GT32BPP" in res_missing_after.stdout

    # 5. process-run con --energy enriquece reportes y lista los pendientes
    res_proc = _run_cli(
        [
            "process-run",
            str(FIXTURE_PATH),
            "--db",
            str(db_path),
            "--out",
            str(out_dir),
            "--energy",
            str(energy_yaml),
        ]
    )
    assert res_proc.returncode == 0, res_proc.stderr
    assert "SKUs pendientes de consumo energético" in res_proc.stdout
    assert "LG GT32BPP" in res_proc.stdout

    wb = load_workbook(out_dir / "reporte_heladeras_2026-12-07.xlsx")
    try:
        ws_rank = wb["Ranking_VP"]
        consumos = {
            ws_rank.cell(r, 2).value: ws_rank.cell(r, 10).value
            for r in range(2, ws_rank.max_row + 1)
        }
        assert consumos["SAMSUNG RT32K5930SL"] == "260 kWh/año"
        assert consumos["LG GT32BPP"] == "Pendiente"
    finally:
        wb.close()
