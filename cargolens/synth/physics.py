"""Simplified physics of a high-energy (MeV) transmission X-ray scan of a 40 ft container.

Model
-----
The scanner fires a fan beam horizontally through the container (across its width) and a
detector column records how much of the beam survives. For each image pixel we track the
*areal density* d (g/cm^2): the mass the beam crossed per unit of detector area, summed
across the full container width. Beer-Lambert then gives the recorded transmission:

    T = exp(-MU_M * d)

At MeV energies the mass attenuation coefficient MU_M is roughly the same for most cargo
materials (~0.04 cm^2/g), because Compton scattering dominates. That is a known
simplification. Real dual-energy systems also use the small material dependence to
separate organic from metallic matter, which we leave for a later iteration.

Why this matters for explainability: because T is tied to mass, the scan itself carries a
*physical* weight estimate. Summing -ln(T)/MU_M over the cargo area recovers the cargo
mass, which can be checked against the declared weight. An officer can follow that check
without any machine learning at all.

Image convention: bright = little material, dark = dense or heavy (the usual cargo display).
"""

from __future__ import annotations

import numpy as np

# --- Image geometry -------------------------------------------------------------------
IMG_H, IMG_W = 128, 512

# Container outer box and the cargo interior in pixel coordinates (row/col, end-exclusive).
BOX_TOP, BOX_BOTTOM, BOX_LEFT, BOX_RIGHT = 10, 117, 12, 500
INT_TOP, INT_BOTTOM, INT_LEFT, INT_RIGHT = 14, 112, 16, 496
INT_H = INT_BOTTOM - INT_TOP     # 98 px  ~ 2.39 m interior height
INT_W = INT_RIGHT - INT_LEFT     # 480 px ~ 12.03 m interior length

PX_W_CM = 1203.0 / INT_W         # ~2.51 cm per pixel along the container
PX_H_CM = 239.0 / INT_H          # ~2.44 cm per pixel vertically
PIXEL_AREA_CM2 = PX_W_CM * PX_H_CM

MAX_PAYLOAD_KG = 26_500.0        # typical 40 ft dry container payload limit

# --- Detector -------------------------------------------------------------------------
MU_M = 0.04          # cm^2/g, mass attenuation coefficient at ~4-6 MeV
I0 = 200_000.0       # unattenuated photon counts per pixel: sets noise and saturation
T_FLOOR = 1.0 / I0   # below this the detector cannot distinguish: the image saturates
D_SATURATION = -np.log(T_FLOOR) / MU_M  # ~305 g/cm^2: denser objects all look black


def container_structure() -> np.ndarray:
    """Areal density of an EMPTY container: deterministic, so it can be subtracted later.

    It includes the corrugated side walls (crossed twice by the beam), the roof edge, the
    timber floor and cross-members, the front wall, the door end with locking bars, and
    the corner castings.
    """
    d = np.zeros((IMG_H, IMG_W), dtype=np.float32)
    cols = np.arange(IMG_W)

    # Side walls: 2 x ~2 mm corrugated steel. The corrugation (pitch ~27 cm, ~11 px) adds a
    # little extra path where the panel is slanted.
    corrugation = 3.0 + 1.5 * np.abs(np.sin(np.pi * cols / 11.0))
    d[BOX_TOP:BOX_BOTTOM, BOX_LEFT:BOX_RIGHT] += corrugation[BOX_LEFT:BOX_RIGHT]

    # Roof seen edge-on (very long path through thin steel), plus the top side rail.
    d[BOX_TOP:BOX_TOP + 2, BOX_LEFT:BOX_RIGHT] += 380.0
    d[BOX_TOP + 2:INT_TOP, BOX_LEFT:BOX_RIGHT] += 60.0

    # Floor: 28 mm timber plus steel cross-members every ~30 cm.
    d[INT_BOTTOM:BOX_BOTTOM - 2, BOX_LEFT:BOX_RIGHT] += 140.0
    for x in range(BOX_LEFT + 4, BOX_RIGHT, 12):
        d[INT_BOTTOM:BOX_BOTTOM, x:x + 2] += 160.0
    d[BOX_BOTTOM - 2:BOX_BOTTOM, BOX_LEFT:BOX_RIGHT] += 300.0   # bottom side rail

    # Front wall (left) and door end (right), both edge-on.
    d[BOX_TOP:BOX_BOTTOM, BOX_LEFT:INT_LEFT] += 300.0
    d[BOX_TOP:BOX_BOTTOM, INT_RIGHT:BOX_RIGHT] += 340.0
    for x in (INT_RIGHT - 30, INT_RIGHT - 60, INT_RIGHT - 120, INT_RIGHT - 150):
        d[BOX_TOP + 2:BOX_BOTTOM - 2, x - 3:x - 2] += 3.0        # thin door locking bars, visible in the empty part

    # Corner castings.
    for (r0, r1) in ((BOX_TOP, BOX_TOP + 6), (BOX_BOTTOM - 6, BOX_BOTTOM)):
        for (c0, c1) in ((BOX_LEFT, BOX_LEFT + 8), (BOX_RIGHT - 8, BOX_RIGHT)):
            d[r0:r1, c0:c1] += 500.0
    return d


