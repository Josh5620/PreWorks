"""The town new runs use (decided 2026-11-18): a hand-authored 41 x 31 street plan.

Each row is one line of tiles, west to east, north row first. 'A'-'Z' is a road tile of the
street with that letter, '.' a building lot whose kind comes from the seeded mix (map seed 1),
' ' open ground with no place. Street and place names are display data: only the API reads
them and they never enter a prompt, so they cannot change a result.

Never edit ROWS once a run on this town is stored (NFR-01); its fingerprint is pinned in
tests/test_town2.py.
"""

ROWS: tuple[str, ...] = (
    "                                         ",
    "                                         ",
    "     RRRRRRRRRRRRRRRRRRRRRRRRRRRRRRRE    ",
    "    WW......C............S..........EE   ",
    "   WW.     .C.          .S.         .EE  ",
    "  WW.      .CC.         .S.          .E  ",
    "  W.        .C.         .S.          .E  ",
    "  W..........CC.        .S.   ...    .E  ",
    "  WMMMMMMMMMMMC.        .S....KKK.....E  ",
    "  W...........CC.       .SPPPPK KPPPPPE  ",
    "  W.          .C.       .S....KKK.....E  ",
    "  W.          .CC.      .S.   .A.    .E  ",
    "  W.           .CC.     .S.   .A.    .E  ",
    "  W.     ...    .CC.    .S.   .A.    .E  ",
    "  W......FFF......C......S.....A......E  ",
    "  WHHHHHHF FHHHHHHHHHHHHHHHHHHHHHHHHHHE  ",
    "  W......FFF........T................ E  ",
    "  W      .G.       .T.                E  ",
    "  W      .G.       .T.                E  ",
    "  W      .G.       .TT.               E  ",
    "  W      .G.        .TT.   ...        E  ",
    "  W      .G......    .TT...QQQ........E  ",
    "  W      .GOOOOOO.    .TTTTQ QVVVVVVVVE  ",
    "  W      .G......      ....QQQ........E  ",
    "  W      .G.               .X.       .E  ",
    "  W      .G.               .X.       .E  ",
    "  WW.    .G.               .X.      .EE  ",
    "   WW.....G                .X.......EE   ",
    "    WWBBBBBBBBBBBBBBBBBBBBBBBBBBBBBEE    ",
    "                                         ",
    "                                         ",
)

STREETS: dict[str, str] = {
    "A": "Alder Street",
    "B": "Brook Road",
    "C": "Church Lane",
    "E": "East Road",
    "F": "Fountain Circle",
    "G": "Green Lane",
    "H": "High Street",
    "K": "Kings Circle",
    "M": "Mill Lane",
    "O": "Orchard Close",
    "P": "Park Road",
    "Q": "Queens Circle",
    "R": "Ridge Road",
    "S": "Station Road",
    "T": "Tanners Way",
    "V": "Vale Road",
    "W": "West Lane",
    "X": "Weir Lane",
}

# Key places: lot (x, y) to (name, its kind on map seed 1, read off the first build).
PLACE_NAMES: dict[tuple[int, int], tuple[str, str]] = {
    (22, 16): ("Town Hall", "civic"),
    (25, 16): ("Public Library", "civic"),
    (35, 27): ("Brookside School", "civic"),
    (19, 14): ("Central Stores", "shop"),
    (12, 14): ("Fountain Bakery", "shop"),
    (23, 14): ("Elm Park", "park"),
    (33, 27): ("Riverside Park", "park"),
    (26, 6): ("Station Works", "work"),
}

# The kind each named lot must have, without its display name (names never reach the engine).
STATED_KINDS: dict[tuple[int, int], str] = {xy: kind for xy, (_, kind) in PLACE_NAMES.items()}

# Display names by tile, for the API: road tile to street name, building tile to place name.
STREET_TILES: dict[int, str] = {
    i: STREETS[ch] for i, ch in enumerate("".join(ROWS)) if ch in STREETS
}
PLACE_TILES: dict[int, str] = {
    y * len(ROWS[0]) + x: name for (x, y), (name, _) in PLACE_NAMES.items()
}
