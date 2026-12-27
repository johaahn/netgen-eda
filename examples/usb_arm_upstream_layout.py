"""Placement and footprints extraits of tomu.kicad_pcb amont
(im-tomu/tomu-hardware, KiCad 4) : board 13.0 x 9.4 mm, 2 layers.
License amont : CC-BY-ITS 4.0 or TAPR OHL 1.0
(https://github.com/im-tomu/tomu-hardware).
Coordonnees normalisees a the origin of outline, axe Y inverse, rot niee.
"""

TOMU_FPS = {
    "C1": {"w_mm": 2.3, "h_mm": 1.2, "pads": [{"number": "1", "x": -0.55, "y": 0.0, "w_mm": 0.6, "h_mm": 0.5, "shape": "rect"}, {"number": "2", "x": 0.55, "y": 0.0, "w_mm": 0.6, "h_mm": 0.5, "shape": "rect"}]},
    "C2": {"w_mm": 2.3, "h_mm": 1.2, "pads": [{"number": "1", "x": -0.55, "y": 0.0, "w_mm": 0.6, "h_mm": 0.5, "shape": "rect"}, {"number": "2", "x": 0.55, "y": 0.0, "w_mm": 0.6, "h_mm": 0.5, "shape": "rect"}]},
    "D1": {"w_mm": 1.9, "h_mm": 1.3, "pads": [{"number": "1", "x": -0.45, "y": 0.0, "w_mm": 0.4, "h_mm": 0.6, "shape": "rect"}, {"number": "2", "x": 0.45, "y": 0.0, "w_mm": 0.4, "h_mm": 0.6, "shape": "rect"}]},
    "J1": {"w_mm": 5.5, "h_mm": 9.25, "pads": [{"number": "1", "x": 5.0, "y": -2.25, "w_mm": 7.5, "h_mm": 2.25, "shape": "rect"}, {"number": "4", "x": 5.0, "y": -8.75, "w_mm": 7.5, "h_mm": 2.25, "shape": "rect"}, {"number": "2", "x": 5.0, "y": -4.5, "w_mm": 7.5, "h_mm": 1.75, "shape": "rect"}, {"number": "3", "x": 5.0, "y": -6.5, "w_mm": 7.5, "h_mm": 1.75, "shape": "rect"}, {"number": "1", "x": 0.75, "y": -2.25, "w_mm": 1.0, "h_mm": 1.25, "shape": "trapezoid"}, {"number": "4", "x": 0.75, "y": -8.75, "w_mm": 1.0, "h_mm": 1.25, "shape": "trapezoid"}, {"number": "1", "x": 0.75, "y": -2.875, "w_mm": 1.0, "h_mm": 1.0, "shape": "rect"}, {"number": "4", "x": 0.75, "y": -8.125, "w_mm": 1.0, "h_mm": 1.0, "shape": "rect"}]},
    "R1": {"w_mm": 1.9, "h_mm": 1.3, "pads": [{"number": "1", "x": -0.45, "y": 0.0, "w_mm": 0.4, "h_mm": 0.6, "shape": "rect"}, {"number": "2", "x": 0.45, "y": 0.0, "w_mm": 0.4, "h_mm": 0.6, "shape": "rect"}]},
    "R2": {"w_mm": 1.9, "h_mm": 1.3, "pads": [{"number": "1", "x": -0.45, "y": 0.0, "w_mm": 0.4, "h_mm": 0.6, "shape": "rect"}, {"number": "2", "x": 0.45, "y": 0.0, "w_mm": 0.4, "h_mm": 0.6, "shape": "rect"}]},
    "SW1": {"w_mm": 0.5, "h_mm": 2.9, "pads": [{"number": "1", "x": 0.0, "y": -2.4, "w_mm": 1.0, "h_mm": 1.0, "shape": "oval"}]},
    "U1": {"w_mm": 5.9, "h_mm": 5.9, "pads": [{"number": "1", "x": -2.325, "y": 1.625, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "2", "x": -2.325, "y": 0.975, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "3", "x": -2.325, "y": 0.325, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "4", "x": -2.325, "y": -0.325, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "5", "x": -2.325, "y": -0.975, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "6", "x": -2.325, "y": -1.625, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "7", "x": -1.625, "y": -2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "8", "x": -0.975, "y": -2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "9", "x": -0.325, "y": -2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "10", "x": 0.325, "y": -2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "11", "x": 0.975, "y": -2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "12", "x": 1.625, "y": -2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "13", "x": 2.325, "y": -1.625, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "14", "x": 2.325, "y": -0.975, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "15", "x": 2.325, "y": -0.325, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "16", "x": 2.325, "y": 0.325, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "17", "x": 2.325, "y": 0.975, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "18", "x": 2.325, "y": 1.625, "w_mm": 0.75, "h_mm": 0.3, "shape": "rect"}, {"number": "19", "x": 1.625, "y": 2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "20", "x": 0.975, "y": 2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "21", "x": 0.325, "y": 2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "22", "x": -0.325, "y": 2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "23", "x": -0.975, "y": 2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "24", "x": -1.625, "y": 2.325, "w_mm": 0.3, "h_mm": 0.75, "shape": "rect"}, {"number": "25", "x": 0.8, "y": -0.8, "w_mm": 1.6, "h_mm": 1.6, "shape": "rect"}, {"number": "25", "x": 0.8, "y": 0.8, "w_mm": 1.6, "h_mm": 1.6, "shape": "rect"}, {"number": "25", "x": -0.8, "y": -0.8, "w_mm": 1.6, "h_mm": 1.6, "shape": "rect"}, {"number": "25", "x": -0.8, "y": 0.8, "w_mm": 1.6, "h_mm": 1.6, "shape": "rect"}]},
    "U2": {"w_mm": 0.5, "h_mm": 2.9, "pads": [{"number": "1", "x": 0.0, "y": -2.4, "w_mm": 1.2, "h_mm": 1.2, "shape": "oval"}]},
    "Y1": {"w_mm": 0.5, "h_mm": 4.056, "pads": [{"number": "1", "x": 0.0, "y": -0.8, "w_mm": 0.8, "h_mm": 0.8, "shape": "rect"}, {"number": "2", "x": 0.0, "y": -2.146, "w_mm": 0.8, "h_mm": 0.6, "shape": "oval"}, {"number": "3", "x": 0.0, "y": -3.556, "w_mm": 0.8, "h_mm": 0.6, "shape": "oval"}]},
}

TOMU_POS = {
    "C1": (2.325, 4.65, -180.0),
    "C2": (2.325, 3.45, -180.0),
    "D1": (10.475, 1.45, -180.0),
    "J1": (-0.175, -0.85, -0.0),
    "R1": (2.5, 5.9, -0.0),
    "R2": (10.475, 6.95, -0.0),
    "SW1": (8.525, 3.65, -180.0),
    "U1": (6.575, 4.75, -180.0),
    "U2": (3.895, 2.01, -90.0),
    "Y1": (3.325, 1.2, -270.0),
}
