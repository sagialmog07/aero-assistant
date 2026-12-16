import { useEffect, useRef } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

import { buildLogo } from "./logoModel";

/**
 * The logo as a solid that turns about its vertical axis. Built from the same numbers as
 * the flat logo (`logoShape.ts`). Loaded only by the login screen, so the rest of the app
 * never downloads three.js.
 *
 * `angleAt` says how far it has turned, at the time `clock` gives. Calls `onFail` if the
 * browser cannot draw it, so the flat logo is shown instead.
 */
export default function LogoScene({
  onFail,
  clock,
  angleAt,
}: {
  onFail: () => void;
  clock: () => number;
  angleAt: (seconds: number) => number;
}) {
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
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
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

    // The box is drawn at one size and scaled by the page, so this is the sharpest it needs.
    const resize = () => {
      const { width, height } = { width: element.offsetWidth, height: element.offsetHeight };
      if (width === 0 || height === 0) return;
      renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();

    let frame = 0;
    const draw = () => {
      logo.group.rotation.y = angleAt(clock());
      renderer.render(scene, camera);
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      logo.dispose();
      scene.environment?.dispose();
      environment.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [onFail, clock, angleAt]);

  // Fills its box, so the canvas never makes the box grow.
  return <div ref={host} style={{ position: "absolute", inset: 0, pointerEvents: "none" }} />;
}
