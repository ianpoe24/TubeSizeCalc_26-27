# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "numpy",
#     "pandas",
#     "openpyxl",
#     "xlrd",
# ]
# ///

from pathlib import Path
import numpy as np
import pandas as pd

# ==============================================================================
# 1. USER CONFIGURATION
# ==============================================================================
DATA_DIR = Path("./ansys_exports")  # Folder containing your .xls files

TUBES = [
    "TopTube",
    "DownTubeUpper",
    "DownTubeLower",
    "SeatTube",
]

# 4130 Chromoly Material & Design Parameters
E_MODULUS_MPA = 205_000.0   # Young's modulus for 4130 steel (MPa)
DENSITY_G_CM3 = 7.85        # Density of 4130 steel (g/cm^3)
SIGMA_Y_HAZ_MPA = 380.0     # Annealed/softened yield strength near TIG welds (MPa)
SIGMA_Y_BASE_MPA = 460.0    # Normalized 4130 base metal yield strength (MPa)
                            # (Use ~550-600 MPa if using cold-drawn/stress-relieved tubing)

TARGET_SF = 1.25            # Minimum required Safety Factor for bottomed-out huck-to-flat
HAZ_LENGTH_MM = 15.0        # Distance from tube ends treated as weld HAZ (mm)
BUTT_END_LENGTH_MM = 75.0   # Thick-wall length at each end for butted tubes (mm)
MAX_D_OVER_T = 45.0         # Local wall buckling & dent resistance limit (D / t)

# Standard 4130 Chromoly Tube Catalog: (Label, OD_mm, t_end_mm, t_mid_mm)
TUBE_CATALOG = [
    # Straight-gauge standard sizes (Aircraft Spruce / Nova / Metric)
    ("25.4 x 0.89 (1.00\" x .035\")",   25.4, 0.89, 0.89),
    ("25.4 x 1.24 (1.00\" x .049\")",   25.4, 1.24, 1.24),
    ("28.6 x 0.89 (1.125\" x .035\")",  28.6, 0.89, 0.89),
    ("28.6 x 1.24 (1.125\" x .049\")",  28.6, 1.24, 1.24),
    ("31.8 x 0.89 (1.25\" x .035\")",   31.8, 0.89, 0.89),
    ("31.8 x 1.00 (1.25\" x 1.0mm)",    31.8, 1.00, 1.00),
    ("31.8 x 1.24 (1.25\" x .049\")",   31.8, 1.24, 1.24),
    ("34.9 x 0.89 (1.375\" x .035\")",  34.9, 0.89, 0.89),
    ("34.9 x 1.00 (1.375\" x 1.0mm)",   34.9, 1.00, 1.00),
    ("34.9 x 1.24 (1.375\" x .049\")",  34.9, 1.24, 1.24),
    ("34.9 x 1.47 (1.375\" x .058\")",  34.9, 1.47, 1.47),
    ("38.1 x 0.89 (1.50\" x .035\")",   38.1, 0.89, 0.89),
    ("38.1 x 1.00 (1.50\" x 1.0mm)",    38.1, 1.00, 1.00),
    ("38.1 x 1.24 (1.50\" x .049\")",   38.1, 1.24, 1.24),
    ("38.1 x 1.47 (1.50\" x .058\")",   38.1, 1.47, 1.47),
    ("41.3 x 1.00 (1.625\" x 1.0mm)",   41.3, 1.00, 1.00),
    ("41.3 x 1.24 (1.625\" x .049\")",  41.3, 1.24, 1.24),
    ("44.5 x 1.24 (1.75\" x .049\")",   44.5, 1.24, 1.24),

    # Double-butted bicycle frame tubes (thicker walls at weld ends, thinner mid-span)
    ("31.8 x 0.9/0.6/0.9 Butted",       31.8, 0.90, 0.60),
    ("31.8 x 1.0/0.7/1.0 Butted",       31.8, 1.00, 0.70),
    ("34.9 x 0.9/0.6/0.9 Butted",       34.9, 0.90, 0.60),
    ("34.9 x 1.0/0.7/1.0 Butted",       34.9, 1.00, 0.70),
    ("34.9 x 1.2/0.8/1.2 Butted",       34.9, 1.20, 0.80),
    ("38.1 x 1.0/0.7/1.0 Butted",       38.1, 1.00, 0.70),
    ("38.1 x 1.2/0.8/1.2 Butted",       38.1, 1.20, 0.80),
    ("38.1 x 1.3/0.9/1.3 Butted",       38.1, 1.30, 0.90),
]


