/**
 * What each vehicle model is called and where it is filed, without its geometry,
 * so a picker or a layer list can name a model before `models.js` has loaded.
 */

/**
 * The three views offered for a model: the tilt each sets, and the heading it is
 * shown at. Top looks straight down; Side sees the model's right flank, nose to
 * the right of the page.
 */
export const MODEL_VIEWS = [
  { id: 'top', label: 'Top', tilt: 0, heading: 0 },
  { id: 'angled', label: 'Angled', tilt: 55, heading: 130 },
  { id: 'side', label: 'Side', tilt: 84, heading: 90 },
];

/** Families in the order a picker shows them. */
export const MODEL_FAMILIES = ['Generic', 'Road', 'Armour', 'Air', 'Sea', 'Rail'];

export const MODEL_META = [
  { id: 'model-block', label: 'Any vehicle', family: 'Generic' },
  { id: 'model-chevron', label: 'Heading', family: 'Generic' },

  { id: 'model-car', label: 'Car', family: 'Road' },
  { id: 'model-pickup-plain', label: 'Pickup', family: 'Road' },
  { id: 'model-pickup', label: 'Technical', family: 'Road' },
  { id: 'model-van', label: 'Van', family: 'Road' },
  { id: 'model-truck', label: 'Truck', family: 'Road' },
  { id: 'model-tanker', label: 'Tanker', family: 'Road' },
  { id: 'model-bus', label: 'Bus', family: 'Road' },
  { id: 'model-moto', label: 'Motorbike', family: 'Road' },

  { id: 'model-mrap', label: 'Armoured car', family: 'Armour' },
  { id: 'model-apc', label: 'APC', family: 'Armour' },
  { id: 'model-ifv', label: 'IFV', family: 'Armour' },
  { id: 'model-tank', label: 'Tank', family: 'Armour' },
  { id: 'model-spg', label: 'Artillery', family: 'Armour' },
  { id: 'model-towed-gun', label: 'Towed gun', family: 'Armour' },
  { id: 'model-mlrs', label: 'Rocket launcher', family: 'Armour' },
  { id: 'model-sam', label: 'Air defence', family: 'Armour' },
  { id: 'model-aa-gun', label: 'AA gun', family: 'Armour' },
  { id: 'model-aa-pickup', label: 'AA technical', family: 'Armour' },
  { id: 'model-dozer', label: 'Engineering', family: 'Armour' },

  { id: 'model-heli', label: 'Helicopter', family: 'Air' },
  { id: 'model-fighter', label: 'Fighter', family: 'Air' },
  { id: 'model-transport', label: 'Transport', family: 'Air' },
  { id: 'model-quad', label: 'Quadcopter', family: 'Air' },
  { id: 'model-fpv', label: 'FPV drone', family: 'Air' },
  { id: 'model-uav', label: 'UAV', family: 'Air' },
  { id: 'model-oneway', label: 'One-way drone', family: 'Air' },

  { id: 'model-skiff', label: 'Skiff', family: 'Sea' },
  { id: 'model-usv', label: 'Uncrewed boat', family: 'Sea' },
  { id: 'model-warship', label: 'Warship', family: 'Sea' },
  { id: 'model-cargo', label: 'Cargo ship', family: 'Sea' },

  { id: 'model-locomotive', label: 'Locomotive', family: 'Rail' },
  { id: 'model-wagon', label: 'Wagon', family: 'Rail' },
];

const BY_ID = new Map(MODEL_META.map((entry) => [entry.id, entry]));

export const modelMeta = (id) => BY_ID.get(id) ?? null;
