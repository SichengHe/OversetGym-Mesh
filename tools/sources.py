"""Document the observation and the prescribed values for each walkthrough."""
from pathlib import Path

REFS = Path(__file__).resolve().parents[1] / "references"
REFERENCES = {
    "cylinder": (REFS / "cylinder.svg", "Circular profile with a 1 m diameter.",
                 "Uniform 1 m span and open ends. The background grid is optional."),
    "gust": (REFS / "gust.mp4", "Two swept wings in tandem. The XD² Lab caption gives 0.9 m separation and a 1-cos gust.",
             "Idealized planforms. Prescribed gust speed of 15 m/s, pitch, heave and optional tip bending and twist. No motion tracking."),
    "jetfoil": (REFS / "jetfoil.txt", "45 rotating blades and 28 stationary vanes. Hub rotates with the rotor.",
                "Idealized blade, duct and drum geometry. One prescribed turn with no measured rotation rate."),
}
