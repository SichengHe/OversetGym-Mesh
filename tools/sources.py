"""Document the observation and the prescribed values for each walkthrough."""
from pathlib import Path

REFS = Path(__file__).resolve().parents[1] / "references"
JETFOIL_PATENT = "https://patents.google.com/patent/US12291977B2/en"
JETFOIL_PROMPT = (REFS / "jetfoil.txt").read_text().strip()
REFERENCES = {
    "cylinder": (REFS / "cylinder.svg", "Circular profile with a 1 m diameter.",
                 "Uniform 1 m span and open ends. The background grid is optional."),
    "gust": (REFS / "gust.mp4", "Two swept wings in tandem. The XD² Lab caption gives 0.9 m separation and a 1-cos gust.",
             "Idealized planforms. Prescribed gust speed of 15 m/s, pitch, heave and optional tip bending and twist. No motion tracking."),
    "jetfoil": (REFS / "jetfoil-patent.png",
                "Whisper Aero, US 12,291,977 B2, cover drawing (Fig. 2A). "
                f"Hub 205, fan 209, housing 217 and stator vanes 219A. {JETFOIL_PATENT}",
                f"Prompt: {JETFOIL_PROMPT} Profiles and dimensions are idealized. One prescribed revolution."),
}