# ==============================================================================
# 2. FILE LOADING & UNIT NORMALIZATION
# ==============================================================================
def find_tube_file(data_dir: Path, tube_name: str, load_type: str) -> Path:
    """Finds matching .xls or .xlsx file regardless of exact casing."""
    for ext in (".xls", ".xlsx", ".txt", ".csv"):
        candidate = data_dir / f"{tube_name}_{load_type}{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"Could not find {tube_name}_{load_type}.xls in {data_dir.resolve()}"
    )


def load_ansys_export(filepath: Path, expected_kind: str) -> pd.DataFrame:
    """
    Reads an ANSYS Mechanical exported .xls file (either TSV text or binary Excel),
    converts units to N and mm, and aggregates worst-case values per Node Number.
    """
    with open(filepath, "rb") as f:
        header_bytes = f.read(8)

    # Check if true binary Excel (OLE2 or XLSX zip) vs ANSYS tab-delimited text
    if header_bytes.startswith(b"\xd0\xcf\x11\xe0") or header_bytes.startswith(b"PK\x03\x04"):
        raw = pd.read_excel(filepath)
    # Check if true binary Excel (OLE2 or XLSX zip) vs ANSYS tab-delimited text
    if header_bytes.startswith(b"\xd0\xcf\x11\xe0") or header_bytes.startswith(b"PK\x03\x04"):
        raw = pd.read_excel(filepath)
    elif header_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        raw = pd.read_csv(filepath, sep="\t", encoding="utf-16")
    else:
        try:
            raw = pd.read_csv(filepath, sep="\t", encoding="utf-8")
        except UnicodeDecodeError:
            raw = pd.read_csv(filepath, sep="\t", encoding="cp1252")

    raw.columns = [str(c).strip() for c in raw.columns]

    # Identify Node Number column
    node_col = next((c for c in raw.columns if "node" in c.lower()), raw.columns[0])

    # Identify Coordinate columns if present
    x_col = next((c for c in raw.columns if c.lower().startswith("x location")), None)
    y_col = next((c for c in raw.columns if c.lower().startswith("y location")), None)
    z_col = next((c for c in raw.columns if c.lower().startswith("z location")), None)

    # Identify the Force/Moment value column (typically the last column)
    val_col = raw.columns[-1]

    # Convert coordinates from meters to millimeters if header specifies (m)
    coord_scale = 1000.0 if (x_col and "(m)" in x_col.lower()) else 1.0

    # Convert moments from N*m to N*mm if header specifies (N·m) or (N*m)
    val_scale = 1.0
    col_lower = val_col.lower().replace("·", "*").replace(" ", "")
    if expected_kind == "Moment":
        if "(n*m)" in col_lower or "(nm)" in col_lower:
            val_scale = 1000.0
        elif "(kn*m)" in col_lower:
            val_scale = 1_000_000.0
        elif "(kn*mm)" in col_lower:
            val_scale = 1000.0
    else:
        if "(kn)" in col_lower:
            val_scale = 1000.0

    df = pd.DataFrame()
    df["node"] = pd.to_numeric(raw[node_col], errors="coerce")
    df = df.dropna(subset=["node"]).copy()
    df["node"] = df["node"].astype(int)

    if x_col and y_col and z_col:
        df["x"] = pd.to_numeric(raw[x_col], errors="coerce") * coord_scale
        df["y"] = pd.to_numeric(raw[y_col], errors="coerce") * coord_scale
        df["z"] = pd.to_numeric(raw[z_col], errors="coerce") * coord_scale

    vals = pd.to_numeric(raw[val_col], errors="coerce") * val_scale
    df["abs_val"] = vals.abs()
    df["signed_val"] = vals

    # Group by node: if shared element nodes appear twice, keep max magnitude
    agg_dict = {
        "abs_val": "max",
        "signed_val": lambda s: s.loc[s.abs().idxmax()],
    }
    if "x" in df.columns:
        agg_dict.update({"x": "first", "y": "first", "z": "first"})

    grouped = df.groupby("node", as_index=False).agg(agg_dict)
    return grouped


