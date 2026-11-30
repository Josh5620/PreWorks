// "Warm town": deep green ground, clay and brick roofs on cream homes, blue-glass offices, asphalt roads.
// A list gives each building one of its colours, picked from its tile so the same town always looks the same.
export const PALETTE = {
  bg: 0x22272b, // dark graphite round the town, with the app's dark chrome
  paper: 0xeef1ec, // the light ground a printed still sits on (the Report)
  ground: 0x86ab6e,
  lot: 0xdfe5d8,
  road: 0x555c62,
  kerb: 0xcfd3cf,
  dash: 0xf4f4f2,
  park: 0x8fb877,
  tree: 0x4b8445,
  trunk: 0x8a7a66,
  wall: { home: [0xf3e8d6, 0xefe2cc, 0xf6eee0], work: [0xe6e2dc, 0xd9d6d1], shop: [0xb5553f, 0xd8c3a2, 0xc9744f], civic: [0xeee6d8] },
  roof: { home: [0xb4553a, 0x9c4a33, 0xc26a45, 0x8f5a3c], work: [0x8b8f94], shop: [0x6e4d3c], civic: [0x9c4a33] },
  awning: [0x2f6f6a, 0xd9a441, 0x7b3f32],
  glass: 0x5d86a8,
  window: 0x3d5468,
  door: 0x5b3a29,
  dome: 0x5f8d7a,
  chimney: 0x8b5a44,
  panel: 0x23364a,
  plant: 0xbcc3c9,
  tank: 0x7d8790,
  pole: 0xd9d9d9,
  flag: 0xd3202f,
  bench: 0x8a6f55,
} as const;