_STRUCTURE = container_structure()


# Material dependence of attenuation at MeV energies is small but real: hydrogen-rich
# organics attenuate slightly more per gram than metals. The weight estimator assumes a
# single MU_M and so carries a few percent of honest, physics-driven error. That is the
# right behaviour for a realistic PoC.
MATERIAL_MU_FACTOR: dict[str, float] = {
    "textiles": 1.03, "electronics": 0.99, "machinery": 0.96, "liquids": 1.05,
    "foodstuffs": 1.03, "furniture": 1.02, "ceramics": 0.98, "tobacco": 1.03,
    "personal_effects": 1.01,
}

# Scan-to-scan calibration drift (source output, detector temperature): an unknown
# multiplicative error on the attenuation, typically a few percent.
CALIBRATION_DRIFT_SD = 0.04


def to_transmission(d: np.ndarray, rng: np.random.Generator, mu_scale: float = 1.0,
                    noise_scale: float = 1.0) -> np.ndarray:
    """Turn an (effective) areal-density map into a noisy detector transmission image in [T_FLOOR, 1].

    `mu_scale` is the per-scan calibration drift. It is unknown to any downstream estimator.
    `noise_scale` > 1 simulates an older or poorly maintained scanner (used by the stress test).
    """
    t = np.exp(-MU_M * mu_scale * d.astype(np.float64))
    # Photon (Poisson) noise, approximated as Gaussian with variance T / I0.
    t = t + noise_scale * rng.standard_normal(t.shape) * np.sqrt(t / I0)
    # Slight per-detector-row gain mismatch: the faint horizontal streaks real scanners show.
    t = t * (1.0 + 0.004 * noise_scale * rng.standard_normal((t.shape[0], 1)))
    return np.clip(t, T_FLOOR, 1.0).astype(np.float32)


def transmission_to_uint16(t: np.ndarray) -> np.ndarray:
    return np.round(t * 65535.0).astype(np.uint16)


def uint16_to_transmission(img: np.ndarray) -> np.ndarray:
    return np.clip(img.astype(np.float32) / 65535.0, T_FLOOR, 1.0)


def areal_density_from_transmission(t: np.ndarray) -> np.ndarray:
    """Invert Beer-Lambert: d_hat = -ln(T) / MU_M. Saturated pixels are capped at D_SATURATION."""
    return -np.log(np.clip(t, T_FLOOR, 1.0)) / MU_M


def estimate_cargo_mass_kg(t: np.ndarray) -> dict[str, float]:
    """Estimate cargo mass from the scan alone (no machine learning).

    Steps: invert the transmission to areal density, subtract the known empty-container
    structure, keep the interior, and integrate over the pixel area.

    The function also returns the fraction of saturated cargo pixels. Saturated pixels
    under-report mass, so a high fraction means the estimate is a LOWER bound. The matcher
    reports this caveat to the officer instead of hiding it.
    """
    d_hat = areal_density_from_transmission(t)
    interior = (d_hat - _STRUCTURE)[INT_TOP:INT_BOTTOM, INT_LEFT:INT_RIGHT]
    interior = np.clip(interior, 0.0, None)
    # Ignore pixels indistinguishable from empty space (noise floor ~0.5 g/cm^2).
    cargo = interior > 1.0
    mass_kg = float(interior[cargo].sum() * PIXEL_AREA_CM2 / 1000.0)
    t_int = t[INT_TOP:INT_BOTTOM, INT_LEFT:INT_RIGHT]
    saturated = (t_int <= T_FLOOR * 1.5) & cargo
    sat_frac = float(saturated.sum() / max(1, cargo.sum()))
    return {
        "mass_kg": mass_kg,
        "cargo_area_fraction": float(cargo.mean()),
        "saturated_fraction": sat_frac,
    }


def structure_map() -> np.ndarray:
    return _STRUCTURE.copy()
