import itertools
import numpy as np
import pandas as pd

# 1. Load CSVs (pd.read_csv automatically handles the UTF-8 BOM)
df_axial = pd.read_csv('axial_force.csv')
df_moment = pd.read_csv('bending_moment.csv')
df_shear = pd.read_csv('shear_force.csv')

# Standardize value column names while keeping both keys
df_axial = df_axial.rename(columns={df_axial.columns[2]: 'axial'})
df_moment = df_moment.rename(columns={df_moment.columns[2]: 'moment'})
df_shear = df_shear.rename(columns={df_shear.columns[2]: 'shear'})

# Merge on BOTH Node Number and Element Number to prevent many-to-many mismatches
df = (
    df_axial[['Node Number', 'Element Number', 'axial']]
    .merge(df_moment[['Node Number', 'Element Number', 'moment']], on=['Node Number', 'Element Number'])
    .merge(df_shear[['Node Number', 'Element Number', 'shear']], on=['Node Number', 'Element Number'])
)

# Verify bending_moment.csv header: set to 1000.0 if units are (N*m) instead of (N*mm)
MOMENT_UNIT_SCALE = 1000.0 if '(N·m)' in df_moment.columns[2] or '(N*m)' in df_moment.columns[2] else 1.0
df['moment'] = df['moment'] * MOMENT_UNIT_SCALE

# 2. Filter by Element Number (captures both End I and End J of every element cleanly)
elem = df['Element Number']
tube_masks = {
    'Top Tube': (elem >= 1) & (elem <= 62),
    'Seat Tube (Upper)': (elem >= 63) & (elem <= 87),
    'Seat Tube (Lower BB Stub)': (elem >= 97) & (elem <= 101),
    'Down Tube (Low)': (elem >= 111) & (elem <= 129),
    'Down Tube (High)': (elem >= 130) & (elem <= 176),
}

# 3. 2D Combined Von Mises Stress Function
def max_stress_2d(axial, moment, shear, od, thickness):
    inner_d = od - 2.0 * thickness
    if inner_d <= 0:
        raise ValueError("Wall thickness exceeds tube radius.")

    inertia = (np.pi / 64.0) * (od**4 - inner_d**4)
    area = (np.pi / 4.0) * (od**2 - inner_d**2)
    q_max = (1.0 / 12.0) * (od**3 - inner_d**3)

    # Outer extreme fiber: axial + bending (transverse shear = 0)
    stress_a = (np.abs(axial) / area) + (np.abs(moment) * (od / 2.0)) / inertia

    # Neutral axis: Von Mises combination of axial normal + max transverse shear
    sigma_b = np.abs(axial) / area
    tau_b = (np.abs(shear) * q_max) / (inertia * (2.0 * thickness))
    stress_b = np.sqrt(sigma_b**2 + 3.0 * (tau_b**2))

    return np.max(np.maximum(stress_a, stress_b))

# 4. Evaluate OD x thickness combinations
OD_options = np.array([31.8, 35.0, 40.0, 45.0])
thickness_options = np.array([0.9, 1.0, 1.1])

steel_yield = 760.0   # MPa (parent tube)
filler_yield = 380.0  # MPa (brazed joint / HAZ)
target_fos = 1.8      # Accounts for unmodeled 3D pedaling/cornering loads

for tube_name, mask in tube_masks.items():
    sub = df[mask]
    print(f"\n=== {tube_name} (Elements {sub['Element Number'].min()}–{sub['Element Number'].max()}) ===")
    for od, t in itertools.product(OD_options, thickness_options):
        peak_stress = max_stress_2d(
            sub['axial'].to_numpy(),
            sub['moment'].to_numpy(),
            sub['shear'].to_numpy(),
            od,
            t,
        )
        fos_tube = steel_yield / peak_stress
        fos_joint = filler_yield / peak_stress

        if fos_joint >= target_fos:
            status = "PASS (Joint & Tube)"
        elif fos_tube >= target_fos:
            status = "PASS MID-SPAN ONLY (Needs thicker butt/gusset at joint)"
        else:
            status = "FAIL"

        print(
            f"OD={od:4.1f} mm, t={t:3.1f} mm (D/t={od/t:4.1f}) | "
            f"Max Stress: {peak_stress:6.1f} MPa | "
            f"FoS Tube: {fos_tube:4.2f} | FoS Joint: {fos_joint:4.2f} -> {status}"
        )