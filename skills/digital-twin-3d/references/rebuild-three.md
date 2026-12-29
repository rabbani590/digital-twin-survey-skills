# Rebuild the Three.js bundle

Only needed to update Three.js or to use another part of it in the viewer. Save this as `entry.js`:

```js
export { Scene, PerspectiveCamera, WebGLRenderer, Color, Group, Mesh, MeshLambertMaterial, MeshBasicMaterial, LineBasicMaterial, LineDashedMaterial, LineSegments, Line, BoxGeometry, SphereGeometry, CylinderGeometry, OctahedronGeometry, TetrahedronGeometry, PlaneGeometry, ShapeGeometry, ExtrudeGeometry, EdgesGeometry, BufferGeometry, Shape, Vector2, Vector3, Box3, Raycaster, HemisphereLight, DirectionalLight, GridHelper, DoubleSide, Float32BufferAttribute } from 'three';
export { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
```

Then run:

```bash
npm install three@0.188.0 esbuild
npx esbuild entry.js --bundle --minify --format=iife --global-name=THREE --legal-comments=inline --outfile=three.bundle.min.js
```

Copy the result to `assets/`. The viewer only sees the names exported in `entry.js`.
