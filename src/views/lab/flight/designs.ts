/** What the player shapes. The physics and the 3D models both read these. */
export type Nose = 'cone' | 'ogive' | 'blunt';
export type EngineId = 'f1' | 'j2' | 'rs25' | 'rl10';
export interface StageDesign { engine: EngineId; count: number; /** Tonnes of fuel and oxygen. */ propellant: number }
export interface RocketDesign {
  /** Metres. */ diameter: number;
  /** Bottom stage first, one to three. */ stages: StageDesign[];
  /** Metres each of the four fins sticks out; 0 for none. */ fin: number;
  nose: Nose;
  /** Wall strength against Saturn V's = 1. Stronger is heavier. */ strength: number;
  /** Tonnes to orbit. */ payload: number;
}

export type Skin = 'aluminium' | 'titanium' | 'steel';
export interface JetDesign {
  /** Square metres. */ wing: number;
  /** Metres, tip to tip. */ span: number;
  /** Degrees the front edge of the wing leans back. */ sweep: number;
  /** Wing thickness over its depth, front to back. */ thick: number;
  /** Metres, nose to tail. */ length: number;
  /** Metres across the body. */ width: number;
  engines: 1 | 2;
  /** Full afterburner thrust of each engine at rest at sea level, kN. */ thrust: number;
  /** Tonnes. */ fuel: number;
  /** Tail area over wing area. */ tail: number;
  skin: Skin;
}
