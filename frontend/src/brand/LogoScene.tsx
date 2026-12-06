import { useEffect, useRef } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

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
const TURN_SECONDS = 9; // one full turn

/**
 * The logo as a solid that turns slowly and leans toward the pointer. Built from the same
 * numbers as the flat logo (`logoShape.ts`). Loaded only by the login screen, so the rest
 * of the app never downloads three.js.
 *
 * Calls `onFail` if the browser cannot draw it, so the flat logo is shown instead.
 */
export default function LogoScene({ onFail }: { onFail: () => void }) {
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      onFail();
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.domElement.style.display = "block";
    renderer.domElement.setAttribute("aria-hidden", "true");
    element.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    // Soft reflections from a simple room, so the surfaces catch the light as they turn.
    const environment = new THREE.PMREMGenerator(renderer);
    scene.environment = environment.fromScene(new RoomEnvironment(), 0.04).texture;
    const key = new THREE.DirectionalLight(0xffffff, 1.6);
    key.position.set(-200, 260, 300);
    scene.add(key);

    const camera = new THREE.PerspectiveCamera(32, 1, 10, 2000);
    camera.position.set(0, 0, 430);

    const logo = buildLogo();
    scene.add(logo.group);

    const resize = () => {
      const { width, height } = element.getBoundingClientRect();
      if (width === 0 || height === 0) return;
      renderer.setSize(width, height, false);
      renderer.domElement.style.width = `${width}px`;
      renderer.domElement.style.height = `${height}px`;
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();

    // The pointer, from -1 to 1 across the window.
    const pointer = { x: 0, y: 0 };
    const onPointer = (event: PointerEvent) => {
      pointer.x = (event.clientX / window.innerWidth) * 2 - 1;
      pointer.y = (event.clientY / window.innerHeight) * 2 - 1;
    };
    window.addEventListener("pointermove", onPointer);

    const clock = new THREE.Clock();
    let lean = { x: 0, y: 0 };
    let frame = 0;
    const draw = () => {
      const seconds = clock.getElapsedTime();
      lean = {
        x: lean.x + (pointer.y * 0.35 - lean.x) * 0.05,
        y: lean.y + (pointer.x * 0.5 - lean.y) * 0.05,
      };
      logo.group.rotation.y = (seconds / TURN_SECONDS) * Math.PI * 2 + lean.y;
      logo.group.rotation.x = lean.x;
      logo.group.position.y = Math.sin(seconds * 1.3) * 4;
      renderer.render(scene, camera);
      frame = requestAnimationFrame(draw);
    };
    draw();

    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onPointer);
      observer.disconnect();
      logo.dispose();
      scene.environment?.dispose();
      environment.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [onFail]);

  // Placed over the whole box, so the canvas never makes the box grow.
  return <div ref={host} style={{ position: "absolute", inset: 0, overflow: "hidden" }} />;
}

/** SVG has y downwards and three.js upwards. */
const flip = (x: number, y: number) => new THREE.Vector2(x, -y);

function buildLogo() {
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

  // The arms, the arc and the dot stand out of both faces. The back is mirrored, so the
  // logo reads the right way round from behind too.
  const face = DEPTH / 2 + BEVEL;
  for (const side of [1, -1]) {
    const layer = new THREE.Group();
    layer.position.z = side * face;
    if (side === -1) layer.scale.x = -1;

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