def load_tube_data(data_dir: Path, tube_name: str) -> tuple[pd.DataFrame, float | None]:
    """Merges Moment, Axial, and Shear tables and flags weld HAZ end nodes."""
    df_m = load_ansys_export(find_tube_file(data_dir, tube_name, "Moment"), "Moment")
    df_a = load_ansys_export(find_tube_file(data_dir, tube_name, "Axial"), "Axial")
    df_s = load_ansys_export(find_tube_file(data_dir, tube_name, "Shear"), "Shear")

    merged = df_m[["node", "abs_val"]].rename(columns={"abs_val": "M_Nmm"})
    merged = merged.merge(
        df_a[["node", "abs_val", "signed_val"]].rename(
            columns={"abs_val": "N_abs_N", "signed_val": "N_signed_N"}
        ),
        on="node",
        how="outer",
    )
    merged = merged.merge(
        df_s[["node", "abs_val"]].rename(columns={"abs_val": "V_N"}),
        on="node",
        how="outer",
    )
    merged[["M_Nmm", "N_abs_N", "N_signed_N", "V_N"]] = merged[
        ["M_Nmm", "N_abs_N", "N_signed_N", "V_N"]
    ].fillna(0.0)

    # Attach coordinates from whichever file has them
    for source in (df_m, df_a, df_s):
        if {"x", "y", "z"}.issubset(source.columns):
            merged = merged.merge(source[["node", "x", "y", "z"]], on="node", how="left")
            break

    # Identify physical endpoints of the tube to flag HAZ regions
    if {"x", "y", "z"}.issubset(merged.columns) and len(merged) >= 2:
        coords = merged[["x", "y", "z"]].to_numpy()
        # Pairwise distance matrix to find the two farthest nodes (tube ends)
        diff = coords[:, None, :] - coords[None, :, :]
        dist_matrix = np.linalg.norm(diff, axis=-1)
        idx1, idx2 = np.unravel_index(np.argmax(dist_matrix), dist_matrix.shape)

        p1, p2 = coords[idx1], coords[idx2]
        tube_length_mm = float(np.linalg.norm(p2 - p1))

        d_to_p1 = np.linalg.norm(coords - p1, axis=1)
        d_to_p2 = np.linalg.norm(coords - p2, axis=1)
        merged["is_haz"] = (d_to_p1 <= HAZ_LENGTH_MM) | (d_to_p2 <= HAZ_LENGTH_MM)
    else:
        # Fallback if coordinates were not exported: treat all nodes conservatively as HAZ
        merged["is_haz"] = True
        tube_length_mm = None

    return merged, tube_length_mm


# ==============================================================================
# 3. STRESS, BUCKLING & TUBE SIZING CALCULATIONS
# ==============================================================================
def section_properties(D: float, t: float) -> tuple[float, float, float]:
    """Returns (Area_mm2, I_mm4, Qmax_mm3) for a circular hollow tube."""
    d = D - 2.0 * t
    if d <= 0:
        raise ValueError(f"Wall thickness {t} mm is too thick for OD {D} mm.")
    A = (np.pi / 4.0) * (D**2 - d**2)
    I = (np.pi / 64.0) * (D**4 - d**4)
    Q_max = (1.0 / 12.0) * (D**3 - d**3)
    return A, I, Q_max


def evaluate_candidate(
    df: pd.DataFrame,
    tube_length_mm: float | None,
    label: str,
    D: float,
    t_end: float,
    t_mid: float,
) -> dict:
    """Evaluates Von Mises stress, D/t buckling, Euler buckling, and mass."""
    A_end, I_end, Q_end = section_properties(D, t_end)
    A_mid, I_mid, Q_mid = section_properties(D, t_mid)

    is_haz = df["is_haz"].to_numpy()
    A = np.where(is_haz, A_end, A_mid)
    I = np.where(is_haz, I_end, I_mid)
    Q = np.where(is_haz, Q_end, Q_mid)
    t = np.where(is_haz, t_end, t_mid)
    sigma_y = np.where(is_haz, SIGMA_Y_HAZ_MPA, SIGMA_Y_BASE_MPA)

    N = df["N_abs_N"].to_numpy()
    V = df["V_N"].to_numpy()
    M = df["M_Nmm"].to_numpy()

    # Point A: Extreme bending fiber (max bending + axial, zero transverse shear)
    sigma_axial = N / A
    sigma_bend = (M * (D / 2.0)) / I
    vm_point_a = sigma_axial + sigma_bend

    # Point B: Neutral axis (max transverse shear + axial, zero bending)
    tau_max = (V * Q) / (I * (2.0 * t))
    vm_point_b = np.sqrt(sigma_axial**2 + 3.0 * (tau_max**2))

    # Governing Von Mises stress at every node (MPa)
    vm_stress = np.maximum(vm_point_a, vm_point_b)
    nodal_sf = sigma_y / np.maximum(vm_stress, 1e-9)

    haz_stress = float(vm_stress[is_haz].max()) if is_haz.any() else 0.0
    base_stress = float(vm_stress[~is_haz].max()) if (~is_haz).any() else 0.0
    min_sf = float(nodal_sf.min())

    # Local wall buckling check (governed by thinnest wall section)
    d_over_t = D / min(t_end, t_mid)

    # Global Euler column buckling check (if tube is under compression)
    max_compression_N = float((-df["N_signed_N"]).clip(lower=0.0).max())
    if tube_length_mm and tube_length_mm > 0 and max_compression_N > 0:
        # K = 1.0 (pinned-pinned conservative bound for welded frame member)
        p_euler_N = (np.pi**2 * E_MODULUS_MPA * I_mid) / (tube_length_mm**2)
        euler_sf = p_euler_N / max_compression_N
    else:
        euler_sf = float("inf")

    # Estimate weight per meter (g/m)
    if t_end == t_mid or not tube_length_mm or tube_length_mm <= 2 * BUTT_END_LENGTH_MM:
        avg_area_mm2 = A_end
    else:
        mid_len = tube_length_mm - 2.0 * BUTT_END_LENGTH_MM
        avg_area_mm2 = (2.0 * BUTT_END_LENGTH_MM * A_end + mid_len * A_mid) / tube_length_mm
    weight_g_per_m = avg_area_mm2 * DENSITY_G_CM3  # (mm^2 * 1000 mm / 1000 mm^3/cm^3) * g/cm^3

    passes = (
        (min_sf >= TARGET_SF)
        and (d_over_t <= MAX_D_OVER_T)
        and (euler_sf >= TARGET_SF)
    )

    return {
        "label": label,
        "D": D,
        "t_end": t_end,
        "t_mid": t_mid,
        "weight_g_m": weight_g_per_m,
        "d_over_t": d_over_t,
        "haz_vm_mpa": haz_stress,
        "base_vm_mpa": base_stress,
        "min_sf": min_sf,
        "euler_sf": euler_sf,
        "passes": passes,
    }


