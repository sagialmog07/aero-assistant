import * as THREE from "three";

import {
  ACCENT_WIDTH,
  ARC,
  ARM_WIDTH,
  DOT_RADIUS,
  LOGO_COLORS,
  armSegments,
  roundedCorners,
} from "./logoShape";

const DEPTH = 22; // the hexagon's thickness, in logo units
const BEVEL = 4;
/** SVG has y downwards and three.js upwards. */
const flip = (x: number, y: number) => new THREE.Vector2(x, -y);

export function buildLogo() {
  const group = new THREE.Group();
  const geometries: THREE.BufferGeometry[] = [];
  const keep = <T extends THREE.BufferGeometry>(geometry: T) => (geometries.push(geometry), geometry);

  const body = new THREE.MeshPhysicalMaterial({
    color: LOGO_COLORS.body,
    metalness: 0.25,
    roughness: 0.38,
    clearcoat: 0.7,
    clearcoatRoughness: 0.25,
  });
  const arms = new THREE.MeshStandardMaterial({ color: LOGO_COLORS.arms, roughness: 0.35 });
  const accent = new THREE.MeshStandardMaterial({
    color: LOGO_COLORS.accent,
    roughness: 0.3,
    emissive: LOGO_COLORS.accent,
    emissiveIntensity: 0.3,
  });

  // The hexagon, with rounded corners and a bevelled edge.
  const outline = new THREE.Shape();
  roundedCorners().forEach(([start, corner, end], i) => {
    const s = flip(...start);
    const c = flip(...corner);
    const e = flip(...end);
    if (i === 0) outline.moveTo(s.x, s.y);
    else outline.lineTo(s.x, s.y);
    outline.quadraticCurveTo(c.x, c.y, e.x, e.y);
  });
  outline.closePath();
  const hexagon = keep(
    new THREE.ExtrudeGeometry(outline, {
      depth: DEPTH,
      bevelEnabled: true,
      bevelThickness: BEVEL,
      bevelSize: BEVEL,
      bevelSegments: 5,
      curveSegments: 16,
    }),
  );
  hexagon.translate(0, 0, -DEPTH / 2);
  group.add(new THREE.Mesh(hexagon, body));

  // Keep the same local arc on both faces. The half-turn itself puts it on the left.
  const face = DEPTH / 2 + BEVEL;
  for (const side of [1, -1]) {
    const layer = new THREE.Group();
    layer.position.z = side * face;


    for (const [from, to] of armSegments()) {
      const a = flip(...from);
      const b = flip(...to);
      const length = a.distanceTo(b);
      const capsule = keep(new THREE.CapsuleGeometry(ARM_WIDTH / 2, length, 6, 16));
      const mesh = new THREE.Mesh(capsule, arms);
      mesh.position.set((a.x + b.x) / 2, (a.y + b.y) / 2, 0);
      mesh.rotation.z = Math.atan2(b.y - a.y, b.x - a.x) - Math.PI / 2;
      mesh.scale.z = 0.6;
      layer.add(mesh);
    }

    const points = [];
    for (let step = 0; step <= 24; step++) {
      const degrees = ARC.from + ((ARC.to - ARC.from) * step) / 24;
      const radians = (degrees * Math.PI) / 180;
      const p = flip(ARC.radius * Math.cos(radians), ARC.radius * Math.sin(radians));
      points.push(new THREE.Vector3(p.x, p.y, 0));
    }
    const tube = keep(
      new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points), 32, ACCENT_WIDTH / 2, 10),
    );
    layer.add(new THREE.Mesh(tube, accent));
    for (const end of [points[0]!, points[points.length - 1]!]) {
      const cap = new THREE.Mesh(keep(new THREE.SphereGeometry(ACCENT_WIDTH / 2, 12, 8)), accent);
      cap.position.copy(end);
      layer.add(cap);
    }

    const dot = new THREE.Mesh(keep(new THREE.SphereGeometry(DOT_RADIUS, 32, 16)), accent);
    dot.scale.z = 0.5;
    layer.add(dot);
    group.add(layer);
  }

  return {
    group,
    dispose: () => {
      geometries.forEach((geometry) => geometry.dispose());
      [body, arms, accent].forEach((material) => material.dispose());
    },
  };
}
