import * as THREE from 'three';

// A slowly turning wireframe globe with orbiting points, drawn behind the banner.
export function mountScene(box) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true }); } catch { return () => {}; }
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, box.clientWidth / box.clientHeight, 0.1, 100);
  camera.position.z = 6;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(box.clientWidth, box.clientHeight);
  box.appendChild(renderer.domElement);
  const globe = new THREE.Mesh(new THREE.IcosahedronGeometry(1.7, 2), new THREE.MeshBasicMaterial({ color: 0xff7a00, wireframe: true, transparent: true, opacity: 0.55 }));
  const points = new Float32Array(900).map(() => (Math.random() - 0.5) * 9);
  const dust = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(points, 3)), new THREE.PointsMaterial({ color: 0xffb066, size: 0.03 }));
  scene.add(globe, dust);
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let frame = 0;
  const draw = () => {
    globe.rotation.y += 0.004; globe.rotation.x += 0.0015; dust.rotation.y -= 0.0008;
    renderer.render(scene, camera);
    if (!still) frame = requestAnimationFrame(draw);
  };
  draw();
  return () => { cancelAnimationFrame(frame); renderer.dispose(); renderer.domElement.remove(); };
}