# ==============================================================================
# 4. MAIN REPORT
# ==============================================================================
def main() -> None:
    print("=" * 94)
    print(f"4130 CHROMOLY TUBE SIZING REPORT  |  Target SF >= {TARGET_SF:.2f}  |  Max D/t <= {MAX_D_OVER_T:.0f}")
    print(f"Allowables -> HAZ (<= {HAZ_LENGTH_MM:.0f} mm from ends): {SIGMA_Y_HAZ_MPA / TARGET_SF:.1f} MPa  |  "
          f"Base Metal: {SIGMA_Y_BASE_MPA / TARGET_SF:.1f} MPa")
    print("=" * 94)

    for tube in TUBES:
        try:
            df, length_mm = load_tube_data(DATA_DIR, tube)
        except FileNotFoundError as err:
            print(f"\n[SKIPPED] {err}")
            continue

        haz_df = df[df["is_haz"]]
        mid_df = df[~df["is_haz"]]

        len_str = f"{length_mm:.1f} mm" if length_mm else "Unknown (no XYZ coords)"
        print(f"\n>>> TUBE: {tube}  (Nodes: {len(df)}, Est. Length: {len_str})")
        print(
            f"    HAZ Peak Loads  -> |M|: {haz_df['M_Nmm'].max()/1e3:7.2f} N·m | "
            f"|V|: {haz_df['V_N'].max():7.1f} N | |N|: {haz_df['N_abs_N'].max():7.1f} N"
        )
        if not mid_df.empty:
            print(
                f"    Mid Peak Loads  -> |M|: {mid_df['M_Nmm'].max()/1e3:7.2f} N·m | "
                f"|V|: {mid_df['V_N'].max():7.1f} N | |N|: {mid_df['N_abs_N'].max():7.1f} N"
            )

        results = [
            evaluate_candidate(df, length_mm, label, D, t_end, t_mid)
            for (label, D, t_end, t_mid) in TUBE_CATALOG
        ]
        passing = sorted([r for r in results if r["passes"]], key=lambda r: r["weight_g_m"])

        if not passing:
            best = max(results, key=lambda r: r["min_sf"])
            print("    [!] NO CATALOG TUBE PASSED ALL CRITERIA.")
            print(
                f"    Closest option: {best['label']} -> HAZ Stress: {best['haz_vm_mpa']:.1f} MPa, "
                f"Min SF: {best['min_sf']:.2f}, D/t: {best['d_over_t']:.1f}"
            )
            continue

        print(
            f"\n    {'Tube Size':<30} {'Mass (g/m)':>10} {'D/t':>6} "
            f"{'HAZ VM (MPa)':>13} {'Mid VM (MPa)':>13} {'Min SF':>8}"
        )
        print("    " + "-" * 84)
        for r in passing[:8]:  # Show top 8 lightest passing options
            print(
                f"    {r['label']:<30} {r['weight_g_m']:>10.0f} {r['d_over_t']:>6.1f} "
                f"{r['haz_vm_mpa']:>13.1f} {r['base_vm_mpa']:>13.1f} {r['min_sf']:>8.2f}"
            )


if __name__ == "__main__":
    main()